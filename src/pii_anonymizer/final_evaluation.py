"""Run the locked T2-final evaluation and save its exact counts."""

import argparse
import json
import platform
import subprocess
from datetime import UTC, datetime
from fractions import Fraction
from hashlib import new, sha256
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import yaml

from pii_anonymizer.baselines import (
    GLINER2_MODEL,
    GLINER2_REVISION,
    GLINER2_WEIGHTS_SHA256,
    Gliner2Detector,
    load_gliner2_checkpoint,
    load_regex,
)
from pii_anonymizer.benchmark import THREADS, cpu_name, set_thread_variables
from pii_anonymizer.delivery import PARAMS, verify_delivery
from pii_anonymizer.model_identity import files_digest
from pii_anonymizer.results import sha256_file
from pii_anonymizer.spans import parse_dataset
from pii_anonymizer.student import extract_checkpoint
from pii_anonymizer.student_evaluation import (
    T1,
    T1_PUBLISHED_RECALL,
    T1_SHA256,
    TEACHER_V1_SHA256,
    locked_int8,
    predictions,
    score_development,
)
from pii_anonymizer.student_selection import full_choices
from pii_anonymizer.t2_holdout import Holdout, guard_student_paths, paths_alias
from pii_anonymizer.teacher_labels import POLICY31
from pii_anonymizer.tracking import _data_provenance

ROOT = PARAMS.parent
FINAL = T1.with_name("t2-final.jsonl")
MANIFEST = T1.with_name("t2-final-holdout.json")
FINAL_SHA256 = "ad2c56c7742521b21d2e60468cf273ce2631ec06883521010ae79957d3de8b01"
REPORT = Path(".pipeline/final-evaluation.json")
RELEASE = {
    "min_teacher_recall_ratio": "95/100",
    "min_published_recall": "959/1080",
    "min_char_precision": "12064/13072",
    "min_swiss_recall": "99/100",
    "teacher_size_bytes": 1244444426,
    "max_size_ratio": "1/8",
    "max_p95_ratio": "2/3",
}
STUDENT = "student-distilled-int8"
STUDENT_ARTIFACT_SHA256 = "442105aa5d684f4d749ffc51ccb8a3040932e69d82f6ad4be2489c06682d8560"
CONTROL = "student-control-int8"
TEACHER = "teacher-v1"
PUBLISHED = "published-gliner2"
COMBINED = f"regex+{STUDENT}"


def clean_commit():
    def git(*args):
        return subprocess.run(
            ["git", "--no-optional-locks", "-C", str(ROOT), *args],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    commit = git("rev-parse", "--verify", "HEAD")
    if git("status", "--porcelain=v1", "--untracked-files=all", "--ignore-submodules=none"):
        raise ValueError("Final evaluation requires a clean Git tree")
    if commit != git("rev-parse", "--verify", "HEAD"):
        raise ValueError("Git HEAD changed during preflight")
    return commit


def checked_bytes(path, expected):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != expected:
        raise ValueError(f"{path.name} SHA-256 differs from the frozen value")
    return raw


def verify_models(args, delivery, work):
    guard_student_paths(args.teacher_v1, args.full_selection, repository=ROOT)
    if delivery["artifact_sha256"] != STUDENT_ARTIFACT_SHA256:
        raise ValueError("params.yaml delivery SHA-256 differs from the frozen student")
    folder, cutoff = verify_delivery(ROOT / delivery["artifact_path"])
    if cutoff != 0.40 or delivery["profile"] != "student-distilled":
        raise ValueError("Final evaluation requires the delivered student at 0.40")

    selected = json.loads(
        checked_bytes(ROOT / delivery["selection_path"], delivery["selection_sha256"])
    )
    full_sha256 = selected["full_selection_sha256"]
    full = json.loads(checked_bytes(args.full_selection, full_sha256))
    control_choice = full_choices(full)["student-control"]
    control = locked_int8(
        args.control_int8_selection,
        args.control_int8,
        "student-control",
        control_choice,
        full_sha256,
        full["datasets"],
    )
    control_cutoff = control["choice"]["threshold"]
    if control_cutoff != 0.65 or control["artifact_bytes"] != 154172536:
        raise ValueError("Control student differs from the locked development operating point")

    teacher_dir = work / TEACHER
    extract_checkpoint(args.teacher_v1, teacher_dir, TEACHER_V1_SHA256)
    teacher = load_gliner2_checkpoint(teacher_dir, archive_sha256=TEACHER_V1_SHA256)
    published = Gliner2Detector()
    guard_student_paths(*published.files, repository=ROOT)
    published_digests = {path.name: bytes.fromhex(sha256_file(path)) for path in published.files}
    if published_digests.get("model.safetensors", b"").hex() != GLINER2_WEIGHTS_SHA256:
        raise ValueError("Published GLiNER2 weights differ from the pinned snapshot")

    models = {
        STUDENT: Gliner2Detector(int8_dir=folder, labels=POLICY31, threshold=cutoff),
        TEACHER: teacher,
        PUBLISHED: published,
        CONTROL: Gliner2Detector(
            int8_dir=args.control_int8, labels=POLICY31, threshold=control_cutoff
        ),
    }
    evidence = {
        STUDENT: {
            "artifact_sha256": delivery["artifact_sha256"],
            "artifact_bytes": delivery["artifact_bytes"],
            "selection_sha256": delivery["selection_sha256"],
            "source_checkpoint_sha256": selected["source_checkpoint_sha256"],
        },
        TEACHER: {"archive_sha256": TEACHER_V1_SHA256},
        PUBLISHED: {
            "model": GLINER2_MODEL,
            "revision": GLINER2_REVISION,
            "files_sha256": files_digest(published_digests),
            "weights_sha256": GLINER2_WEIGHTS_SHA256,
        },
        CONTROL: {
            "artifact_sha256": control["artifact_sha256"],
            "artifact_bytes": control["artifact_bytes"],
            "selection_sha256": sha256_file(args.control_int8_selection),
            "source_checkpoint_sha256": control_choice["checkpoint_sha256"],
        },
    }
    return models, evidence, full_sha256


def comparison(actual, floor):
    passed = actual is not None and floor is not None and actual >= floor
    return {"actual": actual, "minimum": floor, "verdict": "PASS" if passed else "FAIL"}


def final_rules(models, release):
    o1 = {}
    retention_floor = Fraction(release["min_teacher_recall_ratio"])
    for dataset in (T1.stem, FINAL.stem):
        student = models[STUDENT]["scores"][dataset]["strict_recall"]
        teacher = models[TEACHER]["scores"][dataset]["strict_recall"]
        published = models[PUBLISHED]["scores"][dataset]["strict_recall"]
        published_floor = T1_PUBLISHED_RECALL if dataset == T1.stem else published
        o1[dataset] = {
            "teacher_v1_retention": comparison(
                student / teacher if student is not None and teacher else None, retention_floor
            ),
            "published_recall": {
                **comparison(student, published_floor),
                "published_measured": published,
            },
        }

    combined = models[COMBINED]["scores"][FINAL.stem]
    swiss = combined["swiss_identifiers"]
    o2 = comparison(
        models[STUDENT]["scores"][FINAL.stem]["char_precision"],
        models[PUBLISHED]["scores"][FINAL.stem]["char_precision"],
    )
    return {
        "o1_model_only": o1,
        "o1_swiss": {
            **comparison(swiss["recall"], Fraction(release["min_swiss_recall"])),
            "n_protected": swiss["n_protected"],
            "n_entities": swiss["n_entities"],
            "per_type": {label: combined["per_type"][label] for label in ("AVS", "IBAN", "PHONE")},
        },
        "o2_character_precision": o2,
    }


def score_models(detectors, evidence, datasets, swiss_floor):
    regex = load_regex()
    regex_predictions = {FINAL.stem: predictions(regex, datasets[FINAL.stem])}
    models = {}
    for name, detector in detectors.items():
        print(f"Scoring {name}", flush=True)
        start = perf_counter()
        inputs = {FINAL.stem: datasets[FINAL.stem]} if name == CONTROL else datasets
        modes = score_development(
            detector, inputs, regex_predictions if name == STUDENT else {}, swiss_floor
        )
        models[name] = {
            **evidence[name],
            "runtime": detector.runtime,
            "point": detector.operating_point.provenance(),
            "scoring_seconds": perf_counter() - start,
            "scores": {dataset: scores["model_only"] for dataset, scores in modes.items()},
        }
        if name == STUDENT:
            models[COMBINED] = {
                **evidence[name],
                "runtime": detector.runtime,
                "regex_runtime": regex.runtime,
                "point": detector.operating_point.provenance(),
                "scores": {FINAL.stem: modes[FINAL.stem]["regex_plus_model"]},
            }
    return models


def evaluate(args, work):
    started_at = datetime.now(UTC)
    start = perf_counter()
    commit = clean_commit()
    params_raw = (ROOT / "params.yaml").read_bytes()
    params = yaml.safe_load(params_raw)
    release = params["quality_gate"]["release"]
    if release != RELEASE:
        raise ValueError("params.yaml release settings differ from the frozen settings")

    sources = {FINAL: FINAL_SHA256, T1: T1_SHA256}
    if any(paths_alias(ROOT / MANIFEST, ROOT / path) for path in sources):
        raise ValueError("Holdout manifest aliases a test set")
    raw = {path: checked_bytes(ROOT / path, digest) for path, digest in sources.items()}
    manifest_path = ROOT / MANIFEST
    manifest_raw = manifest_path.read_bytes()
    pointer = _data_provenance(manifest_path.with_suffix(".json.dvc"))
    manifest_digest = new(
        pointer["dvc_hash_algorithm"], manifest_raw, usedforsecurity=False
    ).hexdigest()
    if pointer["dvc_path"] != MANIFEST.name or manifest_digest != pointer["dvc_hash"].lower():
        raise ValueError("Holdout manifest does not match its DVC pointer")
    expected = Holdout.from_json(manifest_raw, MANIFEST)
    detectors, evidence, full_sha256 = verify_models(args, params["delivery"], work)

    final = parse_dataset(StringIO(raw[FINAL].decode("utf-8"), newline=None), FINAL)
    actual = Holdout.from_records({"id": row.id, "text": row.text} for row in final)
    if actual != expected:
        raise ValueError("Holdout manifest does not match the frozen T2-final rows")
    t1 = parse_dataset(StringIO(raw[T1].decode("utf-8"), newline=None), T1)
    models = score_models(
        detectors, evidence, {T1.stem: t1, FINAL.stem: final}, Fraction(release["min_swiss_recall"])
    )
    rules = final_rules(models, release)
    verdicts = [
        *(
            rule["verdict"]
            for dataset in rules["o1_model_only"].values()
            for rule in dataset.values()
        ),
        rules["o1_swiss"]["verdict"],
        rules["o2_character_precision"]["verdict"],
    ]
    return {
        "schema_version": 1,
        "git_commit": commit,
        "allow_rerun": args.allow_rerun,
        "started_at": started_at.isoformat(),
        "finished_at": datetime.now(UTC).isoformat(),
        "elapsed_seconds": perf_counter() - start,
        "runtime": {
            "cpu": cpu_name(),
            "python": platform.python_version(),
            "os": platform.system(),
            "threads": THREADS,
        },
        "datasets": {
            path.stem: {"path": str(path), "sha256": digest} for path, digest in sources.items()
        },
        "holdout_manifest": {
            "path": str(MANIFEST),
            "sha256": sha256(manifest_raw).hexdigest(),
            **pointer,
            "source_ids": len(actual.source_ids),
            "text_hashes": len(actual.text_sha256),
        },
        "params_sha256": sha256(params_raw).hexdigest(),
        "release_settings": release,
        "full_selection_sha256": full_sha256,
        "models": models,
        "rules": rules,
        "verdict": "FAIL" if "FAIL" in verdicts else "PASS",
    }


def run(args):
    report = ROOT / REPORT
    guard_student_paths(report, repository=ROOT)
    guard_student_paths(report.parent, repository=ROOT)
    report.parent.mkdir(parents=True, exist_ok=True)
    lock = report.with_suffix(".running")
    lock.mkdir()
    pending = lock / "report.json"
    try:
        if (report.exists() or report.is_symlink()) and not args.allow_rerun:
            raise FileExistsError(f"{REPORT} already exists. Use --allow-rerun to override.")
        set_thread_variables()
        with TemporaryDirectory() as temp:
            result = evaluate(args, Path(temp))
        pending.write_text(json.dumps(result, default=str, indent=2) + "\n", encoding="utf-8")
        pending.replace(report)
    finally:
        pending.unlink(missing_ok=True)
        lock.rmdir()
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--teacher-v1", type=Path, default=ROOT / "models/teacher-v1/model.tar.gz")
    for name, path in (
        ("full-selection", "student-full.json"),
        ("control-int8", "student-control-int8"),
        ("control-int8-selection", "student-control-int8.json"),
    ):
        parser.add_argument(f"--{name}", type=Path, default=ROOT / ".pipeline" / path)
    parser.add_argument("--allow-rerun", action="store_true", help="replace the existing report")
    args = parser.parse_args(argv)
    try:
        result = run(args)
    except (KeyError, OSError, TypeError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")
    for dataset, checks in result["rules"]["o1_model_only"].items():
        print(
            f"O1 {dataset}: retention {checks['teacher_v1_retention']['verdict']}, "
            f"published floor {checks['published_recall']['verdict']}"
        )
    print(f"O1 Swiss: {result['rules']['o1_swiss']['verdict']}")
    print(f"O2 character precision: {result['rules']['o2_character_precision']['verdict']}")
    print(f"{result['verdict']}. Wrote {REPORT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
