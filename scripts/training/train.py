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
from copy import deepcopy
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from types import MethodType

import mlflow
import torch
import torch.nn.functional as F
import yaml
from gliner2 import AutoExtractor, InputExample
from gliner2.training.lora_targets import _resolve_targets
from gliner2.training.trainer import ExtractorTrainer, TrainingConfig
from huggingface_hub import snapshot_download
from torch.optim import AdamW
from torch.utils.data import RandomSampler

if __package__:
    from pii_anonymizer.teacher_labels import TARGETS, to_example
    from pii_anonymizer.tracking import tracked_run
    from pii_anonymizer.training_settings import DEFAULT_MACHINE, STANDARD_SCHEDULING, settings_for
else:
    from teacher_labels import TARGETS, to_example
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


def package(model_dir: Path, archive: Path) -> str:
    """Write the checkpoint folder as a .tar.gz and return its SHA-256."""
    if not (model_dir / "config.json").is_file():
        raise RuntimeError(f"No model checkpoint in {model_dir}")
    (model_dir / "labels.json").write_text(json.dumps(TARGETS) + "\n", encoding="utf-8")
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


def unpack_student(digest: str, destination: Path) -> Path:
    """The student checkpoint of #69, from STUDENTS_DIR in the bucket, checked by its SHA-256."""
    archive = Path(os.environ["STUDENTS_DIR"]) / f"{digest}.tar.gz"
    with archive.open("rb") as handle:
        if hashlib.file_digest(handle, "sha256").hexdigest() != digest:
            raise RuntimeError(f"{archive} does not match its SHA-256")
    with tarfile.open(archive) as handle:
        handle.extractall(destination, filter="data")
    return destination


@dataclass(frozen=True)
class StudentRow:
    row_id: str
    text: str
    gold: tuple[tuple[int, int], ...]
    # Indexes into TARGETS of the labels the row's source annotates.
    supervised: tuple[int, ...]


def student_examples(
    rows: list[dict], normalize
) -> tuple[list[InputExample], dict[str, StudentRow]]:
    """Every row gets all 35 labels, in TARGETS order, so the student scores each of them.

    The gold span loss only sees the labels the row's source annotates (docs/teacher.md).
    `normalize` is GLiNER2's text normalization, which the batch's texts have gone through.
    """
    examples, by_text = [], {}
    for row in rows:
        entities = to_example(
            row["text"], row["entities"], row["source"], supervision="all_targets"
        )
        if list(entities) != TARGETS:
            raise ValueError(f"row {row['id']} has a label outside TARGETS")
        source = to_example(row["text"], row["entities"], row["source"], supervision="source")
        student = StudentRow(
            row["id"],
            row["text"],
            tuple((entity["start"], entity["end"]) for entity in row["entities"]),
            tuple(index for index, label in enumerate(TARGETS) if label in source),
        )
        key = normalize(row["text"])
        previous = by_text.setdefault(key, student)
        if (previous.gold, previous.supervised) != (student.gold, student.supervised):
            raise ValueError(
                f"rows {previous.row_id} and {row['id']} share a text, not their labels"
            )
        examples.append(InputExample(text=row["text"], entities=entities))
    return examples, by_text


def word_logits(scores: torch.Tensor) -> torch.Tensor:
    """The best logit, over every label, of the valid spans covering each word.

    `scores` has GLiNER2's training shape [count, labels, words, widths]. The span at word s
    with width index w covers words s to s + w and is valid when s + w is a word.
    """
    best = scores.amax(dim=(0, 1))
    length, width = best.shape
    return torch.stack(
        [
            F.pad(best[: length - w, w], (d, w - d), value=float("-inf"))
            for w in range(min(width, length))
            for d in range(w + 1)
        ]
    ).amax(dim=0)


def character_targets(row: StudentRow, cache, starts, ends) -> tuple[list[int], list[float]]:
    """For each character the student sees: its word and its union target.

    Whitespace has no target. A zero target on a gold character is left out, so the union's
    misses do not teach the student to drop gold entities (docs/distillation.md).
    """
    from pii_anonymizer.metrics import coverage
    from pii_anonymizer.spans import Span
    from pii_anonymizer.union_targets import load_character_targets

    targets = load_character_targets(cache, row.row_id, row.text)
    gold = coverage(row.text, [Span(start, end, "gold") for start, end in row.gold])
    words, values = [], []
    for word, (start, end) in enumerate(zip(starts, ends, strict=True)):
        # GLiNER2 may append a final period, which is not in the original text.
        for char in range(start, min(end, len(row.text))):
            target = targets[char]
            if target is not None and not (target == 0 and gold[char]):
                words.append(word)
                values.append(target)
    return words, values


def distillation_forward(model, batch, *, alpha: float, rows: dict, cache=None, **_):
    """alpha * mean character BCE against the union targets + (1 - alpha) * mean gold span BCE.

    The span term is GLiNER2's own span loss, with its random masking of negatives, on the
    labels the row's source annotates, divided by the number of valid span-label pairs.
    With alpha = 0, the character term is skipped: the gold-label control.
    """
    if len(batch) == 0:
        return model._empty_loss_dict()
    device = next(model.parameters()).device
    dtype = next(model.parameters()).dtype
    batch = batch.to(device, dtype if dtype != torch.float32 else None)
    token_embs, schema_embs = model._encode_batch(batch)
    all_scores = model._compute_training_span_scores_batched(
        token_embs, schema_embs, batch.task_types, batch.structure_labels
    )
    span_sum = char_sum = torch.zeros((), device=device)
    span_count = char_count = 0
    for i, text in enumerate(batch.original_texts):
        row = rows[text]
        scores = all_scores[i][0] if batch.task_types[i] == ["entities"] else None
        if scores is None:
            raise ValueError(f"row {row.row_id} has no entity scores")
        length, width = scores.shape[-2:]
        keep = list(row.supervised)
        gold = batch.structure_labels[i][0][1][0]
        span_sum = span_sum + model.compute_struct_loss_from_scores(
            scores[:, keep], [1, [[gold[k] for k in keep]]]
        )
        span_count += len(keep) * sum(length - w for w in range(min(width, length)))
        if alpha:
            if len(batch.start_mappings[i]) != length:
                raise ValueError(f"row {row.row_id}: word offsets do not match the scores")
            words, values = character_targets(
                row, cache, batch.start_mappings[i], batch.end_mappings[i]
            )
            if words:
                logits = word_logits(scores)[torch.tensor(words, device=device)].float()
                target = torch.tensor(values, device=device)
                char_sum = char_sum + F.binary_cross_entropy_with_logits(
                    logits, target, reduction="sum"
                )
                char_count += len(words)
    span_loss = span_sum / max(span_count, 1)
    char_loss = char_sum / max(char_count, 1)
    return {
        "total_loss": alpha * char_loss + (1 - alpha) * span_loss,
        "structure_loss": span_loss.detach(),
        "character_loss": char_loss.detach(),
        "batch_size": len(batch),
    }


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
    ):
        self.outputs = outputs
        self.checkpoint_rows = checkpoint_rows
        self.isolate_loader_rng = isolate_loader_rng
        self.rows_seen = 0
        self.checkpoints: dict[str, dict] = {}
        self.skipped_batches = 0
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
        return super()._backward_one(batch, *args, **kwargs)

    def _optimizer_step(self) -> bool:
        applied = super()._optimizer_step()
        if applied and self.checkpoint_rows is not None and self.rows_seen >= self.checkpoint_rows:
            name = f"rows-{self.checkpoint_rows}.tar.gz"
            if name not in self.checkpoints and self.is_main_process:
                self._export(name, step=self.global_step + 1, rows_seen=self.rows_seen)
        return applied

    def _record_failed_batch(self, batch, *, data_loader_step: int, error: BaseException):
        super()._record_failed_batch(batch, data_loader_step=data_loader_step, error=error)
        if not out_of_memory(error):
            raise error
        self.skipped_batches += 1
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

        with TemporaryDirectory(dir=self.output_dir) as temporary:
            directory = Path(temporary) / "model"
            model.save_pretrained(str(directory))
            digest = package(directory, self.outputs / archive)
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


def main(
    params_path: Path, revision: str, outputs: Path, mode: str, profile: str | None = None
) -> None:
    params = yaml.safe_load(params_path.read_bytes())
    settings = settings_for(params, mode, profile)
    pointer = params_path.with_name(Path(settings["data"]).name)
    all_rows, data_md5 = read_rows(pointer)
    holdout, train = split(all_rows, settings)

    from google.cloud import secretmanager

    with secretmanager.SecretManagerServiceClient() as client:
        password = client.access_secret_version(request={"name": PASSWORD_RESOURCE})
    os.environ["MLFLOW_TRACKING_PASSWORD"] = password.payload.data.decode("utf-8")
    outputs.mkdir(parents=True, exist_ok=True)

    student = settings["recipe"] == "student"
    with tracked_run("training", [pointer], params_path, revision) as run:
        mlflow.set_tags(
            {"model": "student" if student else "teacher-v1", "mode": mode}, synchronous=True
        )
        effective = {
            **settings,
            "rows": len(train),
            "data_md5": data_md5,
            "machine": os.getenv("TRAINING_MACHINE", DEFAULT_MACHINE),
            "scheduling_strategy": os.getenv("TRAINING_SCHEDULING_STRATEGY", STANDARD_SCHEDULING),
        }
        mlflow.log_params(
            {
                f"effective.{key}": json.dumps(value) if isinstance(value, dict | list) else value
                for key, value in effective.items()
            },
            synchronous=True,
        )
        if student:
            # Unpack into the job's local working folder, not the bucket mount of the outputs.
            model_path = unpack_student(settings["student_sha256"], Path("student"))
            model = AutoExtractor.from_pretrained(str(model_path)).to("cuda")
            examples, rows_by_text = student_examples(train, model.processor._normalize_text)
            cache = None
            if settings["alpha"]:
                from pii_anonymizer.union_targets import open_cache

                cache = open_cache(params_path.with_name("teacher-v1-union-targets.sqlite"))
            model.forward = MethodType(
                partial(
                    distillation_forward, alpha=settings["alpha"], rows=rows_by_text, cache=cache
                ),
                model,
            )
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
            model = AutoExtractor.from_pretrained(model_path).to("cuda")
        before = recall(model, holdout)
        trainer = Trainer(
            model,
            training_config(settings),
            outputs,
            checkpoint_rows=settings["checkpoint_rows"],
            isolate_loader_rng=profile is not None,
        )
        mlflow.log_params(
            {
                **{f"parameters.{key}": value for key, value in trainer.parameter_counts.items()},
                "lora.resolved_targets": ",".join(trainer.resolved_targets),
            },
            synchronous=True,
        )
        start = time.monotonic()
        summary = trainer.train(train_data=examples)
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
        model_hash = trainer.checkpoints["model.tar.gz"]["sha256"]
        epoch_1 = trainer.checkpoints.get("epoch-1.tar.gz")
        mlflow.log_metrics(metrics, synchronous=True)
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

    (outputs / "training.json").write_text(json.dumps(metadata, indent=2) + "\n")
    print("SUMMARY", json.dumps(metrics), flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]), sys.argv[4], *sys.argv[5:])
