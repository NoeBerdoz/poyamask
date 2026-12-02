"""Replay the scorer on the two allowed tuning sets. Cache offsets and labels only."""

import argparse
import json
from pathlib import Path

from pii_anonymizer.candidate_report import (
    DEFAULT_DATASET,
    GLINER2_LABELS,
    POLICY31,
    PUBLIC_DATASET,
    ValidationSets,
    load_gliner2_checkpoint,
    predict_at_thresholds,
    set_thread_variables,
)
from pii_anonymizer.evaluate import DETECTORS

OUT = Path(__file__).parent
CHECKPOINTS = {
    "v2": Path(".pipeline/teacher/612792cde2f8d4d6cc7abc58e561b086/final"),
    "screen": Path(".pipeline/screens/v1-fixed/final"),
}


def run(key):
    sets = ValidationSets(DEFAULT_DATASET, PUBLIC_DATASET, official=True)
    set_thread_variables()
    detector = (
        load_gliner2_checkpoint(CHECKPOINTS[key]) if key in CHECKPOINTS else DETECTORS["gliner2"]()
    )
    labels = GLINER2_LABELS if key == "card" else POLICY31
    cutoff = 0.50 if key == "card" else 0.40
    t2 = predict_at_thresholds(detector, sets.t2, labels, (cutoff,))[cutoff]
    sets.set_published(t2)
    print(f"{key}: T2-val inference complete", flush=True)
    public = predict_at_thresholds(detector, sets.public, labels, (cutoff,))[cutoff]
    result = sets.measure(key, labels, cutoff, detector.runtime, t2, public)
    csv = result.model.t2.by_format["csv"]
    recall = result.model.public
    counts = (csv.protected * 3, csv.gold * 3, recall.protected, recall.gold)
    print(f"{key}: CSV {counts[0]}/{counts[1]} thirds; public {counts[2]}/{counts[3]}", flush=True)
    expected = {"v2": (404, 459, 6214, 6870), "card": (421, 459, 5221, 6870)}
    if key in expected and counts != expected[key]:
        raise SystemExit(f"{key}: reproduction failed")
    predictions = {
        name: [[[s.start, s.end, s.label] for s in spans] for spans in cohort]
        for name, cohort in (("t2", t2), ("public", public))
    }
    (OUT / f"{key}.json").write_text(json.dumps({"counts": list(map(int, counts)), **predictions}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("model", choices=["v2", "card", "screen"])
    run(parser.parse_args().model)
