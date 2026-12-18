"""Write the raw predictions of one system on one SPY domain, one JSON line per text.

Every system keeps the labels and the cutoff it has in the report. Nothing is tuned on SPY.

    PYTHONPATH=src python scripts/diagnostics/spy/predict.py student sample/legal.jsonl \
        preds/student/legal.jsonl --student models/student/student-distilled-int8
"""

import argparse
import json
import time
from pathlib import Path

from pii_pseudonymizer import baselines
from pii_pseudonymizer.teacher_labels import POLICY31

SYSTEMS = ("published", "teacher-v2", "student", "control", "presidio", "privacy-filter")


def load(system: str, args):
    if system == "published":
        return baselines.load_gliner2()
    if system == "teacher-v2":
        return baselines.Gliner2Detector(
            checkpoint_dir=args.teacher_v2, labels=POLICY31, threshold=0.40
        )
    if system == "student":
        return baselines.Gliner2Detector(int8_dir=args.student, labels=POLICY31, threshold=0.40)
    if system == "control":
        return baselines.Gliner2Detector(int8_dir=args.control, labels=POLICY31, threshold=0.65)
    if system == "presidio":
        return baselines.load_presidio()
    return baselines.load_privacy_filter()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("system", choices=SYSTEMS)
    parser.add_argument("texts", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--teacher-v2", type=Path, help="unpacked teacher v2 checkpoint folder")
    parser.add_argument("--student", type=Path, help="delivered int8 student folder")
    parser.add_argument("--control", type=Path, help="gold-label control int8 folder")
    args = parser.parse_args()

    rows = [json.loads(line) for line in args.texts.open()]
    detector = load(args.system, args)
    print(args.system, detector.runtime, len(rows), "texts", flush=True)
    begin = time.perf_counter()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w") as sink:
        for n, row in enumerate(rows, 1):
            spans = [[s.start, s.end, s.label] for s in detector.detect(row["text"], lang="en")]
            sink.write(json.dumps({"id": row["id"], "spans": spans}) + "\n")
            if n % 100 == 0:
                print(n, f"{(time.perf_counter() - begin) / n:.2f} s/text", flush=True)


if __name__ == "__main__":
    main()
