"""Score detector candidates on T2-val and the public teacher validation sample."""

import argparse
import json
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, replace
from fractions import Fraction
from pathlib import Path
from struct import pack, unpack
from unittest.mock import patch

from pii_anonymizer.baselines import (
    GLINER2_LABELS,
    GLINER2_THRESHOLD,
    Gliner2Detector,
    load_gliner2_checkpoint,
    load_regex,
)
from pii_anonymizer.benchmark import set_thread_variables
from pii_anonymizer.evaluate import DETECTORS, detect_example
from pii_anonymizer.metrics import Scores, coverage, is_protected, score
from pii_anonymizer.results import sha256_file
from pii_anonymizer.spans import Example, Span, load_dataset
from pii_anonymizer.t2_val import DEFAULT_DATASET
from pii_anonymizer.teacher_labels import TARGETS

PUBLIC_DATASET = Path("data/test/teacher-public-val.jsonl")
SWEEP = (0.40, 0.45, 0.50, 0.55, 0.60)
PROMPTS = {"card": GLINER2_LABELS, "targets": TARGETS}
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
V1_FIXED = "v1-fixed"
V1_LEGACY = "v1-legacy"
REGRESSION = Fraction(3, 100)
JSON_REPORT = "candidate-report.json"
MARKDOWN_REPORT = "candidate-report.md"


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

    @property
    def selection_recall(self) -> Fraction | None:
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
        for label, (gold, protected) in scores.per_type.items():
            group = result.by_label_group["Swiss" if label in SWISS_LABELS else "Other"]
            group.protected += protected * weight
            group.gold += gold * weight
        if reference:
            result.lost += len(reference - protected_indices(row, predicted)) * weight
    return result


@dataclass(frozen=True)
class ModeScores:
    t2: T2Scores
    public: Counts


@dataclass(frozen=True)
class Result:
    name: str
    labels: tuple[str, ...]
    threshold: float | None
    runtime: str
    model: ModeScores
    combined: ModeScores


class ValidationSets:
    def __init__(self, t2_path: Path, public_path: Path):
        self.t2 = load_dataset(t2_path)
        self.slices = load_slices(t2_path, self.t2)
        self.public = load_dataset(public_path)
        regex = load_regex()
        self.t2_regex = [detect_example(regex, row.text, row.lang) for row in self.t2]
        self.public_regex = [detect_example(regex, row.text, row.lang) for row in self.public]
        self.datasets = {
            "t2_val": {"path": str(t2_path), "sha256": sha256_file(t2_path), "rows": len(self.t2)},
            "public_val": {
                "path": str(public_path),
                "sha256": sha256_file(public_path),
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
            return ModeScores(
                score_t2(self.t2, self.slices, t2_spans, self.published),
                Counts.from_score(score(self.public, public_spans)),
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

    @classmethod
    def from_references(cls, published: Result, teacher: Result) -> "Floors":
        precision = published.model.t2.weighted.precision
        public_recall = teacher.model.public.recall
        if precision is None or public_recall is None:
            raise ValueError("cannot establish floors from undefined reference metrics")
        return cls(precision, Fraction(95, 100) * public_recall)

    def misses(self, row: Result) -> list[str]:
        precision = row.model.t2.weighted.precision
        public_recall = row.model.public.recall
        missing = []
        if precision is None or precision < self.precision:
            missing.append("T2-val precision")
        if public_recall is None or public_recall < self.public_recall:
            missing.append("public recall")
        if row.model.t2.selection_recall is None:
            missing.append("undefined selection recall")
        return missing

    def passes(self, row: Result) -> bool:
        return not self.misses(row)


def pick(rows: Sequence[Result], floors: Floors) -> list[Result]:
    """Return the leading candidates, keeping exact ties for the user to resolve."""
    passing = [row for row in rows if floors.passes(row)]
    if not passing:
        return []
    best_recall = max(row.model.t2.selection_recall for row in passing)
    # Convert the selection recall gap to equivalent entities on the weighted set.
    tied = [
        row
        for row in passing
        if (best_recall - row.model.t2.selection_recall) * row.model.t2.weighted.gold <= 2
    ]

    def tie_break(row: Result) -> tuple:
        return row.model.t2.weighted.precision, -row.model.t2.lost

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


def choose(
    initial: Sequence[Result],
    sweep: Sequence[Result],
    floors: Floors,
    fixed: Result | None = None,
) -> Verdict:
    leaders = pick(initial, floors)
    swept = not leaders and bool(sweep)
    rows = list(sweep if swept else initial)
    if swept:
        leaders = pick(rows, floors)

    flags = {}
    if fixed is not None:
        for row in rows:
            drops = {}
            for source in ("csv", "txt"):
                reference = fixed.model.t2.by_format[source].recall
                candidate = row.model.t2.by_format[source].recall
                if reference is not None and candidate is not None:
                    drop = reference - candidate
                    if drop > REGRESSION:
                        drops[source] = drop
            if drops:
                flags[result_id(row)] = drops
    return Verdict(swept, list(initial), rows, leaders, flags, fixed is not None)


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
        raise ValueError(f"unknown label choice {prompt!r}. Use default, card or targets.")
    threshold = float(fields[2]) if len(fields) == 3 else None
    if threshold is not None and not 0.0 <= threshold <= 1.0:
        raise ValueError(f"threshold must be between 0 and 1: {threshold}")
    path_or_detector = source if source in DETECTORS else Path(source).resolve()
    return Candidate(alias, path_or_detector, prompt, threshold, eligible)


def score_candidates(
    sets: ValidationSets, candidates: Sequence[Candidate]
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
            eligible = [
                spec
                for spec in names
                if spec.eligible and len(labels) == len(TARGETS) and set(labels) == set(TARGETS)
            ]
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
                    initial.append(row)
                    sweep.extend(
                        replace(measured[threshold], name=spec.name) for threshold in SWEEP
                    )
        del detector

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
            "selection_recall": t2.selection_recall,
            "by_kind": {kind: metric_payload(counts) for kind, counts in t2.by_kind.items()},
            "by_format": {
                source: metric_payload(counts) for source, counts in t2.by_format.items()
            },
            "by_label_group": {
                label: metric_payload(counts) for label, counts in t2.by_label_group.items()
            },
            "lost_vs_published": t2.lost,
        },
        "public_val": metric_payload(mode.public),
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


def verdict_lines(verdict: Verdict, floors: Floors, *, sweep_available: bool) -> list[str]:
    lines = []
    for name, drops in verdict.slice_flags.items():
        details = ", ".join(
            f"{FORMATS[source]} down {float(drop * 100):.2f} points"
            for source, drop in drops.items()
        )
        lines.append(f"{name} exceeds the regression limit against v1-fixed ({details}).")
    if verdict.swept:
        for row in verdict.initial:
            precision = percent(row.model.t2.weighted.precision)
            recall = percent(row.model.public.recall)
            lines.append(
                f"{result_id(row)} missed {', '.join(floors.misses(row))}. "
                f"T2-val precision {precision} (floor {percent(floors.precision)}). "
                f"Public recall {recall} (floor {percent(floors.public_recall)})."
            )
        lines.append("Compared cached predictions at 0.40, 0.45, 0.50, 0.55 and 0.60.")
    if verdict.leaders:
        names = ", ".join(result_id(row) for row in verdict.leaders)
        label = "Leading candidate" if len(verdict.leaders) == 1 else "Candidates still tied"
        lines.append(f"{label} · {names}.")
    elif verdict.rows:
        if sweep_available:
            lines.extend(
                [
                    "No candidate clears both floors. Hold the full run.",
                    "For the WiSE-FT fallback, set TEACHER_V1_DIR and TEACHER_V1_EPOCH_1_DIR to "
                    "the unpacked checkpoints. Run HF_HUB_OFFLINE=1 uv run --offline python "
                    "scripts/diagnostics/teacher_v2_references.py "
                    "--out-dir /tmp/teacher-v2-references",
                ]
            )
        else:
            lines.append("No candidate clears both floors at the evaluated operating points.")
    else:
        lines.append("No eligible candidate was submitted for selection.")
    if verdict.leaders and sweep_available and not verdict.checked_slices:
        lines.append(
            "Before choosing a screen, rerun the command with "
            "--report-only v1-fixed=/path/to/fixed-epoch to check CSV and plain-text recall "
            "against the fixed-supervision control."
        )
    return lines


def control_deltas(fixed: Result | None, legacy: Result | None) -> dict[str, Fraction | None]:
    if fixed is None or legacy is None:
        return {}

    def values(row):
        return {
            "Selection recall": row.model.t2.selection_recall,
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


def render_markdown(
    rows: Sequence[Result],
    floors: Floors,
    published: Result,
    teacher: Result,
    verdict: Verdict,
    *,
    sweep_available: bool,
    deltas: dict[str, Fraction | None] | None = None,
) -> str:
    overview, formats, groups = [], [], []
    for row in rows:
        for mode, scores in (("Model", row.model), ("Regex + model", row.combined)):
            name = result_id(row)
            t2, public = scores.t2, scores.public
            floor_status = (", ".join(floors.misses(row)) or "Pass") if mode == "Model" else "—"
            overview.append(
                [
                    name,
                    str(len(row.labels)) if row.labels else "—",
                    mode,
                    percent(t2.selection_recall),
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

    teacher_recall = teacher.model.public
    sections = [
        "# Candidate validation report",
        "\n".join(
            f"- {line}" for line in verdict_lines(verdict, floors, sweep_available=sweep_available)
        ),
        "Published GLiNER2-PII with 42 labels sets the model-only weighted T2-val "
        "precision floor at "
        f"{format_precision(published.model.t2.weighted)}. The public recall floor is "
        f"{percent(floors.public_recall)} (95% × Teacher v1's {format_recall(teacher_recall)}).",
        "Selection ranks floor-clearing candidates by the mean of realistic and planted recall. "
        "Bracketed values are counts. Realistic rows count once and planted variants count one "
        "third each. Losses are weighted counts of gold entities the published model protects "
        "and the candidate misses. The floor column lists missed floors for model-only scores.",
        markdown_table(
            (
                "Candidate",
                "Labels",
                "Mode",
                "Selection recall",
                "Realistic recall",
                "Planted recall",
                "Weighted recall",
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
    ]
    if deltas:
        sections.extend(
            [
                "## Effect of the supervision fix\n\nThe differences are v1-fixed minus v1-legacy.",
                markdown_table(
                    ("Model-only metric", "Change (percentage points)"),
                    [
                        (label, "undefined" if delta is None else f"{float(delta * 100):+.2f}")
                        for label, delta in deltas.items()
                    ],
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
    floors: Floors,
    *,
    sweep_available: bool,
    fixed: Result | None = None,
    legacy: Result | None = None,
) -> None:
    deltas = control_deltas(fixed, legacy)
    out.mkdir(parents=True, exist_ok=True)
    payload = {
        "datasets": sets.datasets,
        "floors": asdict(floors),
        "results": [result_payload(row) for row in rows],
        "verdict": {
            "swept": verdict.swept,
            "considered": [result_id(row) for row in verdict.rows],
            "leaders": [result_id(row) for row in verdict.leaders],
            "checked_slices": verdict.checked_slices,
            "slice_flags": verdict.slice_flags,
        },
        "v1_fixed_minus_legacy": deltas,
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
            "42 labels or targets to explicitly select the 35 training labels. Only candidates\n"
            "using those 35 labels enter screen selection.\n"
            "The starting threshold defaults to 0.50. If all candidates miss the floors,\n"
            "the report compares thresholds from 0.40 to 0.60 in steps of 0.05.\n"
            "The two references are published GLiNER2-PII and unpacked Teacher v1. Set\n"
            "TEACHER_V1_DIR to the unpacked Teacher v1 reference directory, or reuse your\n"
            "existing environment setting. With no candidate options, the command scores\n"
            "those two references. Both default datasets contain multiple languages.\n\n"
            "Example:\n"
            "  HF_HUB_OFFLINE=1 TEACHER_V1_DIR=/path/to/teacher-v1 \\\n"
            "    uv run --offline python -m pii_anonymizer.candidate_report \\\n"
            "    --candidate screen=/path/to/screen-epoch,targets --out-dir /tmp/teacher-screen"
        ),
    )
    for option, help_text in (
        ("--candidate", "score an end-of-epoch checkpoint for selection"),
        ("--report-only", "score a checkpoint or an additional reference for comparison only"),
    ):
        parser.add_argument(
            option,
            action="append",
            default=[],
            metavar="[NAME=]SOURCE[,LABELS[,THRESHOLD]]",
            help=f"{help_text} (repeatable)",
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

    references = [
        Candidate(PUBLISHED, "gliner2", "card"),
        Candidate(TEACHER, "teacher-v1", "targets"),
    ]
    try:
        candidates = [
            *references,
            *(parse_candidate(value, eligible=True) for value in args.candidate),
            *(parse_candidate(value, eligible=False) for value in args.report_only),
        ]
        names = {candidate.name for candidate in candidates}
        if len(names) != len(candidates):
            raise ValueError("candidate names must be unique, including the two reference names")
        for candidate in candidates:
            if candidate.name in {V1_FIXED, V1_LEGACY} and candidate.threshold not in (
                None,
                GLINER2_THRESHOLD,
            ):
                raise ValueError(f"{candidate.name} is a control and must start at 0.50")
        sets = ValidationSets(args.t2_val, args.public_val)
        set_thread_variables()
        results, initial, sweep = score_candidates(sets, candidates)
        published, teacher = results[PUBLISHED], results[TEACHER]
        fixed, legacy = results.get(V1_FIXED), results.get(V1_LEGACY)
        floors = Floors.from_references(published, teacher)
        verdict = choose(initial, sweep, floors, fixed)
        rows = [results[spec.name] for spec in candidates]
        if verdict.swept:
            ids = {result_id(row) for row in rows}
            rows.extend(row for row in verdict.rows if result_id(row) not in ids)
        write_report(
            args.out_dir,
            sets,
            rows,
            published,
            teacher,
            verdict,
            floors,
            sweep_available=bool(sweep),
            fixed=fixed,
            legacy=legacy,
        )
    except (OSError, ValueError) as error:
        parser.error(str(error))
    for line in verdict_lines(verdict, floors, sweep_available=bool(sweep)):
        print(line)
    print(f"Markdown report · {args.out_dir / MARKDOWN_REPORT}")
    print(f"JSON report · {args.out_dir / JSON_REPORT}")


if __name__ == "__main__":
    main()
