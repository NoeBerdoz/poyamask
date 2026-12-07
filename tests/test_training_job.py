import hashlib
import json
import random
import runpy
import threading
import time
from contextlib import nullcontext
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest
import yaml
from google import cloud

from pii_pseudonymizer.baselines import GLINER2_THRESHOLD, load_gliner2_checkpoint
from pii_pseudonymizer.spans import Span
from pii_pseudonymizer.training_pipeline import unpack_checkpoint
from pii_pseudonymizer.training_settings import settings_for

torch = pytest.importorskip("torch")
pytest.importorskip("gliner2")

from gliner2 import AutoExtractor, ExtractorConfig, InputExample  # noqa: E402
from gliner2.training import data as gliner2_data  # noqa: E402
from tokenizers import Tokenizer  # noqa: E402
from tokenizers.models import WordLevel  # noqa: E402
from tokenizers.pre_tokenizers import Whitespace  # noqa: E402
from transformers import DebertaV2Config, PreTrainedTokenizerFast  # noqa: E402

from pii_pseudonymizer.teacher_labels import TARGETS  # noqa: E402


@pytest.fixture(scope="module")
def worker():
    return runpy.run_path(
        "scripts/training/train.py", run_name="pii_pseudonymizer._training_worker"
    )


def tiny_model():
    words = ["[PAD]", "[UNK]", "[CLS]", "[SEP]", "Alice", "calls", "Bob", "writes", "first_name"]
    backend = Tokenizer(WordLevel({word: i for i, word in enumerate(words)}, "[UNK]"))
    backend.pre_tokenizer = Whitespace()
    tokenizer = PreTrainedTokenizerFast(
        tokenizer_object=backend,
        pad_token="[PAD]",
        unk_token="[UNK]",
        cls_token="[CLS]",
        sep_token="[SEP]",
    )
    encoder = DebertaV2Config(
        vocab_size=len(words),
        hidden_size=16,
        intermediate_size=32,
        num_hidden_layers=1,
        num_attention_heads=2,
        relative_attention=True,
    )
    config = ExtractorConfig(
        model_name="local-encoder", counting_layer="count_lstm_v2", max_width=1
    )
    return AutoExtractor.from_config(config, encoder_config=encoder, tokenizer=tokenizer)


def test_screen_training_order_matches_v1_full_epoch(tmp_path, monkeypatch, worker):
    pytest.importorskip("peft")
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    params = yaml.safe_load(Path("params.yaml").read_bytes())
    rows = [{"id": i} for i in range(50_000)]
    full = settings_for(params, "full")
    v1_rows = rows.copy()
    random.Random(full["seed"]).shuffle(v1_rows)

    def loader_for(trainer, ordered_rows):
        examples = [
            InputExample(text=str(row["id"]), entities={"first_name": [str(row["id"])]})
            for row in ordered_rows
        ]
        dataset = trainer._prepare_data(examples)
        loader = trainer._create_dataloader(dataset, trainer.config.batch_size)
        loader.collate_fn = list
        return loader

    def row_ids(loader):
        return [int(row_id) for batch in loader for row_id, _ in batch]

    def config(settings, name):
        return worker["training_config"](
            settings,
            output_dir=str(tmp_path / name),
            num_workers=0,
            fp16=False,
            pin_memory=False,
        )

    legacy = worker["ExtractorTrainer"](tiny_model(), config(full, "legacy"))
    # Plain GLiNER2 shuffles with the global random module, which threads left by
    # earlier tests also draw from. Give it a private one for the reference order.
    with monkeypatch.context() as patched:
        patched.setattr(gliner2_data, "random", random.Random())
        expected = row_ids(loader_for(legacy, v1_rows))
    assert len(expected) == len(rows)

    second_epoch = None
    for i, profile in enumerate(("v1-legacy", "v1-fixed", "lora", "low-lr"), start=1):
        settings = settings_for(params, "screen", profile)
        holdout, screen_rows = worker["split"](rows, settings)
        assert holdout == []
        assert screen_rows[:10_000] == v1_rows[:10_000]
        assert screen_rows == v1_rows
        trainer = worker["Trainer"](tiny_model(), config(settings, profile), tmp_path)
        loader = loader_for(trainer, screen_rows)
        # The loader must be independent of the model's CPU random draws.
        torch.rand(i)
        rng_state = torch.get_rng_state()
        actual = row_ids(loader)
        assert actual[:10_000] == expected[:10_000]
        assert actual == expected
        assert torch.equal(torch.get_rng_state(), rng_state)
        next_epoch = row_ids(loader)
        assert next_epoch != expected
        if second_epoch is None:
            second_epoch = next_epoch
        assert next_epoch == second_epoch


def full_trainer(tmp_path, monkeypatch, worker):
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    settings = settings_for(yaml.safe_load(Path("params.yaml").read_bytes()), "full")
    config = worker["training_config"](
        settings, output_dir=str(tmp_path), num_workers=0, fp16=False, pin_memory=False
    )
    return worker["Trainer"](tiny_model(), config, tmp_path), settings


def test_training_rows_keep_the_seeded_order_while_other_threads_draw(
    tmp_path, monkeypatch, worker
):
    trainer, settings = full_trainer(tmp_path, monkeypatch, worker)
    examples = [InputExample(text=str(i), entities={"first_name": [str(i)]}) for i in range(50_000)]
    expected = [example.text for example in examples]
    undisturbed = random.Random(settings["seed"])
    undisturbed.shuffle(expected)

    def order():
        return [record["input"] for record in trainer._prepare_data(examples).data]

    # Draw from the global random module all the time, as Sentry's metric flushers do.
    stop = threading.Event()

    def draw():
        while not stop.is_set():
            random.random()
            time.sleep(0.0005)

    # Record the global state the trainer leaves, before another draw can move it.
    states = []
    set_state = random.setstate
    monkeypatch.setattr(random, "setstate", lambda state: (states.append(state), set_state(state)))

    noise = threading.Thread(target=draw, daemon=True)
    noise.start()
    try:
        orders = [order() for _ in range(3)]
    finally:
        stop.set()
        noise.join()
    assert all(rows == expected for rows in orders)
    # The collator's sampling then starts from the state the plain shuffle leaves.
    assert states == [undisturbed.getstate()] * 3


def test_overlapping_training_row_builds_keep_their_orders(tmp_path, monkeypatch, worker):
    trainer, settings = full_trainer(tmp_path, monkeypatch, worker)
    a_entered, b_entered, a_done = threading.Event(), threading.Event(), threading.Event()

    class Paused(InputExample):
        """An example whose conversion waits, to hold one build in the middle."""

        def __init__(self, text, entered, wait_for):
            super().__init__(text=text, entities={"first_name": [text]})
            self.entered, self.wait_for = entered, wait_for

        def to_dict(self):
            self.entered.set()
            assert self.wait_for.wait(30)
            return super().to_dict()

    def build(prefix, paused):
        examples = [paused] + [
            InputExample(text=f"{prefix}{i}", entities={"first_name": [f"{prefix}{i}"]})
            for i in range(1, 5_000)
        ]
        expected = [example.text for example in examples]
        random.Random(settings["seed"]).shuffle(expected)
        return examples, expected

    # A enters first, B enters second, A finishes while B is still building.
    a_examples, a_expected = build("a", Paused("a0", a_entered, b_entered))
    b_examples, b_expected = build("b", Paused("b0", b_entered, a_done))
    orders = {}

    def run(name, examples, finished=None):
        orders[name] = [record["input"] for record in trainer._prepare_data(examples).data]
        if finished is not None:
            finished.set()

    first = threading.Thread(target=run, args=("a", a_examples, a_done))
    second = threading.Thread(target=run, args=("b", b_examples))
    first.start()
    assert a_entered.wait(30)
    second.start()
    first.join(60)
    second.join(60)

    assert orders == {"a": a_expected, "b": b_expected}
    assert gliner2_data.random is random


@pytest.mark.parametrize(("count", "holdout_count"), [(7, 0), (7, 3)])
def test_training_split_still_samples_with_a_row_limit(worker, count, holdout_count):
    rows = [{"id": i} for i in range(10)]
    settings = {"rows": count, "holdout_rows": holdout_count, "seed": 1}
    expected = random.Random(1).sample(rows, count + holdout_count)
    holdout, train = worker["split"](rows, settings)
    assert holdout == expected[:holdout_count]
    assert train == expected[holdout_count:]


def test_lora_gradient_rates_and_standalone_checkpoints(tmp_path, monkeypatch, worker):
    pytest.importorskip("peft")
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    torch.manual_seed(30)
    sentences = ["Alice calls", "Bob writes"]
    model = tiny_model()
    with torch.no_grad():
        # Keep the count at one and make the random model produce some spans.
        model.count_pred[-1].bias[1] = 8.0
        model.span_rep.span_rep_layer.out_project[-1].bias.fill_(1.0)
        model.count_embed.transformer.out_projector[-1].bias.fill_(1.0)
    config = worker["training_config"](
        settings_for(yaml.safe_load(Path("params.yaml").read_bytes()), "screen", "lora"),
        output_dir=str(tmp_path / "checkpoints"),
        num_epochs=2,
        batch_size=1,
        gradient_accumulation_steps=2,
        num_workers=0,
        fp16=False,
    )
    gradients = []
    expected = {}

    class CheckingTrainer(worker["Trainer"]):
        def _optimizer_step(self):
            gradients.append(
                {
                    name: param.grad.abs().sum().item()
                    for name, param in self.model.get_base_model().named_parameters()
                    if param.grad is not None
                }
            )
            return super()._optimizer_step()

        def _export(self, archive, *, step, final=False, **extra):
            merged = deepcopy(self.model).merge_and_unload().eval()
            with torch.inference_mode():
                expected[archive] = [
                    merged.extract_entities_long(
                        text, TARGETS, threshold=GLINER2_THRESHOLD, include_spans=True
                    )["entities"]
                    for text in sentences
                ]
            super()._export(archive, step=step, final=final, **extra)

    trainer = CheckingTrainer(model, config, tmp_path / "exports", checkpoint_rows=1)
    optimizer = trainer._create_optimizer()
    assert [group["lr"] for group in optimizer.param_groups] == [1e-4, 5e-4]
    assert len(trainer.resolved_targets) == 3
    assert all(".attention.self." in target for target in trainer.resolved_targets)
    assert all(
        parameter.requires_grad == (not name.startswith("encoder.") or ".lora_" in name)
        for name, parameter in model.named_parameters()
    )
    examples = [
        InputExample(text=text, entities={"first_name": [text.split()[0]]}) for text in sentences
    ]
    summary = trainer.train(train_data=examples)
    assert summary["total_steps"] == 2
    assert len(gradients) == 2
    for step in gradients:
        assert any(value > 0 for name, value in step.items() if ".lora_" in name)
        assert step["span_rep.span_rep_layer.out_project.0.weight"] > 0
        assert step["span_rep.span_rep_layer.out_project.3.weight"] > 0
        assert any(value > 0 for name, value in step.items() if name.startswith("count_embed."))
    assert set(trainer.checkpoints) == {"rows-1.tar.gz", "epoch-1.tar.gz", "model.tar.gz"}
    assert trainer.checkpoints["rows-1.tar.gz"]["step"] == 1
    assert trainer.checkpoints["rows-1.tar.gz"]["rows_seen"] == 2
    assert trainer.checkpoints["epoch-1.tar.gz"]["step"] == 1
    assert trainer.checkpoints["model.tar.gz"]["step"] == 2
    assert not hasattr(trainer.model, "merge_and_unload")

    for archive, metadata in trainer.checkpoints.items():
        path = trainer.outputs / archive
        assert hashlib.sha256(path.read_bytes()).hexdigest() == metadata["sha256"]
        directory = tmp_path / archive.removesuffix(".tar.gz")
        unpack_checkpoint(path, directory)
        detector = load_gliner2_checkpoint(directory)
        assert detector.labels == TARGETS
        for text, entities in zip(sentences, expected[archive], strict=True):
            spans = [
                Span(entity["start"], min(entity["end"], len(text)), label)
                for label, matches in entities.items()
                for entity in matches
                if entity["start"] < min(entity["end"], len(text))
            ]
            assert spans
            assert detector.detect(text) == sorted(spans, key=lambda s: (s.start, s.end))


def test_worker_reads_a_configured_subset(tmp_path, worker):
    data = tmp_path / "alternate.jsonl"
    pointer = data.with_suffix(".jsonl.dvc")
    row = {"id": "example", "text": "Alice"}
    data.write_text(json.dumps(row) + "\n")
    digest = hashlib.md5(data.read_bytes(), usedforsecurity=False).hexdigest()
    pointer.write_text(yaml.safe_dump({"outs": [{"path": data.name, "md5": digest}]}))
    assert worker["read_rows"](pointer) == ([row], digest)
    data.write_text("{}\n")
    with pytest.raises(RuntimeError, match="its DVC pointer says"):
        worker["read_rows"](pointer)


@pytest.mark.parametrize(
    ("machine", "strategy"),
    [("t4", "STANDARD"), ("l4", "STANDARD"), ("l4", "FLEX_START")],
)
def test_worker_records_effective_settings_from_the_staged_files(
    tmp_path, monkeypatch, worker, machine, strategy
):
    params = yaml.safe_load(Path("params.yaml").read_bytes())
    params["training"]["data"] = "data/train/alternate.jsonl.dvc"
    params["training"]["modes"]["screen"].update(rows=1, checkpoint_rows=None)
    params_path = tmp_path / "params.yaml"
    params_path.write_text(yaml.safe_dump(params))
    data = tmp_path / "alternate.jsonl"
    row = {"id": "example", "text": "Alice", "entities": [], "source": "openpii-1m-train"}
    data.write_text(json.dumps(row) + "\n")
    digest = hashlib.md5(data.read_bytes(), usedforsecurity=False).hexdigest()
    pointer = data.with_suffix(".jsonl.dvc")
    pointer.write_text(yaml.safe_dump({"outs": [{"path": data.name, "md5": digest}]}))

    secret = MagicMock()
    secret.__enter__.return_value.access_secret_version.return_value.payload.data = b"fixture"
    monkeypatch.setattr(
        cloud,
        "secretmanager",
        SimpleNamespace(SecretManagerServiceClient=lambda: secret),
        raising=False,
    )
    monkeypatch.setenv("MLFLOW_TRACKING_PASSWORD", "fixture")
    monkeypatch.delenv("TRAINING_MACHINE", raising=False)
    monkeypatch.delenv("TRAINING_SCHEDULING_STRATEGY", raising=False)
    if machine == "l4":
        monkeypatch.setenv("TRAINING_MACHINE", machine)
        monkeypatch.setenv("TRAINING_SCHEDULING_STRATEGY", strategy)
    trainer = Mock(
        resolved_targets=["encoder.encoder.layer.0.attention.self.query_proj"],
        parameter_counts={"trainable": 1},
        skipped_batches=0,
        checkpoints={"model.tar.gz": {"sha256": "0" * 64, "step": 1}},
    )
    trainer.train.return_value = {"total_steps": 1}
    make_trainer = Mock(return_value=trainer)
    run = Mock(return_value=nullcontext(SimpleNamespace(info=SimpleNamespace(run_id="fixture"))))
    mlflow = Mock()
    for name, replacement in {
        "tracked_run": run,
        "mlflow": mlflow,
        "snapshot_download": Mock(),
        "AutoExtractor": Mock(),
        "Trainer": make_trainer,
    }.items():
        monkeypatch.setitem(worker["main"].__globals__, name, replacement)
    outputs = tmp_path / "outputs"
    worker["main"](params_path, "0" * 40, outputs, "screen", "lora")

    assert run.call_args.args[1] == [pointer]
    assert make_trainer.call_args.kwargs["isolate_loader_rng"] is True
    assert make_trainer.call_args.args[1].fp16 is True
    metadata = json.loads((outputs / "training.json").read_bytes())
    effective = metadata["settings"]
    assert effective["run_profile"] == "lora"
    assert effective["data"] == "data/train/alternate.jsonl.dvc"
    assert effective["data_md5"] == digest
    assert effective["supervision"] == "source"
    assert effective["rows"] == effective["epochs"] == 1
    assert effective["lora"]["lr"] == 1e-4 and effective["task_lr"] == 5e-4
    assert effective["machine"] == machine
    assert effective["scheduling_strategy"] == strategy
    assert metadata["checkpoints"] == trainer.checkpoints
    logged = mlflow.log_params.call_args_list[0].args[0]
    assert logged["effective.data_md5"] == digest
    assert logged["effective.machine"] == machine
    assert logged["effective.scheduling_strategy"] == strategy
    assert json.loads(logged["effective.lora"]) == effective["lora"]
