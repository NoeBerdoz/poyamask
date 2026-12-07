import csv
import json
import tarfile
from hashlib import file_digest, md5
from pathlib import Path
from shutil import copytree
from types import SimpleNamespace

import pytest
import yaml

torch = pytest.importorskip("torch")
pytest.importorskip("gliner2")

from gliner2 import AutoExtractor, ExtractorConfig  # noqa: E402
from tokenizers import Tokenizer  # noqa: E402
from tokenizers.models import WordLevel  # noqa: E402
from tokenizers.pre_tokenizers import Whitespace  # noqa: E402
from torch import nn  # noqa: E402
from transformers import DebertaV2Config, PreTrainedTokenizerFast  # noqa: E402

from pii_pseudonymizer import o3_curve, prune_gliner2, tracking, training_pipeline  # noqa: E402
from pii_pseudonymizer.evaluate import DETECTORS, evaluate  # noqa: E402
from pii_pseudonymizer.quantize_gliner2 import (  # noqa: E402
    MANIFEST_FILE,
    WEIGHTS_FILE,
    load_int8_model,
    main,
)

pytestmark = pytest.mark.usefixtures("isolate_quantized_engine")


def tiny_model(architecture, **options):
    words = ["[PAD]", "[UNK]", "[CLS]", "[SEP]", "[MASK]", "Alice", "writes"]
    tokenizer = Tokenizer(WordLevel({word: index for index, word in enumerate(words)}, "[UNK]"))
    tokenizer.pre_tokenizer = Whitespace()
    tokenizer = PreTrainedTokenizerFast(
        tokenizer_object=tokenizer,
        pad_token="[PAD]",
        unk_token="[UNK]",
        cls_token="[CLS]",
        sep_token="[SEP]",
        mask_token="[MASK]",
    )
    encoder = DebertaV2Config(
        vocab_size=len(words),
        hidden_size=8,
        intermediate_size=16,
        num_hidden_layers=1,
        num_attention_heads=2,
        relative_attention=True,
    )
    config = ExtractorConfig(model_name="local-encoder", architecture=architecture, **options)
    return AutoExtractor.from_config(config, encoder_config=encoder, tokenizer=tokenizer).eval()


def test_local_checkpoint_runs_through_evaluation_and_gate(tmp_path, monkeypatch):
    repo = Path(__file__).resolve().parents[1]
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MLFLOW_ALLOW_FILE_STORE", "true")
    monkeypatch.setenv("MLFLOW_TRACKING_URI", (tmp_path / "mlruns").as_uri())
    client = tracking.MlflowClient()
    proof_experiment = client.create_experiment("tsm-gates-proof")
    monkeypatch.setattr(tracking, "_tracking_client", lambda: client)
    monkeypatch.setattr(training_pipeline, "git_sha", lambda: "a" * 40)

    training_pipeline.OUTPUT.mkdir()
    source = tmp_path / "checkpoint"
    tiny_model("span").save_pretrained(source)
    with tarfile.open(training_pipeline.ARCHIVE, "w:gz") as archive:
        for file in source.rglob("*"):
            if file.is_file():
                archive.add(file, arcname=file.relative_to(source))
    data = (repo / training_pipeline.FIXTURE).read_bytes()
    training_pipeline.DATASET.parent.mkdir(parents=True)
    training_pipeline.DATASET.write_bytes(data)
    digest = md5(data, usedforsecurity=False).hexdigest()
    training_pipeline.POINTER.write_text(
        yaml.safe_dump({"outs": [{"path": training_pipeline.DATASET.name, "md5": digest}]})
    )
    config = yaml.safe_load((repo / "params.yaml").read_bytes())
    config["quality_gate"]["t2_dev_sha256"] = training_pipeline.sha256_file(
        training_pipeline.DATASET
    )
    config["quality_gate"]["demonstration"]["min_recall"] = "0/1"
    config["quality_gate"]["synthetic_proof"] = True
    training_pipeline.PARAMS.write_text(yaml.safe_dump(config))
    training_pipeline.TRAINING.write_text(json.dumps({"run_id": "offline-training"}))
    training_pipeline.LOCK.write_text(
        "stages:\n"
        "  train: {outs: [{path: .pipeline/model.tar.gz, hash: md5, md5: test-train}]}\n"
        "  evaluate: {outs: [{path: .pipeline/evaluation, hash: md5, md5: test-eval}]}\n"
    )

    training_pipeline.run_evaluation()
    training_pipeline.run_gate()

    report = json.loads(training_pipeline.REPORT.read_bytes())
    assert report["verdict"] == "PASS"
    assert report["synthetic_proof"]
    assert report["metrics"]["n_entities"] == "3"
    run = client.get_run(report["run_id"])
    assert run.info.experiment_id == proof_experiment
    assert run.data.tags["dvc.train..pipeline/model.tar.gz.md5"] == "test-train"


def test_forced_reduced_range_reaches_the_int8_loader(tmp_path, monkeypatch):
    import platform

    from pii_pseudonymizer import baselines, quantization, quantize_gliner2

    source = tmp_path / "fp32"
    destination = tmp_path / "int8"
    tiny_model("span").save_pretrained(source)
    main([str(source), str(destination)])
    monkeypatch.setenv("GLINER2_INT8_DIR", str(destination))
    point = DETECTORS["gliner2-int8"]().operating_point

    backend = SimpleNamespace(supported_engines=["x86", "onednn"], engine="x86")
    monkeypatch.setattr(torch.backends, "quantized", backend)
    monkeypatch.setattr(platform, "machine", lambda: "x86_64")
    monkeypatch.setattr(
        quantization, "_supports_full_range", lambda engine: pytest.fail("probe ran")
    )
    requests = []
    real_loader = quantize_gliner2.load_int8_model

    def recording_loader(folder, **options):
        requests.append(options)
        return real_loader(folder, **options)

    monkeypatch.setattr(quantize_gliner2, "load_int8_model", recording_loader)
    detector = baselines.Gliner2Detector(
        int8_dir=destination, activation_range="reduced", _operating_point=point
    )
    assert requests == [{"activation_range": "reduced"}]
    policy = detector.model.quantization_runtime
    assert (policy.engine, policy.activation_range) == ("onednn", "reduced")
    assert "int8 onednn activation_range=reduced" in detector.runtime
    assert backend.engine == "x86"

    with pytest.raises(ValueError, match="applies only to an int8 folder"):
        baselines.Gliner2Detector(checkpoint_dir=source, activation_range="reduced")


@pytest.mark.parametrize("architecture", ["span", "boundary"])
def test_gliner2_int8_folder_loads_without_original_weights(tmp_path, monkeypatch, architecture):
    source = tmp_path / "fp32"
    destination = tmp_path / "int8"
    model = tiny_model(architecture)
    model.save_pretrained(source)
    main([str(source), str(destination)])
    (source / "model.safetensors").unlink()
    emitted = {p for p in destination.rglob("*") if p.is_file()}
    manifest = json.loads((destination / MANIFEST_FILE).read_text())
    assert manifest["source_model"] == source.name
    assert {destination / name for name in manifest["files"]} == emitted
    with (destination / WEIGHTS_FILE).open("rb") as weights:
        digest = file_digest(weights, "sha256").hexdigest()
    assert manifest["weights_sha256"] == digest
    assert [p.name for p in destination.rglob("*") if p.is_file() and p.suffix != ".json"] == [
        WEIGHTS_FILE
    ]

    model = load_int8_model(destination)
    assert model.architecture == architecture
    assert model.encoder.get_input_embeddings().weight().dtype == torch.quint8
    assert type(model.encoder.encoder.layer[0].output.dense) is nn.Linear
    if architecture == "span":
        with torch.inference_mode():
            logits = model._compute_span_scores_core(
                torch.ones(1, 2, 8), torch.ones(1, 1, 8), torch.tensor([2])
            )
        assert torch.isfinite(logits[0, 0, 0, :2]).all()
        assert torch.isneginf(logits[0, 0, 1, 1])

    monkeypatch.setenv("GLINER2_INT8_DIR", str(destination))
    (destination / "build.log").write_text("local notes")
    detector = DETECTORS["gliner2-int8"]()
    assert set(detector.files) == emitted
    policy = detector.model.quantization_runtime
    assert f"int8 {policy.engine} activation_range={policy.activation_range}" in detector.runtime
    assert "float_activation_layers=1 " in detector.runtime
    assert f"source={source.name} sha256:{manifest['artifact_sha256']}" in detector.runtime
    assert all(
        0 <= span.start < span.end <= len("Alice writes")
        for span in detector.detect("Alice writes")
    )


def test_int8_tokenizer_variants_keep_separate_evaluation_rows(tmp_path, monkeypatch):
    first_source = tmp_path / "original" / "checkpoint"
    second_source = tmp_path / "swapped" / "checkpoint"
    tiny_model("span").save_pretrained(first_source)
    copytree(first_source, second_source)
    tokenizer_path = second_source / "tokenizer.json"
    tokenizer = json.loads(tokenizer_path.read_text())
    vocab = tokenizer["model"]["vocab"]
    vocab["Alice"], vocab["writes"] = vocab["writes"], vocab["Alice"]
    tokenizer_path.write_text(json.dumps(tokenizer))

    first = tmp_path / "original-int8"
    second = tmp_path / "swapped-int8"
    main([str(first_source), str(first)])
    main([str(second_source), str(second)])
    manifest = json.loads((first / MANIFEST_FILE).read_text())
    second_manifest = json.loads((second / MANIFEST_FILE).read_text())
    assert manifest["source_model"] == second_manifest["source_model"]
    assert manifest["files"] == second_manifest["files"]
    changed = {
        name
        for name in manifest["files"]
        if name != MANIFEST_FILE and (first / name).read_bytes() != (second / name).read_bytes()
    }
    assert changed == {"tokenizer.json"}

    dataset = tmp_path / "t1.jsonl"
    dataset.write_text(
        '{"id":"1","text":"Alice writes","entities":[{"start":0,"end":5,"label":"PERSON"}]}\n'
    )
    out = tmp_path / "results"
    monkeypatch.setattr("pii_pseudonymizer.evaluate.cpu_name", lambda: "Test CPU")
    for folder in (first, second):
        monkeypatch.setenv("GLINER2_INT8_DIR", str(folder))
        evaluate("gliner2-int8", DETECTORS["gliner2-int8"](), dataset, out)

    for name in ("results.csv", "recall_per_type.csv"):
        with (out / name).open(newline="") as f:
            rows = list(csv.DictReader(f))
        assert len(rows) == 2
        assert len({row["runtime"] for row in rows}) == 2


@pytest.mark.parametrize(
    ("candidate_pool", "scorer"),
    [("per_query", "SparseBoundaryPairScorer"), ("shared", "SharedPoolScorer")],
)
def test_o3_boundary_records_its_scorer_and_refuses_shared_mode(
    tmp_path, monkeypatch, candidate_pool, scorer
):
    source = tmp_path / "checkpoint"
    tiny_model("boundary", boundary_head={"candidate_pool": candidate_pool}).save_pretrained(source)
    (source / "labels.json").write_text('["person"]')
    dataset = tmp_path / "t2-dev.jsonl"
    dataset.write_text('{"id":"1","text":"Alice writes","entities":[]}\n')
    ids = tmp_path / "latency_ids.txt"
    ids.write_text("1\n")
    tokens = tmp_path / "tokens.json"
    monkeypatch.setattr(prune_gliner2, "TRAINING_SUBSET", dataset)
    prune_gliner2.freeze_tokens(source, tokens, "test")
    points = tmp_path / "points"
    o3_curve.build(source, points, tokens)

    rows = o3_curve.score(points, [dataset], tmp_path / "results", latency_ids=ids)
    assert len(rows) == len(o3_curve.POINTS)
    for row in rows:
        assert row["runtime"].endswith(f"span_scorer={scorer}")
        assert row["latency_calls"] == "10"

    def unexpected_evaluation(*args, **kwargs):
        pytest.fail("shared mode must reject boundary checkpoints before evaluation")

    monkeypatch.setattr("pii_pseudonymizer.evaluate.evaluate", unexpected_evaluation)
    shared_out = tmp_path / "shared"
    with pytest.raises(o3_curve.O3Error, match=r"--shared-scorer requires.*span.*boundary"):
        o3_curve.score(points, [dataset], shared_out, shared_scorer=True)
    assert not shared_out.exists()


def test_int8_count_lstm_v2_extracts_entities(tmp_path):
    model = tiny_model("span", counting_layer="count_lstm_v2", max_width=1)
    with torch.no_grad():
        count = model.count_pred[-1]
        count.weight.zero_()
        count.bias.zero_()
        count.bias[1] = 10
        # Make the span and its query agree regardless of the random encoder weights.
        for projection in (
            model.count_embed.transformer.out_projector[-1],
            model.span_rep.span_rep_layer.out_project[-1],
        ):
            projection.weight.zero_()
            projection.bias.fill_(1)

    text = "Alice writes"
    expected = model.extract_entities(text, ["person"], include_spans=True)
    assert expected["entities"]["person"]
    source = tmp_path / "fp32"
    destination = tmp_path / "int8"
    model.save_pretrained(source)
    main([str(source), str(destination)])
    reloaded = load_int8_model(destination)
    layer = reloaded.count_embed.transformer.transformer.layers[0]
    assert layer.linear1.weight().dtype == torch.qint8
    assert reloaded.extract_entities(text, ["person"], include_spans=True) == expected
