"""The O3 compression points of one GLiNER2 checkpoint (NoeBerdoz/poyamask#73).

Three points per checkpoint: the checkpoint as is (fp32), the same with the frozen vocabulary
of NoeBerdoz/poyamask#71 (pruned), and the pruned checkpoint converted to
int8 by NoeBerdoz/poyamask#72 (pruned-int8).

Usage:
    uv run --group gliner2-tests python -m pii_pseudonymizer.o3_curve build <checkpoint> <points>
    uv run --group gliner2-tests python -m pii_pseudonymizer.o3_curve build --quantized \
        <int8 folder> <points>
    uv run --group gliner2-tests python -m pii_pseudonymizer.o3_curve score <points> <set.jsonl>...
    uv run --group figures python -m pii_pseudonymizer.o3_curve plot <name>... --cpu <cpu>
    uv run python -m pii_pseudonymizer.o3_curve table <name>... --cpu <cpu>

`<checkpoint>` is a local GLiNER2 folder, or `published` for GLiNER2-PII at the pinned commit.
`build` writes `<points>/pruned`, `<points>/pruned-int8` and `<points>/points.json`, which
records the three folders, their exact sizes and digests, and the labels the model receives.
`build --quantized` takes a checkpoint that is already pruned and int8, such as the delivered
student, and writes only `<points>/points.json`, with that folder as its single pruned-int8 point.
`score` runs each point alone through the evaluation script, so the rows go to
`results/results.csv` as `<name>-fp32`, `<name>-pruned` and `<name>-pruned-int8`, where
`<name>` is the name of the `<points>` folder. The latency is timed on T2-dev only, as the
protocol says (docs/benchmark-protocol.md). T2-final is refused: it is for the final checks.
`--shared-scorer` requires the span architecture, uses the non-factorized scorer for all
three points, and appends `-shared-scorer` to each model name in the results.
See docs/final-results.md.
"""

import argparse
import csv
import json
from collections.abc import Sequence
from fractions import Fraction
from pathlib import Path
from types import MethodType

import yaml

from pii_pseudonymizer import operating_points
from pii_pseudonymizer.benchmark import set_thread_variables, size_on_disk
from pii_pseudonymizer.model_identity import model_files
from pii_pseudonymizer.results import sha256_file

POINTS = ("fp32", "pruned", "pruned-int8")
MANIFEST = "points.json"
TOKENS = Path("data/train/teacher-v1-kept-tokens.json")
PARAMS = Path("params.yaml")
RESULTS = Path("results/results.csv")
FIGURE = Path("report/figures/o3-curve.svg")
T1_SETS = ("t1-openpii-1m", "t1-open-pii-500k")
T2_DEV = "t2-dev"


class O3Error(ValueError):
    """The points or their inputs cannot be used."""


def model_name(name: str, point: str, *, shared_scorer: bool = False) -> str:
    suffix = "-shared-scorer" if shared_scorer else ""
    return f"{name}-{point}{suffix}"


def point_files(folder: Path) -> list[Path]:
    """Every file of a model folder, except the records of `hf download --local-dir`."""
    return model_files(folder)


def point_record(folder: Path) -> dict:
    """The exact size and the digest of a model folder.

    The int8 manifest (NoeBerdoz/poyamask#72) defines the digest using the
    SHA-256 of each file with its relative name. The manifest itself holds that digest.
    """
    from pii_pseudonymizer.quantize_gliner2 import _artifact_sha256, _inference_file_digests

    files = point_files(folder)
    if not files:
        raise O3Error(f"no model files in {folder}")
    return {
        "path": str(folder.resolve()),
        "size_bytes": size_on_disk(files),
        "sha256": _artifact_sha256(_inference_file_digests(folder, files)),
    }


def resolve_source(source: str) -> Path:
    """A local checkpoint folder, or the published GLiNER2-PII snapshot at its pinned commit."""
    if source != "published":
        return Path(source)
    from pii_pseudonymizer.baselines import published_gliner2_snapshot

    return published_gliner2_snapshot()


def source_labels(source: Path) -> list[str]:
    """The labels of the checkpoint, as the evaluation gives them to GLiNER2-PII or a teacher."""
    from pii_pseudonymizer.baselines import resolve_gliner2_labels
    from pii_pseudonymizer.teacher_labels import TARGETS

    # labels.json first, then the published model's 42 labels, then the teacher's targets
    # for older teacher checkpoints, as for the detector in NoeBerdoz/poyamask#117.
    return resolve_gliner2_labels(source, fallback_labels=TARGETS)


def build(
    source: Path,
    points: Path,
    tokens: Path = TOKENS,
    *,
    archive_sha256: str | None = None,
    quantized: bool = False,
) -> dict:
    """Write the pruned and int8 points of `source` into `points`, and their manifest.

    With `quantized`, `source` is already a pruned int8 folder: the manifest records it as the
    only point, and nothing is converted.
    """
    if not source.is_dir():
        raise NotADirectoryError(source)
    if points.resolve().is_relative_to(source.resolve()):
        raise O3Error(f"output folder {points} must be outside source checkpoint {source}")
    if points.exists():
        raise FileExistsError(points)

    from pii_pseudonymizer.baselines import disable_hf_telemetry

    disable_hf_telemetry()
    from pii_pseudonymizer.prune_gliner2 import write_pruned_model
    from pii_pseudonymizer.quantize_gliner2 import (
        MANIFEST_FILE,
        WEIGHTS_FILE,
        read_int8_artifact,
        write_int8_model,
    )

    identity = operating_points.identify_folder(source, archive_sha256=archive_sha256)
    mapped = operating_points.MAPPING.get(identity.archive_sha256)
    labels = list(mapped.prompts) if mapped else source_labels(source)
    if quantized:
        # A quantized point must be a known model with its int8 weights and their manifest.
        if identity.archive_sha256 is None:
            raise O3Error(f"{source} is not a recognised model: give --archive-sha256")
        missing = [name for name in (WEIGHTS_FILE, MANIFEST_FILE) if not (source / name).is_file()]
        if missing:
            raise O3Error(f"{source} is not an int8 folder: no {', '.join(missing)}")
        read_int8_artifact(source)
        manifest = {
            "name": points.name,
            "source": str(source.resolve()),
            "labels": labels,
            "archive_sha256": identity.archive_sha256,
            "points": {"pruned-int8": point_record(source)},
        }
        points.mkdir(parents=True)
        (points / MANIFEST).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        return manifest
    pruned = points / "pruned"
    int8 = points / "pruned-int8"
    write_pruned_model(source, tokens, pruned)
    write_int8_model(pruned, int8)
    manifest = {
        "name": points.name,
        "source": str(source.resolve()),
        "tokens": tokens.as_posix(),
        "tokens_sha256": sha256_file(tokens),
        "labels": labels,
        "archive_sha256": identity.archive_sha256,
        "points": {
            "fp32": point_record(source),
            "pruned": point_record(pruned),
            "pruned-int8": point_record(int8),
        },
    }
    (points / MANIFEST).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def read_manifest(points: Path) -> dict:
    return json.loads((points / MANIFEST).read_text(encoding="utf-8"))


def check_dataset(path: Path) -> None:
    # T2-final is reserved for the final checks (docs/smart-goals.md). Refuse it before opening.
    if path.name.startswith("t2-final"):
        raise O3Error(f"{path} is T2-final, which this development curve must not read")


def load_point(
    manifest: dict,
    point: str,
    *,
    shared_scorer: bool = False,
    labels: list[str] | None = None,
    threshold: float | None = None,
):
    """The detector of one point, checked against the size and digest recorded by `build`."""
    from pii_pseudonymizer.baselines import Gliner2Detector
    from pii_pseudonymizer.quantize_gliner2 import Int8SpanExtractor

    if point not in manifest["points"]:
        raise O3Error(f"{manifest['name']} has no {point} point")
    expected = manifest["points"][point]
    folder = Path(expected["path"])
    actual = point_record(folder)
    if actual != expected:
        raise O3Error(f"{folder} changed since build: {actual} != {expected}")
    # An already-quantized checkpoint has no fp32 point: its int8 folder is the source.
    fp32 = manifest["points"].get("fp32")
    source = Path(fp32["path"]) if fp32 else folder
    identity = operating_points.identify_folder(
        source, archive_sha256=manifest.get("archive_sha256")
    )
    if fp32 and identity.files_sha256 != fp32["sha256"]:
        raise O3Error(f"{source} changed since build")
    operating_point = operating_points.resolve(
        identity.archive_sha256,
        manifest["labels"],
        files_sha256=identity.files_sha256,
        prompts=labels,
        threshold=threshold,
    )
    is_int8 = point == "pruned-int8"
    if is_int8:
        # The int8 runtime already names its engine and its artifact digest.
        detector = Gliner2Detector(folder, _operating_point=operating_point)
    else:
        detector = Gliner2Detector(checkpoint_dir=folder, _operating_point=operating_point)
        detector.runtime += f" sha256:{expected['sha256']}"

    model = detector.model
    if shared_scorer and model.architecture != "span":
        raise O3Error(
            f"--shared-scorer requires the span architecture, "
            f"but {folder} uses {model.architecture!r}"
        )
    if model.architecture == "span":
        non_factorized = Int8SpanExtractor._compute_span_scores_core
        if shared_scorer:
            model._compute_span_scores_core = MethodType(non_factorized, model)
        scorer = (
            "non-factorized"
            if model._compute_span_scores_core.__func__ is non_factorized
            else "factorized"
        )
    elif model.architecture == "boundary":
        head = model.boundary_head
        scorer = type(
            head.shared_pool_scorer
            if head.settings.candidate_pool == "shared"
            else head.pair_scorer
        ).__name__
    else:
        raise O3Error(f"{folder} uses an unsupported GLiNER2 architecture {model.architecture!r}")
    detector.runtime += f" span_scorer={scorer}"
    # The size counts every file of the folder, the int8 manifest included.
    detector.files = point_files(folder)
    return detector


def score(
    points: Path,
    datasets: Sequence[Path],
    out_dir: Path,
    *,
    only: Sequence[str] | None = None,
    latency_ids: Path | None = None,
    shared_scorer: bool = False,
    labels: list[str] | None = None,
    threshold: float | None = None,
) -> list[dict[str, str]]:
    """Score each point alone on each test set, with the evaluation script's rows."""
    from pii_pseudonymizer.evaluate import LATENCY_IDS, evaluate

    for dataset in datasets:
        check_dataset(dataset)
    manifest = read_manifest(points)
    rows = []
    for point in only or [point for point in POINTS if point in manifest["points"]]:
        detector = load_point(
            manifest, point, shared_scorer=shared_scorer, labels=labels, threshold=threshold
        )
        for dataset in datasets:
            row = evaluate(
                model_name(manifest["name"], point, shared_scorer=shared_scorer),
                detector,
                dataset,
                out_dir,
                latency_ids or LATENCY_IDS,
            )
            print(
                f"{row['model']} on {row['dataset']}: {row['n_protected']}/{row['n_entities']}, "
                f"{row['size_bytes']} bytes, p95 {row['latency_p95_ms'] or '-'} ms"
            )
            rows.append(row)
    return rows


def read_rows(
    results: Path, names: Sequence[str], cpu: str, *, shared_scorer: bool = False
) -> dict[tuple[str, str], dict]:
    """Read one scorer mode on `cpu`, keyed by unsuffixed (model, dataset)."""
    models = {
        model_name(name, point, shared_scorer=shared_scorer): model_name(name, point)
        for name in names
        for point in POINTS
    }
    with results.open(newline="", encoding="utf-8") as file:
        return {
            (models[row["model"]], row["dataset"]): row
            for row in csv.DictReader(file)
            if row["model"] in models and row["cpu"] == cpu
        }


def size_limit(params: Path = PARAMS) -> tuple[int, Fraction]:
    """The fp32 teacher's size in bytes and the O3 size ratio, from params.yaml."""
    release = yaml.safe_load(params.read_bytes())["quality_gate"]["release"]
    return release["teacher_size_bytes"], Fraction(release["max_size_ratio"])


def _count(row: dict | None, top: str, bottom: str) -> str:
    if row is None or not row[bottom]:
        return "—"
    hit, total = int(row[top]), int(row[bottom])
    return f"{hit / total:.2%} ({hit:,} / {total:,})".replace("%", " %")


def table(rows: dict, names: Sequence[str], params: Path = PARAMS) -> str:
    """The O3 table in Markdown: size, recall and precision with their counts, latency."""
    teacher_size, ratio = size_limit(params)
    lines = [
        "| Point | Size (bytes) | Smaller than the fp32 teacher | "
        "T1 OpenPII-1M recall | T1 500k recall | T2-dev recall | T2-dev char. precision | "
        "T2-dev span scorer | T2-dev p50 (ms) | T2-dev p95 (ms) |",
        "|---|---:|---:|---:|---:|---:|---:|---|---:|---:|",
    ]
    for name in names:
        for point in POINTS:
            model = model_name(name, point)
            scored = [
                rows[model, dataset] for dataset in (T2_DEV, *T1_SETS) if (model, dataset) in rows
            ]
            if not scored:
                continue
            dev = rows.get((model, T2_DEV))
            size = int(scored[0]["size_bytes"])
            runtime = dev.get("runtime", "") if dev else ""
            _, _, scorer = runtime.partition(" span_scorer=")
            lines.append(
                f"| `{scored[0]['model']}` | {size:,} | {teacher_size / size:.2f} times "
                f"| {_count(rows.get((model, T1_SETS[0])), 'n_protected', 'n_entities')} "
                f"| {_count(rows.get((model, T1_SETS[1])), 'n_protected', 'n_entities')} "
                f"| {_count(dev, 'n_protected', 'n_entities')} "
                f"| {_count(dev, 'correct_chars', 'predicted_chars')} "
                f"| {scorer or '—'} "
                f"| {dev['latency_p50_ms'] if dev else '—'} "
                f"| {dev['latency_p95_ms'] if dev else '—'} |"
            )
    limit = teacher_size * ratio
    lines.append(f"\nO3 size limit: {ratio} of {teacher_size:,} bytes = {float(limit):,.0f} bytes.")
    return "\n".join(lines) + "\n"


def cpu_label(cpu: str) -> str:
    """The machine as the figure names it: Apple chips as a generic Apple silicon laptop."""
    return "an Apple silicon laptop" if cpu.startswith("Apple") else cpu


def plot(rows: dict, names: Sequence[str], cpu: str, figure: Path, params: Path = PARAMS) -> None:
    """Size against strict recall on T2-dev, one line per checkpoint, with the O3 size limit."""
    import matplotlib

    matplotlib.use("svg")
    import matplotlib.pyplot as plt

    teacher_size, ratio = size_limit(params)
    # Stable element IDs, so the same numbers give the same file.
    plt.rcParams["svg.hashsalt"] = "o3-curve"
    figure_, axes = plt.subplots(figsize=(6.4, 4))
    for name in names:
        sizes, recalls = [], []
        for point in POINTS:
            row = rows.get((model_name(name, point), T2_DEV))
            if row is None:
                continue
            size = int(row["size_bytes"]) / 1e6
            recall = int(row["n_protected"]) / int(row["n_entities"]) * 100
            sizes.append(size)
            recalls.append(recall)
            axes.annotate(
                f"{point}\n{recall:.1f} %",
                (size, recall),
                textcoords="offset points",
                xytext=(0, 8),
                ha="center",
                fontsize=8,
            )
        if sizes:
            axes.plot(sizes, recalls, marker="o", label=name)
    limit_mb = float(teacher_size * ratio) / 1e6
    axes.axvline(limit_mb, color="grey", linestyle="--", linewidth=1)
    axes.annotate(
        f"O3 limit: {ratio} of the teacher, {limit_mb:.1f} MB",
        (limit_mb, 0.02),
        xycoords=("data", "axes fraction"),
        xytext=(4, 0),
        textcoords="offset points",
        fontsize=8,
        color="grey",
    )
    axes.set_xlim(0, teacher_size / 1e6 * 1.08)
    low, high = axes.get_ylim()
    axes.set_ylim(low - 1, high + 2)
    axes.set_xlabel("Size on disk (MB, all files)")
    axes.set_ylabel("Strict recall on T2-dev (%)")
    axes.set_title(f"O3 compression curve (recall measured on {cpu_label(cpu)})", fontsize=9)
    axes.legend(fontsize=8, loc="lower right")
    axes.grid(alpha=0.3)
    figure_.tight_layout()
    figure.parent.mkdir(parents=True, exist_ok=True)
    figure_.savefig(figure, metadata={"Date": None})
    plt.close(figure_)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    build_ = commands.add_parser("build", help="write the pruned and int8 points")
    build_.add_argument("source", help="GLiNER2 checkpoint folder, or 'published'")
    build_.add_argument("points", type=Path, help="new folder for the points, named after them")
    build_.add_argument("--tokens", type=Path, default=TOKENS)
    build_.add_argument("--archive-sha256", help="verified SHA-256 of the source archive")
    build_.add_argument(
        "--quantized",
        action="store_true",
        help="the checkpoint is already pruned and int8: record it as the only point",
    )
    score_ = commands.add_parser("score", help="score each point alone on test sets")
    score_.add_argument("points", type=Path)
    score_.add_argument("datasets", type=Path, nargs="+")
    score_.add_argument("--out", type=Path, default=RESULTS.parent)
    score_.add_argument("--point", choices=POINTS, action="append", dest="only")
    score_.add_argument("--label", action="append", dest="labels")
    score_.add_argument("--threshold", type=float)
    score_.add_argument(
        "--shared-scorer",
        action="store_true",
        help="use the non-factorized scorer for all points (span architecture only)",
    )
    for name, help_ in (("table", "print the O3 table"), ("plot", "draw the O3 curve")):
        command = commands.add_parser(name, help=help_)
        command.add_argument("names", nargs="+", help="names of the points folders")
        command.add_argument("--cpu", required=True, help="the cpu column of the rows to use")
        command.add_argument("--results", type=Path, default=RESULTS)
        command.add_argument("--shared-scorer", action="store_true", help="read shared-scorer rows")
    commands.choices["plot"].add_argument("--figure", type=Path, default=FIGURE)
    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            manifest = build(
                resolve_source(args.source),
                args.points,
                args.tokens,
                archive_sha256=args.archive_sha256,
                quantized=args.quantized,
            )
            for point, record in manifest["points"].items():
                print(f"{point}: {record['size_bytes']} bytes, sha256 {record['sha256']}")
        elif args.command == "score":
            set_thread_variables()
            score(
                args.points,
                args.datasets,
                args.out,
                only=args.only,
                shared_scorer=args.shared_scorer,
                labels=args.labels,
                threshold=args.threshold,
            )
        else:
            rows = read_rows(args.results, args.names, args.cpu, shared_scorer=args.shared_scorer)
            if not rows:
                raise O3Error(f"no rows of {args.names} on {args.cpu!r} in {args.results}")
            if args.command == "table":
                print(table(rows, args.names), end="")
            else:
                plot(rows, args.names, args.cpu, args.figure)
                print(f"wrote {args.figure}")
    except O3Error as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
