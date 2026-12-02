"""Score detector candidates on T2-val and the public teacher validation sample."""

import argparse
import json
import os
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from struct import pack, unpack
from unittest.mock import patch

from pii_anonymizer.baselines import (
    GLINER2_LABELS,
    GLINER2_THRESHOLD,
    Gliner2Detector,
    load_gliner2_checkpoint,
    load_regex,
    resolve_gliner2_labels,
)
from pii_anonymizer.benchmark import set_thread_variables
from pii_anonymizer.evaluate import DETECTORS, _verified_model_sha256, detect_example
from pii_anonymizer.metrics import Scores, coverage, is_protected, score
from pii_anonymizer.results import sha256_file
from pii_anonymizer.spans import Example, Span, load_dataset
from pii_anonymizer.t2_val import DEFAULT_DATASET
from pii_anonymizer.teacher_labels import POLICY31, TARGETS
from pii_anonymizer.training_settings import STANDARD_SCHEDULING, settings_for

PUBLIC_DATASET = Path("data/test/teacher-public-val.jsonl")
VALIDATION_SHA256 = {
    DEFAULT_DATASET: "b670643cabc208a7d26634fbce15096c8c3daf43dfcfcfd5cb033937e769e8ca",
    PUBLIC_DATASET: "6c9cb1393281a8ed8fc54b0bcaeab394f7338de181946288d170507a914a22bd",
}
SCREEN_NAMES = frozenset({"v1-legacy", "v1-fixed", "lora", "low-lr"})
FULL_RUN_RECIPES = ("v1-fixed", "lora", "low-lr")
FULL_RUN_ORDER = {
    f"{recipe}-e{epoch}": (epoch, order)
    for order, recipe in enumerate(FULL_RUN_RECIPES)
    for epoch in (1, 2)
}
# Freeze the training settings apart from the launch metadata.
ROUND3_RUN_FACTS = {
    "data_md5": "6bd031a7829dc8913c41b4a21d889c11",
    "rows": 50_000,
    "machine": "l4",
}
ROUND3_TRAINING_SETTINGS_SHA256 = {
    "v1-fixed": "493f6c25d969570afe8e1c7b4228c948a362b8119f0834dcccbf189f6eef64a3",
    "lora": "7e8a8f3c259a20618a2bc648831be89ce6fa22c30df9f2e413c55328e796d8ab",
    "low-lr": "aa6ef1120a84dc62704099a192e7e961a8ab8ddc7175faf15946e34248cc8295",
}
ROUND3_LAUNCH_SETTINGS = {"scheduling_strategy", "region", "queue_wait_seconds", "max_wait_seconds"}
ROUND3_LAUNCH_REGIONS = ("europe-west4", "us-central1", "europe-west1")
AUGMENTED_SCREEN_REGIONS = (*ROUND3_LAUNCH_REGIONS, "europe-west3", "us-east4", "us-west1")
SWEEP = (0.40, 0.45, 0.50, 0.55, 0.60, 0.65)
PROMPTS = {"card": GLINER2_LABELS, "targets": TARGETS, "policy31": POLICY31}
FORMATS = {
    "prompt": "Prompt",
    "email": "Email",
    "pdf": "PDF",
    "docx": "DOCX",
    "csv": "CSV",
    "txt": "Plain text",
}
KINDS = {"realistic": Fraction(1), "planted": Fraction(1, 3)}
SWISS_LABELS = {"AVS", "IBAN", "PHONE"}
PUBLISHED = "gliner2-card"
TEACHER = "teacher-v1-reference"
PUBLISHED_TARGETS = "gliner2-targets"
PUBLISHED_31 = "gliner2-policy31"
TEACHER_31 = "teacher-v1-policy31"
V1_FIXED = "v1-fixed"
V1_LEGACY = "v1-legacy"
REGRESSION = Fraction(3, 100)
JSON_REPORT = "candidate-report.json"
MARKDOWN_REPORT = "candidate-report.md"
SELECTION_PROVENANCE = (
    "T2-dev informed the T2-val trap categories. The selection rule was amended after "
    "reference scoring and before any screen was scored. T2-final is the independent evaluation."
)
ROUND2_PROVENANCE = (
    "Round 1 found no qualifying screen and its verdict stands. Round 2 opened after inspection "
    "of Round 1 false-positive characters by predicted label. T2-dev informed the T2-val trap "
    "categories. Round 2's T2-val scores are tuning results. Only T2-final provides an "
    "unbiased evaluation. The four omitted prompts had no matching label in the T2 label "
    "table, the OpenPII-1M source labels, or the published model's 42-label list. "
    "Policy31 is the prompt configuration tested here. "
    "The alternative using published precision alone, rebasing public recall on Teacher v1 "
    "with 31 prompts alone, and treating Swiss recall as descriptive was set aside to preserve "
    "the existing bars."
)
ROUND3_PROVENANCE = (
    "The extension to two epochs was decided after Round 2 because a one-epoch screen can "
    "favor recipes that learn faster. T2-dev informed the T2-val trap categories. Comparing "
    "more checkpoints on T2-val makes these tuning results. Only T2-final provides an unbiased "
    "evaluation."
)
ROUND2_WINNER = "the Round 2 v1-fixed screen with policy31 at 0.40"
# Model-only v1-fixed with policy31 at 0.50 in the frozen Round 2 report.
ROUND3_SLICE_RECALL = {"csv": Fraction(314, 459), "txt": Fraction(89, 102)}


def predict_at_thresholds(
    detector: Gliner2Detector,
    examples: Sequence[Example],
    labels: list[str],
    thresholds: Iterable[float],
) -> dict[float, list[list[Span]]]:
    """Run inference at the lowest threshold and replay the chunk merge above it."""
    cutoffs = sorted(set(thresholds))
    lowest = cutoffs[0]
    if len(cutoffs) == 1:
        return {lowest: [detector.detect_at(row.text, labels, lowest) for row in examples]}

    model = detector.model
    if model.architecture != "span":
        raise ValueError("threshold caching requires the GLiNER2 span architecture")
    batch_extract = model.batch_extract
    cached = []

    def capture(texts, *args, **kwargs):
        chunks = batch_extract(texts, *args, **kwargs)
        cached.append((texts, chunks))
        return chunks

    # Chunk-level greedy suppression visits spans in descending confidence order.
    # Filtering those survivors is safe, but the weighted document merge must run again.
    with patch.object(model, "batch_extract", capture):
        predictions = {lowest: [detector.detect_at(row.text, labels, lowest) for row in examples]}

    def replay(texts, *args, threshold, **kwargs):
        original_texts, chunks = next(remaining)
        if texts != original_texts:
            raise RuntimeError("chunk texts changed during threshold replay")
        # Match the native decoder's comparison against an FP32 threshold.
        cutoff = unpack("f", pack("f", threshold))[0]
        return [
            {
                "entities": {
                    label: [span for span in spans if span["confidence"] >= cutoff]
                    for label, spans in chunk.get("entities", {}).items()
                }
            }
            for chunk in chunks
        ]

    for threshold in cutoffs[1:]:
        remaining = iter(cached)
        with patch.object(model, "batch_extract", replay):
            predictions[threshold] = [
                detector.detect_at(row.text, labels, threshold) for row in examples
            ]
        if next(remaining, None) is not None:
            raise RuntimeError("threshold replay did not consume all cached chunks")
    return predictions


@dataclass(frozen=True)
class RowSlice:
    kind: str
    format: str


def load_slices(path: Path, examples: Sequence[Example]) -> list[RowSlice]:
    """Read the T2-val metadata omitted by the shared dataset loader."""
    by_id = {}
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                row = json.loads(line)
                kind, source = row.get("kind"), row.get("source")
                if kind not in KINDS or source not in FORMATS:
                    raise ValueError(f"{path}: unknown T2-val kind or format for {row['id']}")
                by_id[str(row["id"])] = RowSlice(kind, source)
    return [by_id[example.id] for example in examples]


@dataclass
class Recall:
    protected: Fraction = Fraction(0)
    gold: Fraction = Fraction(0)

    @property
    def recall(self) -> Fraction | None:
        return self.protected / self.gold if self.gold else None


@dataclass
class Counts(Recall):
    correct_chars: Fraction = Fraction(0)
    predicted_chars: Fraction = Fraction(0)

    @classmethod
    def from_score(cls, scores: Scores, weight: Fraction = Fraction(1)) -> "Counts":
        return cls(
            scores.n_protected * weight,
            scores.n_entities * weight,
            scores.correct_chars * weight,
            scores.predicted_chars * weight,
        )

    def add(self, counts: "Counts") -> None:
        self.protected += counts.protected
        self.gold += counts.gold
        self.correct_chars += counts.correct_chars
        self.predicted_chars += counts.predicted_chars

    @property
    def precision(self) -> Fraction | None:
        return self.correct_chars / self.predicted_chars if self.predicted_chars else None


@dataclass
class T2Scores:
    weighted: Counts
    by_kind: dict[str, Counts]
    by_format: dict[str, Counts]
    by_label_group: dict[str, Recall]
    lost: Fraction
    false_positive_chars_by_label: dict[str, Fraction] = field(default_factory=dict)
    protected_by_row: list[set[int]] = field(default_factory=list)
    by_swiss_type: dict[str, Recall] = field(default_factory=dict)

    @property
    def mean_kind_recall(self) -> Fraction | None:
        realistic = self.by_kind["realistic"].recall
        planted = self.by_kind["planted"].recall
        if realistic is None or planted is None:
            return None
        return (realistic + planted) / 2


def protected_indices(example: Example, spans: Sequence[Span]) -> set[int]:
    mask = coverage(example.text, spans)
    return {
        i for i, entity in enumerate(example.entities) if is_protected(example.text, entity, mask)
    }


def add_false_positives(
    totals: dict[str, Fraction],
    example: Example,
    predicted: Sequence[Span],
    weight: Fraction = Fraction(1),
) -> None:
    """Count each non-gold, non-whitespace position once per predicted label."""
    gold = coverage(example.text, example.entities)
    by_label = defaultdict(set)
    for span in predicted:
        by_label[span.label].update(
            i for i in range(span.start, span.end) if not gold[i] and not example.text[i].isspace()
        )
    for label, positions in by_label.items():
        totals[label] = totals.get(label, Fraction(0)) + len(positions) * weight


def score_t2(
    examples: Sequence[Example],
    slices: Sequence[RowSlice],
    predictions: Sequence[Sequence[Span]],
    baseline: Sequence[set[int]],
) -> T2Scores:
    result = T2Scores(
        Counts(),
        {kind: Counts() for kind in KINDS},
        {source: Counts() for source in FORMATS},
        {group: Recall() for group in ("Swiss", "Other")},
        Fraction(0),
    )
    for row, row_slice, predicted, reference in zip(
        examples, slices, predictions, baseline, strict=True
    ):
        weight = KINDS[row_slice.kind]
        scores = score([row], [predicted])
        counts = Counts.from_score(scores, weight)
        result.weighted.add(counts)
        result.by_kind[row_slice.kind].add(counts)
        result.by_format[row_slice.format].add(counts)
        add_false_positives(result.false_positive_chars_by_label, row, predicted, weight)
        for label, (gold, protected) in scores.per_type.items():
            group = result.by_label_group["Swiss" if label in SWISS_LABELS else "Other"]
            group.protected += protected * weight
            group.gold += gold * weight
            if label in SWISS_LABELS:
                counts_by_type = result.by_swiss_type.setdefault(label, Recall())
                counts_by_type.protected += protected * weight
                counts_by_type.gold += gold * weight
        protected = protected_indices(row, predicted)
        result.protected_by_row.append(protected)
        result.lost += len(reference - protected) * weight
    return result


@dataclass(frozen=True)
class ModeScores:
    t2: T2Scores
    public: Counts
    public_false_positive_chars_by_label: dict[str, Fraction] = field(default_factory=dict)


@dataclass(frozen=True)
class Result:
    name: str
    labels: tuple[str, ...]
    threshold: float | None
    runtime: str
    model: ModeScores
    combined: ModeScores


def is_holdout_path(path: Path) -> bool:
    for part in path.parts:
        name = part.casefold().replace("_", "-")
        if name.startswith(("t2-dev", "t2-final", "t2dev", "t2final")) or re.search(
            r"(?:^|[-.])holdout(?:$|[-.])", name
        ):
            return True
    return False


def validation_hashes(t2_path: Path, public_path: Path, *, official: bool) -> tuple[str, str]:
    """Check both paths before opening either validation input."""
    paths = (t2_path, public_path)
    for path in paths:
        if is_holdout_path(path) or is_holdout_path(path.resolve()):
            raise ValueError(f"Holdout paths are unavailable for candidate scoring: {path}")
        # An alternate name can be a hard link to a protected file in data/test.
        for holdout in PUBLIC_DATASET.parent.glob("*"):
            if is_holdout_path(holdout) and holdout.is_file() and path.is_file():
                if path.samefile(holdout):
                    raise ValueError(f"Holdout paths are unavailable for candidate scoring: {path}")

    if official:
        for path, expected in zip(paths, VALIDATION_SHA256, strict=True):
            if Path(os.path.abspath(path)) != expected.absolute():
                raise ValueError(f"--official requires the default validation path {expected}")
    t2_sha, public_sha = (sha256_file(path) for path in paths)
    if official:
        for path, actual in zip(VALIDATION_SHA256, (t2_sha, public_sha), strict=True):
            if actual != VALIDATION_SHA256[path]:
                raise ValueError(f"{path} SHA-256 {actual} differs from {VALIDATION_SHA256[path]}")
    return t2_sha, public_sha


class ValidationSets:
    def __init__(self, t2_path: Path, public_path: Path, *, official: bool = False):
        t2_sha, public_sha = validation_hashes(t2_path, public_path, official=official)
        self.t2 = load_dataset(t2_path)
        self.slices = load_slices(t2_path, self.t2)
        self.public = load_dataset(public_path)
        regex = load_regex()
        self.t2_regex = [detect_example(regex, row.text, row.lang) for row in self.t2]
        self.public_regex = [detect_example(regex, row.text, row.lang) for row in self.public]
        self.datasets = {
            "t2_val": {"path": str(t2_path), "sha256": t2_sha, "rows": len(self.t2)},
            "public_val": {
                "path": str(public_path),
                "sha256": public_sha,
                "rows": len(self.public),
            },
        }

    def set_published(self, predictions: Sequence[Sequence[Span]]) -> None:
        self.published = [
            protected_indices(example, spans)
            for example, spans in zip(self.t2, predictions, strict=True)
        ]

    def measure(
        self,
        name: str,
        labels: list[str],
        threshold: float | None,
        runtime: str,
        t2: list[list[Span]],
        public: list[list[Span]],
    ) -> Result:
        def mode(t2_spans, public_spans):
            public_counts = Counts.from_score(score(self.public, public_spans))
            false_positives = {}
            for row, spans in zip(self.public, public_spans, strict=True):
                add_false_positives(false_positives, row, spans)
            return ModeScores(
                score_t2(self.t2, self.slices, t2_spans, self.published),
                public_counts,
                false_positives,
            )

        # The mask union has the same coverage as UnionDetector, including overlapping spans.
        return Result(
            name,
            tuple(labels),
            threshold,
            runtime,
            mode(t2, public),
            mode(
                [rules + spans for rules, spans in zip(self.t2_regex, t2, strict=True)],
                [rules + spans for rules, spans in zip(self.public_regex, public, strict=True)],
            ),
        )


@dataclass(frozen=True)
class Floors:
    precision: Fraction
    public_recall: Fraction

    def misses(self, row: Result) -> list[str]:
        precision = row.model.t2.weighted.precision
        public_recall = row.model.public.recall
        missing = []
        if precision is None or precision < self.precision:
            missing.append("T2-val precision")
        if public_recall is None or public_recall < self.public_recall:
            missing.append("public recall")
        if row.model.t2.weighted.recall is None:
            missing.append("undefined weighted recall")
        return missing

    def passes(self, row: Result) -> bool:
        return not self.misses(row)


PUBLIC_RECALL_FACTOR = Fraction(95, 100)
FROZEN_TEACHER_35_RECALL = Fraction(6564, 6870)
FROZEN_PUBLISHED_42_PRECISION = Fraction(37862, 42200)
FROZEN_FLOORS = Floors(Fraction(36346, 43898), PUBLIC_RECALL_FACTOR * FROZEN_TEACHER_35_RECALL)
ROUND3_FLOORS = Floors(Fraction(18931, 21100), Fraction(10393, 11450))
FROZEN_TEACHER_31_PRECISION = Fraction(35918, 40175)
FROZEN_TEACHER_31_RECALL = Fraction(6332, 6870)


@dataclass(frozen=True)
class FloorMaximum:
    baseline_source: str
    baseline: Fraction
    teacher_v1_policy31: Fraction | None
    multiplier: Fraction = Fraction(1)

    @property
    def floor(self) -> Fraction | None:
        if self.teacher_v1_policy31 is None:
            return None
        return self.multiplier * max(self.baseline, self.teacher_v1_policy31)

    @property
    def maximum_source(self) -> str | None:
        if self.teacher_v1_policy31 is None:
            return None
        if self.baseline == self.teacher_v1_policy31:
            return "both"
        return self.baseline_source if self.baseline > self.teacher_v1_policy31 else TEACHER_31


def round2_floor_terms(teacher31: Result) -> dict[str, FloorMaximum]:
    return {
        "precision": FloorMaximum(
            PUBLISHED, FROZEN_PUBLISHED_42_PRECISION, teacher31.model.t2.weighted.precision
        ),
        "public_recall": FloorMaximum(
            TEACHER, FROZEN_TEACHER_35_RECALL, teacher31.model.public.recall, PUBLIC_RECALL_FACTOR
        ),
    }


@dataclass(frozen=True)
class ScoreChange:
    weighted_recall: Fraction | None
    weighted_precision: Fraction | None
    public_recall: Fraction | None
    weighted_gold_gained: Fraction
    weighted_gold_lost: Fraction


@dataclass(frozen=True)
class PromptChange(ScoreChange):
    original: str
    policy31: str
    original_labels: int


@dataclass(frozen=True)
class EpochChange(ScoreChange):
    recipe: str
    threshold: float


def compare_scores(slices: Sequence[RowSlice], original: Result, changed: Result) -> ScoreChange:
    before, after = original.model, changed.model
    gained = lost = Fraction(0)
    for row, old, new in zip(
        slices, before.t2.protected_by_row, after.t2.protected_by_row, strict=True
    ):
        gained += KINDS[row.kind] * len(new - old)
        lost += KINDS[row.kind] * len(old - new)

    def change(old: Fraction | None, new: Fraction | None) -> Fraction | None:
        return new - old if old is not None and new is not None else None

    return ScoreChange(
        change(before.t2.weighted.recall, after.t2.weighted.recall),
        change(before.t2.weighted.precision, after.t2.weighted.precision),
        change(before.public.recall, after.public.recall),
        gained,
        lost,
    )


def compare_prompts(slices: Sequence[RowSlice], original: Result, policy31: Result) -> PromptChange:
    return PromptChange(
        **asdict(compare_scores(slices, original, policy31)),
        original=original.name,
        policy31=policy31.name,
        original_labels=len(original.labels),
    )


def compare_epochs(
    slices: Sequence[RowSlice], rows: Sequence[Result], verified: set[str]
) -> list[EpochChange]:
    by_point = {(row.name, row.threshold): row for row in rows}
    changes = []
    for recipe in FULL_RUN_RECIPES:
        first, second = f"{recipe}-e1", f"{recipe}-e2"
        if not {first, second} <= verified:
            continue
        for threshold in SWEEP:
            if (first, threshold) in by_point and (second, threshold) in by_point:
                changes.append(
                    EpochChange(
                        **asdict(
                            compare_scores(
                                slices, by_point[(first, threshold)], by_point[(second, threshold)]
                            )
                        ),
                        recipe=recipe,
                        threshold=threshold,
                    )
                )
    return changes


@dataclass(frozen=True)
class RoundThreeDetails:
    teacher31: Result
    epoch_changes: Sequence[EpochChange]


@dataclass(frozen=True)
class RoundTwoDetails:
    floor_terms: dict[str, FloorMaximum]
    prompt_changes: Sequence[PromptChange]

    @property
    def floors(self) -> Floors | None:
        precision = self.floor_terms["precision"].floor
        public_recall = self.floor_terms["public_recall"].floor
        if precision is None or public_recall is None:
            return None
        return Floors(precision, public_recall)


def measured_teacher_floors(teacher: Result) -> dict[str, Fraction | None]:
    recall = teacher.model.public.recall
    return {
        "precision": teacher.model.t2.weighted.precision,
        "public_recall": PUBLIC_RECALL_FACTOR * recall if recall is not None else None,
    }


def reference_disagreement(teacher: Result, floors: Floors) -> str | None:
    measured = measured_teacher_floors(teacher)
    if measured == asdict(floors):
        return None
    return (
        f"Teacher v1 reference disagrees with the frozen floors. "
        f"T2-val precision measured {measured['precision']}, frozen {floors.precision}. "
        f"Public recall floor measured {measured['public_recall']}, frozen {floors.public_recall}."
    )


def teacher31_disagreement(teacher: Result) -> str | None:
    precision = teacher.model.t2.weighted.precision
    recall = teacher.model.public.recall
    if precision == FROZEN_TEACHER_31_PRECISION and recall == FROZEN_TEACHER_31_RECALL:
        return None
    return (
        f"Teacher v1 with policy31 disagrees with Round 2. T2-val precision measured "
        f"{precision}, frozen {FROZEN_TEACHER_31_PRECISION}. "
        f"Public recall measured {recall}, frozen {FROZEN_TEACHER_31_RECALL}."
    )


def pick(rows: Sequence[Result], floors: Floors, *, full_run: bool = False) -> list[Result]:
    """Rank eligible rows after applying the two floors."""
    passing = [row for row in rows if floors.passes(row)]
    if not passing:
        return []
    best_recall = max(row.model.t2.weighted.recall for row in passing)
    # All rows share the weighted gold denominator. The window is 2/933 on T2-val.
    tied = [
        row
        for row in passing
        if best_recall - row.model.t2.weighted.recall <= 2 / row.model.t2.weighted.gold
    ]
    order = (
        FULL_RUN_ORDER
        if full_run
        else {
            name: (0, index) for index, name in enumerate(dict.fromkeys(row.name for row in rows))
        }
    )

    def tie_break(row: Result) -> tuple:
        distance = abs(Fraction(str(row.threshold)) - Fraction(1, 2))
        epoch, index = order[row.name]
        return row.model.t2.weighted.precision, -row.model.t2.lost, -distance, -epoch, -index

    best_tie_break = max(map(tie_break, tied))
    return [row for row in tied if tie_break(row) == best_tie_break]


@dataclass
class Verdict:
    swept: bool
    initial: list[Result]
    rows: list[Result]
    leaders: list[Result]
    slice_flags: dict[str, dict[str, Fraction]]
    checked_slices: bool
    needs_fixed: bool
    partial_reasons: tuple[str, ...] = ()
    official: bool = False


def slice_exclusions(
    rows: Sequence[Result], reference_recalls: Mapping[str, Fraction | None]
) -> dict[str, dict[str, Fraction]]:
    exclusions = {}
    for row in rows:
        drops = {}
        for source in ("csv", "txt"):
            reference = reference_recalls[source]
            candidate = row.model.t2.by_format[source].recall
            if (
                reference is not None
                and candidate is not None
                and reference - candidate > REGRESSION
            ):
                drops[source] = reference - candidate
        if drops:
            exclusions[result_id(row)] = drops
    return exclusions


def choose(
    initial: Sequence[Result],
    sweep: Sequence[Result],
    floors: Floors,
    fixed: Result | None = None,
    *,
    require_fixed: bool = True,
    full_run: bool = False,
) -> Verdict:
    reference_recalls: Mapping[str, Fraction | None] = {}
    if full_run:
        reference_recalls = ROUND3_SLICE_RECALL
    elif fixed is not None:
        reference_recalls = {
            source: fixed.model.t2.by_format[source].recall for source in ("csv", "txt")
        }
    checked_slices = all(reference_recalls.get(source) is not None for source in ("csv", "txt"))
    if initial and require_fixed and not checked_slices:
        return Verdict(False, list(initial), list(initial), [], {}, False, True)

    flags = slice_exclusions(initial, reference_recalls) if checked_slices else {}
    leaders = pick(
        [row for row in initial if result_id(row) not in flags], floors, full_run=full_run
    )
    swept = not leaders and bool(sweep)
    rows = list(sweep if swept else initial)
    if swept:
        if checked_slices:
            flags.update(slice_exclusions(rows, reference_recalls))
        leaders = pick(
            [row for row in rows if result_id(row) not in flags], floors, full_run=full_run
        )
    return Verdict(swept, list(initial), rows, leaders, flags, checked_slices, False)


def result_id(row: Result) -> str:
    return row.name if row.threshold is None else f"{row.name} @ {row.threshold}"


@dataclass(frozen=True)
class Candidate:
    name: str
    source: str | Path
    prompt: str | None = None
    threshold: float | None = None
    eligible: bool = False


def parse_candidate(value: str, *, eligible: bool) -> Candidate:
    fields = value.split(",")
    if len(fields) > 3:
        raise ValueError(f"invalid candidate {value!r}")
    alias, separator, source = fields[0].partition("=")
    if not separator:
        source = alias
        alias = source if source in DETECTORS else Path(source).name
    if not alias or not source:
        raise ValueError(f"candidate must have a name and a source: {value!r}")
    prompt = fields[1] if len(fields) > 1 and fields[1] != "default" else None
    if prompt is not None and prompt not in PROMPTS:
        raise ValueError(
            f"unknown label choice {prompt!r}. Use default, card, targets or policy31."
        )
    threshold = float(fields[2]) if len(fields) == 3 else None
    if threshold is not None and not 0.0 <= threshold <= 1.0:
        raise ValueError(f"threshold must be between 0 and 1: {threshold}")
    path_or_detector = source if source in DETECTORS else Path(source).resolve()
    return Candidate(alias, path_or_detector, prompt, threshold, eligible)


def uses_screen_labels(labels: Sequence[str], prompt: str) -> bool:
    if prompt == "policy31":
        return list(labels) == POLICY31
    return len(labels) == len(TARGETS) and set(labels) == set(TARGETS)


def read_checkpoint_record(candidate: Candidate, record_path: Path, prompt: str) -> dict:
    if not isinstance(candidate.source, Path):
        raise ValueError("an official screen requires an unpacked checkpoint directory")
    labels = (
        PROMPTS[candidate.prompt] if candidate.prompt else resolve_gliner2_labels(candidate.source)
    )
    if not uses_screen_labels(labels, prompt):
        if prompt == "policy31":
            raise ValueError("the screen must use the 31 policy31 prompts in order")
        raise ValueError("the screen must use the 35 target labels")

    if (
        record_path.name != "training.json"
        or is_holdout_path(record_path)
        or is_holdout_path(record_path.resolve())
    ):
        raise ValueError("supply the run's training.json")
    return json.loads(record_path.read_text(encoding="utf-8"))


def verify_screen_checkpoint(
    candidate: Candidate, record_path: Path, *, screen_prompt: str = "targets"
) -> str:
    """Bind the unpacked files to the final archive recorded for this screen."""
    record = read_checkpoint_record(candidate, record_path, screen_prompt)
    try:
        final = record["checkpoints"]["model.tar.gz"]
        milestone = record["checkpoints"]["rows-10000.tar.gz"]
        step, milestone_step = final["step"], milestone["step"]
        digest = final["sha256"]
        valid = (
            record["mode"] == "screen"
            and record["settings"]["run_profile"] == candidate.name
            and record["settings"]["epochs"] == final["epoch"] == 1
            and record["settings"]["rows"] == record["metrics"]["train_rows"] == 50_000
            and 10_000 <= milestone["rows_seen"] < 50_000
            and type(step) is int
            and type(milestone_step) is int
            and 0 < milestone_step < step == record["metrics"]["total_steps"]
            and digest == record["model_sha256"]
            and digest != milestone["sha256"]
        )
    except (KeyError, TypeError) as error:
        raise ValueError("training record is missing the screen checkpoint metadata") from error
    if not valid:
        raise ValueError("training record does not identify a completed 50,000-row screen")
    archive = record_path.with_name("model.tar.gz")
    if _verified_model_sha256(archive, [candidate.source]) != digest:
        raise ValueError("final archive SHA-256 differs from the training record")
    return digest


def effective_settings_bytes(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")


def round3_expected_settings(recipe: str) -> dict:
    import yaml

    try:
        params = yaml.safe_load(Path("params.yaml").read_bytes())
        expected = settings_for(params, "full", recipe) | ROUND3_RUN_FACTS
    except (KeyError, TypeError, yaml.YAMLError) as error:
        raise ValueError(
            "params.yaml cannot resolve the frozen Round 3 training settings"
        ) from error
    if (
        sha256(effective_settings_bytes(expected)).hexdigest()
        != ROUND3_TRAINING_SETTINGS_SHA256[recipe]
    ):
        raise ValueError(f"params.yaml does not match the frozen Round 3 settings for {recipe}")
    return expected


def round3_recorded_training_settings(
    record: dict,
    *,
    require_strategy: bool = True,
    context: str = "Round 3",
    allowed_regions: Sequence[str] = ROUND3_LAUNCH_REGIONS,
) -> dict:
    settings = record["settings"]
    if not isinstance(settings, dict):
        raise ValueError("training record must contain the effective settings")
    strategy = settings.get(
        "scheduling_strategy", None if require_strategy else STANDARD_SCHEDULING
    )
    if strategy not in (STANDARD_SCHEDULING, "FLEX_START"):
        raise ValueError(
            f"Launch setting scheduling_strategy is {strategy!r}. Use STANDARD or FLEX_START"
        )

    regions = [metadata["region"] for metadata in (settings, record) if "region" in metadata]
    job = record.get("job")
    if job is not None:
        match = (
            re.fullmatch(r"projects/[^/]+/locations/([^/]+)/customJobs/[^/]+", job)
            if isinstance(job, str)
            else None
        )
        if match is None:
            raise ValueError(
                f"{context} expects a Vertex custom job resource name in training.json"
            )
        regions.append(match[1])
    for region in regions:
        if region not in allowed_regions:
            allowed = ", ".join(allowed_regions)
            raise ValueError(f"Launch setting region is {region!r}. {context} allows {allowed}")

    return {key: value for key, value in settings.items() if key not in ROUND3_LAUNCH_SETTINGS}


def verify_augmented_screen(
    candidate: Candidate, record_path: Path, expected_settings: dict, *, v3: bool = False
) -> str:
    """Verify the final augmented checkpoint without opening the 10k archive."""
    record = read_checkpoint_record(candidate, record_path, "policy31")
    context = "Amendment 8" if v3 else "Amendment 7"
    try:
        settings = round3_recorded_training_settings(
            record,
            require_strategy=False,
            context=context,
            allowed_regions=AUGMENTED_SCREEN_REGIONS,
        )
        if effective_settings_bytes(settings) != effective_settings_bytes(expected_settings):
            differences = sorted(
                key
                for key in settings.keys() | expected_settings.keys()
                if effective_settings_bytes(settings.get(key))
                != effective_settings_bytes(expected_settings.get(key))
                or (key in settings) != (key in expected_settings)
            )
            raise ValueError(f"{context} training settings differ: {', '.join(differences)}")
        checkpoints = record["checkpoints"]
        final = checkpoints["model.tar.gz"]
        step, total = final["step"], record["metrics"]["total_steps"]
        digest = final["sha256"]
        valid = (
            record.get("mode", "screen") == "screen"
            and type(final["epoch"]) is int
            and final["epoch"] == 1
            and record["metrics"]["train_rows"] == expected_settings["rows"]
            and type(step) is type(total) is int
            and 0 < step == total
            and digest == record["model_sha256"]
        )
    except (KeyError, TypeError) as error:
        raise ValueError(f"training record is missing the {context} checkpoint metadata") from error
    if not valid:
        raise ValueError("training record does not identify a completed one-epoch screen")
    milestone = checkpoints.get("rows-10000.tar.gz")
    if not isinstance(milestone, dict):
        raise ValueError("training record must contain the rows-10000 checkpoint metadata")
    milestone_digest, milestone_step = milestone.get("sha256"), milestone.get("step")
    if (
        not isinstance(milestone_digest, str)
        or not re.fullmatch(r"[0-9a-f]{64}", milestone_digest)
        or type(milestone_step) is not int
        or not 0 < milestone_step < step
    ):
        raise ValueError("rows-10000 checkpoint needs a valid SHA-256 and an earlier step")
    if digest == milestone_digest:
        raise ValueError("Final archive SHA-256 matches the recorded rows-10000 checkpoint")
    if _verified_model_sha256(record_path.with_name("model.tar.gz"), [candidate.source]) != digest:
        raise ValueError("final archive SHA-256 differs from the training record")
    return digest


def verify_full_checkpoint(candidate: Candidate, record_path: Path) -> tuple[str, str]:
    """Verify the declared epoch and identify the full run by its two archive digests."""
    recipe, _ = candidate.name.rsplit("-e", 1)
    epoch, _ = FULL_RUN_ORDER[candidate.name]
    return verify_full_epoch(candidate, record_path, epoch, round3_expected_settings(recipe))


def verify_full_epoch(
    candidate: Candidate, record_path: Path, epoch: int, expected_settings: dict
) -> tuple[str, str]:
    record = read_checkpoint_record(candidate, record_path, "policy31")
    try:
        settings = round3_recorded_training_settings(record)
        for key in sorted(expected_settings.keys() | settings.keys()):
            if key not in expected_settings:
                raise ValueError(f"Training setting {key} is unexpected in Round 3")
            if key not in settings:
                raise ValueError(f"Training setting {key} is missing from the record")
            actual, expected = settings[key], expected_settings[key]
            if effective_settings_bytes(actual) != effective_settings_bytes(expected):
                raise ValueError(
                    f"Training setting {key} is {actual!r}. Round 3 requires {expected!r}"
                )

        first = record["checkpoints"]["epoch-1.tar.gz"]
        final = record["checkpoints"]["model.tar.gz"]
        first_step, final_step = first["step"], final["step"]
        valid = (
            record["mode"] == "full"
            and final["epoch"] == expected_settings["epochs"]
            and record["metrics"]["train_rows"] == expected_settings["rows"]
            and first["epoch"] == 1
            and record.get("epoch_1", first) == first
            and type(first_step) is int
            and type(final_step) is int
            and 0 < first_step < final_step == record["metrics"]["total_steps"]
            and final["sha256"] == record["model_sha256"]
            and first["sha256"] != final["sha256"]
        )
    except (KeyError, TypeError) as error:
        raise ValueError("training record is missing a full-run checkpoint record") from error
    if not valid:
        raise ValueError("training record does not identify both epochs of the completed full run")
    archive_name, checkpoint = ("epoch-1.tar.gz", first) if epoch == 1 else ("model.tar.gz", final)
    if (
        _verified_model_sha256(record_path.with_name(archive_name), [candidate.source])
        != checkpoint["sha256"]
    ):
        raise ValueError(f"{archive_name} SHA-256 differs from the training record")
    return first["sha256"], final["sha256"]


def check_official_inputs(
    candidates: Sequence[Candidate],
    records: dict[str, Path],
    *,
    official: bool,
    screen_prompt: str = "targets",
    full_run: bool = False,
) -> tuple[list[str], set[str]]:
    verified = set()
    if not official:
        return ["Use --official to request a verdict for the four end-of-epoch screens."], verified
    submitted = {candidate.name: candidate for candidate in candidates if candidate.eligible}
    expected = FULL_RUN_ORDER.keys() if full_run else SCREEN_NAMES
    issues = []
    if missing := expected - submitted.keys():
        issues.append(f"Missing --candidate entries: {', '.join(sorted(missing))}.")
    if extras := submitted.keys() - expected:
        issues.append(f"Use --report-only for extra candidates: {', '.join(sorted(extras))}.")
    run_digests = {}
    for name, candidate in submitted.items():
        if name not in expected:
            continue
        if name not in records:
            issues.append(f"Missing --training-record for {name}.")
            continue
        try:
            if full_run:
                digests = verify_full_checkpoint(candidate, records[name])
                recipe, _ = name.rsplit("-e", 1)
                if run_digests.setdefault(recipe, digests) != digests:
                    verified.difference_update((f"{recipe}-e1", f"{recipe}-e2"))
                    raise ValueError("both epochs must come from the same full run")
            else:
                verify_screen_checkpoint(candidate, records[name], screen_prompt=screen_prompt)
        except (ValueError, OSError) as error:
            issues.append(f"{name} cannot enter official selection. {error}.")
        else:
            verified.add(name)
    return issues, verified


def score_candidates(
    sets: ValidationSets, candidates: Sequence[Candidate], *, screen_prompt: str = "targets"
) -> tuple[dict[str, Result], list[Result], list[Result]]:
    """Share a model load across prompts and an inference run across thresholds."""
    by_source = defaultdict(list)
    for candidate in candidates:
        by_source[candidate.source].append(candidate)

    results = {}
    initial = []
    sweep = []
    for source, specs in by_source.items():
        detector = (
            DETECTORS[source]() if isinstance(source, str) else load_gliner2_checkpoint(source)
        )
        if not isinstance(detector, Gliner2Detector):
            for spec in specs:
                if spec.prompt is not None or spec.threshold is not None:
                    raise ValueError(f"{spec.name}: labels and thresholds require a GLiNER2 model")
            t2 = [detect_example(detector, row.text, row.lang) for row in sets.t2]
            public = [detect_example(detector, row.text, row.lang) for row in sets.public]
            row = sets.measure(specs[0].name, [], None, detector.runtime, t2, public)
            results.update({spec.name: replace(row, name=spec.name) for spec in specs})
            continue

        by_labels = defaultdict(list)
        for spec in specs:
            labels = detector.labels if spec.prompt is None else PROMPTS[spec.prompt]
            by_labels[tuple(labels)].append(spec)

        for label_tuple, names in by_labels.items():
            labels = list(label_tuple)
            primary = {
                spec.name: GLINER2_THRESHOLD if spec.threshold is None else spec.threshold
                for spec in names
            }
            eligible = (
                [spec for spec in names if spec.eligible]
                if uses_screen_labels(labels, screen_prompt)
                else []
            )
            thresholds = set(primary.values())
            if eligible:
                thresholds.update(SWEEP)
            print(
                f"Running inference for {', '.join(primary)} with {len(labels)} labels "
                f"at threshold {min(thresholds):g}",
                flush=True,
            )
            t2 = predict_at_thresholds(detector, sets.t2, labels, thresholds)
            if PUBLISHED in primary:
                sets.set_published(t2[primary[PUBLISHED]])
            public = predict_at_thresholds(detector, sets.public, labels, thresholds)
            measured = {
                threshold: sets.measure(
                    names[0].name,
                    labels,
                    threshold,
                    detector.runtime,
                    t2[threshold],
                    public[threshold],
                )
                for threshold in sorted(thresholds)
            }
            for spec in names:
                row = replace(measured[primary[spec.name]], name=spec.name)
                results[spec.name] = row
                if spec in eligible:
                    initial.append(replace(measured[GLINER2_THRESHOLD], name=spec.name))
                    sweep.extend(
                        replace(measured[threshold], name=spec.name) for threshold in SWEEP
                    )
        del detector

    order = {spec.name: index for index, spec in enumerate(candidates)}
    initial.sort(key=lambda row: order[row.name])
    sweep.sort(key=lambda row: order[row.name])
    return results, initial, sweep


def metric_payload(counts: Recall) -> dict:
    metrics = {**asdict(counts), "recall": counts.recall}
    if isinstance(counts, Counts):
        metrics["precision"] = counts.precision
    return metrics


def mode_payload(mode: ModeScores) -> dict:
    t2 = mode.t2
    return {
        "t2_val": {
            "weighted": metric_payload(t2.weighted),
            "selection_recall": t2.weighted.recall,
            "mean_kind_recall": t2.mean_kind_recall,
            "by_kind": {kind: metric_payload(counts) for kind, counts in t2.by_kind.items()},
            "by_format": {
                source: metric_payload(counts) for source, counts in t2.by_format.items()
            },
            "by_label_group": {
                label: metric_payload(counts) for label, counts in t2.by_label_group.items()
            },
            "lost_vs_published": t2.lost,
            "false_positive_chars_by_label": t2.false_positive_chars_by_label,
        },
        "public_val": {
            **metric_payload(mode.public),
            "false_positive_chars_by_label": mode.public_false_positive_chars_by_label,
        },
    }


def result_payload(row: Result) -> dict:
    return {
        "name": row.name,
        "labels": row.labels,
        "threshold": row.threshold,
        "runtime": row.runtime,
        "model": mode_payload(row.model),
        "regex+model": mode_payload(row.combined),
    }


def percent(value: Fraction | None) -> str:
    return "undefined" if value is None else f"{float(value):.2%}"


def metric(value: Fraction | None, numerator: Fraction, denominator: Fraction) -> str:
    # Parentheses keep fractional counts legible, e.g. (10/3) / (16/3).
    def count(number: Fraction) -> str:
        return str(number) if number.denominator == 1 else f"({number})"

    return f"{percent(value)} [{count(numerator)} / {count(denominator)}]"


def format_recall(counts: Recall) -> str:
    return metric(counts.recall, counts.protected, counts.gold)


def format_precision(counts: Counts) -> str:
    return metric(counts.precision, counts.correct_chars, counts.predicted_chars)


def verdict_lines(
    verdict: Verdict, floors: Floors | None, *, sweep_available: bool, full_run: bool = False
) -> list[str]:
    if verdict.partial_reasons:
        return ["Partial report. No official verdict.", *verdict.partial_reasons]
    heading = "Official full-run verdict." if full_run else "Official screen verdict."
    lines = [heading] if verdict.official else []
    reference = "frozen Round 2 v1-fixed" if full_run else "v1-fixed"
    for name, drops in verdict.slice_flags.items():
        details = ", ".join(
            f"{FORMATS[source]} down {float(drop * 100):.2f} points"
            for source, drop in drops.items()
        )
        lines.append(f"{name} is excluded by the {reference} slice check ({details}).")
    if verdict.needs_fixed:
        lines.append(
            "Screen selection requires v1-fixed at 0.50 with gold entities in both CSV and "
            "plain text. Supply it with --candidate v1-fixed=/path/to/fixed-epoch."
        )
        return lines
    if verdict.swept and floors is not None:
        for row in verdict.initial:
            precision = percent(row.model.t2.weighted.precision)
            recall = percent(row.model.public.recall)
            misses = floors.misses(row)
            if result_id(row) in verdict.slice_flags:
                misses.append("the CSV/plain-text requirement")
            lines.append(
                f"{result_id(row)} missed {', '.join(misses)}. "
                f"T2-val precision {precision} (floor {percent(floors.precision)}). "
                f"Public recall {recall} (floor {percent(floors.public_recall)})."
            )
        cutoffs = ", ".join(f"{threshold:.2f}" for threshold in SWEEP)
        lines.append(f"Compared cached predictions at thresholds {cutoffs}.")
    if verdict.leaders:
        names = ", ".join(result_id(row) for row in verdict.leaders)
        label = "Leading candidate" if len(verdict.leaders) == 1 else "Candidates still tied"
        qualification = (
            f" Meets both floors and the {reference} slice check." if verdict.checked_slices else ""
        )
        lines.append(f"{label} · {names}.{qualification}")
        if full_run and len(verdict.leaders) == 1:
            lines.append(
                "Lock the checkpoint, policy31 and the threshold for the single T2-dev check."
            )
    elif verdict.rows:
        if full_run:
            lines.append(
                "No full-run checkpoint qualifies. "
                f"Send {ROUND2_WINNER} to the single T2-dev check."
            )
        elif sweep_available:
            lines.append("No screen qualifies. Hold the full run.")
        else:
            lines.append("No candidate clears both floors at the evaluated operating points.")
    else:
        lines.append("No eligible candidate was submitted for selection.")
    return lines


def control_deltas(
    fixed: Result | None, legacy: Result | None, *, screen_prompt: str = "targets"
) -> dict[str, Fraction | None]:
    if not all(
        row is not None
        and uses_screen_labels(row.labels, screen_prompt)
        and row.threshold == GLINER2_THRESHOLD
        for row in (fixed, legacy)
    ):
        return {}

    def values(row):
        return {
            "T2-val weighted strict recall": row.model.t2.weighted.recall,
            "T2-val 50/50 mean recall": row.model.t2.mean_kind_recall,
            "T2-val weighted character precision": row.model.t2.weighted.precision,
            "Public recall": row.model.public.recall,
            "Public character precision": row.model.public.precision,
        }

    return {
        label: current - previous if current is not None and previous is not None else None
        for (label, current), previous in zip(
            values(fixed).items(), values(legacy).values(), strict=True
        )
    }


def markdown_table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    def line(cells):
        return (
            "| " + " | ".join(cell.replace("|", r"\|").replace("\n", " ") for cell in cells) + " |"
        )

    return "\n".join([line(headers), line(["---"] * len(headers)), *(line(row) for row in rows)])


def percentage_point_change(delta: Fraction | None) -> str:
    return "undefined" if delta is None else f"{float(delta * 100):+.2f}"


def render_round2_details(round2: RoundTwoDetails) -> list[str]:
    def exact(value: Fraction | None) -> str:
        return f"{value} ({percent(value)})" if value is not None else "undefined"

    names = {
        PUBLISHED: "Published GLiNER2-PII (42)",
        TEACHER: "Teacher v1 (35)",
        TEACHER_31: "Teacher v1 (31)",
        "both": "Both terms",
        None: "undefined",
    }
    floor_rows = []
    for metric, title in (
        ("precision", "Weighted T2-val precision"),
        ("public_recall", "Public recall"),
    ):
        terms = round2.floor_terms[metric]
        floor_rows.append(
            [
                title,
                f"{names[terms.baseline_source]} · {exact(terms.baseline)}",
                exact(terms.teacher_v1_policy31),
                names[terms.maximum_source],
                str(terms.multiplier),
                exact(terms.floor),
            ]
        )
    return [
        "## Round 2 provenance\n\n" + ROUND2_PROVENANCE,
        "## Round 2 selection floors",
        markdown_table(
            ("Metric", "Frozen reference", "Teacher v1 (31)", "Maximum", "Multiplier", "Floor"),
            floor_rows,
        ),
        "## Paired prompt changes at 0.50\n\n"
        "Changes use model predictions with the same weights and gold entities in both runs. "
        "Recall and precision differences are in percentage points. Gains and losses are "
        "weighted T2-val gold entity counts.",
        markdown_table(
            (
                "Original",
                "Original labels",
                "Policy31",
                "Weighted recall Δ",
                "Weighted precision Δ",
                "Public recall Δ",
                "Gold gained",
                "Gold lost",
            ),
            [
                (
                    pair.original,
                    str(pair.original_labels),
                    pair.policy31,
                    percentage_point_change(pair.weighted_recall),
                    percentage_point_change(pair.weighted_precision),
                    percentage_point_change(pair.public_recall),
                    str(pair.weighted_gold_gained),
                    str(pair.weighted_gold_lost),
                )
                for pair in round2.prompt_changes
            ],
        ),
    ]


def render_round3_details(round3: RoundThreeDetails) -> list[str]:
    teacher31 = round3.teacher31.model
    return [
        "## Round 3 provenance\n\n" + ROUND3_PROVENANCE,
        f"Teacher v1 with policy31 measured {format_precision(teacher31.t2.weighted)} weighted "
        f"T2-val precision and {format_recall(teacher31.public)} public recall. "
        f"The frozen values are {FROZEN_TEACHER_31_PRECISION} and {FROZEN_TEACHER_31_RECALL}.",
        "The slice check uses model-only v1-fixed with policy31 at 0.50 from Round 2. "
        f"Its weighted recall was {ROUND3_SLICE_RECALL['csv']} on CSV and "
        f"{ROUND3_SLICE_RECALL['txt']} on plain text.",
        "## Paired epoch changes\n\n"
        "Each model-only comparison subtracts epoch 1 from epoch 2 at the same threshold and "
        "uses the same prompts and gold entities. Recall and precision differences are in "
        "percentage points. Gains and losses are weighted T2-val gold entity counts.",
        markdown_table(
            (
                "Recipe",
                "Threshold",
                "Weighted recall Δ",
                "Weighted precision Δ",
                "Public recall Δ",
                "Gold gained",
                "Gold lost",
            ),
            [
                (
                    pair.recipe,
                    f"{pair.threshold:.2f}",
                    percentage_point_change(pair.weighted_recall),
                    percentage_point_change(pair.weighted_precision),
                    percentage_point_change(pair.public_recall),
                    str(pair.weighted_gold_gained),
                    str(pair.weighted_gold_lost),
                )
                for pair in round3.epoch_changes
            ],
        ),
    ]


def render_markdown(
    rows: Sequence[Result],
    floors: Floors | None,
    published: Result,
    teacher: Result,
    verdict: Verdict,
    *,
    sweep_available: bool,
    deltas: dict[str, Fraction | None] | None = None,
    round2: RoundTwoDetails | None = None,
    round3: RoundThreeDetails | None = None,
) -> str:
    def false_positive_cell(counts: dict[str, Fraction]) -> str:
        labels = sorted(counts, key=lambda label: (-counts[label], label))
        return ", ".join(f"{label} ({counts[label]})" for label in labels if counts[label]) or "—"

    overview, formats, groups, false_positives = [], [], [], []
    for row in rows:
        for mode, scores in (("Model", row.model), ("Regex + model", row.combined)):
            name = result_id(row)
            t2, public = scores.t2, scores.public
            floor_status = "—"
            if (
                floors is not None
                and mode == "Model"
                and ((round2 is None and round3 is None) or row.labels == tuple(POLICY31))
            ):
                floor_status = ", ".join(floors.misses(row)) or "Pass"
            overview.append(
                [
                    name,
                    str(len(row.labels)) if row.labels else "—",
                    mode,
                    percent(t2.mean_kind_recall),
                    format_recall(t2.by_kind["realistic"]),
                    format_recall(t2.by_kind["planted"]),
                    format_recall(t2.weighted),
                    format_precision(t2.by_kind["realistic"]),
                    format_precision(t2.by_kind["planted"]),
                    format_precision(t2.weighted),
                    f"{t2.lost} of {published.model.t2.weighted.protected}",
                    format_recall(public),
                    format_precision(public),
                    floor_status,
                ]
            )
            formats.append(
                [
                    name,
                    mode,
                    *(
                        f"{format_recall(counts)} / {format_precision(counts)}"
                        for counts in t2.by_format.values()
                    ),
                ]
            )
            groups.append(
                [name, mode, *(format_recall(counts) for counts in t2.by_label_group.values())]
            )
            false_positives.append(
                [
                    name,
                    mode,
                    false_positive_cell(t2.false_positive_chars_by_label),
                    false_positive_cell(scores.public_false_positive_chars_by_label),
                ]
            )

    teacher_recall = teacher.model.public
    measured = measured_teacher_floors(teacher)
    floor_sections = []
    if round2 is not None:
        floor_sections = render_round2_details(round2)
    elif floors is not None:
        floor_sections = [
            f"The frozen weighted T2-val precision floor is {floors.precision} "
            f"({percent(floors.precision)}). The frozen public recall floor is "
            f"{floors.public_recall} ({percent(floors.public_recall)})."
        ]
    sections = [
        "# Candidate validation report",
        "\n".join(
            f"- {line}"
            for line in verdict_lines(
                verdict, floors, sweep_available=sweep_available, full_run=round3 is not None
            )
        ),
        *floor_sections,
        f"Teacher v1 measured {format_precision(teacher.model.t2.weighted)} weighted T2-val "
        f"precision and {format_recall(teacher_recall)} public recall. Its measured public "
        f"recall floor is {measured['public_recall']}. The published GLiNER2-PII 42-label "
        f"precision reference is {format_precision(published.model.t2.weighted)}.",
        *([SELECTION_PROVENANCE] if round2 is None and round3 is None else []),
        *(render_round3_details(round3) if round3 is not None else []),
        "Selection uses model predictions and pooled weighted recall after the floors "
        "and the CSV and plain-text check. Each slice can fall at most three recall points "
        f"below {'the frozen Round 2 ' if round3 is not None else ''}v1-fixed at 0.50. "
        "Regex + model combines both sets of predictions. "
        "The 50/50 mean of realistic and planted recall is descriptive. Bracketed values are "
        "counts. Realistic rows count once and planted variants count one third each. Losses "
        "are weighted gold entities the published model protects and the candidate misses. "
        "The floor column lists missed floors for model-only scores.",
        markdown_table(
            (
                "Candidate",
                "Labels",
                "Mode",
                "50/50 mean recall",
                "Realistic recall",
                "Planted recall",
                "Pooled weighted recall",
                "Realistic precision",
                "Planted precision",
                "Weighted precision",
                "Losses vs published",
                "Public recall",
                "Public precision",
                "Floors (model only)",
            ),
            overview,
        ),
        "## Format slices\n\nEach cell shows weighted recall followed by character precision.",
        markdown_table(("Candidate", "Mode", *FORMATS.values()), formats),
        "## Gold label groups\n\nSwiss recall covers AVS, IBAN and PHONE.",
        markdown_table(("Candidate", "Mode", "Swiss recall", "Other recall"), groups),
        "## False-positive characters by predicted label\n\n"
        "Each count covers non-whitespace characters outside gold spans. A character counts "
        "once per label, and overlapping labels can each count it. "
        "T2-val counts use row weights.",
        markdown_table(
            ("Candidate", "Mode", "T2-val (weighted)", "Public validation"), false_positives
        ),
    ]
    if deltas:
        sections.extend(
            [
                "## Effect of the supervision fix\n\nThe differences are v1-fixed minus v1-legacy.",
                markdown_table(
                    ("Model-only metric", "Change (percentage points)"),
                    [(label, percentage_point_change(delta)) for label, delta in deltas.items()],
                ),
            ]
        )
    return "\n\n".join(sections) + "\n"


def write_report(
    out: Path,
    sets: ValidationSets,
    rows: Sequence[Result],
    published: Result,
    teacher: Result,
    verdict: Verdict,
    floors: Floors | None,
    *,
    sweep_available: bool,
    verified_fixed: Result | None = None,
    verified_legacy: Result | None = None,
    round2: RoundTwoDetails | None = None,
    round3: RoundThreeDetails | None = None,
) -> None:
    deltas = control_deltas(
        verified_fixed, verified_legacy, screen_prompt="policy31" if round2 else "targets"
    )
    out.mkdir(parents=True, exist_ok=True)
    payload = {
        "datasets": sets.datasets,
        "floors": asdict(floors) if floors is not None else None,
        "measured_teacher_floors": measured_teacher_floors(teacher),
        "selection_provenance": (
            ROUND3_PROVENANCE if round3 else ROUND2_PROVENANCE if round2 else SELECTION_PROVENANCE
        ),
        "published_42_precision": published.model.t2.weighted.precision,
        "results": [result_payload(row) for row in rows],
        "verdict": {
            "official": verdict.official,
            "partial_reasons": verdict.partial_reasons,
            "swept": verdict.swept,
            "considered": [result_id(row) for row in verdict.rows],
            "leaders": [result_id(row) for row in verdict.leaders],
            "checked_slices": verdict.checked_slices,
            "needs_fixed": verdict.needs_fixed,
            "slice_flags": verdict.slice_flags,
        },
        "v1_fixed_minus_legacy": deltas,
    }
    if round2 is not None:
        payload["round2"] = {
            "floor_terms": {
                metric: {
                    **asdict(terms),
                    "maximum_source": terms.maximum_source,
                    "floor": terms.floor,
                }
                for metric, terms in round2.floor_terms.items()
            },
            "paired_prompt_changes": [asdict(pair) for pair in round2.prompt_changes],
        }
    if round3 is not None:
        payload["round3"] = {
            "fixed_slice_reference": {
                "candidate": V1_FIXED,
                "round": 2,
                "prompts": "policy31",
                "threshold": GLINER2_THRESHOLD,
                "weighted_recall": ROUND3_SLICE_RECALL,
            },
            "paired_epoch_changes": [asdict(pair) for pair in round3.epoch_changes],
        }
        if verdict.official and not verdict.leaders:
            payload["round3"]["round2_winner_for_t2_dev_check"] = {
                "candidate": V1_FIXED,
                "prompts": "policy31",
                "threshold": 0.40,
            }
    (out / JSON_REPORT).write_text(
        json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8"
    )
    (out / MARKDOWN_REPORT).write_text(
        render_markdown(
            rows,
            floors,
            published,
            teacher,
            verdict,
            sweep_available=sweep_available,
            deltas=deltas,
            round2=round2,
            round3=round3,
        ),
        encoding="utf-8",
    )


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="python -m pii_anonymizer.candidate_report",
        description="Score Teacher v2 checkpoints and write validation reports with a verdict.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "SOURCE is a detector name or an unpacked GLiNER2 checkpoint directory.\n"
            "NAME defaults to the detector or directory name. Omitting LABELS or passing\n"
            "default uses the detector or checkpoint labels. Use card for the published\n"
            "42 labels, targets for the 35 training labels, or policy31 for Round 2.\n"
            "Use --official for Round 1 (35 prompts) or --official-round2 for Round 2\n"
            "(31 prompts with automatic original-prompt comparisons). Official Round 2\n"
            "uses policy31 by default for --candidate. Both rounds require the two frozen\n"
            "validation files and v1-legacy, v1-fixed, lora and low-lr as --candidate.\n"
            "Use --official-round3 for v1-fixed-e1, v1-fixed-e2, lora-e1, lora-e2,\n"
            "low-lr-e1 and low-lr-e2. Round 3 uses policy31 and the frozen validation files.\n"
            "Pair each checkpoint with --training-record NAME=/path/to/run/training.json.\n"
            "Keep model.tar.gz next to training.json, plus epoch-1.tar.gz for Round 3.\n"
            "Use --report-only for 10k checkpoints. Selection starts at 0.50. Use\n"
            "--report-only for extra thresholds in Rounds 2 and 3.\n"
            "If no checkpoint qualifies at 0.50, selection considers each checkpoint at 0.40\n"
            "through 0.65 in steps of 0.05.\n"
            "Offline scoring uses published GLiNER2-PII from the Hugging Face cache. Set\n"
            "TEACHER_V1_DIR to the unpacked Teacher v1 reference directory, or reuse your\n"
            "existing environment setting. With no candidate options, the command scores\n"
            "those two references. Both default datasets contain multiple languages.\n\n"
            "Example partial report:\n"
            "  HF_HUB_OFFLINE=1 TEACHER_V1_DIR=/path/to/teacher-v1 \\\n"
            "    uv run --offline python -m pii_anonymizer.candidate_report \\\n"
            "    --report-only screen=/path/to/screen-epoch,targets --out-dir /tmp/teacher-screen"
        ),
    )
    for option, help_text in (
        ("--candidate", "declare an end-of-epoch screen"),
        ("--report-only", "score a checkpoint or an additional reference for comparison only"),
    ):
        parser.add_argument(
            option,
            action="append",
            default=[],
            metavar="[NAME=]SOURCE[,LABELS[,THRESHOLD]]",
            help=f"{help_text} (repeatable)",
        )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--official", action="store_true", help="request the official Round 1 verdict"
    )
    mode.add_argument(
        "--official-round2", action="store_true", help="request the official Round 2 verdict"
    )
    mode.add_argument(
        "--official-round3", action="store_true", help="request the official Round 3 verdict"
    )
    mode.add_argument(
        "--augmented-v2", action="store_true", help="select an augmented epoch under Amendment 6"
    )
    mode.add_argument(
        "--augmented-v2-run2", action="store_true", help="score the final epoch under Amendment 7"
    )
    mode.add_argument("--augmented-v3", action="store_true", help="select v3 under Amendment 8")
    parser.add_argument("--v2-run2-checkpoint", type=Path, help="frozen v2 run 2 final checkpoint")
    parser.add_argument("--run-dir", type=Path, help="augmented training run directory")
    parser.add_argument("--data-md5", help="augmented training DVC pointer MD5")
    parser.add_argument("--round3-report", type=Path, help="frozen Round 3 JSON report")
    parser.add_argument("--round3-run-dir", type=Path, help="full Round 3 v1-fixed run directory")
    parser.add_argument("--run1-report", type=Path, help="frozen first augmented run JSON report")
    parser.add_argument("--round2-run-dir", type=Path, help="Round 2 v1-fixed screen directory")
    parser.add_argument(
        "--training-record",
        action="append",
        default=[],
        metavar="NAME=TRAINING.JSON",
        help="pair an official checkpoint with its training record (repeatable)",
    )
    parser.add_argument(
        "--t2-val", type=Path, default=DEFAULT_DATASET, help="T2-val JSONL (default: %(default)s)"
    )
    parser.add_argument(
        "--public-val",
        type=Path,
        default=PUBLIC_DATASET,
        help="public teacher validation JSONL (default: %(default)s)",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        required=True,
        help=f"output directory for {MARKDOWN_REPORT} and {JSON_REPORT}",
    )
    args = parser.parse_args(argv)
    round3_inputs = (args.round3_report, args.round3_run_dir)
    run2_inputs = (args.run1_report, args.round2_run_dir)
    if args.augmented_v2 or args.augmented_v2_run2 or args.augmented_v3:
        from pii_anonymizer.augmented_v2 import PROTOCOL, RUN2_PROTOCOL, V3_PROTOCOL, run_selection

        if not args.run_dir or not args.data_md5:
            parser.error("Augmented selection requires --run-dir and --data-md5")
        if args.augmented_v3:
            if not args.v2_run2_checkpoint or any((*round3_inputs, *run2_inputs)):
                parser.error("--augmented-v3 requires --v2-run2-checkpoint as its comparison")
            protocol, comparisons = V3_PROTOCOL, ()
        elif args.v2_run2_checkpoint:
            parser.error("--v2-run2-checkpoint requires --augmented-v3")
        elif args.augmented_v2_run2:
            if not all(run2_inputs) or any(round3_inputs):
                parser.error("--augmented-v2-run2 requires --run1-report and --round2-run-dir")
            protocol, comparisons = RUN2_PROTOCOL, run2_inputs
        else:
            if not all(round3_inputs) or any(run2_inputs):
                parser.error("--augmented-v2 requires --round3-report and --round3-run-dir")
            protocol, comparisons = PROTOCOL, round3_inputs
        if args.candidate or args.report_only or args.training_record:
            parser.error(
                "Augmented selection takes checkpoints and records from the run directories"
            )
        try:
            status = run_selection(
                args.out_dir,
                args.run_dir,
                args.data_md5,
                *comparisons,
                t2_path=args.t2_val,
                public_path=args.public_val,
                protocol=protocol,
                incumbent_checkpoint=args.v2_run2_checkpoint,
            )
        except (OSError, ValueError) as error:
            parser.error(str(error))
        if status == "withheld":
            raise SystemExit(1)
        return
    if any((args.run_dir, args.data_md5, *round3_inputs, *run2_inputs, args.v2_run2_checkpoint)):
        parser.error("Augmented selection inputs require an augmented selection mode")

    full_run = args.official_round3
    use_policy31 = args.official_round2 or full_run
    official = args.official or use_policy31
    screen_prompt = "policy31" if use_policy31 else "targets"
    references = [
        Candidate(PUBLISHED, "gliner2", "card"),
        Candidate(TEACHER, "teacher-v1", "targets"),
    ]
    prompt_pairs = []
    if use_policy31:
        references.append(Candidate(TEACHER_31, "teacher-v1", "policy31"))
    if args.official_round2:
        references.extend(
            [
                Candidate(PUBLISHED_TARGETS, "gliner2", "targets"),
                Candidate(PUBLISHED_31, "gliner2", "policy31"),
            ]
        )
        prompt_pairs.extend(
            [
                (TEACHER, TEACHER_31),
                (PUBLISHED_TARGETS, PUBLISHED_31),
                (PUBLISHED, PUBLISHED_31),
            ]
        )
    try:
        screens = [parse_candidate(value, eligible=True) for value in args.candidate]
        if use_policy31:
            screens = [
                replace(candidate, prompt="policy31") if candidate.prompt is None else candidate
                for candidate in screens
            ]
        candidates = [
            *references,
            *screens,
            *(parse_candidate(value, eligible=False) for value in args.report_only),
        ]
        names = {candidate.name for candidate in candidates}
        if len(names) != len(candidates):
            raise ValueError("candidate names must be unique, including the two reference names")
        records = {}
        for record in args.training_record:
            name, separator, path = record.partition("=")
            if not separator or not name or not path or name in records:
                raise ValueError(
                    f"expected one --training-record NAME=TRAINING.JSON per screen: {record}"
                )
            records[name] = Path(path)
        for candidate in candidates:
            if candidate.threshold not in (None, GLINER2_THRESHOLD):
                if use_policy31 and candidate.eligible:
                    raise ValueError(f"{candidate.name} must start at 0.50 with policy31")
                if candidate.name in {V1_FIXED, V1_LEGACY}:
                    raise ValueError(f"{candidate.name} is a control and must start at 0.50")
        sets = ValidationSets(args.t2_val, args.public_val, official=official)
        issues, verified = check_official_inputs(
            candidates, records, official=official, screen_prompt=screen_prompt, full_run=full_run
        )
        if full_run:
            candidates = [spec for spec in candidates if not spec.eligible or spec.name in verified]
        if args.official_round2:
            for candidate in screens:
                if candidate.name not in verified:
                    continue
                original_name = f"{candidate.name}-targets"
                if original_name in names:
                    raise ValueError(f"Round 2 reserves the comparison name {original_name}")
                candidates.append(Candidate(original_name, candidate.source, "targets"))
                prompt_pairs.append((original_name, candidate.name))
        set_thread_variables()
        scoring_inputs = (
            [replace(spec, eligible=False) for spec in candidates] if issues else candidates
        )
        results, initial, sweep = score_candidates(
            sets, scoring_inputs, screen_prompt=screen_prompt
        )
        published, teacher = results[PUBLISHED], results[TEACHER]
        fixed, legacy = results.get(V1_FIXED), results.get(V1_LEGACY)
        floors: Floors | None = ROUND3_FLOORS if full_run else FROZEN_FLOORS
        reference_errors = []
        if official and (disagreement := reference_disagreement(teacher, FROZEN_FLOORS)):
            reference_errors.append(disagreement)
        if use_policy31:
            published_precision = published.model.t2.weighted.precision
            if published_precision != FROZEN_PUBLISHED_42_PRECISION:
                reference_errors.append(
                    f"Published-42 precision measured {published_precision}, "
                    f"frozen {FROZEN_PUBLISHED_42_PRECISION}."
                )
        if full_run and (disagreement := teacher31_disagreement(results[TEACHER_31])):
            reference_errors.append(disagreement)
        round2 = None
        if args.official_round2:
            round2 = RoundTwoDetails(
                round2_floor_terms(results[TEACHER_31]),
                [
                    compare_prompts(sets.slices, results[old], results[new])
                    for old, new in prompt_pairs
                ],
            )
            floors = round2.floors
            if floors is None:
                reference_errors.append("Teacher v1 with policy31 has an undefined floor term.")
        issues.extend(reference_errors)
        expected = FULL_RUN_ORDER.keys() if full_run else SCREEN_NAMES
        if not issues and {row.name for row in initial} != expected:
            label_rule = "the 31 policy31 prompts" if use_policy31 else "the 35 target labels"
            cohort = "six full-run checkpoints" if full_run else "four screens"
            issues.append(f"All {cohort} must be scored at 0.50 with {label_rule}.")
        if not issues and floors is not None:
            verdict = choose(initial, sweep, floors, fixed, full_run=full_run)
            if verdict.needs_fixed:
                issues.append("The v1-fixed CSV and plain-text recall comparison is unavailable.")
        if issues:
            verdict = Verdict(False, [], [], [], {}, False, False, tuple(issues))
        else:
            verdict = replace(verdict, official=True)
        primary_rows = [results[spec.name] for spec in candidates]
        examined = sweep if use_policy31 else verdict.rows
        rows = list({result_id(row): row for row in [*primary_rows, *initial, *examined]}.values())
        round3 = None
        if full_run:
            round3 = RoundThreeDetails(
                results[TEACHER_31], compare_epochs(sets.slices, rows, verified)
            )
        write_report(
            args.out_dir,
            sets,
            rows,
            published,
            teacher,
            verdict,
            floors,
            sweep_available=verdict.official,
            verified_fixed=fixed if V1_FIXED in verified else None,
            verified_legacy=legacy if V1_LEGACY in verified else None,
            round2=round2,
            round3=round3,
        )
    except (OSError, ValueError) as error:
        parser.error(str(error))
    for line in verdict_lines(verdict, floors, sweep_available=verdict.official, full_run=full_run):
        print(line)
    print(f"Markdown report · {args.out_dir / MARKDOWN_REPORT}")
    print(f"JSON report · {args.out_dir / JSON_REPORT}")
    if reference_errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
