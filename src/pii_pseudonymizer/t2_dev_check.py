"""Run the single promotion check for the locked Round 2 v1-fixed screen."""

import argparse
import json
import re
from collections.abc import Sequence
from datetime import UTC, datetime
from fractions import Fraction
from hashlib import file_digest
from pathlib import Path

import yaml

from pii_pseudonymizer.baselines import load_gliner2_checkpoint, load_regex
from pii_pseudonymizer.benchmark import set_thread_variables
from pii_pseudonymizer.candidate_report import (
    FORMATS,
    V1_FIXED,
    Candidate,
    Counts,
    format_precision,
    format_recall,
    is_holdout_path,
    load_slices,
    markdown_table,
    metric_payload,
    percent,
    verify_screen_checkpoint,
)
from pii_pseudonymizer.evaluate import detect_example
from pii_pseudonymizer.metrics import score
from pii_pseudonymizer.results import sha256_file
from pii_pseudonymizer.spans import load_dataset
from pii_pseudonymizer.teacher_labels import POLICY31

SCREEN_SHA256 = "6a6a0a9d20570ae04520c89959c5241b157859ae7ce0235b4d08672e8db476f7"
MARKER_DIR = Path.home() / ".cache" / "pii-anonymizer" / "t2-dev-check"
THRESHOLD = 0.40
PARAMS = Path("params.yaml")
T2_DEV = Path("data/test/t2-dev.jsonl")
AUX_DATASETS = {
    Path("data/test/t1-openpii-1m.jsonl"): (
        "435e3d8321c53f8a5dc1c506eb9c096bfbd3227df3ff7a873f5012c4dbc6ffca"
    ),
    Path("data/test/t1-swiss.jsonl"): (
        "1b644b1f5518fd79d852710751e06e7cd9bc6bafd49e32811d9b2767d991cb9e"
    ),
}
JSON_REPORT = "t2-dev-check.json"
MARKDOWN_REPORT = "t2-dev-check.md"
PRECISION_FLOOR = "12064/13072"
PUBLISHED_PROTECTED = 959
GATES = (
    ("T2-dev strict recall", "t2-dev", "recall", "980/1080"),
    ("T2-dev character precision", "t2-dev", "precision", PRECISION_FLOOR),
    ("T1 OpenPII-1M strict recall", "t1-openpii-1m", "recall", "95/100"),
    ("Swiss-set strict recall", "t1-swiss", "recall", "94/100"),
)
HISTORICAL_HEADERS = (
    "Detector at 0.50",
    "T2-dev strict recall",
    "T2-dev character precision",
    "T1 OpenPII-1M strict recall",
    "Swiss-set strict recall",
)
HISTORICAL = (
    ("Teacher v1, 35 prompts", "865/1080", "11304/11964", "7211/7275", "5403/5614"),
    ("Published GLiNER2-PII, 42 prompts", "959/1080", "12064/13072", "5867/7275", "4393/5614"),
    ("Published GLiNER2-PII, 35 prompts", "980/1080", "12293/14063", "—", "—"),
)


def refuse_holdout_inputs(paths: Sequence[Path]) -> None:
    """Allow the named T2-dev file and pointer, and guard the other holdout paths."""
    allowed = {T2_DEV, T2_DEV.with_suffix(".jsonl.dvc")}
    protected = [
        path
        for path in T2_DEV.parent.glob("*")
        if path not in allowed and is_holdout_path(Path(path.name)) and path.is_file()
    ]
    for path in paths:
        absolute, resolved = path.absolute(), path.resolve()
        checked = absolute.parent if path in allowed else absolute
        if is_holdout_path(checked) or (resolved != absolute and is_holdout_path(resolved)):
            raise ValueError(f"Holdout paths are unavailable for this check: {path}")
        if path.is_file() and any(path.samefile(other) for other in protected):
            raise ValueError(f"An input aliases a protected holdout file: {path}")


def verify_datasets() -> tuple[dict[Path, str], str]:
    pointer = T2_DEV.with_suffix(".jsonl.dvc")
    refuse_holdout_inputs([PARAMS, pointer, T2_DEV, *AUX_DATASETS])
    try:
        expected_sha = yaml.safe_load(PARAMS.read_text(encoding="utf-8"))["quality_gate"][
            "t2_dev_sha256"
        ]
        if not re.fullmatch(r"[0-9a-f]{64}", expected_sha):
            raise ValueError
    except (KeyError, TypeError, ValueError, yaml.YAMLError) as error:
        raise ValueError("params.yaml must record the frozen quality_gate.t2_dev_sha256") from error
    try:
        (entry,) = yaml.safe_load(pointer.read_text(encoding="utf-8"))["outs"]
        md5 = entry["md5"]
        if entry["path"] != T2_DEV.name or entry["hash"] != "md5":
            raise ValueError
        if not re.fullmatch(r"[0-9a-f]{32}", md5):
            raise ValueError
    except (KeyError, TypeError, ValueError, yaml.YAMLError) as error:
        raise ValueError(f"Invalid frozen DVC pointer: {pointer}") from error

    datasets = {T2_DEV: expected_sha, **AUX_DATASETS}
    for path, expected in datasets.items():
        if sha256_file(path) != expected:
            raise ValueError(f"SHA-256 of {path} differs from the frozen dataset")
    with T2_DEV.open("rb") as handle:
        if file_digest(handle, "md5").hexdigest() != md5:
            raise ValueError(f"MD5 of {T2_DEV} differs from {pointer}")
    return datasets, md5


def score_locked_candidate(datasets: dict[Path, str], checkpoint: Path):
    set_thread_variables()
    detector = load_gliner2_checkpoint(checkpoint)
    regex = load_regex()
    totals = {"model": {}, "regex+model": {}}
    slices = {mode: {source: Counts() for source in FORMATS} for mode in totals}
    for path in datasets:
        examples = load_dataset(path)
        row_slices = load_slices(path, examples) if path == T2_DEV else None
        print(f"Scoring {path.stem} with 31 prompts at 0.40", flush=True)
        model = [detector.detect_at(row.text, POLICY31, THRESHOLD) for row in examples]
        combined = [
            detect_example(regex, row.text, row.lang) + spans
            for row, spans in zip(examples, model, strict=True)
        ]
        for mode, predictions in (("model", model), ("regex+model", combined)):
            totals[mode][path.stem] = Counts.from_score(score(examples, predictions))
            if row_slices is not None:
                for row, row_slice, spans in zip(examples, row_slices, predictions, strict=True):
                    slices[mode][row_slice.format].add(Counts.from_score(score([row], [spans])))
    return detector.runtime, totals, slices


def promotion_checks(model: dict[str, Counts]) -> tuple[list[dict], bool]:
    gates = []
    for name, dataset, measure, floor in GATES:
        value = getattr(model[dataset], measure)
        gates.append(
            {
                "name": name,
                "dataset": dataset,
                "metric": measure,
                "value": value,
                "floor": floor,
                "passed": value is not None and value >= Fraction(floor),
            }
        )
    t2 = model["t2-dev"]
    beats_published = (
        t2.protected > PUBLISHED_PROTECTED
        and t2.precision is not None
        and t2.precision >= Fraction(PRECISION_FLOOR)
    )
    return gates, beats_published


def score_and_write_reports(
    staging: Path, datasets: dict[Path, str], md5: str, checkpoint: Path, screen: Path
) -> tuple[str, list[str]]:
    runtime, totals, slices = score_locked_candidate(datasets, checkpoint)
    model = totals["model"]
    gates, beats_published = promotion_checks(model)
    failed_gates = [gate["name"] for gate in gates if not gate["passed"]]
    verdict = "NO PROMOTION" if failed_gates else "PROMOTE"
    payload = {
        "verdict": verdict,
        "candidate": {
            "name": V1_FIXED,
            "checkpoint": str(checkpoint),
            "training_record": str(screen / "training.json"),
            "archive_sha256": SCREEN_SHA256,
            "prompts": POLICY31,
            "threshold": THRESHOLD,
            "runtime": runtime,
        },
        "datasets": {str(path): digest for path, digest in datasets.items()},
        "t2_dev_dvc_md5": md5,
        "gates": gates,
        "published_comparison": {
            "protected_must_exceed": PUBLISHED_PROTECTED,
            "precision_floor": PRECISION_FLOOR,
            "passed": beats_published,
        },
        "scores": {
            mode: {key: metric_payload(counts) for key, counts in metrics.items()}
            for mode, metrics in totals.items()
        },
        "t2_dev_by_format": {
            mode: {key: metric_payload(counts) for key, counts in metrics.items()}
            for mode, metrics in slices.items()
        },
        "historical_references": [
            dict(zip(HISTORICAL_HEADERS, row, strict=True)) for row in HISTORICAL
        ],
    }
    (staging / JSON_REPORT).write_text(
        json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8"
    )

    gate_rows = []
    for gate in gates:
        counts = model[gate["dataset"]]
        measured = format_recall(counts) if gate["metric"] == "recall" else format_precision(counts)
        minimum = f"{percent(Fraction(gate['floor']))} [{gate['floor']}]"
        gate_rows.append((gate["name"], measured, minimum, "Pass" if gate["passed"] else "Fail"))
    headers = ("Dataset", "Mask", "Strict recall", "Character precision")
    t2 = model[T2_DEV.stem]
    markdown = [
        "# T2-dev promotion check",
        f"**{verdict}**",
        f"`{V1_FIXED}` used 31 `POLICY31` prompts with a detection threshold of 0.40. "
        f"Archive SHA-256 `{SCREEN_SHA256}`.",
        "## Promotion gates",
        markdown_table(("Model-only gate", "Measured", "Minimum", "Result"), gate_rows),
        "## Published GLiNER2-PII comparison (informational)",
        f"The candidate {'meets' if beats_published else 'falls short of'} "
        "the 42-prompt comparison.",
        markdown_table(
            ("T2-dev model-only measure", "Measured", "Requirement"),
            [
                ("Protected entities", str(t2.protected), f"More than {PUBLISHED_PROTECTED}"),
                ("Character precision", format_precision(t2), f"At least {PRECISION_FLOOR}"),
            ],
        ),
        "## Dataset scores",
        markdown_table(
            headers,
            [
                (key, mode, format_recall(counts), format_precision(counts))
                for mode, metrics in totals.items()
                for key, counts in metrics.items()
            ],
        ),
        "## T2-dev scores by format",
        markdown_table(
            ("Format", *headers[1:]),
            [
                (FORMATS[key], mode, format_recall(counts), format_precision(counts))
                for mode, metrics in slices.items()
                for key, counts in metrics.items()
            ],
        ),
        "## Historical model-only reference scores",
        markdown_table(HISTORICAL_HEADERS, HISTORICAL),
    ]
    (staging / MARKDOWN_REPORT).write_text("\n\n".join(markdown) + "\n", encoding="utf-8")
    return verdict, failed_gates


def start_t2_dev_run(out: Path) -> None:
    """Claim the one and only T2-dev scoring for the locked checkpoint.

    The marker is permanent: nothing here ever deletes it, so a failed or
    interrupted run cannot make the operator score T2-dev a second time.
    """
    MARKER_DIR.mkdir(parents=True, exist_ok=True)
    marker = MARKER_DIR / f"{SCREEN_SHA256}.started"
    claim = {"out_dir": str(out.resolve()), "started_utc": datetime.now(UTC).isoformat()}
    try:
        with open(marker, "x", encoding="utf-8") as handle:
            json.dump(claim, handle)
    except FileExistsError as error:
        try:
            first = json.loads(marker.read_text(encoding="utf-8"))["out_dir"]
        except (OSError, KeyError, ValueError):
            first = "an unknown output directory"
        raise ValueError(
            f"T2-dev was already scored for this checkpoint. The earlier run wrote to "
            f"{first}; see {marker}."
        ) from error


def run_check(out: Path, screen: Path) -> tuple[str, list[str]]:
    if any(
        part.casefold().replace("_", "-").startswith(("t2-final", "t2final"))
        for path in (out.absolute(), out.resolve())
        for part in path.parts
    ):
        raise ValueError(f"The output directory cannot be under a T2-final path: {out}")
    out.mkdir(parents=True, exist_ok=True)
    staging = out / ".t2-dev-check-in-progress"
    reports = (MARKDOWN_REPORT, JSON_REPORT)
    try:
        staging.mkdir()
    except FileExistsError as error:
        raise ValueError(
            f"A T2-dev check is already in progress or was interrupted in {out}"
        ) from error
    try:
        for name in reports:
            destination = out / name
            if destination.exists() or destination.is_symlink():
                raise ValueError(f"A T2-dev report already exists. Open {destination}.")
        print("Verifying the frozen datasets and v1-fixed checkpoint", flush=True)
        datasets, md5 = verify_datasets()
        checkpoint, record = screen / "final", screen / "training.json"
        refuse_holdout_inputs([checkpoint, record, screen / "model.tar.gz"])
        refuse_holdout_inputs(list(checkpoint.rglob("*")))
        candidate = Candidate(V1_FIXED, checkpoint, "policy31", THRESHOLD)
        if verify_screen_checkpoint(candidate, record, screen_prompt="policy31") != SCREEN_SHA256:
            raise ValueError("Screen archive SHA-256 differs from the locked v1-fixed checkpoint")
        start_t2_dev_run(out)
        result = score_and_write_reports(staging, datasets, md5, checkpoint, screen)
        for name in reports:
            (staging / name).replace(out / name)
        return result
    finally:
        for name in reports:
            (staging / name).unlink(missing_ok=True)
        staging.rmdir()


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="python -m pii_pseudonymizer.t2_dev_check",
        description="Decide whether the locked v1-fixed screen qualifies for promotion. "
        "Uses 31 prompts and a detection threshold of 0.40 on all three datasets.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "The frozen worktree requires these files in data/test\n"
            "  t2-dev.jsonl, t1-openpii-1m.jsonl, t1-swiss.jsonl\n"
            "The v1-fixed artifacts are read from --screen-dir.\n\n"
            "Run once from the frozen worktree root\n"
            "  python -m pii_pseudonymizer.t2_dev_check \\\n"
            "      --out-dir reports/t2-dev-promotion --screen-dir path/to/screen/v1-fixed\n"
            "A completed check exits with status 0 and prints PROMOTE or NO PROMOTION."
        ),
        allow_abbrev=False,
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        required=True,
        help="create this directory if needed. A saved report blocks reruns here",
    )
    parser.add_argument(
        "--screen-dir",
        type=Path,
        required=True,
        help="folder holding the locked screen's final/, training.json and model.tar.gz",
    )
    args = parser.parse_args(argv)
    try:
        verdict, failed_gates = run_check(args.out_dir, args.screen_dir)
    except (OSError, ValueError) as error:
        parser.exit(2, f"Error · {error}\n")
    print(verdict)
    if failed_gates:
        print(f"Failed gates · {', '.join(failed_gates)}")
    print(f"Report · {args.out_dir / MARKDOWN_REPORT}")


if __name__ == "__main__":
    main()
