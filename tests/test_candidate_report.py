import json
from dataclasses import asdict, replace
from fractions import Fraction

import pytest

from pii_anonymizer import candidate_report as report
from pii_anonymizer.spans import Example, Span


def test_t2_weights_entity_char_and_loss_counts_before_aggregation():
    realistic = Example("r", "AB CD!", (Span(0, 2, "AVS"), Span(3, 5, "NAME")))
    variants = [
        Example(f"p{i}", "EF GH!", (Span(0, 2, "PHONE"), Span(3, 5, "DATE"))) for i in range(3)
    ]
    examples = [realistic, *variants]
    predictions = [[Span(0, 2, "x"), Span(5, 6, "x")], [Span(0, 6, "x")], [], []]
    slices = [report.RowSlice("realistic", "csv"), *[report.RowSlice("planted", "csv")] * 3]
    result = report.score_t2(examples, slices, predictions, [{0, 1}] * 4)

    assert result.by_kind["realistic"] == report.Counts(1, 2, 2, 3)
    assert result.by_kind["planted"] == report.Counts(
        Fraction(2, 3), 2, Fraction(4, 3), Fraction(5, 3)
    )
    assert result.weighted == result.by_format["csv"]
    assert result.weighted.recall == result.mean_kind_recall == Fraction(5, 12)
    assert result.weighted == report.Counts(Fraction(5, 3), 4, Fraction(10, 3), Fraction(14, 3))
    assert result.weighted.precision == Fraction(5, 7)
    assert result.by_label_group == {
        "Swiss": report.Recall(Fraction(4, 3), 2),
        "Other": report.Recall(Fraction(1, 3), 2),
    }
    assert result.lost == Fraction(7, 3)
    assert result.false_positive_chars_by_label == {"x": Fraction(4, 3)}
    assert result.by_format["txt"].recall is None
    assert result.by_format["txt"].precision is None


def _result(name, protected, *, precision=90, public=95, lost=5, threshold=0.5, csv=97, plain=96):
    kinds = {
        "realistic": report.Counts(Fraction(protected, 2), Fraction(50)),
        "planted": report.Counts(Fraction(protected, 2), Fraction(50)),
    }
    formats = {
        "csv": report.Counts(Fraction(csv), Fraction(100)),
        "txt": report.Counts(Fraction(plain), Fraction(100)),
    }
    scores = report.T2Scores(
        report.Counts(Fraction(protected), Fraction(100), Fraction(precision), Fraction(100)),
        kinds,
        formats,
        {},
        Fraction(lost),
    )
    mode = report.ModeScores(scores, report.Counts(Fraction(public), Fraction(100)))
    return report.Result(name, (), threshold, "fixture", mode, mode)


def test_pick_checks_exact_floors_then_recall_precision_and_losses():
    floors = report.Floors.from_teacher(_result("teacher", 80, public=100))
    assert floors == report.Floors(Fraction(9, 10), Fraction(19, 20))
    best = _result("best recall", 90)
    better_precision = _result("precision", 88, precision=91)
    fewer_losses = _result("losses", 88, precision=91, lost=4)
    outside_tie = _result("outside", Fraction(879, 10), precision=100, lost=0)
    bad_precision = _result("precision floor", 100, precision=Fraction(8999, 100))
    bad_public = _result("public floor", 100, public=Fraction(9499, 100))
    assert report.pick([best, bad_precision, bad_public], floors) == [best]
    assert report.pick([best, outside_tie, better_precision], floors) == [better_precision]
    assert report.pick([best, outside_tie, better_precision, fewer_losses], floors) == [
        fewer_losses
    ]
    exact_tie = replace(fewer_losses, name="exact tie")
    assert report.pick([fewer_losses, exact_tie], floors) == [fewer_losses]
    assert report.pick([exact_tie, fewer_losses], floors) == [exact_tie]


def test_pick_uses_pooled_recall_when_kind_denominators_differ():
    best = _result("top", 83)
    other = _result("below", 80, precision=100)
    best.model.t2.by_kind.update(
        realistic=report.Counts(Fraction(67), Fraction(80)),
        planted=report.Counts(Fraction(16), Fraction(20)),
    )
    other.model.t2.by_kind.update(
        realistic=report.Counts(Fraction(62), Fraction(80)),
        planted=report.Counts(Fraction(18), Fraction(20)),
    )
    floors = report.Floors(Fraction(9, 10), Fraction(19, 20))
    assert best.model.t2.mean_kind_recall < other.model.t2.mean_kind_recall
    assert report.pick([best, other], floors) == [best]


def test_pick_prefers_threshold_distance_before_declared_screen_order():
    floors = report.Floors(Fraction(9, 10), Fraction(19, 20))
    first_screen = _result("first", 90, threshold=0.60)
    nearer = _result("second", 90, threshold=0.55)
    equally_near = replace(first_screen, threshold=0.45)
    assert report.pick([first_screen, nearer], floors) == [nearer]
    assert report.pick([equally_near, nearer], floors) == [equally_near]


def test_sweep_applies_slice_exclusions_and_accepts_exactly_three_points():
    floors = report.Floors(Fraction(9, 10), Fraction(19, 20))
    fixed = _result("v1-fixed", 88, csv=98, plain=99)
    csv_drop = _result("trial", 90, csv=94)
    plain_drop = _result("trial", 90, threshold=0.55, csv=95, plain=95)
    passing = _result("trial", 80, threshold=0.65, csv=95, plain=96)
    verdict = report.choose([csv_drop], [csv_drop, plain_drop, passing], floors, fixed)
    assert verdict.swept
    assert verdict.leaders == [passing]
    assert verdict.slice_flags == {
        "trial @ 0.5": {"csv": Fraction(4, 100)},
        "trial @ 0.55": {"txt": Fraction(4, 100)},
    }

    verdict = report.choose([fixed], [passing], floors, fixed)
    assert not verdict.swept
    assert verdict.rows == [fixed]
    assert verdict.leaders == [fixed]

    verdict = report.choose([csv_drop], [plain_drop], floors, fixed)
    assert verdict.swept
    assert verdict.leaders == []

    verdict = report.choose([passing], [passing], floors)
    assert verdict.needs_fixed
    assert not verdict.swept
    assert verdict.leaders == []


def test_false_positives_use_predicted_labels_and_deduplicate_within_each_label():
    row = Example("r", "A B CD!", (Span(0, 3, "gold"),))
    predicted = [Span(2, 7, "x"), Span(5, 7, "x"), Span(3, 6, "y"), Span(0, 1, "z")]
    counts = {}
    report.add_false_positives(counts, row, predicted)
    assert counts == {"x": 3, "y": 2, "z": 0}


class _FixtureModel:
    architecture = "span"

    def __init__(self, false_positive_confidence):
        self.calls = []
        self.false_positive_confidence = false_positive_confidence

    def batch_extract(self, texts, *, threshold):
        self.calls.append((texts, threshold))
        entities = [
            {"start": 0, "end": 2, "confidence": 0.9},
            {"start": 3, "end": 5, "confidence": self.false_positive_confidence},
        ]
        return [{"entities": {"name": [e for e in entities if e["confidence"] >= threshold]}}]


class _FixtureDetector(report.Gliner2Detector):
    runtime = "fixture"

    def __init__(self, labels, false_positive_confidence=0.52):
        self.labels = labels
        self.model = _FixtureModel(false_positive_confidence)

    def detect_at(self, text, labels, threshold):
        entities = self.model.batch_extract([text], threshold=threshold)[0]["entities"]
        return [
            Span(entity["start"], entity["end"], label)
            for label, spans in entities.items()
            for entity in spans
        ]


@pytest.mark.parametrize(
    ("teacher_confidence", "screen_confidence", "selected_threshold"),
    [(0.52, 0.52, 0.50), (0.48, 0.62, 0.65)],
)
def test_cli_selects_at_half_or_sweeps_through_65(
    tmp_path, monkeypatch, capsys, teacher_confidence, screen_confidence, selected_threshold
):
    t2, public = tmp_path / "t2.jsonl", tmp_path / "public.jsonl"
    rows = [
        {
            "id": name,
            "text": "AB CD",
            "kind": name,
            "source": source,
            "entities": [asdict(Span(0, 2, "NAME"))],
        }
        for name, source in (("realistic", "csv"), ("planted", "txt"))
    ]
    t2.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
    public.write_text(json.dumps(rows[0]), encoding="utf-8")
    out = tmp_path / "out"

    published = _FixtureDetector(report.GLINER2_LABELS, 0.45)
    # The teacher and fixture checkpoint use exactly the same labels as the target prompt.
    teacher = _FixtureDetector(report.TARGETS, teacher_confidence)
    checkpoint = _FixtureDetector(report.TARGETS, screen_confidence)
    monkeypatch.setattr(
        report, "DETECTORS", {"gliner2": lambda: published, "teacher-v1": lambda: teacher}
    )
    monkeypatch.setattr(report, "set_thread_variables", lambda: None)

    model_dir = tmp_path / "checkpoint"
    second_dir = tmp_path / "other-checkpoint"
    other = _FixtureDetector(report.TARGETS, screen_confidence)

    def load_checkpoint(path):
        return {model_dir: checkpoint, second_dir: other}[path]

    monkeypatch.setattr(report, "load_gliner2_checkpoint", load_checkpoint)
    report.main(
        [
            "--t2-val",
            str(t2),
            "--public-val",
            str(public),
            "--out-dir",
            str(out),
            "--candidate",
            f"screen={model_dir},default,0.55",
            "--candidate",
            f"second={second_dir}",
            "--candidate",
            f"third={model_dir}",
            "--report-only",
            f"v1-fixed={model_dir}",
            "--report-only",
            f"mid={model_dir},targets,0.65",
        ]
    )
    result = json.loads((out / "candidate-report.json").read_text(encoding="utf-8"))
    assert checkpoint.model.calls == [(["AB CD"], 0.4)] * 3
    assert result["verdict"]["leaders"] == [f"screen @ {selected_threshold}"]
    swept = selected_threshold == 0.65
    assert result["verdict"]["swept"] is swept
    considered_thresholds = (0.40, 0.45, 0.50, 0.55, 0.60, 0.65) if swept else (0.50,)
    assert result["verdict"]["considered"] == [
        f"{name} @ {threshold}"
        for name in ("screen", "second", "third")
        for threshold in considered_thresholds
    ]
    assert result["floors"]["precision"] == ("1" if swept else "1/2")
    assert result["published_42_precision"] == "1"
    assert result["results"][2]["threshold"] == 0.55
    assert result["results"][2]["labels"] == report.TARGETS
    assert result["results"][2]["model"]["t2_val"]["weighted"]["gold"] == "4/3"
    assert result["results"][2]["regex+model"]["public_val"]["gold"] == "1"
    assert result["results"][2]["model"]["public_val"]["precision"] == ("1/2" if swept else "1")
    screen = next(
        row["model"]
        for row in result["results"]
        if row["name"] == "screen" and row["threshold"] == 0.5
    )
    assert screen["t2_val"]["false_positive_chars_by_label"] == {"name": "8/3"}
    assert screen["public_val"]["false_positive_chars_by_label"] == {"name": "2"}
    assert "Leading candidate" in capsys.readouterr().out
    assert "| screen @ 0.5 |" in (out / "candidate-report.md").read_text(encoding="utf-8")
