"""Run the locked T2-final evaluation and save its exact counts."""

import argparse
import json
import os
import platform
import subprocess
from datetime import UTC, datetime
from fractions import Fraction
from hashlib import new, sha256
from io import StringIO
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from time import perf_counter
from uuid import uuid4

import yaml

from pii_pseudonymizer.baselines import (
    GLINER2_MODEL,
    GLINER2_REVISION,
    GLINER2_WEIGHTS_SHA256,
    Gliner2Detector,
    load_gliner2_checkpoint,
    load_regex,
    published_gliner2_snapshot,
)
from pii_pseudonymizer.benchmark import THREADS, cpu_name, set_thread_variables
from pii_pseudonymizer.delivery import PARAMS, verify_delivery
from pii_pseudonymizer.model_identity import files_digest, model_files
from pii_pseudonymizer.results import sha256_file
from pii_pseudonymizer.spans import parse_dataset
from pii_pseudonymizer.student import extract_checkpoint
from pii_pseudonymizer.student_evaluation import (
    T1,
    T1_SHA256,
    TEACHER_V1_SHA256,
    locked_int8,
    predictions,
    score_development,
)
from pii_pseudonymizer.student_selection import full_choices
from pii_pseudonymizer.t2_holdout import Holdout, guard_student_paths, paths_alias
from pii_pseudonymizer.teacher_labels import POLICY31
from pii_pseudonymizer.tracking import _data_provenance

ROOT = PARAMS.parent
FINAL = T1.with_name("t2-final.jsonl")
MANIFEST = T1.with_name("t2-final-holdout.json")
FINAL_SHA256 = "ad2c56c7742521b21d2e60468cf273ce2631ec06883521010ae79957d3de8b01"
REPORT = Path(".pipeline/final-evaluation.json")
STUDENT = "student-distilled-int8"
STUDENT_ARTIFACT_SHA256 = "442105aa5d684f4d749ffc51ccb8a3040932e69d82f6ad4be2489c06682d8560"
# The SMART rules of docs/smart-goals.md. T2-final is judged on these constants only.
O1_TEACHER_RECALL_RATIO = "95/100"
O1_T1_PUBLISHED_RECALL = "5867/7275"
O1_PUBLISHED_RECALL_RATIO = "1/1"
O1_SWISS_RECALL = "99/100"
O2_PUBLISHED_PRECISION_RATIO = "1/1"
# The paired T2-dev release gate. It is checked so that a silent change stops the run,
# and recorded as provenance. It never sets a T2-final verdict.
RELEASE = {
    "champion_archive_sha256": "a450a8ca0c3acfc61f87dde1958cc4d094c0b47549b6498e19aba6f3a602dc11",
    "champion_files_sha256": "9e26f5444bbe5431be9639103795111da17b9b5a7178c363bd1c8e60ae9a9125",
    "champion_artifact_sha256": "442105aa5d684f4d749ffc51ccb8a3040932e69d82f6ad4be2489c06682d8560",
    "champion_artifact_bytes": 154172538,
    "champion_dvc_pointer": "models/champion/champion-int8.tar.gz.dvc",
    "champion_selection_path": "models/champion/champion-int8.json",
    "champion_selection_sha256": "47f8066fc47de3f4a5310176865fd5e5706f58f0181bee876514549c3d638c82",
    "champion_prompts": "POLICY31",
    "champion_threshold": 0.40,
    "min_teacher_recall_ratio": "95/100",
    "min_swiss_recall": "99/100",
    "teacher_size_bytes": 1244444426,
    "max_size_ratio": "1/8",
    "max_p95_ratio": "2/3",
}
CONTROL = "student-control-int8"
CONTROL_SELECTION_SHA256 = "ab653d3e99bccf5878fac69ab6fea8b1fb8b9cc48288c030f2553e1c158c2624"
CONTROL_ARTIFACT_SHA256 = "e059cba3a4f6408e6d3366756b44b7c629db3cc8ee9fb5ad594614ba1efff5d8"
TEACHER = "teacher-v1"
PUBLISHED = "published-gliner2"
PUBLISHED_FILES_SHA256 = "8ba9ef935b7656def6f25512d23cb9f4b5948cb3db28085f0c24ce453499b991"
PUBLISHED_FILES = {
    "config.json",
    "encoder_config/config.json",
    "model.safetensors",
    "tokenizer.json",
    "tokenizer_config.json",
}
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


def verify_published_snapshot(snapshot):
    files = {path.relative_to(snapshot).as_posix(): path for path in model_files(snapshot)}
    if files.keys() != PUBLISHED_FILES:
        raise ValueError("Published GLiNER2 inference files differ from the pinned snapshot")
    guard_student_paths(*files.values(), repository=ROOT)
    digests = {name: bytes.fromhex(sha256_file(path)) for name, path in files.items()}
    digest = files_digest(digests)
    if (
        digest != PUBLISHED_FILES_SHA256
        or digests["model.safetensors"].hex() != GLINER2_WEIGHTS_SHA256
    ):
        raise ValueError("Published GLiNER2 file digest differs from the pinned snapshot")
    return {
        "model": GLINER2_MODEL,
        "revision": GLINER2_REVISION,
        "files_sha256": digest,
        "weights_sha256": GLINER2_WEIGHTS_SHA256,
    }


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
        selection_sha256=CONTROL_SELECTION_SHA256,
    )
    control_cutoff = control["choice"]["threshold"]
    if (
        control_cutoff != 0.65
        or control["artifact_bytes"] != 154172536
        or control["artifact_sha256"] != CONTROL_ARTIFACT_SHA256
    ):
        raise ValueError("Control student differs from the locked development operating point")

    teacher_dir = work / TEACHER
    extract_checkpoint(args.teacher_v1, teacher_dir, TEACHER_V1_SHA256)
    teacher = load_gliner2_checkpoint(teacher_dir, archive_sha256=TEACHER_V1_SHA256)
    snapshot = published_gliner2_snapshot()
    published_evidence = verify_published_snapshot(snapshot)
    published = Gliner2Detector(published_snapshot=snapshot)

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
        PUBLISHED: published_evidence,
        CONTROL: {
            "artifact_sha256": control["artifact_sha256"],
            "artifact_bytes": control["artifact_bytes"],
            "selection_sha256": CONTROL_SELECTION_SHA256,
            "source_checkpoint_sha256": control_choice["checkpoint_sha256"],
        },
    }
    return models, evidence, full_sha256


def comparison(actual, floor):
    passed = actual is not None and floor is not None and actual >= floor
    return {"actual": actual, "minimum": floor, "verdict": "PASS" if passed else "FAIL"}


def scaled(ratio, measured):
    return None if measured is None else Fraction(ratio) * measured


def smart_rules():
    return {
        "source": "constants in pii_pseudonymizer.final_evaluation",
        "o1_teacher_v1_retention": O1_TEACHER_RECALL_RATIO,
        "o1_published_recall": {
            T1.stem: O1_T1_PUBLISHED_RECALL,
            FINAL.stem: f"{O1_PUBLISHED_RECALL_RATIO} of the same-run published recall",
        },
        "o1_swiss_recall": O1_SWISS_RECALL,
        "o2_character_precision": (
            f"{O2_PUBLISHED_PRECISION_RATIO} of the same-run published character precision"
        ),
    }


def check_release_settings(release):
    if release != RELEASE:
        raise ValueError("params.yaml release settings differ from the pinned paired release gate")


def final_rules(models):
    o1 = {}
    for dataset in (T1.stem, FINAL.stem):
        student = models[STUDENT]["scores"][dataset]["strict_recall"]
        teacher = models[TEACHER]["scores"][dataset]["strict_recall"]
        published = models[PUBLISHED]["scores"][dataset]["strict_recall"]
        published_floor = (
            Fraction(O1_T1_PUBLISHED_RECALL)
            if dataset == T1.stem
            else scaled(O1_PUBLISHED_RECALL_RATIO, published)
        )
        o1[dataset] = {
            "teacher_v1_retention": comparison(
                student / teacher if student is not None and teacher else None,
                Fraction(O1_TEACHER_RECALL_RATIO),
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
        scaled(
            O2_PUBLISHED_PRECISION_RATIO, models[PUBLISHED]["scores"][FINAL.stem]["char_precision"]
        ),
    )
    return {
        "o1_model_only": o1,
        "o1_swiss": {
            **comparison(swiss["recall"], Fraction(O1_SWISS_RECALL)),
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


def overall_verdict(rules):
    verdicts = [
        *(
            rule["verdict"]
            for dataset in rules["o1_model_only"].values()
            for rule in dataset.values()
        ),
        rules["o1_swiss"]["verdict"],
        rules["o2_character_precision"]["verdict"],
    ]
    return "FAIL" if "FAIL" in verdicts else "PASS"


def evaluate(args, work, start_attempt):
    started_at = datetime.now(UTC)
    start = perf_counter()
    commit = clean_commit()
    params_raw = (ROOT / "params.yaml").read_bytes()
    params = yaml.safe_load(params_raw)
    release = params["quality_gate"]["release"]
    check_release_settings(release)

    t1_path = ROOT / args.t1
    final_path = ROOT / FINAL
    manifest_path = ROOT / MANIFEST
    if any(paths_alias(manifest_path, path) for path in (final_path, t1_path)):
        raise ValueError("Holdout manifest aliases a test set")
    if paths_alias(t1_path, final_path):
        raise ValueError("T1 aliases T2-final")
    t1_raw = checked_bytes(t1_path, T1_SHA256)
    detectors, evidence, full_sha256 = verify_models(args, params["delivery"], work)
    t1 = parse_dataset(StringIO(t1_raw.decode("utf-8"), newline=None), t1_path)

    manifest_raw = manifest_path.read_bytes()
    pointer = _data_provenance(manifest_path.with_suffix(".json.dvc"))
    manifest_digest = new(
        pointer["dvc_hash_algorithm"], manifest_raw, usedforsecurity=False
    ).hexdigest()
    if pointer["dvc_path"] != MANIFEST.name or manifest_digest != pointer["dvc_hash"].lower():
        raise ValueError("Holdout manifest does not match its DVC pointer")
    expected = Holdout.from_json(manifest_raw, MANIFEST)
    final_raw = checked_bytes(final_path, FINAL_SHA256)
    attempt = start_attempt(commit)

    final = parse_dataset(StringIO(final_raw.decode("utf-8"), newline=None), FINAL)
    actual = Holdout.from_records({"id": row.id, "text": row.text} for row in final)
    if actual != expected:
        raise ValueError("Holdout manifest does not match the frozen T2-final rows")
    models = score_models(
        detectors, evidence, {T1.stem: t1, FINAL.stem: final}, Fraction(O1_SWISS_RECALL)
    )
    rules = final_rules(models)
    return {
        "schema_version": 3,
        "git_commit": commit,
        "allow_rerun": args.allow_rerun,
        "attempt": attempt,
        "started_at": started_at.isoformat(),
        "finished_at": datetime.now(UTC).isoformat(),
        "elapsed_seconds": perf_counter() - start,
        "runtime": {
            "cpu": cpu_name(),
            "architecture": platform.machine(),
            "python": platform.python_version(),
            "os": platform.system(),
            "threads": THREADS,
        },
        "datasets": {
            T1.stem: {"path": str(args.t1), "sha256": T1_SHA256},
            FINAL.stem: {"path": str(FINAL), "sha256": FINAL_SHA256},
        },
        "holdout_manifest": {
            "path": str(MANIFEST),
            "sha256": sha256(manifest_raw).hexdigest(),
            **pointer,
            "source_ids": len(actual.source_ids),
            "text_hashes": len(actual.text_sha256),
        },
        "params_sha256": sha256(params_raw).hexdigest(),
        "release_settings_provenance": release,
        "full_selection_sha256": full_sha256,
        "models": models,
        "smart_rules": smart_rules(),
        "rules": rules,
        "verdict": overall_verdict(rules),
    }


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def publish_bytes(path, raw):
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        pending = Path(stream.name)
        try:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            pending.replace(path)
            sync_directory(path.parent)
        finally:
            pending.unlink(missing_ok=True)


def json_bytes(record):
    return (json.dumps(record, default=str, indent=2) + "\n").encode("utf-8")


def record_attempt(args, commit, attempts, earlier, report):
    attempts.mkdir(exist_ok=True)
    sync_directory(attempts.parent)
    record = {
        "attempt_id": uuid4().hex,
        "git_commit": commit,
        "artifact_sha256": STUDENT_ARTIFACT_SHA256,
        "dataset_sha256": FINAL_SHA256,
        "started_at": datetime.now(UTC).isoformat(),
        "allow_rerun": args.allow_rerun,
        "previous_attempts": [
            {"path": str(path.relative_to(ROOT)), "sha256": sha256_file(path)} for path in earlier
        ],
    }
    if report.exists():
        raw = report.read_bytes()
        digest = sha256(raw).hexdigest()
        archive = attempts / f"report-{digest}.json"
        publish_bytes(archive, raw)
        record["previous_report"] = {
            "path": str(archive.relative_to(ROOT)),
            "sha256": digest,
        }
    evidence = attempts / f"attempt-{record['attempt_id']}.json"
    publish_bytes(evidence, json_bytes(record))
    return {**record, "path": str(evidence.relative_to(ROOT))}


def run(args):
    from fcntl import LOCK_EX, LOCK_NB, flock

    report = ROOT / REPORT
    lock = report.with_suffix(".lock")
    attempts = report.with_suffix(".attempts")
    guard_student_paths(report, report.parent, lock, attempts, repository=ROOT)
    report.parent.mkdir(exist_ok=True)
    sync_directory(report.parent.parent)
    with lock.open("a+b") as handle:
        try:
            flock(handle, LOCK_EX | LOCK_NB)
        except BlockingIOError as exc:
            raise FileExistsError("A final evaluation is already running") from exc
        if (report.exists() or report.is_symlink()) and not args.allow_rerun:
            raise FileExistsError(f"{REPORT} already exists. Use --allow-rerun to override.")
        earlier = sorted(attempts.glob("attempt-*.json"))
        if earlier and not args.allow_rerun:
            raise FileExistsError(
                f"A final evaluation attempt already started in {attempts.relative_to(ROOT)}. "
                "Use --allow-rerun to override."
            )
        guard_student_paths(*earlier, repository=ROOT)

        def start_attempt(commit):
            return record_attempt(args, commit, attempts, earlier, report)

        set_thread_variables()
        with TemporaryDirectory() as temp:
            result = evaluate(args, Path(temp), start_attempt)
        publish_bytes(report, json_bytes(result))
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--teacher-v1", type=Path, default=ROOT / "models/teacher-v1/model.tar.gz")
    parser.add_argument("--t1", type=Path, default=T1)
    for name, path in (
        ("full-selection", "student-full.json"),
        ("control-int8", "student-control-int8"),
        ("control-int8-selection", "student-control-int8.json"),
    ):
        parser.add_argument(f"--{name}", type=Path, default=ROOT / ".pipeline" / path)
    parser.add_argument("--allow-rerun", action="store_true", help="allow another recorded attempt")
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
