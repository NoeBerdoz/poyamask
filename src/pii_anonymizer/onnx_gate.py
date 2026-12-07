"""Choose the browser's int8 ONNX file on validation, then score it against the champion.

Part of NoeBerdoz/tsm-machledata-anonymizer#148 (docs/browser-detection.md, steps 6 to 8).

Three commands, run in this order:

    python -m pii_anonymizer.onnx_gate package <model.onnx> <tokenizer.json> <labels.json> \
        <out.tar.gz> --variant per-tensor --source-checkpoint-sha256 <sha> --fp32-onnx-sha256 <sha>
    python -m pii_anonymizer.onnx_gate choose --variant per-tensor=<a.tar.gz> \
        --variant per-channel=<b.tar.gz> --out results/browser/onnx-variant-choice.json
        [--candidate weight-only]
    python -m pii_anonymizer.onnx_gate score <chosen.tar.gz> \
        --choice results/browser/onnx-variant-choice.json --out results/browser/<verdict>.json \
        [--rule browser-equivalence --graph-optimization basic]

`choose` reads only T2-val and the public validation set. It scores the locked champion and
every variant of one candidate in one run and applies that candidate's rule, which was
written before any of its variants was scored. Two candidates exist: `dynamic` (dynamic
int8 activations, `VARIANT_RULE`, chosen and scored first) and `weight-only` (int8 weights
expanded to float, float compute, `WEIGHT_ONLY_RULE`).

`score` reads frozen T2-dev. It refuses to run unless the choice file is committed and
unchanged, scores the chosen archive and the champion in one run, on the same machine, and
compares exact fractions as the release gate does: model-only strict recall
and, separately, character precision must each be at least the champion's. Equality passes.
Neither command overwrites an earlier result, so every verdict is kept.

The browser-port amendment of 7 December 2026 (`--rule browser-equivalence`) scores the
archive with native `basic` when committed evidence shows browser parity and asks for equivalence
with the champion instead: each same-run difference must lie inside EQUIVALENCE_BAND, the
measured spread of the champion file itself across CPUs. It is applied once per archive.
"""

import argparse
import json
import platform
import re
import subprocess
import uuid
from fractions import Fraction
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

import yaml

from pii_anonymizer import gate, onnx_student
from pii_anonymizer.benchmark import THREADS, cpu_name, set_thread_variables
from pii_anonymizer.results import sha256_file
from pii_anonymizer.teacher_labels import POLICY31
from pii_anonymizer.tracking import _data_provenance

PARAMS = Path("params.yaml")
T2_DEV = Path("data/test/t2-dev.jsonl")
# The two validation sets that may select (docs/distillation.md). T2-dev never selects.
VALIDATION = (Path("data/val/t2-val.jsonl"), Path("data/test/teacher-public-val.jsonl"))
VARIANTS = ("per-tensor", "per-channel")
CANDIDATE = "onnx-int8"
WORK = Path(".pipeline/onnx-gate")
RESULTS = Path("results/browser")
PARITY_RECORD = "onnx-runtime-parity-2.json"
SCORE_ATTEMPTS = "score-attempts"
DEFAULT_GRAPH_OPTIMIZATION = "all"

VARIANT_RULE = (
    "Pool the counts of T2-val and the public validation set. A variant meets the champion "
    "when its pooled model-only strict recall and, separately, its pooled character "
    "precision are each at least the champion's pooled fraction from the same run (exact "
    "fractions, equality passes). Choose per-tensor if it meets the champion. Otherwise "
    "choose per-channel if it meets the champion. Otherwise choose the variant with the "
    "higher pooled recall, then the higher pooled character precision, then per-tensor."
)


WEIGHT_ONLY_VARIANTS = ("weight-only-per-tensor", "weight-only-per-channel")

WEIGHT_ONLY_RULE = (
    "Second candidate, int8 weights expanded to float by DequantizeLinear, float compute. "
    "Pool the counts of T2-val and the public validation set. A variant meets the champion "
    "when its pooled model-only strict recall and, separately, its pooled character "
    "precision are each at least the champion's pooled fraction from the same run (exact "
    "fractions, equality passes). A variant whose unpacked archive files exceed 155,555,553 "
    "bytes is set aside first. If exactly one variant meets the champion, choose it. If "
    "both or neither do, choose the higher pooled recall, then the smaller size of the "
    "unpacked archive files, then weight-only-per-tensor."
)
O3_LIMIT_BYTES = 155_555_553

# candidate -> (its variants in tie-break order, its rule, the step it records)
CANDIDATES = {
    "dynamic": (VARIANTS, VARIANT_RULE, "7: int8 variant choice on validation"),
    "weight-only": (
        WEIGHT_ONLY_VARIANTS,
        WEIGHT_ONLY_RULE,
        "7, second candidate: int8 weights with float compute, variant choice on validation",
    ),
}
ALL_VARIANTS = VARIANTS + WEIGHT_ONLY_VARIANTS


# The browser-port amendment, 7 December 2026 (docs/browser-detection.md). A browser file is
# the delivered student in another runtime, so it needs an equivalence test, not a test that
# it beats the champion. The band comes only from the locked champion's own T2-dev counts on
# different CPUs, recorded before any ONNX file was scored (docs/distillation.md, the 5 and
# 6 December amendments). Each edge is the lowest or highest recorded fraction minus the
# fraction on this machine, the Apple M5 Max with QNNPACK.
EQUIVALENCE = "browser-equivalence"
EQUIVALENCE_GRAPH_OPTIMIZATION = "basic"
EQUIVALENCE_CPU = "Apple M5 Max"
# The champion on this machine (W5, reproduced in both ONNX gate runs).
EQUIVALENCE_REFERENCE = {
    "n_protected": 954,
    "n_entities": 1080,
    "correct_chars": 12052,
    "predicted_chars": 12724,
}
# The same champion file on other CPUs: (recall, character precision, source).
CHAMPION_ACROSS_CPUS = (
    ((954, 1080), (12052, 12724), "Apple M5 Max, QNNPACK, W5"),
    ((951, 1080), (12032, 12683), "hosted x86_64, engine not logged, Actions run 47450043902"),
    (
        (958, 1080),
        (12083, 12735),
        "Xeon 6975P-C, oneDNN reduced, Actions runs 47679087504, 47682085708",
    ),
    ((957, 1080), (12082, 12818), "Xeon Platinum 8573C, oneDNN reduced, Actions run 47680488755"),
    (
        (956, 1080),
        (12063, 12754),
        "unlogged CPU, oneDNN reduced, earlier NoeBerdoz/tsm-machledata-anonymizer#153 runs",
    ),
)


def _band(index: int) -> tuple[Fraction, Fraction]:
    values = [Fraction(*measured[index]) for measured in CHAMPION_ACROSS_CPUS]
    reference = values[0]
    return min(values) - reference, max(values) - reference


# recall: -3/1,080 to +4/1,080; character precision: about -0.461 to +0.162 points.
EQUIVALENCE_BAND = {"recall": _band(0), "char_precision": _band(1)}

EQUIVALENCE_RULE = (
    "Browser-port amendment, 7 December 2026. The archive is scored with native ONNX Runtime "
    "at graph optimization level basic, with committed parity evidence for the archive and "
    "native runtime version against ORT Web 1.31.1 WASM at all, in the same run as "
    "the locked champion. It passes if its exact model-only strict recall minus the "
    "champion's same-run recall lies in [-3/1080, +4/1080], and separately its exact "
    "character precision minus the champion's same-run character precision lies in "
    "[12082/12818 - 12052/12724, 12083/12735 - 12052/12724], edges included. The band is the "
    "recorded spread of the champion file itself across CPUs, measured from this machine's "
    "counts (954/1080, 12052/12724). The champion must reproduce those counts in the run, "
    "the run must be on the Apple M5 Max, the unpacked files must fit 155,555,553 bytes, and "
    "an exclusive reservation permits one attempt under the rule per archive."
)


class OnnxGateError(ValueError):
    """Missing or invalid input for the ONNX choice or score."""


def counts(row: dict[str, str]) -> dict[str, int]:
    return {
        key: int(row[key])
        for key in ("n_protected", "n_entities", "correct_chars", "predicted_chars")
    }


def pooled(rows: list[dict[str, int]]) -> dict[str, int]:
    return {key: sum(row[key] for row in rows) for key in rows[0]}


def meets(candidate: dict[str, int], champion: dict[str, int]) -> dict[str, bool]:
    """The two champion checks of the release gate, on exact fractions."""
    if candidate["n_entities"] != champion["n_entities"]:
        raise OnnxGateError("candidate and champion differ in n_entities")
    return {
        "recall": Fraction(candidate["n_protected"], candidate["n_entities"])
        >= Fraction(champion["n_protected"], champion["n_entities"]),
        "char_precision": bool(candidate["predicted_chars"] and champion["predicted_chars"])
        and Fraction(candidate["correct_chars"], candidate["predicted_chars"])
        >= Fraction(champion["correct_chars"], champion["predicted_chars"]),
    }


def equivalent(candidate: dict[str, int], champion: dict[str, int]) -> dict[str, bool]:
    """The two checks of the browser-port amendment, on exact same-run differences."""
    if candidate["n_entities"] != champion["n_entities"]:
        raise OnnxGateError("candidate and champion differ in n_entities")
    recall = Fraction(candidate["n_protected"], candidate["n_entities"]) - Fraction(
        champion["n_protected"], champion["n_entities"]
    )
    recall_low, recall_high = EQUIVALENCE_BAND["recall"]
    precision_low, precision_high = EQUIVALENCE_BAND["char_precision"]
    return {
        "recall": recall_low <= recall <= recall_high,
        "char_precision": bool(candidate["predicted_chars"] and champion["predicted_chars"])
        and precision_low
        <= Fraction(candidate["correct_chars"], candidate["predicted_chars"])
        - Fraction(champion["correct_chars"], champion["predicted_chars"])
        <= precision_high,
    }


def choose_weight_only(
    variants: dict[str, dict[str, int]], champion: dict[str, int], sizes: dict[str, int]
) -> str:
    """Apply WEIGHT_ONLY_RULE to pooled validation counts and unpacked sizes."""
    if sorted(variants) != sorted(WEIGHT_ONLY_VARIANTS) or sorted(sizes) != sorted(variants):
        raise OnnxGateError(f"score exactly the variants {WEIGHT_ONLY_VARIANTS}")
    eligible = [name for name in WEIGHT_ONLY_VARIANTS if sizes[name] <= O3_LIMIT_BYTES]
    if not eligible:
        raise OnnxGateError("no variant fits the O3 size limit")
    passing = [name for name in eligible if all(meets(variants[name], champion).values())]
    if len(passing) == 1:
        return passing[0]

    def rank(name: str) -> tuple[Fraction, int, int]:
        row = variants[name]
        return (
            Fraction(row["n_protected"], row["n_entities"]),
            -sizes[name],
            -WEIGHT_ONLY_VARIANTS.index(name),
        )

    return max(eligible, key=rank)


def choose_variant(variants: dict[str, dict[str, int]], champion: dict[str, int]) -> str:
    """Apply VARIANT_RULE (the first, dynamic int8 candidate) to pooled validation counts."""
    if sorted(variants) != sorted(VARIANTS):
        raise OnnxGateError(f"score exactly the variants {VARIANTS}")
    for name in VARIANTS:
        if all(meets(variants[name], champion).values()):
            return name

    def rank(name: str) -> tuple[Fraction, Fraction, int]:
        row = variants[name]
        return (
            Fraction(row["n_protected"], row["n_entities"]),
            Fraction(row["correct_chars"], row["predicted_chars"]),
            -VARIANTS.index(name),
        )

    return max(VARIANTS, key=rank)


def fraction_text(row: dict[str, int]) -> dict[str, str]:
    return {
        "recall": f"{row['n_protected']}/{row['n_entities']}",
        "char_precision": f"{row['correct_chars']}/{row['predicted_chars']}",
    }


def _git(*args: str) -> str:
    return subprocess.check_output(["git", *args], text=True).strip()


def _new_file(path: Path) -> None:
    if path.exists() or path.is_symlink():
        raise OnnxGateError(f"{path} exists: every result is kept, choose another name")


def _publish_json(path: Path, record: dict, exists_error: str) -> None:
    """Publish a complete JSON file with an atomic link that fails if the name exists."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent) as pending:
        pending.write(json.dumps(record, indent=2) + "\n")
        pending.flush()
        try:
            path.hardlink_to(pending.name)
        except FileExistsError:
            raise OnnxGateError(exists_error) from None


def _verified_dataset(path: Path) -> str:
    """Check a dataset against its DVC pointer and return its SHA-256."""
    import hashlib

    name = path.name
    if name.startswith("t2-final") or "holdout" in name:
        raise OnnxGateError("T2-final and the holdout are never read here")
    pointer = path.with_name(name + ".dvc")
    recorded = _data_provenance(pointer)
    if recorded["dvc_path"] != name:
        raise OnnxGateError(f"{pointer} names another file")
    with path.open("rb") as handle:
        digest = hashlib.new(recorded["dvc_hash_algorithm"], usedforsecurity=False)
        if hashlib.file_digest(handle, lambda: digest).hexdigest() != recorded["dvc_hash"]:
            raise OnnxGateError(f"{path} does not match its DVC pointer")
    return sha256_file(path)


def _load_champion(folder: Path):
    """Verify the locked champion like the release job, then load it the same way."""
    from pii_anonymizer import training_pipeline

    params_sha256 = sha256_file(PARAMS)
    champion_folder, lock = training_pipeline.verify_champion(folder, params_sha256)
    detector, policy = training_pipeline.load_release_int8(
        champion_folder, lock.threshold, training_pipeline.release_activation_range()
    )
    return detector, policy, lock, training_pipeline.release_platform(policy)


def _evaluate(name: str, detector, dataset: Path, out: Path, job: str, artifact: str) -> dict:
    from pii_anonymizer import evaluate

    return evaluate.evaluate(
        name, detector, dataset, out, latency_ids=None, benchmark_job=job, artifact_sha256=artifact
    )


def _row_record(row: dict[str, str]) -> dict:
    return {
        "counts": counts(row),
        **fraction_text(counts(row)),
        "model_sha256": row["model_sha256"],
        "dataset_sha256": row["dataset_sha256"],
        "runtime": row["runtime"],
        "cpu": row["cpu"],
        "size_bytes": int(row["size_bytes"]) if row["size_bytes"] else None,
    }


def package(args: argparse.Namespace) -> None:
    if args.variant not in ALL_VARIANTS:
        raise OnnxGateError(f"variant must be one of {ALL_VARIANTS}")
    labels = json.loads(args.labels.read_bytes())
    if labels != list(POLICY31):
        raise OnnxGateError("labels.json must hold the ordered POLICY31 prompts")
    _new_file(args.out)
    manifest = onnx_student.build_archive(
        args.model,
        args.tokenizer,
        args.labels,
        args.out,
        details={
            "variant": args.variant,
            "threshold": args.threshold,
            "source_checkpoint_sha256": args.source_checkpoint_sha256,
            "fp32_onnx_sha256": args.fp32_onnx_sha256,
        },
    )
    files_bytes = sum(item["bytes"] for item in manifest["files"].values())
    print(
        json.dumps(
            {
                "archive": str(args.out),
                "archive_sha256": sha256_file(args.out),
                "archive_bytes": args.out.stat().st_size,
                "files_bytes_without_manifest": files_bytes,
                "variant": args.variant,
            },
            indent=2,
        )
    )


def choose(args: argparse.Namespace) -> None:
    names, rule, step = CANDIDATES[args.candidate]
    archives = dict(item.split("=", 1) for item in args.variant)
    if sorted(archives) != sorted(names):
        raise OnnxGateError(f"give one archive for each of {names}")
    _new_file(args.out)
    hashes = {name: sha256_file(Path(path)) for name, path in archives.items()}
    datasets = {path.stem: _verified_dataset(path) for path in VALIDATION}
    job = f"onnx-choice-{uuid.uuid4()}"
    results = WORK / job
    results.mkdir(parents=True)
    set_thread_variables()
    rows: dict[str, dict[str, dict[str, int]]] = {}
    records: dict[str, dict] = {}
    with TemporaryDirectory() as temp:
        champion, policy, lock, platform_params = _load_champion(Path(temp) / "champion")
        for path in VALIDATION:
            row = _evaluate(gate.CHAMPION, champion, path, results, job, lock.artifact_sha256)
            rows.setdefault(gate.CHAMPION, {})[path.stem] = counts(row)
            records.setdefault(gate.CHAMPION, {})[path.stem] = _row_record(row)
        del champion
        for name in names:
            detector = onnx_student.load_onnx_detector(
                Path(archives[name]), Path(temp) / name, hashes[name], threads=THREADS
            )
            if detector.operating_point.name != name:
                raise OnnxGateError(f"{archives[name]} is not the {name} variant")
            for path in VALIDATION:
                row = _evaluate(f"onnx-{name}", detector, path, results, job, hashes[name])
                rows.setdefault(name, {})[path.stem] = counts(row)
                records.setdefault(name, {})[path.stem] = _row_record(row)
            del detector
    totals = {name: pooled(list(by_set.values())) for name, by_set in rows.items()}
    variants = {name: totals[name] for name in names}
    if args.candidate == "weight-only":
        sizes = {name: int(next(iter(records[name].values()))["size_bytes"]) for name in names}
        chosen = choose_weight_only(variants, totals[gate.CHAMPION], sizes)
    else:
        chosen = choose_variant(variants, totals[gate.CHAMPION])
    report = {
        "issue": "NoeBerdoz/tsm-machledata-anonymizer#148",
        "step": step,
        "candidate": args.candidate,
        "rule": rule,
        "datasets_sha256": datasets,
        "benchmark_job": job,
        "git_sha": _git("rev-parse", "HEAD"),
        "cpu": cpu_name(),
        "machine": platform.machine(),
        "champion": {
            "archive_sha256": lock.archive_sha256,
            "artifact_sha256": lock.artifact_sha256,
            "runtime": platform_params,
        },
        "pooled": {
            name: {"counts": total, **fraction_text(total)} for name, total in totals.items()
        },
        "meets_champion": {name: meets(totals[name], totals[gate.CHAMPION]) for name in names},
        "per_dataset": records,
        "archives": {
            name: {
                "sha256": hashes[name],
                "bytes": Path(archives[name]).stat().st_size,
            }
            for name in names
        },
        "chosen": {"variant": chosen, "archive_sha256": hashes[chosen]},
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"pooled": report["pooled"], "chosen": report["chosen"]}, indent=2))


def _frozen_choice(path: Path) -> dict:
    """The committed variant choice. A T2-dev score needs it in git, unchanged."""
    try:
        _git("ls-files", "--error-unmatch", str(path))
    except subprocess.CalledProcessError:
        raise OnnxGateError(f"commit {path} before any T2-dev score") from None
    if _git("status", "--porcelain", "--", str(path)):
        raise OnnxGateError(f"{path} differs from its committed version")
    return json.loads(path.read_bytes())


def _verify_browser_parity(archive_sha256: str, runtime_version: str) -> str:
    path = RESULTS / PARITY_RECORD
    try:
        commit = _git("rev-parse", "HEAD")
        record = json.loads(_git("show", f"{commit}:{path.as_posix()}"))
        native = record["native_ort"]
        web = record["ort_web"]
        ids = record["text_ids"]
        invented, t2_dev = ids["invented"], ids["t2_dev"]
        valid = (
            record["archive_sha256"] == archive_sha256
            and native["version"] == runtime_version
            and native["graph_optimization"] == EQUIVALENCE_GRAPH_OPTIMIZATION
            and native["execution_provider"] == "CPUExecutionProvider"
            and web["version"] == "1.31.1"
            and web["graph_optimization"] == "all"
            and web["execution_provider"] == "wasm"
            and web["fuses_matmul_nbits"] is False
            and record["span_agreement"] == {"matched": 105, "total": 105}
            and isinstance(invented, list)
            and isinstance(t2_dev, list)
            and len(invented) == 5
            and len(t2_dev) == 100
            and all(isinstance(item, str) and item for item in invented + t2_dev)
            and len(set(invented + t2_dev)) == 105
        )
    except (subprocess.CalledProcessError, ValueError, TypeError, KeyError):
        valid = False
    if not valid:
        raise OnnxGateError(
            f"{path} must contain committed 105/105 browser parity for archive "
            f"{archive_sha256} with native ONNX Runtime {runtime_version} at basic"
        )
    return commit


def score(args: argparse.Namespace) -> None:
    amended = args.rule == EQUIVALENCE
    if amended:
        if args.graph_optimization != EQUIVALENCE_GRAPH_OPTIMIZATION:
            raise OnnxGateError(
                f"{EQUIVALENCE} scores the browser's path: --graph-optimization "
                f"{EQUIVALENCE_GRAPH_OPTIMIZATION}"
            )
        if cpu_name() != EQUIVALENCE_CPU:
            raise OnnxGateError(f"the band was measured from the {EQUIVALENCE_CPU} only")
    elif args.graph_optimization != DEFAULT_GRAPH_OPTIMIZATION:
        raise OnnxGateError(
            f"--rule champion requires --graph-optimization {DEFAULT_GRAPH_OPTIMIZATION}"
        )
    choice = _frozen_choice(args.choice)
    frozen = choice["chosen"]["archive_sha256"]
    if not re.fullmatch(r"[0-9a-f]{64}", frozen):
        raise OnnxGateError("the choice must specify a SHA-256 archive digest")
    attempts = RESULTS / SCORE_ATTEMPTS
    canonical = attempts / args.rule / frozen / "verdict.json"
    output_inside_attempts = args.out.resolve().is_relative_to(attempts.resolve())
    output_is_canonical = amended and args.out.resolve() == canonical.resolve()
    if output_inside_attempts and not output_is_canonical:
        raise OnnxGateError(f"{attempts} is reserved for canonical score records")
    _new_file(args.out)
    config = yaml.safe_load(PARAMS.read_bytes())["quality_gate"]
    release = config["release"]
    job = f"onnx-release-{uuid.uuid4()}"
    results = WORK / job
    set_thread_variables()
    with TemporaryDirectory() as temp:
        # The archive is checked against the frozen choice before anything reads T2-dev.
        detector = onnx_student.load_onnx_detector(
            args.archive,
            Path(temp) / "onnx",
            frozen,
            threads=THREADS,
            graph_optimization=args.graph_optimization,
        )
        if amended:
            parity_commit = _verify_browser_parity(frozen, detector.student.runtime_version)
        dataset_sha256 = _verified_dataset(T2_DEV)
        if dataset_sha256 != config["t2_dev_sha256"]:
            raise OnnxGateError("T2-dev differs from quality_gate.t2_dev_sha256")
        if amended:
            common_git_dir = Path(_git("rev-parse", "--path-format=absolute", "--git-common-dir"))
            reservation = (
                common_git_dir / "onnx-gate-reservations" / args.rule / frozen / "reservation.json"
            )
            _publish_json(
                reservation,
                {"rule": args.rule, "archive_sha256": frozen, "benchmark_job": job},
                f"{reservation} already reserves this archive under the amendment",
            )
        results.mkdir(parents=True)
        candidate = _evaluate(CANDIDATE, detector, T2_DEV, results, job, frozen)
        del detector
        champion, policy, lock, platform_params = _load_champion(Path(temp) / "champion")
        champion_row = _evaluate(
            gate.CHAMPION, champion, T2_DEV, results, job, lock.artifact_sha256
        )
        del champion
    if candidate["cpu"] != champion_row["cpu"]:
        raise OnnxGateError("the candidate and the champion ran on different CPUs")
    candidate_counts = counts(candidate)
    champion_counts = counts(champion_row)
    candidate_fractions = fraction_text(candidate_counts)
    champion_fractions = fraction_text(champion_counts)
    compare = equivalent if amended else meets
    gold_matches = candidate_counts["n_entities"] == champion_counts["n_entities"]
    if amended and not gold_matches:
        checks = {"recall": False, "char_precision": False}
    else:
        checks = compare(candidate_counts, champion_counts)
    limit = release["teacher_size_bytes"] * Fraction(release["max_size_ratio"])
    size = int(candidate["size_bytes"])
    checks["model_size"] = size <= limit
    named = {
        "champion recall": {
            "passed": checks["recall"],
            "detail": f"candidate {candidate_fractions['recall']} vs champion "
            f"{champion_fractions['recall']}",
        },
        "champion character precision": {
            "passed": checks["char_precision"],
            "detail": f"candidate {candidate_fractions['char_precision']} vs "
            f"champion {champion_fractions['char_precision']}",
        },
        "model size": {
            "passed": checks["model_size"],
            "detail": f"{size} bytes <= {int(limit)} bytes",
        },
    }
    if amended and not gold_matches:
        named["champion recall"]["detail"] += ". Candidate and champion gold counts differ."
        named["champion character precision"]["detail"] += (
            ". Comparison requires matching gold counts."
        )
    if not candidate_counts["predicted_chars"] or not champion_counts["predicted_chars"]:
        named["champion character precision"]["detail"] += (
            ". Character precision is undefined with zero predicted characters."
        )
    if amended:
        checks["reference"] = champion_counts == EQUIVALENCE_REFERENCE
        named["champion reproduces the band's reference"] = {
            "passed": checks["reference"],
            "detail": f"champion {champion_fractions} vs reference "
            f"{fraction_text(EQUIVALENCE_REFERENCE)}",
        }
        for name, label in (("recall", "recall"), ("char_precision", "character precision")):
            low, high = EQUIVALENCE_BAND[name]
            named[f"champion {label}"]["band"] = [str(low), str(high)]
    verdict = "PASS" if all(checks.values()) else "FAIL"
    step = (
        "8, browser-port amendment: equivalence of the frozen ONNX archive with the champion "
        "on T2-dev, scored with native basic after verifying browser parity"
        if amended
        else "8: paired T2-dev score of the frozen ONNX archive against the champion"
    )
    report = {
        "issue": "NoeBerdoz/tsm-machledata-anonymizer#148",
        "step": step,
        "rule": args.rule,
        "rule_text": EQUIVALENCE_RULE if amended else "release gate champion checks",
        "graph_optimization": args.graph_optimization,
        "verdict": verdict,
        "checks": named,
        "not_checked_here": [
            "teacher recall",
            "Swiss recall",
            "p95 latency",
        ],
        "candidate": {
            "archive": args.archive.name,
            "archive_sha256": frozen,
            "archive_bytes": args.archive.stat().st_size,
            "variant": choice["chosen"]["variant"],
            **_row_record(candidate),
        },
        "champion": {
            "archive_sha256": lock.archive_sha256,
            "artifact_sha256": lock.artifact_sha256,
            "runtime_settings": platform_params,
            **_row_record(champion_row),
        },
        "dataset": {"name": T2_DEV.name, "sha256": dataset_sha256},
        "choice_file": str(args.choice),
        "choice_commit": _git("log", "-1", "--format=%H", "--", str(args.choice)),
        "benchmark_job": job,
        "git_sha": _git("rev-parse", "HEAD"),
        "machine": platform.machine(),
        "python": platform.python_version(),
    }
    if amended:
        report["browser_parity"] = {
            "file": str(RESULTS / PARITY_RECORD),
            "git_sha": parity_commit,
        }
        _publish_json(canonical, report, f"{canonical} already holds the canonical verdict")
    if not output_is_canonical:
        _publish_json(args.out, report, f"{args.out} exists: every result is kept")
    print(json.dumps({"verdict": verdict, "checks": report["checks"]}, indent=2))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)

    packing = commands.add_parser("package", help="build the reproducible ONNX archive")
    packing.add_argument("model", type=Path)
    packing.add_argument("tokenizer", type=Path)
    packing.add_argument("labels", type=Path)
    packing.add_argument("out", type=Path)
    packing.add_argument("--variant", required=True, choices=ALL_VARIANTS)
    packing.add_argument("--threshold", type=float, default=0.40)
    packing.add_argument("--source-checkpoint-sha256", required=True)
    packing.add_argument("--fp32-onnx-sha256", required=True)

    choosing = commands.add_parser("choose", help="choose the int8 variant on validation")
    choosing.add_argument("--variant", action="append", required=True, help="name=archive")
    choosing.add_argument("--out", type=Path, required=True)
    choosing.add_argument(
        "--candidate",
        choices=sorted(CANDIDATES),
        default="dynamic",
        help="dynamic int8 (the first candidate) or weight-only (int8 weights, float compute)",
    )

    scoring = commands.add_parser("score", help="score the frozen archive on T2-dev")
    scoring.add_argument("archive", type=Path)
    scoring.add_argument("--choice", type=Path, required=True)
    scoring.add_argument("--out", type=Path, required=True)
    scoring.add_argument(
        "--rule",
        choices=("champion", EQUIVALENCE),
        default="champion",
        help="champion: at least the champion (the first two runs); "
        f"{EQUIVALENCE}: the 7 December 2026 amendment, once per archive",
    )
    scoring.add_argument(
        "--graph-optimization",
        choices=onnx_student.GRAPH_OPTIMIZATION_LEVELS,
        default=DEFAULT_GRAPH_OPTIMIZATION,
        help="native ONNX Runtime graph optimization level; browser-equivalence requires basic",
    )

    args = parser.parse_args(argv)
    try:
        {"package": package, "choose": choose, "score": score}[args.command](args)
    except OnnxGateError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
