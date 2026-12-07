"""The thin shell around the student's ONNX graph, in Python.

Part of NoeBerdoz/tsm-machledata-anonymizer#148.

The browser page will do exactly these steps in JavaScript. This Python copy is the
reference for that port and the detector that the parity and timing scripts run.
It does not import GLiNER2: every rule below is written out, so that the parity check
shows that the rules are complete.

For one piece of text (one chunk of the engine, at most 384 words):

1. Cut the text to its first and last GLiNER2 word, as GLiNER2's long-text reader does.
2. Add a "." if the text does not end with ".", "!" or "?".
3. Split it into words with GLiNER2's word pattern, lowercase them, keep the first 384.
4. Build the prompt `( [P] entities ( [E] account_id … [E] username ) ) [SEP_TEXT] words`.
   Each piece is tokenized on its own, without [CLS] or [SEP].
5. Run the graph: `count_logits [1, 20]` and `span_logits [1, labels, words, 8]`.
6. If the count's argmax is 0, there is nothing. Otherwise keep every (label, start, width)
   with sigmoid >= threshold that ends inside the text, and per label keep spans greedily
   by confidence without overlaps.

The engine's own 384-word chunks with 64 words of overlap come first (engine.py).
"""

import re
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import numpy as np

MAX_WORDS = 384
MAX_WIDTH = 8
# The engine's chunks (engine.py): 384 words, 64 of them shared with the previous chunk.
CHUNK_WORDS = 384
CHUNK_OVERLAP = 64
ENGINE_WORD = re.compile(r"\w+|[^\w\s]")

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
    # Character offsets of each word in `text`, the normalized chunk text.
    word_starts: list[int]
    word_ends: list[int]
    text: str
    # Where `text` starts in the caller's chunk.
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
        """The graph inputs for one engine chunk, or None when it has no word."""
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
    chunk_length: int,
) -> list[FoundSpan]:
    """Labelled spans in the caller's chunk, sorted by position, as GLiNER2 returns them."""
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
            # The added "." can end one character past the chunk.
            end = min(last + inputs.offset, chunk_length)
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
    ):
        import onnxruntime as ort

        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        options.inter_op_num_threads = 1
        options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        self.session = ort.InferenceSession(
            str(model_file), options, providers=["CPUExecutionProvider"]
        )
        self.prompt = Prompt(tokenizer_file, labels)
        self.labels = list(labels)
        self.threshold = threshold

    def run(self, inputs: GraphInputs) -> tuple[np.ndarray, np.ndarray]:
        count_logits, span_logits = self.session.run(None, inputs.feeds())
        return count_logits, span_logits

    def predict(self, chunk: str) -> list[FoundSpan]:
        """One engine chunk, like Gliner2Detector.detect on that chunk."""
        inputs = self.prompt.build(chunk)
        if inputs is None:
            return []
        count_logits, span_logits = self.run(inputs)
        return decode(inputs, count_logits, span_logits, self.labels, self.threshold, len(chunk))

    def find(self, text: str) -> list[FoundSpan]:
        """A text of any length, chunk by chunk, like engine._find."""
        spans = []
        for start, chunk in engine_chunks(text):
            spans += [
                FoundSpan(start + s.start, start + s.end, s.label, s.score)
                for s in self.predict(chunk)
            ]
        return spans
