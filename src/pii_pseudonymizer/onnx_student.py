"""The student as one ONNX file, with the thin shell around it (#148).

The browser page does exactly the steps of `Prompt` and `decode` in JavaScript. This module
is the reference for that port, and `OnnxDetector` is the detector that the evaluation and
the release gate score. The shell does not import GLiNER2: every rule is written out, so the
parity check (scripts/onnx/parity.py) shows that the rules are complete.

For one window of text (at most 384 GLiNER2 words):

1. Cut the text to its first and last GLiNER2 word, as GLiNER2's long-text reader does.
2. Add a "." if the text does not end with ".", "!" or "?".
3. Split it into words with GLiNER2's word pattern, lowercase them, keep the first 384.
4. Build the prompt `( [P] entities ( [E] account_id … [E] username ) ) [SEP_TEXT] words`.
   Each piece is tokenized on its own, without [CLS] or [SEP].
5. Run the graph: `count_logits [1, 20]` and `span_logits [1, labels, words, 8]`.
6. If the count's argmax is 0, there is nothing. Otherwise keep every (label, start, width)
   with sigmoid >= threshold that ends inside the text, and per label keep spans greedily
   by confidence without overlaps.

A whole text goes through GLiNER2's own long-text windows (384 words, 64 shared), like
`Gliner2Detector.detect`, the path the gate scores for the PyTorch student. Texts of one
window need nothing else. Longer texts merge their windows with GLiNER2's own merge
function, which the evaluation environment has. The app and the browser cut texts into
the engine's chunks first (engine.py), and each chunk is one window.

The archive holds the graph, the tokenizer, the labels and a manifest. Its SHA-256 is the
identity that a gate verdict names.
"""

import gzip
import io
import json
import re
import sys
import tarfile
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from pii_pseudonymizer import operating_points
from pii_pseudonymizer.model_identity import ModelArchiveError, ModelIdentity, verify_archive
from pii_pseudonymizer.results import sha256_file
from pii_pseudonymizer.spans import Span

MAX_WORDS = 384
MAX_WIDTH = 8
WINDOW_OVERLAP = 64
# The engine's chunks (engine.py): 384 words, 64 of them shared with the previous chunk.
CHUNK_WORDS = 384
CHUNK_OVERLAP = 64
ENGINE_WORD = re.compile(r"\w+|[^\w\s]")

MODEL_FILE = "model.onnx"
TOKENIZER_FILE = "tokenizer.json"
LABELS_FILE = "labels.json"
MANIFEST_FILE = "onnx-student.json"
ARCHIVE_FILES = (LABELS_FILE, MODEL_FILE, MANIFEST_FILE, TOKENIZER_FILE)
MANIFEST_FORMAT = "onnx-student-1"

# GLiNER2 2.1.0's whitespace word splitter: URLs, e-mails, @names, words joined by - or _,
# then any other visible character. Combining marks and zero-width joiners stay in a word.
_MARKS = "".join(
    chr(code) for code in range(sys.maxunicode + 1) if unicodedata.category(chr(code))[0] == "M"
)
_LETTER = rf"[\w{_MARKS}‌‍]"
GLINER_WORD = re.compile(
    rf"""(?:https?://[^\s]+|www\.[^\s]+)
    |[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{{2,}}
    |@[a-z0-9_]+
    |{_LETTER}+(?:[-_]{_LETTER}+)*
    |\S""",
    re.VERBOSE | re.IGNORECASE,
)


@dataclass(frozen=True)
class GraphInputs:
    input_ids: list[int]
    word_positions: list[int]
    schema_positions: list[int]
    # Character offsets of each word in `text`, the normalized window text.
    word_starts: list[int]
    word_ends: list[int]
    text: str
    # Where `text` starts in the caller's window.
    offset: int

    def feeds(self) -> dict[str, np.ndarray]:
        ids = np.array([self.input_ids], dtype=np.int64)
        return {
            "input_ids": ids,
            "attention_mask": np.ones_like(ids),
            "word_positions": np.array([self.word_positions], dtype=np.int64),
            "schema_positions": np.array([self.schema_positions], dtype=np.int64),
        }


@dataclass(frozen=True)
class FoundSpan:
    start: int
    end: int
    label: str
    score: float


class Prompt:
    """Token ids of the prompt pieces, from the model's own tokenizer.json."""

    def __init__(self, tokenizer_file: Path, labels: list[str]):
        from tokenizers import Tokenizer

        self.tokenizer = Tokenizer.from_file(str(tokenizer_file))
        self.labels = list(labels)
        self._cache: dict[str, list[int]] = {}
        schema = ["(", "[P]", "entities", "("]
        for label in self.labels:
            schema += ["[E]", label]
        schema += [")", ")", "[SEP_TEXT]"]
        self.prefix: list[int] = []
        self.schema_positions: list[int] = []
        for index, piece in enumerate(schema):
            # [P] is piece 1, each [E] is piece 4, 6, 8, ...
            if index == 1 or (index >= 4 and index % 2 == 0 and piece == "[E]"):
                self.schema_positions.append(len(self.prefix))
            self.prefix += self.ids(piece)

    def ids(self, piece: str) -> list[int]:
        if piece not in self._cache:
            self._cache[piece] = self.tokenizer.encode(piece, add_special_tokens=False).ids
        return self._cache[piece]

    def build(self, chunk: str) -> GraphInputs | None:
        """The graph inputs for one window, or None when it has no word."""
        found = list(GLINER_WORD.finditer(chunk))
        if not found:
            # GLiNER2 still runs on "." here and can find nothing in it.
            return None
        offset = found[0].start()
        text = chunk[offset : found[-1].end()]
        if not text.endswith((".", "!", "?")):
            text += "."
        words = list(GLINER_WORD.finditer(text))[:MAX_WORDS]
        ids = list(self.prefix)
        positions = []
        for word in words:
            # A word without sub-tokens points at the next token, as in GLiNER2.
            positions.append(len(ids))
            ids += self.ids(word.group().lower())
        return GraphInputs(
            ids,
            positions,
            list(self.schema_positions),
            [word.start() for word in words],
            [word.end() for word in words],
            text,
            offset,
        )


def sigmoid(logits: np.ndarray) -> np.ndarray:
    return (1.0 / (1.0 + np.exp(-logits.astype(np.float64)))).astype(np.float32)


def decode(
    inputs: GraphInputs,
    count_logits: np.ndarray,
    span_logits: np.ndarray,
    labels: list[str],
    threshold: float,
    chunk_length: int | None,
) -> list[FoundSpan]:
    """Labelled spans in the caller's window, sorted by position, as GLiNER2 returns them.

    With `chunk_length`, an end past the window (the added ".") is cut to it. With None, the
    end is kept as GLiNER2 gives it, for its long-text merge.
    """
    if int(np.argmax(count_logits[0])) <= 0:
        return []
    scores = sigmoid(span_logits[0])  # [labels, words, width]
    words = len(inputs.word_starts)
    found = []
    for index, label in enumerate(labels):
        candidates = []
        # Row-major order, as torch.where gives them: by start word, then width.
        for start, width in zip(*np.nonzero(scores[index] >= np.float32(threshold)), strict=True):
            end = start + width + 1
            if end > words:
                continue
            first, last = inputs.word_starts[start], inputs.word_ends[end - 1]
            if not inputs.text[first:last].strip():
                continue
            candidates.append((float(scores[index, start, width]), first, last))
        kept: list[tuple[float, int, int]] = []
        # A stable sort keeps the row-major order between equal scores.
        for score, first, last in sorted(candidates, key=lambda c: c[0], reverse=True):
            if any(first < other[2] and other[1] < last for other in kept):
                continue
            kept.append((score, first, last))
        for score, first, last in kept:
            start = first + inputs.offset
            end = last + inputs.offset
            if chunk_length is not None:
                end = min(end, chunk_length)
            if start < end:
                found.append(FoundSpan(start, end, label, score))
    return sorted(found, key=lambda span: (span.start, span.end))


def engine_chunks(text: str) -> list[tuple[int, str]]:
    """(start, chunk text) of the engine's 384-word chunks, as engine._find cuts them."""
    words = list(ENGINE_WORD.finditer(text))
    chunks = []
    for first in range(0, len(words), CHUNK_WORDS - CHUNK_OVERLAP):
        if first and len(words) - first <= CHUNK_OVERLAP:
            break
        part = words[first : first + CHUNK_WORDS]
        start = part[0].start()
        chunks.append((start, text[start : part[-1].end()]))
    return chunks


@dataclass(frozen=True)
class Window:
    """One of GLiNER2's long-text windows: characters and words of the whole text."""

    start_char: int
    end_char: int
    start_word: int
    end_word: int


def gliner2_windows(text: str) -> list[Window]:
    """GLiNER2 2.1.0's `split_text_into_chunks` with 384 words and 64 shared."""
    words = list(GLINER_WORD.finditer(text))
    if not words:
        return [Window(0, len(text), 0, 0)]
    windows = []
    first = 0
    while first < len(words):
        last = min(first + MAX_WORDS, len(words))
        windows.append(Window(words[first].start(), words[last - 1].end(), first, last))
        if last == len(words):
            break
        first += MAX_WORDS - WINDOW_OVERLAP
    return windows


def merge_windows(text: str, windows: list[Window], found: list[list[FoundSpan]]) -> list[Span]:
    """Merge the spans of several windows with GLiNER2's own long-text merge."""
    from gliner2.inference.chunking import TextChunk, merge_chunk_results

    chunks, results = [], []
    for window, spans in zip(windows, found, strict=True):
        chunk = text[window.start_char : window.end_char]
        chunks.append(
            TextChunk(chunk, window.start_char, window.end_char, window.start_word, window.end_word)
        )
        entities: dict[str, list[dict]] = {}
        for span in spans:
            entities.setdefault(span.label, []).append(
                {
                    "text": chunk[span.start : span.end],
                    "confidence": span.score,
                    "start": span.start,
                    "end": span.end,
                }
            )
        results.append({"entities": entities})
    # A span checkpoint resolves overlap_policy None to GLiNER2's "disallow" merge.
    merged = merge_chunk_results(
        text, chunks, results, include_confidence=True, include_spans=True, overlap_policy=None
    )
    return [
        Span(item["start"], item["end"], label)
        for label, items in merged["entities"].items()
        for item in items
    ]


# ONNX Runtime's graph optimization levels. `all` is its default. ORT Web 1.31.1 gives the
# spans of native `basic` (docs/browser-detection.md, runtime agreement).
GRAPH_OPTIMIZATION_LEVELS = ("disabled", "basic", "extended", "all")


def optimization_level(name: str):
    """The onnxruntime enum for one of GRAPH_OPTIMIZATION_LEVELS."""
    if name not in GRAPH_OPTIMIZATION_LEVELS:
        raise ValueError(f"graph optimization must be one of {GRAPH_OPTIMIZATION_LEVELS}")
    import onnxruntime as ort

    levels = {
        "disabled": ort.GraphOptimizationLevel.ORT_DISABLE_ALL,
        "basic": ort.GraphOptimizationLevel.ORT_ENABLE_BASIC,
        "extended": ort.GraphOptimizationLevel.ORT_ENABLE_EXTENDED,
        "all": ort.GraphOptimizationLevel.ORT_ENABLE_ALL,
    }
    return levels[name]


class OnnxStudent:
    """The student's ONNX graph with the shell around it."""

    def __init__(
        self,
        model_file: Path,
        tokenizer_file: Path,
        labels: list[str],
        threshold: float,
        *,
        threads: int = 4,
        graph_optimization: str = "all",
    ):
        import onnxruntime as ort

        options = ort.SessionOptions()
        options.graph_optimization_level = optimization_level(graph_optimization)
        options.intra_op_num_threads = threads
        options.inter_op_num_threads = 1
        options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        self.session = ort.InferenceSession(
            str(model_file), options, providers=["CPUExecutionProvider"]
        )
        self.runtime_version = ort.__version__
        self.threads = threads
        self.graph_optimization = graph_optimization
        self.prompt = Prompt(tokenizer_file, labels)
        self.labels = list(labels)
        self.threshold = threshold

    def run(self, inputs: GraphInputs) -> tuple[np.ndarray, np.ndarray]:
        count_logits, span_logits = self.session.run(None, inputs.feeds())
        return count_logits, span_logits

    def predict(self, chunk: str, *, cut: bool = True) -> list[FoundSpan]:
        """One window, like Gliner2Detector.detect on that window."""
        inputs = self.prompt.build(chunk)
        if inputs is None:
            return []
        count_logits, span_logits = self.run(inputs)
        length = len(chunk) if cut else None
        return decode(inputs, count_logits, span_logits, self.labels, self.threshold, length)

    def find(self, text: str) -> list[FoundSpan]:
        """A text of any length, chunk by chunk, like engine._find."""
        spans = []
        for start, chunk in engine_chunks(text):
            spans += [
                FoundSpan(start + s.start, start + s.end, s.label, s.score)
                for s in self.predict(chunk)
            ]
        return spans


class OnnxDetector:
    """The ONNX student from a verified archive, scored like `Gliner2Detector.detect`."""

    def __init__(
        self,
        folder: Path,
        manifest: dict,
        identity: ModelIdentity,
        *,
        threads: int = 4,
        graph_optimization: str = "all",
    ):
        self.student = OnnxStudent(
            folder / MODEL_FILE,
            folder / TOKENIZER_FILE,
            list(manifest["prompts"]),
            float(manifest["threshold"]),
            threads=threads,
            graph_optimization=graph_optimization,
        )
        self.files = [folder / name for name in ARCHIVE_FILES]
        self.runtime = (
            f"onnxruntime {self.student.runtime_version} CPUExecutionProvider "
            f"intra_op_threads={threads} graph_optimization={graph_optimization} "
            f"onnx@{identity.archive_sha256}"
        )
        self.operating_point = operating_points.OperatingPoint(
            identity.archive_sha256,
            identity.files_sha256,
            manifest["variant"],
            tuple(manifest["prompts"]),
            float(manifest["threshold"]),
            "onnx-manifest",
            "onnx-manifest",
        )

    def detect(self, text: str, lang: str | None = None) -> list[Span]:
        windows = gliner2_windows(text)
        found = [
            self.student.predict(text[window.start_char : window.end_char], cut=False)
            for window in windows
        ]
        if len(windows) == 1:
            start = windows[0].start_char
            spans = [Span(start + s.start, start + s.end, s.label) for s in found[0]]
        else:
            spans = merge_windows(text, windows, found)
        # The last word of a text can end one past it, as in baselines.gliner2_spans.
        cut = [Span(s.start, min(s.end, len(text)), s.label) for s in spans]
        return sorted((s for s in cut if s.start < s.end), key=lambda s: (s.start, s.end))


# The archive


def _tar_member(name: str, size: int) -> tarfile.TarInfo:
    info = tarfile.TarInfo(name)
    info.size = size
    info.mode = 0o644
    info.mtime = 0
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    return info


def build_archive(model: Path, tokenizer: Path, labels: Path, out: Path, *, details: dict) -> dict:
    """Write a reproducible tar.gz of the graph, the tokenizer, the labels and a manifest."""
    prompts = json.loads(labels.read_bytes())
    sources = {MODEL_FILE: model, TOKENIZER_FILE: tokenizer, LABELS_FILE: labels}
    manifest = {
        "format": MANIFEST_FORMAT,
        **details,
        "prompts": prompts,
        "files": {
            name: {"sha256": sha256_file(path), "bytes": path.stat().st_size}
            for name, path in sorted(sources.items())
        },
    }
    if not isinstance(manifest.get("threshold"), float) or not isinstance(
        manifest.get("variant"), str
    ):
        raise ValueError("details need a float threshold and a variant name")
    raw_manifest = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("wb") as handle:
        with gzip.GzipFile(filename="", mode="wb", fileobj=handle, mtime=0) as zipped:
            with tarfile.open(fileobj=zipped, mode="w", format=tarfile.PAX_FORMAT) as archive:
                for name in ARCHIVE_FILES:
                    if name == MANIFEST_FILE:
                        archive.addfile(
                            _tar_member(name, len(raw_manifest)), io.BytesIO(raw_manifest)
                        )
                        continue
                    path = sources[name]
                    with path.open("rb") as source:
                        archive.addfile(_tar_member(name, path.stat().st_size), source)
    return manifest


def open_archive(
    archive: Path, destination: Path, expected_sha256: str
) -> tuple[dict, ModelIdentity]:
    """Check the archive's SHA-256, unpack it and check every file against its manifest."""
    if sha256_file(archive) != expected_sha256:
        raise ModelArchiveError("ONNX archive SHA-256 differs from the expected value")
    destination.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive, "r:gz") as opened:
        members = opened.getmembers()
        names = sorted(member.name for member in members)
        if names != sorted(ARCHIVE_FILES) or not all(member.isfile() for member in members):
            raise ModelArchiveError(f"unexpected ONNX archive entries: {names}")
        opened.extractall(destination, members=members, filter="data")
    identity = verify_archive(archive, [destination / name for name in ARCHIVE_FILES])
    if identity.archive_sha256 != expected_sha256:
        raise ModelArchiveError("ONNX archive changed while it was read")
    manifest = json.loads((destination / MANIFEST_FILE).read_bytes())
    if manifest.get("format") != MANIFEST_FORMAT:
        raise ModelArchiveError("unknown ONNX manifest format")
    for name, recorded in manifest["files"].items():
        path = destination / name
        if sha256_file(path) != recorded["sha256"] or path.stat().st_size != recorded["bytes"]:
            raise ModelArchiveError(f"{name} differs from the ONNX manifest")
    if sorted(manifest["files"]) != sorted(set(ARCHIVE_FILES) - {MANIFEST_FILE}):
        raise ModelArchiveError("the ONNX manifest does not list the archive's files")
    if json.loads((destination / LABELS_FILE).read_bytes()) != manifest["prompts"]:
        raise ModelArchiveError("labels.json differs from the manifest's prompts")
    return manifest, identity


def load_onnx_detector(
    archive: Path,
    destination: Path,
    expected_sha256: str,
    *,
    threads: int = 4,
    graph_optimization: str = "all",
) -> OnnxDetector:
    manifest, identity = open_archive(archive, destination, expected_sha256)
    return OnnxDetector(
        destination, manifest, identity, threads=threads, graph_optimization=graph_optimization
    )
