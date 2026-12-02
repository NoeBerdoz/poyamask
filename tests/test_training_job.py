import hashlib
import json
import random
import runpy
from contextlib import closing, nullcontext
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest
import yaml
from google import cloud

from pii_anonymizer.baselines import GLINER2_THRESHOLD, load_gliner2_checkpoint
from pii_anonymizer.spans import Span
from pii_anonymizer.training_pipeline import unpack_checkpoint
from pii_anonymizer.training_settings import settings_for

torch = pytest.importorskip("torch")
pytest.importorskip("gliner2")

from gliner2 import AutoExtractor, ExtractorConfig, InputExample  # noqa: E402
from tokenizers import Tokenizer  # noqa: E402
from tokenizers.models import WordLevel  # noqa: E402
from tokenizers.pre_tokenizers import Whitespace  # noqa: E402
from transformers import DebertaV2Config, PreTrainedTokenizerFast  # noqa: E402

from pii_anonymizer.teacher_labels import TARGETS  # noqa: E402


@pytest.fixture(scope="module")
def worker():
    return runpy.run_path("scripts/training/train.py", run_name="pii_anonymizer._training_worker")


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


def test_word_logits_take_the_best_span_covering_each_word(worker):
    torch.manual_seed(0)
    scores = torch.randn(1, 3, 5, 3)
    expected = [
        max(
            scores[0, :, start, width].max().item()
            for start in range(5)
            for width in range(3)
            if start + width < 5 and start <= word <= start + width
        )
        for word in range(5)
    ]
    assert worker["word_logits"](scores).tolist() == pytest.approx(expected)


def _openpii_row(row_id, text, entities):
    return {"id": row_id, "text": text, "source": "openpii-1m-train", "entities": entities}


def test_student_rows_score_every_label_but_supervise_the_source(worker):
    from pii_anonymizer.teacher_labels import SOURCE_TARGETS

    given = [{"start": 0, "end": 5, "label": "GIVENNAME"}]
    rows = [_openpii_row("a", "Alice calls", given), _openpii_row("b", "Alice calls", given)]
    examples, by_text = worker["student_examples"](rows, lambda text: text + ".")

    assert [list(example.entities) for example in examples] == [TARGETS, TARGETS]
    assert examples[0].entities["first_name"] == ["Alice"]
    supervised = by_text["Alice calls."].supervised
    assert [TARGETS[i] for i in supervised] == SOURCE_TARGETS["openpii-1m-train"]
    with pytest.raises(ValueError, match="share a text"):
        worker["student_examples"]([rows[0], _openpii_row("c", "Alice calls", [])], str)


def test_distillation_loss_mixes_union_and_masked_gold_terms(tmp_path, monkeypatch, worker):
    import sqlite3

    import torch.nn.functional as F

    from pii_anonymizer import union_targets

    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    torch.manual_seed(7)
    text = "Alice calls Bob"
    rows = [_openpii_row("r", text, [{"start": 0, "end": 5, "label": "GIVENNAME"}])]
    model = tiny_model()
    examples, by_text = worker["student_examples"](rows, model.processor._normalize_text)

    class Spans:
        def __init__(self, spans):
            self.spans = spans

        def detect(self, _):
            return self.spans

    # Only GLiNER2-PII finds Bob: Bob 0.75, the rest 0. Alice is gold, so its 0 is left out.
    cache_path = tmp_path / "targets.sqlite"
    with closing(sqlite3.connect(cache_path)) as cache:
        union_targets._prepare(cache, {}, [("r", text)], verify=False)
        union_targets._build(
            cache, [("r", text)], (Spans([Span(12, 15, "first_name")]), Spans([])), 0, 1
        )
    config = worker["training_config"](
        settings_for(yaml.safe_load(Path("params.yaml").read_bytes()), "screen", "v1-fixed"),
        output_dir=str(tmp_path / "checkpoints"),
        batch_size=1,
        num_workers=0,
        fp16=False,
    )
    trainer = worker["Trainer"](model, config, tmp_path)
    loader = trainer._create_dataloader(trainer._prepare_data(examples), 1)
    batch = next(iter(loader))
    model.eval()  # No dropout and no random negative masking, so the reference is exact.

    with torch.no_grad():
        tokens, schemas = model._encode_batch(batch)
        (scores,) = model._compute_training_span_scores_batched(
            tokens, schemas, batch.task_types, batch.structure_labels
        )[0][:1]
        keep = list(by_text[batch.original_texts[0]].supervised)
        length, width = scores.shape[-2:]
        labels = torch.zeros_like(scores)
        labels[0, TARGETS.index("first_name"), 0, 0] = 1  # Alice is word 0, width 0
        valid = torch.tensor(
            [[start + w < length for w in range(width)] for start in range(length)]
        )
        span_bce = F.binary_cross_entropy_with_logits(scores, labels, reduction="none")
        expected_span = (span_bce[:, keep] * valid).sum() / (len(keep) * valid.sum())
        best = [
            max(
                scores[0, :, s, w].max()
                for s in range(length)
                for w in range(width)
                if s + w < length and s <= word <= s + w
            )
            for word in range(length)
        ]
        # Characters of "calls" (word 1, target 0) and "Bob" (word 2, target 0.75).
        logits = torch.stack([best[1]] * 5 + [best[2]] * 3)
        targets = torch.tensor([0.0] * 5 + [0.75] * 3)
        expected_char = F.binary_cross_entropy_with_logits(logits, targets)

        with closing(union_targets.open_cache(cache_path)) as cache:
            control = worker["distillation_forward"](model, batch, alpha=0, rows=by_text)
            mixed = worker["distillation_forward"](
                model, batch, alpha=0.7, rows=by_text, cache=cache
            )

    assert control["total_loss"].item() == pytest.approx(expected_span.item(), rel=1e-5)
    assert control["character_loss"].item() == 0
    assert mixed["character_loss"].item() == pytest.approx(expected_char.item(), rel=1e-5)
    assert mixed["total_loss"].item() == pytest.approx(
        0.7 * expected_char.item() + 0.3 * expected_span.item(), rel=1e-5
    )


def test_student_profiles_need_an_alpha_and_a_pinned_checkpoint():
    params = yaml.safe_load(Path("params.yaml").read_bytes())
    profile = {
        "recipe": "student",
        "encoder_lr": 1.0e-5,
        "task_lr": 5.0e-4,
        "supervision": "source",
        "alpha": 0.5,
        "student_sha256": "a" * 64,
    }
    params["training"]["runs"]["student"] = profile
    settings = settings_for(params, "screen", "student")
    assert (settings["alpha"], settings["student_sha256"]) == (0.5, "a" * 64)
    assert settings["max_hours"] == params["training"]["modes"]["screen"]["max_hours"]
    params["training"]["runs"]["student"] = {**profile, "max_hours": 1.5}
    assert settings_for(params, "screen", "student")["max_hours"] == 1.5
    for key, value, message in [
        ("alpha", 1.5, "alpha must be between 0 and 1"),
        ("student_sha256", "not-a-digest", "student_sha256 must be"),
        ("supervision", "all_targets", "supervision must be source"),
    ]:
        params["training"]["runs"]["student"] = {**profile, key: value}
        with pytest.raises(ValueError, match=message):
            settings_for(params, "screen", "student")
