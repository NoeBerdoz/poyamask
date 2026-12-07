"""Pre-decoding span scores and target construction for the union evaluation."""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import groupby
from typing import TYPE_CHECKING
from unittest.mock import patch

from pii_pseudonymizer.baselines import GLINER2_LABELS, Gliner2Detector, gliner2_spans
from pii_pseudonymizer.metrics import coverage
from pii_pseudonymizer.spans import Span
from pii_pseudonymizer.teacher_labels import TARGETS

if TYPE_CHECKING:
    from gliner2.inference.chunking import TextChunk
    from torch import Tensor

CARD_SYNONYMS = {
    "person": "full_name",
    "middle_name": "full_name",
    "address": "street_address",
    "license_number": "government_id",
    "tax_id": "tax_number",
    "account_number": "bank_account",
    "payment_card": "card_number",
    "sensitive_account_id": "account_id",
    "secret": "api_key",
    "access_token": "api_key",
    "recovery_code": "api_key",
    "date_of_birth": "date",
    "sensitive_date": "date",
    "document_date": "date",
    "expiration_date": "date",
    "transaction_date": "date",
}
DROPPED_CARD_LABELS = {"country", "state_or_region", "card_expiry"}
CARD_GROUPS = {
    target: [
        i
        for i, label in enumerate(GLINER2_LABELS)
        if label not in DROPPED_CARD_LABELS and CARD_SYNONYMS.get(label, label) == target
    ]
    for target in TARGETS
}


@dataclass(frozen=True)
class ScoredWindow:
    chunk: "TextChunk"
    offsets: list[tuple[int, int]]
    probabilities: "Tensor"


def mask_target(text: str, published: Sequence[Span], teacher: Sequence[Span]) -> list[Span]:
    """Represent the retained non-whitespace mask as contiguous spans."""
    votes = zip(coverage(text, published), coverage(text, teacher), strict=True)
    retained = (
        (0, 0.75, 1)[first + second] >= 0.5 and not char.isspace()
        for char, (first, second) in zip(text, votes, strict=True)
    )
    return [
        Span(indices[0][0], indices[-1][0] + 1, "mask")
        for keep, group in groupby(enumerate(retained), key=lambda pair: pair[1])
        if keep and (indices := list(group))
    ]


def capture_scores(detector: Gliner2Detector, text: str) -> tuple[list[Span], list[ScoredWindow]]:
    """Capture the pinned GLiNER2 2.1.0 sigmoid tensor on the native detect path."""
    import torch
    from gliner2.inference.chunking import split_text_into_chunks
    from gliner2.processing.word_splitter import word_splitter_from

    model = detector.model
    if model.architecture != "span":
        raise ValueError("Union scoring requires the GLiNER2 span architecture")

    chunks = split_text_into_chunks(text, 384, 64, word_splitter_from(model))
    extract_entities = model._extract_entities
    batch_extract = model.batch_extract
    captured = []
    windows = []

    def record(names, scores, length, tokens, original, starts, ends, *args):
        if names != detector.labels:
            raise ValueError("GLiNER2 score labels differ from the ordered prompts")
        captured.append((original, starts, ends, scores[0, :, -length:]))
        return extract_entities(names, scores, length, tokens, original, starts, ends, *args)

    def collect(texts, *args, **kwargs):
        if texts != [chunk.text for chunk in chunks]:
            raise ValueError("GLiNER2 detection used different windows from the score path")
        results = batch_extract(texts, *args, **kwargs)
        pending = iter(captured)
        for chunk, result in zip(chunks, results, strict=True):
            if not result.get("entities"):
                windows.append(ScoredWindow(chunk, [], torch.empty((0, len(detector.labels)))))
                continue
            original, starts, ends, scores = next(pending)
            if original != model.processor._normalize_text(chunk.text):
                raise ValueError("GLiNER2 score offsets refer to a different window")
            offsets, word_indices, widths = [], [], []
            for start, char_start in enumerate(starts):
                for width in range(min(scores.shape[-1], len(ends) - start)):
                    char_end = ends[start + width]
                    if original[char_start:char_end].strip():
                        offsets.append((chunk.start_char + char_start, chunk.start_char + char_end))
                        word_indices.append(start)
                        widths.append(width)
            if len(set(offsets)) != len(offsets):
                raise ValueError("GLiNER2 produced duplicate span offsets within a window")
            windows.append(ScoredWindow(chunk, offsets, scores[:, word_indices, widths].T))
        if next(pending, None) is not None:
            raise ValueError("GLiNER2 returned unassigned window scores")
        return results

    with (
        patch.object(model, "_extract_entities", record),
        patch.object(model, "batch_extract", collect),
    ):
        spans = detector.detect(text)
    if len(windows) != len(chunks):
        raise ValueError("GLiNER2 score capture did not visit every window")
    return spans, windows


def fuse_window(published: ScoredWindow, teacher: ScoredWindow) -> ScoredWindow:
    """Join on original-text offsets and average scores on card-covered targets."""
    import torch

    if published.chunk != teacher.chunk:
        raise ValueError("Published and teacher scores must use identical windows")

    offsets = sorted(set(published.offsets) | set(teacher.offsets))
    indices = {offset: index for index, offset in enumerate(offsets)}

    def align(window):
        values = torch.zeros((len(offsets), window.probabilities.shape[1]), dtype=torch.float64)
        values[[indices[offset] for offset in window.offsets]] = window.probabilities.double()
        return values

    card, fused = align(published), align(teacher)
    for label, target in enumerate(TARGETS):
        group = CARD_GROUPS[target]
        if group:
            fused[:, label] = (card[:, group].amax(dim=1) + fused[:, label]) / 2
    return ScoredWindow(teacher.chunk, offsets, fused)


@dataclass(frozen=True)
class ScoredSpan:
    start: int
    end: int
    label: int
    confidence: float


@dataclass(frozen=True)
class CandidateWindow:
    chunk: "TextChunk"
    spans: list[ScoredSpan]


def sparse_window(window: ScoredWindow, threshold: float) -> CandidateWindow:
    probabilities = window.probabilities
    rows, labels = (probabilities >= threshold).nonzero(as_tuple=True)
    return CandidateWindow(
        window.chunk,
        [
            ScoredSpan(*window.offsets[row], label, confidence)
            for row, label, confidence in zip(
                rows.tolist(), labels.tolist(), probabilities[rows, labels].tolist(), strict=True
            )
        ],
    )


def decode(
    text: str, windows: Sequence[CandidateWindow], labels: Sequence[str], threshold: float
) -> list[Span]:
    """Apply the pinned span architecture's per-label decoder and document merge."""
    from gliner2.inference.candidate_decoder import finalize_spans
    from gliner2.inference.chunking import merge_chunk_results
    from gliner2.processor import SchemaTransformer

    chunks = []
    results = []
    for window in windows:
        chunk = window.chunk
        chunks.append(chunk)
        normalized = SchemaTransformer._normalize_text(chunk.text)
        by_label = defaultdict(list)
        for span in window.spans:
            if span.confidence >= threshold:
                start = span.start - chunk.start_char
                end = span.end - chunk.start_char
                by_label[span.label].append(
                    (normalized[start:end].strip(), span.confidence, start, end)
                )
        results.append(
            {
                "entities": {
                    label: [
                        {"text": value, "confidence": confidence, "start": start, "end": end}
                        for value, confidence, start, end in finalize_spans(by_label[index])
                    ]
                    for index, label in enumerate(labels)
                }
            }
        )
    return gliner2_spans(merge_chunk_results(text, chunks, results, include_spans=True), text)


def verify_member(
    detector: Gliner2Detector, text: str, native: list[Span], windows: Sequence[ScoredWindow]
) -> None:
    replay = decode(text, [sparse_window(window, 0.5) for window in windows], detector.labels, 0.5)
    if replay != native:
        raise ValueError("GLiNER2 scores did not reproduce native detect() spans at 0.50")
