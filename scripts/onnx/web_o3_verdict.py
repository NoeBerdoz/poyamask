"""Check the web O3 speed records and apply the rule with the full recorded p95 values.

Part of the web channel results (docs/browser-detection.md, "Web channel results against the
SMART goals", rules of 10 December 2026). The web student passes if its p95 is at most two
thirds of the fp32 teacher's p95 in the same session, equality passing. The comparison uses
the exact values of the records (student × 3 ≤ teacher × 2 on the decimal values as written),
never rounded numbers.

Browser path: two records of the page's ?bench=approved mode (web/browser/app.js). Each must
be cross-origin isolated, with 4 threads, ONNX Runtime Web 1.31.1 and 300 calls, and carry the
expected model SHA-256. Native fallback: one record of scripts/onnx/latency.py at `basic`
with ONNX Runtime 1.32.0, holding the runs `web-student` and `teacher-fp32`.

Usage:
    python scripts/onnx/web_o3_verdict.py browser <student.json> <teacher.json> \
        --student-sha256 <sha> --teacher-sha256 <sha>
    python scripts/onnx/web_o3_verdict.py native <native.json>
"""

import argparse
import json
from decimal import Decimal
from pathlib import Path

CALLS = 300
THREADS = 4
ORT_WEB = "1.31.1"
ORT_NATIVE = "onnxruntime 1.32.0"


def _decimal(value) -> Decimal:
    return Decimal(repr(value)) if isinstance(value, float) else Decimal(value)


def _load(path: Path) -> dict:
    return json.loads(path.read_bytes(), parse_float=Decimal)


def check_browser(record: dict, sha256: str) -> list[str]:
    problems = []
    if "error" in record:
        problems.append(f"the page reported an error: {record['error']}")
        return problems
    expected = {
        "sha256": sha256,
        "crossOriginIsolated": True,
        "threads": THREADS,
        "ort": ORT_WEB,
        "calls": CALLS,
        "texts": 30,
    }
    for key, value in expected.items():
        if record.get(key) != value:
            problems.append(f"{key} is {record.get(key)!r}, expected {value!r}")
    return problems


def check_native(record: dict) -> list[str]:
    problems = []
    if record.get("graph_optimization") != "basic":
        problems.append("graph_optimization is not basic")
    if record.get("threads") != THREADS or record.get("texts") != 30:
        problems.append("threads or texts differ from 4 and 30")
    for name in ("onnxruntime web-student", "onnxruntime teacher-fp32"):
        run = record.get("runs", {}).get(name)
        if run is None:
            problems.append(f"no run {name}")
        elif run.get("calls") != CALLS or run.get("runtime") != ORT_NATIVE:
            problems.append(f"{name}: calls or runtime differ from 300 and {ORT_NATIVE}")
    return problems


def verdict(student_p95, teacher_p95) -> dict:
    student, teacher = _decimal(student_p95), _decimal(teacher_p95)
    passed = student * 3 <= teacher * 2
    return {
        "student_p95_ms": str(student),
        "teacher_p95_ms": str(teacher),
        "limit_ms": str(teacher * 2 / 3),
        "ratio": str(student / teacher),
        "verdict": "PASS" if passed else "FAIL",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="path", required=True)
    browser = sub.add_parser("browser")
    browser.add_argument("student", type=Path)
    browser.add_argument("teacher", type=Path)
    browser.add_argument("--student-sha256", required=True)
    browser.add_argument("--teacher-sha256", required=True)
    native = sub.add_parser("native")
    native.add_argument("record", type=Path)
    args = parser.parse_args()

    if args.path == "browser":
        student, teacher = _load(args.student), _load(args.teacher)
        problems = check_browser(student, args.student_sha256) + check_browser(
            teacher, args.teacher_sha256
        )
        p95 = (student.get("p95_ms"), teacher.get("p95_ms"))
    else:
        record = _load(args.record)
        problems = check_native(record)
        runs = record.get("runs", {})
        p95 = (
            runs.get("onnxruntime web-student", {}).get("p95_ms"),
            runs.get("onnxruntime teacher-fp32", {}).get("p95_ms"),
        )
    if problems:
        raise SystemExit("Not a valid run:\n- " + "\n- ".join(problems))
    print(json.dumps({"path": args.path, **verdict(*p95)}, indent=2))


if __name__ == "__main__":
    main()
