"""Prepare and time the four locked O3 points on the frozen T2-dev sample."""

import argparse
import json
import os
import platform
import re
from contextlib import nullcontext
from dataclasses import asdict
from fractions import Fraction
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from pii_pseudonymizer import delivery, operating_points
from pii_pseudonymizer.baselines import Gliner2Detector, disable_hf_telemetry
from pii_pseudonymizer.benchmark import (
    RUNS_PER_INPUT,
    WARMUP_CALLS,
    cpu_name,
    measure_latency,
    set_thread_variables,
)
from pii_pseudonymizer.evaluate import LATENCY_IDS, detect_example, read_ids
from pii_pseudonymizer.model_identity import files_digest, model_files
from pii_pseudonymizer.results import sha256_file
from pii_pseudonymizer.t2_holdout import guard_student_paths
from pii_pseudonymizer.teacher_labels import POLICY31

TEACHER = "fp32"
STUDENT = "student-int8"
TEACHER_POINTS = (TEACHER, "pruned", "pruned-int8")
POINTS = (*TEACHER_POINTS, STUDENT)
INT8_POINTS = ("pruned-int8", STUDENT)
MANIFEST = "manifest.json"
SAMPLE = "snippets.json"
SELECTION = "student-distilled-int8.json"
REFERENCE_CPU = "Intel Core i5-1130G7"
VERDICT = "student p95 ≤ 2/3 of the fp32 teacher p95"


def write_json(path, value):
    with path.open("x", encoding="utf-8") as output:
        json.dump(value, output, ensure_ascii=False, indent=2, allow_nan=False)
        output.write("\n")


def bundle_files(bundle):
    if bundle.is_symlink() or not bundle.is_dir():
        raise ValueError(f"Expected a bundle directory: {bundle}")
    files = {}
    for root, dirs, names in bundle.walk():
        for name in dirs + names:
            path = root / name
            relative = path.relative_to(bundle)
            if path.is_symlink():
                raise ValueError(f"Symlink in bundle: {relative}")
            if name in names:
                if not path.is_file():
                    raise ValueError(f"Expected a regular bundle file: {relative}")
                if relative.as_posix() != MANIFEST:
                    files[relative.as_posix()] = path
    return files


def point_files_digest(digests, point):
    prefix = point + "/"
    files = {
        path.removeprefix(prefix): bytes.fromhex(digest)
        for path, digest in digests.items()
        if path.startswith(prefix)
    }
    if not files:
        raise ValueError(f"No bundle files for {point}")
    return files_digest(files)


def development_snippets():
    import yaml

    from pii_pseudonymizer.latency_sample import LATENCY_TEXTS, latency_ids
    from pii_pseudonymizer.student_evaluation import T2_DEV, final_path
    from pii_pseudonymizer.student_selection import PARAMS
    from pii_pseudonymizer.subset import read_jsonl
    from pii_pseudonymizer.t2_holdout import paths_alias

    if final_path(T2_DEV.resolve()) or any(
        paths_alias(T2_DEV, path) for path in T2_DEV.parent.iterdir() if final_path(path)
    ):
        raise ValueError(f"{T2_DEV} aliases a final-set input")
    digest = sha256_file(T2_DEV)
    if digest != yaml.safe_load(PARAMS.read_bytes())["quality_gate"]["t2_dev_sha256"]:
        raise ValueError(f"{T2_DEV} differs from the frozen development set")
    rows = read_jsonl(T2_DEV)
    ids = read_ids(LATENCY_IDS)
    if len(ids) != LATENCY_TEXTS or ids != latency_ids(rows):
        raise ValueError("The O3 latency IDs differ from the frozen T2-dev sample")
    by_id = {row["id"]: row for row in rows}
    return digest, [
        {"id": key, "text": by_id[key]["text"], "lang": by_id[key].get("lang")} for key in ids
    ]


def prepare(args):
    from pii_pseudonymizer import o3_curve
    from pii_pseudonymizer.student import TEACHER_SHA256, TOKEN_SHA256, extract_checkpoint
    from pii_pseudonymizer.student_evaluation import locked_int8
    from pii_pseudonymizer.student_selection import FULL_PROFILES, full_choices, guard

    destination = args.bundle
    guard(
        destination,
        args.teacher_v2,
        args.full_selection,
        args.distilled_int8,
        args.distilled_int8_selection,
        o3_curve.TOKENS,
    )
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    student_files = model_files(args.distilled_int8)
    guard(*student_files)
    if destination.resolve().is_relative_to(args.distilled_int8.resolve()):
        raise ValueError("The bundle must be outside the distilled int8 folder")
    _, threshold = delivery.verify_delivery(
        args.distilled_int8, selection=args.distilled_int8_selection
    )
    raw = args.full_selection.read_bytes()
    full = json.loads(raw)
    profile = FULL_PROFILES[0]
    choice = full_choices(full)[profile]
    full_digest = sha256(raw).hexdigest()
    student = locked_int8(
        args.distilled_int8_selection,
        args.distilled_int8,
        profile,
        choice,
        full_digest,
        full["datasets"],
    )
    if sha256_file(o3_curve.TOKENS) != TOKEN_SHA256["full"]:
        raise ValueError("The O3 teacher points require the frozen full vocabulary")
    dev_digest, snippets = development_snippets()

    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as temp:
        staging = Path(temp)
        bundle = staging / "bundle"
        extract_checkpoint(args.teacher_v2, bundle / TEACHER, TEACHER_SHA256)
        curve_dir = staging / "curve"
        curve = o3_curve.build(
            bundle / TEACHER, curve_dir, o3_curve.TOKENS, archive_sha256=TEACHER_SHA256
        )
        for point in TEACHER_POINTS[1:]:
            (curve_dir / point).rename(bundle / point)
        for source in student_files:
            target = bundle / STUDENT / source.relative_to(args.distilled_int8)
            target.parent.mkdir(parents=True, exist_ok=True)
            copyfile(source, target)
        copyfile(args.distilled_int8_selection, bundle / SELECTION)
        write_json(bundle / SAMPLE, snippets)

        files = bundle_files(bundle)
        digests = {name: sha256_file(path) for name, path in files.items()}
        teacher_point = operating_points.resolve(
            TEACHER_SHA256, POLICY31, files_sha256=point_files_digest(digests, TEACHER)
        )
        student_point = operating_points.resolve(
            None,
            POLICY31,
            files_sha256=point_files_digest(digests, STUDENT),
            threshold=threshold,
        )
        manifest = {
            "format": 2,
            "source": {
                "t2_dev_sha256": dev_digest,
                "teacher_vocabulary_sha256": curve["tokens_sha256"],
                "full_selection_sha256": full_digest,
                "distilled_checkpoint_sha256": choice["checkpoint_sha256"],
                "distilled_int8_artifact_sha256": student["artifact_sha256"],
            },
            "operating_points": {
                **{point: teacher_point.provenance() for point in TEACHER_POINTS},
                STUDENT: student_point.provenance(),
            },
            "files_sha256": digests,
        }
        write_json(bundle / MANIFEST, manifest)
        size = (
            sum(path.stat().st_size for path in files.values()) + (bundle / MANIFEST).stat().st_size
        )
        bundle.rename(destination)
    return size


def read_bundle(bundle):
    files = bundle_files(bundle)
    manifest_path = bundle / MANIFEST
    guard_student_paths(bundle, manifest_path, *files.values(), repository=delivery.PARAMS.parent)
    manifest_raw = manifest_path.read_bytes()
    manifest = json.loads(manifest_raw)
    if manifest["format"] != 2:
        raise ValueError("Unsupported O3 bundle format")
    digests = manifest["files_sha256"]
    if files.keys() != digests.keys() or not {SAMPLE, SELECTION} <= files.keys():
        raise ValueError("Bundle file inventory differs from the manifest")
    for name, path in files.items():
        if name not in (SAMPLE, SELECTION) and name.split("/", 1)[0] not in POINTS:
            raise ValueError(f"Unexpected bundle file: {name}")
        if sha256_file(path) != digests[name]:
            raise ValueError(f"Bundle SHA-256 mismatch: {name}")

    points = manifest["operating_points"]
    if points.keys() != set(POINTS):
        raise ValueError("Bundle must contain the four O3 operating points")
    _, threshold = delivery.verify_delivery(bundle / STUDENT, selection=files[SELECTION])
    teacher = points[TEACHER]
    teacher_digest = point_files_digest(digests, TEACHER)
    archive = teacher["archive_sha256"]
    mapped = operating_points.MAPPING.get(archive)
    if not mapped or mapped.name != "v2-aug-run2-e1" or mapped.files_sha256 != teacher_digest:
        raise ValueError("Bundle fp32 point differs from the mapped v2 run 2 teacher")

    resolved = {}
    for point in POINTS:
        record = points[point]
        digest = point_files_digest(digests, point)
        expected = (
            operating_points.resolve(None, POLICY31, files_sha256=digest, threshold=threshold)
            if point == STUDENT
            else operating_points.resolve(archive, POLICY31, files_sha256=teacher_digest)
        )
        if record != expected.provenance() or record["prompts"] != POLICY31:
            raise ValueError(f"Invalid operating point: {point}")
        resolved[point] = expected

    snippets = json.loads(files[SAMPLE].read_bytes())
    if (
        len(snippets) != 30
        or len({row["id"] for row in snippets}) != 30
        or any(
            not isinstance(row["id"], str)
            or not row["id"]
            or not isinstance(row["text"], str)
            or not row["text"].strip()
            or (row["lang"] is not None and not isinstance(row["lang"], str))
            for row in snippets
        )
    ):
        raise ValueError("Expected 30 distinct latency snippets")
    return sha256(manifest_raw).hexdigest(), resolved, snippets


def o3_verdict(cpu, teacher_p95, student_p95):
    reference = bool(re.search(r"\bi5-1130G7\b", cpu, re.IGNORECASE))
    # Compare the exact decimal values serialized in the report.
    passed = 3 * Fraction(str(student_p95)) <= 2 * Fraction(str(teacher_p95))
    status = "PASS" if passed else "FAIL"
    machine = "reference laptop" if reference else f"non-reference CPU (reference: {REFERENCE_CPU})"
    return {
        "pass": passed,
        "reference_laptop": reference,
        "line": f"{cpu} ({machine}): {VERDICT}: {status}",
    }


def time_bundle(bundle):
    manifest_digest, settings_by_point, snippets = read_bundle(bundle)
    disable_hf_telemetry()
    import torch

    from pii_pseudonymizer.quantization import use_quantized_engine

    backend = torch.backends.quantized
    default_engine = backend.engine
    points = {}
    for point, settings in settings_by_point.items():
        print(f"Timing {point}", flush=True)
        folder = bundle / point
        if point in INT8_POINTS:
            detector = Gliner2Detector(int8_dir=folder, _operating_point=settings)
            policy = detector.model.quantization_runtime
            engine_context = use_quantized_engine(policy.engine)
        else:
            detector = Gliner2Detector(checkpoint_dir=folder, _operating_point=settings)
            engine_context = nullcontext()
        with engine_context as engine:
            latency = measure_latency(
                lambda row, detector=detector: detect_example(detector, row["text"], row["lang"]),
                snippets,
                text_of=lambda row: row["text"],
                warmup_per_input=True,
            )
        points[point] = {
            "operating_point": settings.provenance(),
            "runtime": detector.runtime,
            "quantized_engine": engine,
            **asdict(latency),
        }
        del detector

    cpu = cpu_name()
    return {
        "bundle_manifest_sha256": manifest_digest,
        "cpu": cpu,
        "os": platform.platform(),
        "machine": platform.machine(),
        "versions": {
            "python": platform.python_version(),
            "torch": str(torch.__version__),
            "gliner2": version("gliner2"),
            "transformers": version("transformers"),
        },
        "threads": {
            "intra_op": torch.get_num_threads(),
            "inter_op": torch.get_num_interop_threads(),
        },
        "torch_default_quantized_engine": default_engine,
        "latency_sample_ids": [row["id"] for row in snippets],
        "warmup_calls_per_snippet": WARMUP_CALLS,
        "timed_calls_per_snippet": RUNS_PER_INPUT,
        "points": points,
        "o3_speed": o3_verdict(cpu, points[TEACHER]["p95_ms"], points[STUDENT]["p95_ms"]),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="phase", required=True)
    build = commands.add_parser(
        "prepare", help="build a portable timing bundle on the source machine"
    )
    for name in ("teacher-v2", "full-selection", "distilled-int8", "distilled-int8-selection"):
        build.add_argument(f"--{name}", type=Path, required=True)
    run = commands.add_parser("time", help="verify and time a bundle in the target CPU runtime")
    for command in (build, run):
        command.add_argument("--bundle", type=Path, required=True)
    run.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    set_thread_variables()
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    try:
        if args.phase == "prepare":
            size = prepare(args)
            print(f"Wrote {args.bundle} ({size:,} bytes)", flush=True)
        else:
            if args.output.resolve().is_relative_to(args.bundle.resolve()):
                raise ValueError("Write the timing report outside the bundle")
            if args.output.exists() or args.output.is_symlink():
                raise FileExistsError(args.output)
            report = time_bundle(args.bundle)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            write_json(args.output, report)
            print(report["o3_speed"]["line"], flush=True)
            print(f"Wrote {args.output}", flush=True)
    except (ImportError, KeyError, OSError, RuntimeError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
