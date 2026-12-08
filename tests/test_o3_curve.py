import csv
import json
import os
import shutil

import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("gliner2")

from gliner2 import AutoExtractor, ExtractorConfig  # noqa: E402
from tokenizers import Tokenizer  # noqa: E402
from tokenizers.models import WordLevel  # noqa: E402
from tokenizers.pre_tokenizers import Whitespace  # noqa: E402
from transformers import DebertaV2Config, PreTrainedTokenizerFast  # noqa: E402

from pii_pseudonymizer import o3_curve, operating_points, prune_gliner2  # noqa: E402
from pii_pseudonymizer.model_identity import ModelArchiveError  # noqa: E402
from pii_pseudonymizer.quantize_gliner2 import MANIFEST_FILE, Int8SpanExtractor  # noqa: E402
from pii_pseudonymizer.teacher_labels import POLICY31  # noqa: E402

pytestmark = pytest.mark.usefixtures("isolate_quantized_engine")

TEXT = "Alice writes"


def _tiny_checkpoint(folder):
    words = ["[PAD]", "removed", "[UNK]", "[CLS]", "[SEP]", "alice", "writes", "person"]
    backend = Tokenizer(WordLevel({word: index for index, word in enumerate(words)}, "[UNK]"))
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
        hidden_size=8,
        intermediate_size=16,
        num_hidden_layers=1,
        num_attention_heads=2,
        relative_attention=True,
    )
    config = ExtractorConfig(
        model_name="local-encoder", counting_layer="count_lstm_v2", max_width=1
    )
    model = AutoExtractor.from_config(config, encoder_config=encoder, tokenizer=tokenizer).eval()
    with torch.no_grad():
        # Predict one entity and make every span match its query, whatever the encoder says.
        count = model.count_pred[-1]
        count.weight.zero_()
        count.bias.zero_()
        count.bias[1] = 10
        for layer in (
            model.count_embed.transformer.out_projector[-1],
            model.span_rep.span_rep_layer.out_project[-1],
        ):
            layer.weight.zero_()
            layer.bias.fill_(1)
    model.save_pretrained(folder)
    (folder / "labels.json").write_text(json.dumps(["person"]))


def _bytes_on_disk(folder):
    """Every file of the folder, summed independently of the code under test."""
    return sum(
        os.stat(os.path.join(root, name)).st_size
        for root, _, names in os.walk(folder)
        for name in names
    )


@pytest.fixture
def points(tmp_path, monkeypatch, request, map_model_folder):
    source = tmp_path / "checkpoint"
    _tiny_checkpoint(source)
    subset = tmp_path / "train.jsonl"
    subset.write_text(json.dumps({"text": TEXT}) + "\n", encoding="utf-8")
    monkeypatch.setattr(prune_gliner2, "TRAINING_SUBSET", subset)
    tokens = tmp_path / "tokens.json"
    prune_gliner2.freeze_tokens(source, tokens, "test")
    folder = tmp_path / "points" / "tiny"
    args = ["build", str(source), str(folder), "--tokens", str(tokens)]
    if getattr(request, "param", None):
        real_sha = next(
            sha for sha, point in operating_points.MAPPING.items() if point.threshold == 0.40
        )
        with pytest.raises(ModelArchiveError, match="does not match"):
            o3_curve.build(source, folder, tokens, archive_sha256=real_sha)
        assert not folder.exists()
        map_model_folder(source, "2" * 64)
    o3_curve.main(args)
    return folder


@pytest.mark.parametrize("points", [True], indirect=True)
def test_all_points_use_the_source_archive_operating_point(points):
    manifest = o3_curve.read_manifest(points)
    for point in o3_curve.POINTS:
        detector = o3_curve.load_point(manifest, point)
        assert detector.labels == POLICY31
        assert detector.operating_point.threshold == 0.40
        assert detector.operating_point.threshold_source == "mapping"
    overridden = o3_curve.load_point(manifest, "fp32", labels=["person"], threshold=0.6)
    assert overridden.labels == ["person"]
    assert overridden.operating_point.threshold == 0.6
    assert overridden.operating_point.threshold_source == "override"
    manifest["archive_sha256"] = "1" * 64
    with pytest.raises(ModelArchiveError, match="does not match"):
        o3_curve.load_point(manifest, "pruned-int8")


def test_build_writes_three_points_with_exact_sizes(points):
    manifest = o3_curve.read_manifest(points)
    assert manifest["name"] == "tiny"
    assert manifest["labels"] == ["person"]
    assert list(manifest["points"]) == list(o3_curve.POINTS)
    for record in manifest["points"].values():
        assert record["size_bytes"] == _bytes_on_disk(record["path"])

    pruned = points / "pruned"
    vocab = json.loads((pruned / "tokenizer.json").read_text())["model"]["vocab"]
    assert "removed" not in vocab
    sizes = [manifest["points"][point]["size_bytes"] for point in o3_curve.POINTS]
    assert sizes[1] < sizes[0]

    # The int8 point keeps the checkpoint's labels, listed in its manifest.
    int8 = points / "pruned-int8"
    assert json.loads((int8 / "labels.json").read_text()) == ["person"]
    assert "labels.json" in json.loads((int8 / MANIFEST_FILE).read_text())["files"]
    with pytest.raises(FileExistsError):
        o3_curve.build(points.parent.parent / "checkpoint", points)


def test_build_refuses_nested_output_before_writing(tmp_path):
    source = tmp_path / "checkpoint"
    _tiny_checkpoint(source)
    alias = tmp_path / "alias"
    alias.symlink_to(source, target_is_directory=True)
    files_before = sorted(source.rglob("*"))
    bytes_before = _bytes_on_disk(source)
    for output in (source / "nested" / "points", alias / "nested" / "points", source):
        with pytest.raises(o3_curve.O3Error, match="must be outside source checkpoint"):
            o3_curve.build(source, output)
    assert sorted(source.rglob("*")) == files_before
    assert _bytes_on_disk(source) == bytes_before


def test_each_point_is_scored_alone_with_exact_sizes(points, tmp_path, monkeypatch):
    dataset = tmp_path / "t2-dev.jsonl"
    dataset.write_text(
        json.dumps(
            {"id": "a", "text": TEXT, "entities": [{"start": 0, "end": 5, "label": "PERSON"}]}
        )
        + "\n"
    )
    latency_ids = tmp_path / "latency_ids.txt"
    latency_ids.write_text("a\n")
    monkeypatch.setattr("pii_pseudonymizer.evaluate.cpu_name", lambda: "Test CPU")
    out = tmp_path / "results"

    o3_curve.score(points, [dataset], out, latency_ids=latency_ids)

    manifest = o3_curve.read_manifest(points)
    with (out / "results.csv").open(newline="") as file:
        rows = {row["model"]: row for row in csv.DictReader(file)}
    assert set(rows) == {"tiny-fp32", "tiny-pruned", "tiny-pruned-int8"}
    for point in o3_curve.POINTS:
        row = rows[f"tiny-{point}"]
        record = manifest["points"][point]
        assert int(row["size_bytes"]) == record["size_bytes"] == _bytes_on_disk(record["path"])
        assert record["sha256"] in row["runtime"]
        assert (row["n_protected"], row["n_entities"]) == ("1", "1")
        assert row["latency_calls"] == "10"
        assert row["cpu"] == "Test CPU"
    assert "int8" in rows["tiny-pruned-int8"]["runtime"]
    assert rows["tiny-pruned-int8"]["runtime"].endswith("span_scorer=non-factorized")
    for point in ("fp32", "pruned"):
        assert rows[f"tiny-{point}"]["runtime"].endswith("span_scorer=factorized")

    table = o3_curve.table(o3_curve.read_rows(out / "results.csv", ["tiny"], "Test CPU"), ["tiny"])
    assert "| `tiny-pruned-int8` |" in table
    assert "100.00 % (1 / 1)" in table

    from pii_pseudonymizer import evaluate

    original_evaluate = evaluate.evaluate
    original_scorer = Int8SpanExtractor._compute_span_scores_core
    observed = []
    scorer_calls = 0

    def count_scorer_calls(self, *args, **kwargs):
        nonlocal scorer_calls
        scorer_calls += 1
        return original_scorer(self, *args, **kwargs)

    def check_scorer(model, detector, *args):
        assert detector.model._compute_span_scores_core.__func__ is count_scorer_calls
        calls_before = scorer_calls
        row = original_evaluate(model, detector, *args)
        assert scorer_calls > calls_before
        observed.append(model)
        return row

    monkeypatch.setattr(Int8SpanExtractor, "_compute_span_scores_core", count_scorer_calls)
    monkeypatch.setattr(evaluate, "evaluate", check_scorer)
    o3_curve.score(points, [dataset], out, latency_ids=latency_ids, shared_scorer=True)

    assert observed == [f"tiny-{point}-shared-scorer" for point in o3_curve.POINTS]
    results = out / "results.csv"
    deployed = o3_curve.read_rows(results, ["tiny"], "Test CPU")
    assert deployed == {(model, "t2-dev"): row for model, row in rows.items()}
    shared = o3_curve.read_rows(results, ["tiny"], "Test CPU", shared_scorer=True)
    assert shared.keys() == deployed.keys()
    for row in shared.values():
        assert row["runtime"].endswith("span_scorer=non-factorized")
        assert (row["n_protected"], row["latency_calls"]) == ("1", "10")
    shared_table = o3_curve.table(shared, ["tiny"])
    assert "| `tiny-pruned-int8-shared-scorer` |" in shared_table
    assert shared_table.count("| non-factorized |") == len(o3_curve.POINTS)


def test_an_already_quantized_checkpoint_is_scored_as_its_only_point(
    points, tmp_path, monkeypatch, map_model_folder
):
    # The delivered student exists only as a pruned int8 folder, like a built pruned-int8 point.
    student = tmp_path / "student-int8"
    shutil.copytree(points / "pruned-int8", student)
    map_model_folder(student, "3" * 64, name="fixture-student")
    folder = tmp_path / "points" / "student"
    o3_curve.main(["build", "--quantized", str(student), str(folder)])

    manifest = o3_curve.read_manifest(folder)
    assert list(manifest["points"]) == ["pruned-int8"]
    assert manifest["archive_sha256"] == "3" * 64
    assert manifest["labels"] == POLICY31
    assert manifest["points"]["pruned-int8"]["size_bytes"] == _bytes_on_disk(student)
    assert sorted(path.name for path in folder.iterdir()) == [o3_curve.MANIFEST]
    with pytest.raises(o3_curve.O3Error, match="no fp32 point"):
        o3_curve.load_point(manifest, "fp32")

    dataset = tmp_path / "t2-dev.jsonl"
    dataset.write_text(
        json.dumps(
            {"id": "a", "text": TEXT, "entities": [{"start": 0, "end": 5, "label": "PERSON"}]}
        )
        + "\n"
    )
    latency_ids = tmp_path / "latency_ids.txt"
    latency_ids.write_text("a\n")
    monkeypatch.setattr("pii_pseudonymizer.evaluate.cpu_name", lambda: "Test CPU")
    out = tmp_path / "results"
    rows = o3_curve.score(folder, [dataset], out, latency_ids=latency_ids)

    assert [row["model"] for row in rows] == ["student-pruned-int8"]
    assert int(rows[0]["size_bytes"]) == _bytes_on_disk(student)
    assert "int8" in rows[0]["runtime"]
    detector = o3_curve.load_point(manifest, "pruned-int8")
    assert detector.operating_point.name == "fixture-student"
    assert detector.operating_point.threshold == 0.40
    assert o3_curve.read_rows(out / "results.csv", ["student"], "Test CPU").keys() == {
        ("student-pruned-int8", "t2-dev")
    }
    (student / "labels.json").write_text(json.dumps(["changed"]))
    with pytest.raises(o3_curve.O3Error, match="changed since build"):
        o3_curve.load_point(manifest, "pruned-int8")


def test_quantized_build_refuses_an_unknown_or_weightless_folder(
    points, tmp_path, map_model_folder
):
    # A valid int8 artifact that no mapping knows must not pass as the delivered student.
    other = tmp_path / "other-int8"
    shutil.copytree(points / "pruned-int8", other)
    with pytest.raises(o3_curve.O3Error, match="not a recognised model"):
        o3_curve.build(other, tmp_path / "out" / "student", quantized=True)
    with pytest.raises(ModelArchiveError, match="does not match"):
        o3_curve.build(other, tmp_path / "out" / "student", archive_sha256="4" * 64, quantized=True)

    # A known folder without int8 weights is no int8 point.
    weightless = tmp_path / "weightless"
    weightless.mkdir()
    (weightless / "labels.json").write_text(json.dumps(["person"]))
    map_model_folder(weightless, "5" * 64)
    with pytest.raises(o3_curve.O3Error, match="not an int8 folder"):
        o3_curve.build(weightless, tmp_path / "out" / "student", quantized=True)
    assert not (tmp_path / "out").exists()


def test_a_changed_point_is_refused(points, tmp_path):
    weights = points / "pruned" / "model.safetensors"
    with weights.open("ab") as file:
        file.write(b"\0")
    with pytest.raises(o3_curve.O3Error, match="changed since build"):
        o3_curve.score(points, [tmp_path / "t2-dev.jsonl"], tmp_path, only=["pruned"])


def test_t2_final_is_refused_before_anything_is_read(tmp_path, monkeypatch):
    def no_reading(*args, **kwargs):
        raise AssertionError("nothing may be loaded")

    monkeypatch.setattr(o3_curve, "read_manifest", no_reading)
    monkeypatch.setattr("pii_pseudonymizer.evaluate.load_dataset", no_reading)
    for name in ("t2-final.jsonl", "t2-final-holdout.json"):
        with pytest.raises(o3_curve.O3Error, match="T2-final"):
            o3_curve.score(tmp_path, [tmp_path / "t2-dev.jsonl", tmp_path / name], tmp_path)
    with pytest.raises(SystemExit):
        o3_curve.main(["score", str(tmp_path), str(tmp_path / "t2-final.jsonl")])
    assert not any(name.startswith("t2-final") for name in (*o3_curve.T1_SETS, o3_curve.T2_DEV))


def test_plot_draws_the_t2_dev_points_and_the_size_limit(tmp_path):
    pytest.importorskip("matplotlib")
    results = tmp_path / "results.csv"
    columns = ["model", "dataset", "cpu", "n_protected", "n_entities", "size_bytes"]
    sizes = {"fp32": 1_244_444_426, "pruned": 719_812_707, "pruned-int8": 196_946_356}
    with results.open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()
        for point, size in sizes.items():
            for cpu in ("Test CPU", "Other CPU"):
                writer.writerow(
                    {
                        "model": f"tiny-{point}",
                        "dataset": "t2-dev",
                        "cpu": cpu,
                        "n_protected": "959",
                        "n_entities": "1080",
                        "size_bytes": str(size),
                    }
                )
    figure = tmp_path / "curve.svg"
    rows = o3_curve.read_rows(results, ["tiny"], "Test CPU")
    assert len(rows) == 3
    o3_curve.plot(rows, ["tiny"], "Test CPU", figure)
    drawing = figure.read_text()
    assert "O3 limit: 1/8 of the teacher, 155.6 MB" in drawing
    assert "recall measured on Test CPU" in drawing
    assert "pruned-int8" in drawing
    first = figure.read_bytes()
    o3_curve.plot(rows, ["tiny"], "Test CPU", figure)
    assert figure.read_bytes() == first

    # The figure keeps the chip name out: Apple rows show a generic machine.
    o3_curve.plot(rows, ["tiny"], "Apple M5 Max", figure)
    drawing = figure.read_text()
    assert "recall measured on an Apple silicon laptop" in drawing
    assert "M5" not in drawing
