"""The ONNX student's shell, archive and detector (#148), with small fixtures only."""

import csv
import json
import tarfile

import numpy as np
import pytest

from pii_pseudonymizer import evaluate, onnx_student
from pii_pseudonymizer.model_identity import ModelArchiveError
from pii_pseudonymizer.onnx_student import (
    MANIFEST_FILE,
    MODEL_FILE,
    FoundSpan,
    GraphInputs,
    build_archive,
    decode,
    engine_chunks,
    gliner2_windows,
    open_archive,
)
from pii_pseudonymizer.results import sha256_file
from pii_pseudonymizer.spans import Span

LABELS = ["first_name", "city"]


def inputs(words: list[str]) -> GraphInputs:
    text = " ".join(words)
    starts, position = [], 0
    for word in words:
        starts.append(position)
        position += len(word) + 1
    ends = [start + len(word) for start, word in zip(starts, words, strict=True)]
    return GraphInputs([], [], [], starts, ends, text, 0)


def logits(words: int, high: dict[tuple[int, int, int], float]) -> np.ndarray:
    values = np.full((1, len(LABELS), words, onnx_student.MAX_WIDTH), -10.0, dtype=np.float32)
    for (label, start, width), value in high.items():
        values[0, label, start, width] = value
    return values


COUNT_ONE = np.array([[0.0, 5.0] + [0.0] * 18], dtype=np.float32)


def test_gliner_words_keep_emails_urls_and_joined_words():
    text = "Mail anna.keller@example.ch or see https://x.org/a?b=1, Jean-Luc_B."
    words = [match.group() for match in onnx_student.GLINER_WORD.finditer(text)]
    assert words == [
        "Mail",
        "anna.keller@example.ch",
        "or",
        "see",
        "https://x.org/a?b=1,",
        "Jean-Luc_B",
        ".",
    ]


def test_decode_keeps_the_best_span_per_label_without_overlap():
    graph = inputs(["Hi", "Anna", "Keller", "from", "Sion"])
    spans = decode(
        graph,
        COUNT_ONE,
        logits(5, {(0, 1, 0): 2.0, (0, 1, 1): 3.0, (0, 2, 0): 1.0, (1, 4, 0): 0.0}),
        LABELS,
        0.40,
        len(graph.text),
    )
    # sigmoid(0.0) = 0.5 passes 0.40; "Anna Keller" beats the two words inside it.
    assert [(s.start, s.end, s.label) for s in spans] == [(3, 14, "first_name"), (20, 24, "city")]


def test_decode_finds_nothing_when_the_count_says_zero():
    graph = inputs(["Anna"])
    count_zero = np.array([[5.0] + [0.0] * 19], dtype=np.float32)
    assert decode(graph, count_zero, logits(1, {(0, 0, 0): 5.0}), LABELS, 0.4, 4) == []


def test_decode_drops_spans_past_the_last_word_and_cuts_the_added_dot():
    graph = GraphInputs([], [], [], [0, 5], [4, 6], "Anna.", 0)
    high = {(0, 1, 1): 5.0, (0, 0, 1): 4.0}
    assert decode(graph, COUNT_ONE, logits(2, high), LABELS, 0.4, 4) == [
        FoundSpan(0, 4, "first_name", pytest.approx(0.98201376))
    ]
    uncut = decode(graph, COUNT_ONE, logits(2, high), LABELS, 0.4, None)
    assert [(s.start, s.end) for s in uncut] == [(0, 6)]


def test_engine_chunks_share_64_words():
    text = " ".join(f"w{index}" for index in range(700))
    chunks = engine_chunks(text)
    assert [start for start, _ in chunks] == [0, text.index("w320 ")]
    assert chunks[1][1].split()[0] == "w320" and chunks[1][1].split()[-1] == "w699"


def test_windows_match_gliner2_long_text_chunks():
    chunking = pytest.importorskip("gliner2.inference.chunking")
    text = "Écrivez à anna@exemple.ch. " + " ".join(f"mot{index}-x" for index in range(900))
    expected = chunking.split_text_into_chunks(text, chunk_size=384, chunk_overlap=64)
    assert [
        (window.start_char, window.end_char, window.start_word, window.end_word)
        for window in gliner2_windows(text)
    ] == [(c.start_char, c.end_char, c.start_word, c.end_word) for c in expected]
    assert gliner2_windows("  ") == [onnx_student.Window(0, 2, 0, 0)]


def test_merge_keeps_the_better_of_two_overlapping_windows():
    pytest.importorskip("gliner2")
    text = "a " * 400 + "Anna Keller"
    windows = gliner2_windows(text)
    assert len(windows) == 2
    second = windows[1].start_char
    anna = text.index("Anna")
    found = [
        [],
        [
            FoundSpan(anna - second, anna - second + 4, "first_name", 0.6),
            FoundSpan(anna - second, anna - second + 11, "first_name", 0.9),
        ],
    ]
    assert onnx_student.merge_windows(text, windows, found) == [Span(anna, anna + 11, "first_name")]


def write_files(folder, model_bytes=b"graph"):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "student.onnx").write_bytes(model_bytes)
    (folder / "tokenizer.json").write_text("{}", encoding="utf-8")
    (folder / "labels.json").write_text(json.dumps(LABELS), encoding="utf-8")
    return folder / "student.onnx", folder / "tokenizer.json", folder / "labels.json"


DETAILS = {"variant": "per-tensor", "threshold": 0.4}


def test_archive_is_reproducible_and_checked(tmp_path):
    files = write_files(tmp_path / "in")
    first, second = tmp_path / "a.tar.gz", tmp_path / "b.tar.gz"
    build_archive(*files, first, details=DETAILS)
    build_archive(*files, second, details=DETAILS)
    assert sha256_file(first) == sha256_file(second)

    manifest, identity = open_archive(first, tmp_path / "out", sha256_file(first))
    assert manifest["prompts"] == LABELS
    assert manifest["files"][MODEL_FILE]["sha256"] == sha256_file(files[0])
    assert identity.archive_sha256 == sha256_file(first)
    assert (tmp_path / "out" / MODEL_FILE).read_bytes() == b"graph"


def test_archive_with_another_hash_or_a_changed_file_is_refused(tmp_path):
    files = write_files(tmp_path / "in")
    archive = tmp_path / "a.tar.gz"
    manifest = build_archive(*files, archive, details=DETAILS)
    with pytest.raises(ModelArchiveError, match="SHA-256"):
        open_archive(archive, tmp_path / "x", "0" * 64)

    forged = tmp_path / "forged.tar.gz"
    with tarfile.open(forged, "w:gz") as tar:
        for name, path in (
            (MODEL_FILE, files[0]),
            ("tokenizer.json", files[1]),
            ("labels.json", files[2]),
        ):
            tar.add(path, arcname=name)
        manifest["files"][MODEL_FILE]["sha256"] = "0" * 64
        (tmp_path / MANIFEST_FILE).write_text(json.dumps(manifest), encoding="utf-8")
        tar.add(tmp_path / MANIFEST_FILE, arcname=MANIFEST_FILE)
    with pytest.raises(ModelArchiveError, match="differs from the ONNX manifest"):
        open_archive(forged, tmp_path / "y", sha256_file(forged))


def test_archive_needs_a_variant_and_a_float_threshold(tmp_path):
    files = write_files(tmp_path / "in")
    with pytest.raises(ValueError, match="variant"):
        build_archive(*files, tmp_path / "a.tar.gz", details={"threshold": 0.4})


def tiny_tokenizer(path):
    tokenizers = pytest.importorskip("tokenizers")
    pieces = ["(", "[P]", "entities", "[E]", ")", "[SEP_TEXT]", "anna", "lives", "in", "sion"]
    vocab = {"[UNK]": 0, **{piece: index + 1 for index, piece in enumerate(pieces + LABELS)}}
    tokenizer = tokenizers.Tokenizer(tokenizers.models.WordLevel(vocab, unk_token="[UNK]"))
    tokenizer.pre_tokenizer = tokenizers.pre_tokenizers.WhitespaceSplit()
    tokenizer.save(str(path))
    return vocab


def test_prompt_builds_the_gliner2_inputs(tmp_path):
    vocab = tiny_tokenizer(tmp_path / "tokenizer.json")
    prompt = onnx_student.Prompt(tmp_path / "tokenizer.json", LABELS)
    built = prompt.build("  Anna lives in Sion")
    prefix = ["(", "[P]", "entities", "(", "[E]", "first_name", "[E]", "city", ")", ")"]
    expected = [vocab[p] for p in [*prefix, "[SEP_TEXT]", "anna", "lives", "in", "sion"]]
    # The "." added at the end is unknown to this vocabulary.
    assert built.input_ids == [*expected, 0]
    assert built.schema_positions == [1, 4, 6]
    assert built.word_positions == [11, 12, 13, 14, 15]
    assert (built.offset, built.text) == (2, "Anna lives in Sion.")
    assert prompt.build(" \n ") is None


def tiny_graph(path, name_token: int):
    """count says 1; the span (label 0, the word with `name_token`, width 1) scores 10."""
    onnx = pytest.importorskip("onnx")
    from onnx import TensorProto, helper

    def tensor(name, values, kind=TensorProto.FLOAT, dims=None):
        array = np.array(values)
        return helper.make_tensor(name, kind, dims or list(array.shape), array.flatten())

    nodes = [
        helper.make_node("Squeeze", ["input_ids", "zero"], ["ids"]),
        helper.make_node("Squeeze", ["word_positions", "zero"], ["positions"]),
        helper.make_node("Gather", ["ids", "positions"], ["word_ids"]),
        helper.make_node("Equal", ["word_ids", "name"], ["is_name"]),
        helper.make_node("Cast", ["is_name"], ["is_name_float"], to=TensorProto.FLOAT),
        helper.make_node("Mul", ["is_name_float", "twenty"], ["scaled"]),
        helper.make_node("Sub", ["scaled", "ten"], ["word_logits"]),
        helper.make_node("Reshape", ["word_logits", "word_shape"], ["word_column"]),
        helper.make_node("Add", ["word_column", "label_bias"], ["by_label"]),
        helper.make_node("Add", ["by_label", "width_bias"], ["span_logits"]),
        helper.make_node("Identity", ["count"], ["count_logits"]),
    ]
    initializers = [
        tensor("zero", [0], TensorProto.INT64),
        tensor("name", [name_token], TensorProto.INT64, [1]),
        tensor("twenty", [20.0]),
        tensor("ten", [10.0]),
        tensor("word_shape", [1, 1, -1, 1], TensorProto.INT64),
        tensor("label_bias", [0.0, -30.0], dims=[1, 2, 1, 1]),
        tensor("width_bias", [0.0] + [-30.0] * 7, dims=[1, 1, 1, 8]),
        tensor("count", [[0.0, 5.0] + [0.0] * 18]),
    ]
    ints = TensorProto.INT64
    graph = helper.make_graph(
        nodes,
        "tiny",
        [
            helper.make_tensor_value_info("input_ids", ints, [1, "tokens"]),
            helper.make_tensor_value_info("attention_mask", ints, [1, "tokens"]),
            helper.make_tensor_value_info("word_positions", ints, [1, "words"]),
            helper.make_tensor_value_info("schema_positions", ints, [1, 3]),
        ],
        [
            helper.make_tensor_value_info("count_logits", TensorProto.FLOAT, [1, 20]),
            helper.make_tensor_value_info("span_logits", TensorProto.FLOAT, [1, 2, "words", 8]),
        ],
        initializers,
    )
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 18)])
    model.ir_version = 9
    onnx.checker.check_model(model)
    onnx.save_model(model, str(path))


def test_detector_runs_the_archive_and_the_evaluation_records_its_hash(tmp_path, monkeypatch):
    pytest.importorskip("onnxruntime")
    folder = tmp_path / "in"
    folder.mkdir()
    vocab = tiny_tokenizer(folder / "tokenizer.json")
    tiny_graph(folder / "student.onnx", vocab["anna"])
    (folder / "labels.json").write_text(json.dumps(LABELS), encoding="utf-8")
    archive = tmp_path / "onnx.tar.gz"
    build_archive(
        folder / "student.onnx",
        folder / "tokenizer.json",
        folder / "labels.json",
        archive,
        details=DETAILS,
    )
    digest = sha256_file(archive)
    detector = onnx_student.load_onnx_detector(archive, tmp_path / "out", digest, threads=1)
    assert detector.detect("Anna lives in Sion") == [Span(0, 4, "first_name")]
    assert detector.runtime.startswith("onnxruntime ") and digest in detector.runtime
    assert "graph_optimization=all" in detector.runtime
    basic = onnx_student.load_onnx_detector(
        archive, tmp_path / "basic", digest, threads=1, graph_optimization="basic"
    )
    assert "graph_optimization=basic" in basic.runtime
    assert basic.student.graph_optimization == "basic"
    assert basic.detect("Anna lives in Sion") == [Span(0, 4, "first_name")]

    dataset = tmp_path / "set.jsonl"
    record = {
        "id": "x-1",
        "text": "Anna lives in Sion",
        "entities": [{"start": 0, "end": 4, "label": "first_name"}],
    }
    dataset.write_text(json.dumps(record) + "\n", encoding="utf-8")
    monkeypatch.setattr(evaluate, "cpu_name", lambda: "Test CPU")
    evaluate.main(
        [
            "onnx-student",
            str(dataset),
            str(tmp_path / "results"),
            "--model-file",
            str(archive),
            "--latency-ids",
            str(tmp_path / "none.txt"),
        ]
    )
    with (tmp_path / "results" / "results.csv").open(encoding="utf-8") as handle:
        row = next(csv.DictReader(handle))
    assert (row["model"], row["n_protected"], row["n_entities"]) == ("onnx-student", "1", "1")
    assert row["model_sha256"] == digest
    assert row["runtime"].startswith("onnxruntime ")
    assert "graph_optimization=all" in row["runtime"]
    assert json.loads(row["operating_point"])["archive_sha256"] == digest

    evaluate.main(
        [
            "onnx-student",
            str(dataset),
            str(tmp_path / "results-basic"),
            "--model-file",
            str(archive),
            "--latency-ids",
            str(tmp_path / "none.txt"),
            "--graph-optimization",
            "basic",
        ]
    )
    with (tmp_path / "results-basic" / "results.csv").open(encoding="utf-8") as handle:
        row = next(csv.DictReader(handle))
    assert "graph_optimization=basic" in row["runtime"]
    assert row["n_protected"] == "1"


def test_graph_optimization_is_only_for_the_onnx_student(capsys):
    with pytest.raises(SystemExit):
        evaluate.main(["regex", "set.jsonl", "out", "--graph-optimization", "basic"])
    assert "onnx-student only" in capsys.readouterr().err


def test_evaluate_needs_the_onnx_archive(capsys):
    with pytest.raises(SystemExit):
        evaluate.main(["onnx-student", "set.jsonl", "out"])
    assert "--model-file" in capsys.readouterr().err


def test_an_unknown_graph_optimization_level_is_refused():
    with pytest.raises(ValueError, match="graph optimization"):
        onnx_student.optimization_level("fast")
