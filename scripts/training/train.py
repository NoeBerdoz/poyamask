"""Fine-tune GLiNER2-PII inside the Agent Platform job.

    python train.py params.yaml <git sha> <outputs dir> ci|trial|full|screen [profile]

The worker writes a standalone archive at each epoch boundary and at the optional
row milestone. The final archive is model.tar.gz. The hashes are recorded in training.json.
"""

import hashlib
import json
import os
import random
import shutil
import sys
import tarfile
import time
from contextlib import ExitStack
from copy import deepcopy
from dataclasses import asdict
from functools import partial
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import mlflow
import torch
import yaml
from gliner2 import AutoExtractor, InputExample
from gliner2.training.data import DataLoader_Factory
from gliner2.training.lora_targets import _resolve_targets
from gliner2.training.trainer import ExtractorDataset, ExtractorTrainer, TrainingConfig
from huggingface_hub import snapshot_download
from torch.optim import AdamW
from torch.utils.data import RandomSampler

if __package__:
    from pii_pseudonymizer.teacher_labels import POLICY31, TARGETS, to_example
    from pii_pseudonymizer.tracking import tracked_run
    from pii_pseudonymizer.training_settings import (
        DEFAULT_MACHINE,
        STANDARD_SCHEDULING,
        settings_for,
    )
else:
    from teacher_labels import POLICY31, TARGETS, to_example
    from tracking import tracked_run
    from training_settings import DEFAULT_MACHINE, STANDARD_SCHEDULING, settings_for

PASSWORD_RESOURCE = "projects/tsmmachledata-projet/secrets/mlflow-training-password/versions/latest"


def read_rows(pointer: Path) -> tuple[list[dict], str]:
    """The training subset, after checking it against the md5 of its DVC pointer."""
    expected = yaml.safe_load(pointer.read_bytes())["outs"][0]["md5"]
    data = pointer.with_suffix("")
    with data.open("rb") as handle:
        digest = hashlib.file_digest(handle, lambda: hashlib.md5(usedforsecurity=False)).hexdigest()
    if digest != expected:
        raise RuntimeError(f"{data} has md5 {digest}, its DVC pointer says {expected}")
    with data.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()], digest


def split(rows: list[dict], settings: dict) -> tuple[list[dict], list[dict]]:
    """The held-out rows and the training rows, drawn with the seed."""
    rng = random.Random(settings["seed"])
    count = settings["rows"]
    holdout = settings["holdout_rows"]
    if count is None or (count == len(rows) and holdout == 0):
        # Use the v1 full-run shuffle when training on the whole subset.
        rows = list(rows)
        rng.shuffle(rows)
    else:
        rows = rng.sample(rows, count + holdout)
    return rows[:holdout], rows[holdout:]


def recall(model, rows: list[dict]) -> float:
    """The share of gold entities whose characters are all masked, as in smart-goals.md."""
    if not rows:
        return float("nan")
    model.eval()
    if hasattr(model, "processor"):
        model.processor.change_mode(is_training=False)
    with torch.no_grad():
        results = model.batch_extract_entities(
            [row["text"] for row in rows], TARGETS, batch_size=16, include_spans=True
        )
    found = total = 0
    for row, result in zip(rows, results, strict=True):
        masked = set()
        for items in result["entities"].values():
            for item in items:
                masked.update(range(item["start"], item["end"]))
        for entity in row["entities"]:
            value = row["text"][entity["start"] : entity["end"]]
            start = entity["start"] + len(value) - len(value.lstrip())
            end = entity["end"] - (len(value) - len(value.rstrip()))
            total += 1
            found += all(index in masked for index in range(start, end))
    return found / total if total else float("nan")


def package(model_dir: Path, archive: Path, labels: list[str] = TARGETS) -> str:
    """Write the checkpoint folder as a .tar.gz and return its SHA-256."""
    if not (model_dir / "config.json").is_file():
        raise RuntimeError(f"No model checkpoint in {model_dir}")
    (model_dir / "labels.json").write_text(json.dumps(labels) + "\n", encoding="utf-8")
    files = sorted(path for path in model_dir.rglob("*") if path.is_file())
    local = model_dir.parent / archive.name
    with tarfile.open(local, "w:gz", compresslevel=1) as handle:
        for path in files:
            handle.add(path, arcname=path.relative_to(model_dir), recursive=False)
    with local.open("rb") as handle:
        digest = hashlib.file_digest(handle, "sha256").hexdigest()
    archive.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(local, archive)
    return digest


def out_of_memory(error: BaseException) -> bool:
    # Inside TorchScript, a CUDA out-of-memory error is a plain RuntimeError.
    return isinstance(error, torch.cuda.OutOfMemoryError) or "out of memory" in str(error)


class Trainer(ExtractorTrainer):
    """Train with separate head and adapter rates and export full checkpoints."""

    def __init__(
        self,
        model,
        config: TrainingConfig,
        outputs: Path,
        *,
        checkpoint_rows: int | None = None,
        isolate_loader_rng: bool = True,
        student: bool = False,
        qat=None,
    ):
        self.outputs = outputs
        self.checkpoint_rows = checkpoint_rows
        self.isolate_loader_rng = isolate_loader_rng
        self.rows_seen = 0
        self.checkpoints: dict[str, dict] = {}
        self.skipped_batches = 0
        self.student = student
        self.qat = qat
        self.batches_seen = 0
        self.pending_batches = 0
        self.loss_checks = 0
        self.weight_checks = 0
        self.nonfinite = None
        self.resolved_targets: list[str] = []
        super().__init__(model, config)
        trainable = sum(p.numel() for p in self.model.parameters() if p.requires_grad)
        encoder_trainable = sum(p.numel() for p in model.encoder.parameters() if p.requires_grad)
        self.parameter_counts = {
            "total": sum(p.numel() for p in self.model.parameters()),
            "trainable": trainable,
            "lora": encoder_trainable if config.use_lora else 0,
            "heads": trainable - encoder_trainable,
        }
        print("TRAINABLE", json.dumps(self.parameter_counts), flush=True)

    def _setup_lora(self):
        if not self.config.use_lora:
            return super()._setup_lora()

        base = self.model
        for selector in self.config.lora_target_modules:
            targets = _resolve_targets(base, [selector])
            if not targets or any(
                not name.startswith("encoder.") or ".attention." not in name for name in targets
            ):
                raise ValueError(f"LoRA target {selector!r} must resolve to encoder attention only")
        self.resolved_targets = _resolve_targets(base, self.config.lora_target_modules)
        super()._setup_lora()
        # The span scorer reads the head weights directly, so train those weights themselves.
        for name, parameter in base.named_parameters():
            if not name.startswith("encoder."):
                parameter.requires_grad_(True)
        print("LORA TARGETS", json.dumps(self.resolved_targets), flush=True)

    def _create_optimizer(self):
        if not self.config.use_lora:
            return super()._create_optimizer()

        base = self.model.get_base_model()
        adapters, heads = [], []
        for name, parameter in base.named_parameters():
            if parameter.requires_grad:
                group = adapters if name.startswith("encoder.") else heads
                group.append(parameter)
        optimizer_kwargs = (
            {"fused": True}
            if self.device.type == "cuda" and self.config.fused_optimizer
            else {"foreach": True}
        )
        # The worker sets encoder_lr to the adapter rate for this recipe.
        return AdamW(
            [
                {"params": adapters, "lr": self.config.encoder_lr},
                {"params": heads, "lr": self.config.task_lr},
            ],
            weight_decay=self.config.weight_decay,
            betas=(self.config.adam_beta1, self.config.adam_beta2),
            eps=self.config.adam_epsilon,
            **optimizer_kwargs,
        )

    def _prepare_data(self, data, is_train=True):
        if not is_train or data is None or isinstance(data, ExtractorDataset):
            return super()._prepare_data(data, is_train)
        # GLiNER2 seeds the global random module and then shuffles the rows with it.
        # A draw from another thread in between (Sentry metric flushers, MLflow
        # telemetry) changes the row order. Load and validate without shuffling,
        # shuffle with a local generator, then apply the sample limit as GLiNER2 does.
        records = DataLoader_Factory.load(
            data, max_samples=-1, shuffle=False, validate=self.config.validate_data
        )
        if records:
            generator = random.Random(self.config.seed)
            generator.shuffle(records)
            # The collator's sampling starts from the state the plain shuffle leaves.
            random.setstate(generator.getstate())
        limit = self.config.max_train_samples
        if limit > 0 and len(records) > limit:
            records = records[:limit]
        return ExtractorDataset(records, shuffle=False, validate=False)

    def _create_dataloader(self, dataset, batch_size, shuffle=True, is_training=True):
        loader = super()._create_dataloader(dataset, batch_size, shuffle, is_training)
        if self.isolate_loader_rng and is_training and isinstance(loader.sampler, RandomSampler):
            # In v1 PyTorch drew the worker seed and then the sampler seed from the
            # seeded CPU RNG. Recreate those draws with independent RNGs.
            generator = torch.Generator().manual_seed(self.config.seed)
            _, sampler_seed = (
                torch.empty(2, dtype=torch.int64).random_(generator=generator).tolist()
            )
            loader.generator = generator.manual_seed(self.config.seed)
            loader.sampler.generator = torch.Generator().manual_seed(sampler_seed)
        return loader

    def _backward_one(self, batch, *args, **kwargs):
        # Count rows presented to training, including any skipped for lack of GPU memory.
        if self.checkpoint_rows is not None:
            self.rows_seen += len(batch)
        self.batches_seen += 1
        loss = super()._backward_one(batch, *args, **kwargs)
        self.pending_batches += 1
        return loss

    def _optimizer_step(self) -> bool:
        scale = self.scaler.get_scale() if self.student and self.config.fp16 else None
        applied = super()._optimizer_step()
        if scale is not None and self.scaler.get_scale() < scale:
            # AMP discards this accumulation window.
            self.skipped_batches += self.pending_batches
        self.pending_batches = 0
        if applied and self.checkpoint_rows is not None and self.rows_seen >= self.checkpoint_rows:
            name = f"rows-{self.checkpoint_rows}.tar.gz"
            if name not in self.checkpoints and self.is_main_process:
                self._export(name, step=self.global_step + 1, rows_seen=self.rows_seen)
        return applied

    def _record_failed_batch(self, batch, *, data_loader_step: int, error: BaseException):
        super()._record_failed_batch(batch, data_loader_step=data_loader_step, error=error)
        if not out_of_memory(error):
            raise error
        self.skipped_batches += 1 + (self.pending_batches if self.student else 0)
        self.pending_batches = 0
        torch.cuda.empty_cache()

    def _save_checkpoint(self, name: str):
        if not self.is_main_process:
            return
        if name == "final":
            # The final archive also serves as the last epoch's checkpoint.
            self._export("model.tar.gz", step=self.global_step, final=True)
        elif self.epoch + 1 < self.config.num_epochs:
            self._export(f"epoch-{self.epoch + 1}.tar.gz", step=self.global_step)

    def _export(self, archive: str, *, step: int, final: bool = False, **extra) -> None:
        model = self.model
        if self.student:
            self.weight_checks += 1
            with torch.no_grad():
                maxima = [
                    torch.linalg.vector_norm(p.detach().reshape(-1), ord=float("inf"))
                    for p in model.parameters()
                    if p.numel()
                ]
                if not torch.isfinite(torch.stack(maxima)).all().item():
                    self.nonfinite = "weights"
                    raise FloatingPointError("Non-finite student weights")
        if self.config.use_lora:
            if final:
                model = self.model = model.merge_and_unload()
                self.lora_layers.clear()
            else:
                # Copy tensors straight to the CPU to avoid duplicating the model on the T4.
                memo = {
                    id(p): torch.nn.Parameter(p.detach().to("cpu", copy=True), p.requires_grad)
                    for p in model.parameters()
                }
                memo.update({id(b): b.detach().to("cpu", copy=True) for b in model.buffers()})
                model = deepcopy(model, memo).merge_and_unload()

        if self.qat is not None:
            if not final:
                raise ValueError("QAT only exports the end of epoch checkpoint")
            self.qat.strip()
            model.float()

        with TemporaryDirectory(dir=self.output_dir) as temporary:
            directory = Path(temporary) / "model"
            model.save_pretrained(str(directory))
            digest = package(
                directory, self.outputs / archive, POLICY31 if self.student else TARGETS
            )
        checkpoint = {"sha256": digest, "step": step, "epoch": self.epoch + 1, **extra}
        self.checkpoints[archive] = checkpoint
        if archive == "epoch-1.tar.gz":
            (self.outputs / "epoch-1.json").write_text(json.dumps(checkpoint) + "\n")
        print("CHECKPOINT", archive, json.dumps(checkpoint), flush=True)


def training_config(settings: dict, **overrides) -> TrainingConfig:
    lora = settings.get("lora")
    config = {
        "output_dir": "checkpoint",
        "seed": settings["seed"],
        "num_epochs": settings["epochs"],
        "batch_size": settings["batch_size"],
        "gradient_accumulation_steps": settings["gradient_accumulation_steps"],
        "encoder_lr": settings["encoder_lr"],
        "task_lr": settings["task_lr"],
        "fp16": True,
        "eval_strategy": "epoch",
        "save_best": False,
        "num_workers": 2,
        "skip_step_errors": True,
    }
    if settings.get("student"):
        # The validated frozen rows carry cache IDs and source supervision in
        # their schemas. The generic sanitizer drops these fields.
        config["validate_data"] = False
    if settings.get("student", {}).get("role") == "qat":
        config.update(weight_decay=0.01, scheduler_type="linear", warmup_ratio=0.1)
    if lora:
        config.update(
            use_lora=True,
            encoder_lr=lora["lr"],
            lora_r=lora["r"],
            lora_alpha=lora["alpha"],
            lora_dropout=lora["dropout"],
            lora_target_modules=lora["target_modules"],
        )
    return TrainingConfig(**(config | overrides))


def prepare_student_files(work: Path, pointer: Path, binding: dict) -> None:
    """Copy the additional inputs from the staged cloud directory onto worker disk."""
    staged = Path(binding["staged_directory"])
    shutil.copytree(staged / "pii_pseudonymizer", work / "pii_pseudonymizer")
    if binding.get("source_checkpoint_sha256"):
        from pii_pseudonymizer.student import QAT_SOURCE_NAME

        shutil.copyfile(staged / QAT_SOURCE_NAME, work / QAT_SOURCE_NAME)
    else:
        shutil.copytree(staged / "student-init", work / "student-init")
    if binding["selection_sha256"]:
        name = "student-selection.json"
        shutil.copyfile(staged / name, work / name)
    pointer.parent.mkdir(parents=True, exist_ok=True)
    for path in (pointer, pointer.with_suffix("")):
        (work / path.name).rename(path)
    if binding["cache_sha256"]:
        name = "teacher-v2-targets.sqlite"
        shutil.copyfile(staged / name, pointer.parent / name)


def main(
    params_path: Path,
    revision: str,
    outputs: Path,
    mode: str,
    profile: str | None = None,
    student_inputs: str | None = None,
) -> None:
    params = yaml.safe_load(params_path.read_bytes())
    settings = settings_for(params, mode, profile)
    student = settings.get("student")
    pointer = (
        params_path.parent / settings["data"]
        if student
        else params_path.with_name(Path(settings["data"]).name)
    )
    if bool(student) != bool(student_inputs):
        raise ValueError("Student jobs require verified staged student inputs")
    inputs = json.loads(student_inputs) if student else None
    qat = bool(student and student.get("role") == "qat")
    if student:
        prepare_student_files(params_path.parent, pointer, inputs)
    all_rows, data_md5 = read_rows(pointer)
    holdout, train = split(all_rows, settings)

    from google.cloud import secretmanager

    with secretmanager.SecretManagerServiceClient() as client:
        password = client.access_secret_version(request={"name": PASSWORD_RESOURCE})
    os.environ["MLFLOW_TRACKING_PASSWORD"] = password.payload.data.decode("utf-8")
    outputs.mkdir(parents=True, exist_ok=True)

    with tracked_run("training", [pointer], params_path, revision) as run, ExitStack() as stack:
        effective = {
            **settings,
            "rows": len(train),
            "data_md5": data_md5,
            "machine": os.getenv("TRAINING_MACHINE", DEFAULT_MACHINE),
            "scheduling_strategy": os.getenv("TRAINING_SCHEDULING_STRATEGY", STANDARD_SCHEDULING),
        }
        cache = None
        if student:
            from pii_pseudonymizer.student import (
                INITIAL_MANIFEST,
                QAT_CACHE_SHA256,
                QAT_SOURCE_NAME,
                QAT_SOURCE_SHA256,
                TOKEN_SHA256,
                extract_checkpoint,
                file_sha256,
                student_configuration,
                verify_initial_checkpoint,
                verify_screen_identity,
            )
            from pii_pseudonymizer.student_loss import student_forward, training_examples
            from pii_pseudonymizer.teacher_targets import CACHE, SUBSET_MD5, open_training_cache

            if data_md5 != SUBSET_MD5 or effective["machine"] != "l4" or len(train) != 50_000:
                raise ValueError("Student jobs require the frozen v2 subset and L4")
            selection = None
            if student["mode"] == "full" and not qat:
                selection_path = params_path.with_name("student-selection.json")
                if file_sha256(selection_path) != inputs["selection_sha256"]:
                    raise ValueError("Staged student selection SHA-256 mismatch")
                selection = json.loads(selection_path.read_bytes())
            student = student_configuration(student, selection)
            params_sha256 = file_sha256(params_path)
            if selection:
                verify_screen_identity(selection, revision, params_sha256)
            model_path = params_path.with_name("student-init")
            if qat:
                from pii_pseudonymizer.student_qat import SCHEME

                source = params_path.with_name(QAT_SOURCE_NAME)
                if inputs["source_checkpoint_sha256"] != QAT_SOURCE_SHA256:
                    raise ValueError("QAT source archive binding differs from the frozen recipe")
                extract_checkpoint(source, model_path, QAT_SOURCE_SHA256)
                if json.loads((model_path / "labels.json").read_bytes()) != POLICY31:
                    raise ValueError("QAT source must use ordered POLICY31")
                effective.update(
                    base_model="student-distilled epoch 2",
                    model_revision=QAT_SOURCE_SHA256,
                    source_checkpoint_sha256=QAT_SOURCE_SHA256,
                    vocabulary_tokens_sha256=TOKEN_SHA256["full"],
                    quantization_scheme=SCHEME,
                )
            else:
                if file_sha256(model_path / INITIAL_MANIFEST) != inputs["initial_sha256"]:
                    raise ValueError("Staged initial checkpoint manifest SHA-256 mismatch")
                initial = verify_initial_checkpoint(model_path, student)
                if (
                    selection
                    and initial["files_sha256"] != selection["choice"]["initial_files_sha256"]
                ):
                    raise ValueError("Full runs must use the selected screen's initial weights")
                effective.update(
                    base_model=initial["teacher_operating_point"],
                    model_revision=initial["files_sha256"],
                    teacher_archive_sha256=initial["teacher_archive_sha256"],
                    initial_files_sha256=initial["files_sha256"],
                    vocabulary_tokens_sha256=initial["tokens_sha256"],
                )
            digest = inputs["cache_sha256"]
            if qat and digest != QAT_CACHE_SHA256:
                raise ValueError("QAT requires the frozen cache digest")
            if student["alpha"]:
                if file_sha256(params_path.parent / CACHE) != digest:
                    raise ValueError("Staged target cache SHA-256 mismatch")
                if selection and digest != selection["choice"]["cache_sha256"]:
                    raise ValueError("Full run must use the selected screen's target cache")
                cache = stack.enter_context(
                    open_training_cache(params_path.parent / CACHE, pointer.with_suffix(""))
                )
            elif digest is not None:
                raise ValueError("The gold-only control takes no target cache")
            effective.update(
                student=student,
                target_cache_sha256=digest,
                selection_sha256=inputs["selection_sha256"],
                params_sha256=params_sha256,
            )
            examples = training_examples(train)
        else:
            examples = [
                InputExample(
                    text=row["text"],
                    entities=to_example(
                        row["text"],
                        row["entities"],
                        row["source"],
                        supervision=settings["supervision"],
                    ),
                )
                for row in train
            ]
            model_path = snapshot_download(
                settings["base_model"], revision=settings["model_revision"]
            )

        mlflow.set_tags(
            {"model": "student" if student else "teacher-v1", "mode": mode}, synchronous=True
        )
        mlflow.log_params(
            {
                f"effective.{key}": json.dumps(value) if isinstance(value, dict | list) else value
                for key, value in effective.items()
            },
            synchronous=True,
        )
        model_options = {"attention_backend": "standard"} if qat else {}
        model = AutoExtractor.from_pretrained(str(model_path), **model_options).to("cuda")
        qat_modules = None
        if qat:
            from pii_pseudonymizer.student import VOCAB_SIZES
            from pii_pseudonymizer.student_qat import StudentQAT

            if (
                model.encoder.config.num_hidden_layers != 6
                or model.encoder.get_input_embeddings().num_embeddings != VOCAB_SIZES["full"]
            ):
                raise ValueError("QAT requires the six-layer full-vocabulary student")
            qat_modules = StudentQAT(model)
        if student:
            model.processor.sampling_config = None
        before = recall(model, holdout)
        trainer = Trainer(
            model,
            training_config(settings),
            outputs,
            checkpoint_rows=settings["checkpoint_rows"],
            isolate_loader_rng=profile is not None,
            student=bool(student),
            qat=qat_modules,
        )
        if student:
            objective = partial(student_forward, model, alpha=student["alpha"], cache=cache)

            def checked_forward(batch):
                trainer.loss_checks += 1
                try:
                    return objective(batch)
                except FloatingPointError:
                    trainer.nonfinite = "loss"
                    raise

            stack.enter_context(patch.object(model, "forward", checked_forward))
        mlflow.log_params(
            {
                **{f"parameters.{key}": value for key, value in trainer.parameter_counts.items()},
                "lora.resolved_targets": ",".join(trainer.resolved_targets),
            },
            synchronous=True,
        )
        start = time.monotonic()
        failure = None
        try:
            summary = trainer.train(train_data=examples)
        except FloatingPointError:
            if not student or trainer.nonfinite is None:
                raise
            failure = f"non-finite {trainer.nonfinite}"
            summary = {"total_steps": trainer.global_step}
        if student and not failure and 100 * trainer.skipped_batches > trainer.batches_seen:
            failure = "more than 1% skipped batches"
        seconds = time.monotonic() - start

        train_chars = sum(len(r["text"]) for r in train)
        chars_per_second = train_chars * settings["epochs"] / seconds
        all_chars = sum(len(r["text"]) for r in all_rows)
        metrics = {
            "train_rows": len(train),
            "holdout_rows": len(holdout),
            "train_chars": train_chars,
            "train_seconds": seconds,
            "rows_per_second": len(train) * settings["epochs"] / seconds,
            "chars_per_second": chars_per_second,
            # The training time of the full subset at this speed, without setup.
            "full_run_hours_estimate": all_chars * settings["epochs"] / chars_per_second / 3600,
            "total_steps": summary["total_steps"],
            "gpu_max_memory_gb": torch.cuda.max_memory_allocated() / 1e9,
            "skipped_batches": trainer.skipped_batches,
        }
        if holdout:
            metrics["recall_before"] = before
            metrics["recall_after"] = recall(trainer.model, holdout)
        if student:
            metrics.update(
                batches_seen=trainer.batches_seen,
                loss_checks=trainer.loss_checks,
                weight_checks=trainer.weight_checks,
            )
        model_hash = trainer.checkpoints.get("model.tar.gz", {}).get("sha256")
        epoch_1 = trainer.checkpoints.get("epoch-1.tar.gz")
        mlflow.log_metrics(metrics, synchronous=True)
        if model_hash:
            mlflow.log_param("model_sha256", model_hash, synchronous=True)
        if epoch_1:
            mlflow.log_param("epoch_1_sha256", epoch_1["sha256"], synchronous=True)
        metadata = {
            "git_sha": revision,
            "run_id": run.info.run_id,
            "mode": mode,
            "model_sha256": model_hash,
            "epoch_1": epoch_1,
            "checkpoints": trainer.checkpoints,
            "settings": effective,
            "lora_resolved_targets": trainer.resolved_targets,
            "parameter_counts": trainer.parameter_counts,
            "metrics": metrics,
        }
        if student:
            metadata.update(
                status="failed" if failure else "succeeded",
                failure=failure,
                training_config=asdict(trainer.config),
                runtime={name: version(name) for name in ("torch", "gliner2", "transformers")},
            )
            metrics["nonfinite"] = trainer.nonfinite
            mlflow.set_tag("student_status", metadata["status"], synchronous=True)

    (outputs / "training.json").write_text(json.dumps(metadata, indent=2) + "\n")
    print("SUMMARY", json.dumps(metrics), flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]), sys.argv[4], *sys.argv[5:])
