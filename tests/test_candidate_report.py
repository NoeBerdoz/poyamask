import json
from dataclasses import asdict, replace
from fractions import Fraction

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
    assert result.selection_recall == Fraction(5, 12)
    assert result.weighted == report.Counts(Fraction(5, 3), 4, Fraction(10, 3), Fraction(14, 3))
    assert result.weighted.precision == Fraction(5, 7)
    assert result.by_label_group == {
        "Swiss": report.Recall(Fraction(4, 3), 2),
        "Other": report.Recall(Fraction(1, 3), 2),
    }
    assert result.lost == Fraction(7, 3)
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
    floors = report.Floors.from_references(
        _result("published", 80), _result("teacher", 80, public=100)
    )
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
    assert report.pick([fewer_losses, exact_tie], floors) == [fewer_losses, exact_tie]


def test_pick_tie_uses_selection_recall_when_kind_denominators_differ():
    best = _result("top", 80)
    other = _result("below", 80, precision=100)
    best.model.t2.by_kind.update(
        realistic=report.Counts(Fraction(60), Fraction(80)),
        planted=report.Counts(Fraction(20), Fraction(20)),
    )
    other.model.t2.by_kind.update(
        realistic=report.Counts(Fraction(62), Fraction(80)),
        planted=report.Counts(Fraction(18), Fraction(20)),
    )
    floors = report.Floors(Fraction(9, 10), Fraction(19, 20))
    assert best.model.t2.selection_recall == Fraction(7, 8)
    assert report.pick([best, other], floors) == [best]


def test_sweep_only_after_no_initial_pass_and_flags_drops_over_three_points():
    floors = report.Floors(Fraction(9, 10), Fraction(19, 20))
    fixed = _result("v1-fixed", 88, csv=98, plain=99)
    failing = _result("trial", 90, precision=89)
    passing = _result("trial", 90, threshold=0.55, csv=95, plain=95)
    verdict = report.choose([failing], [failing, passing], floors, fixed)
    assert verdict.swept
    assert verdict.leaders == [passing]
    assert verdict.slice_flags == {"trial @ 0.55": {"txt": Fraction(4, 100)}}

    verdict = report.choose([fixed], [passing], floors, fixed)
    assert not verdict.swept
    assert verdict.rows == [fixed]
    assert verdict.leaders == [fixed]

    verdict = report.choose([failing], [failing], floors)
    assert verdict.swept
    assert verdict.leaders == []


class _FixtureModel:
    architecture = "span"

    def __init__(self):
        self.calls = []

    def batch_extract(self, texts, *, threshold):
        self.calls.append((texts, threshold))
        entities = [
            {"start": 0, "end": 2, "confidence": 0.9},
            {"start": 3, "end": 5, "confidence": 0.52},
        ]
        return [{"entities": {"name": [e for e in entities if e["confidence"] >= threshold]}}]


class _FixtureDetector(report.Gliner2Detector):
    runtime = "fixture"

    def __init__(self, labels):
        self.labels = labels
        self.model = _FixtureModel()

    def detect_at(self, text, labels, threshold):
        entities = self.model.batch_extract([text], threshold=threshold)[0]["entities"]
        return [
            Span(entity["start"], entity["end"], label)
            for label, spans in entities.items()
            for entity in spans
        ]


def test_cli_uses_checkpoint_labels_and_replays_all_sweep_points(tmp_path, monkeypatch, capsys):
    t2, public = tmp_path / "t2.jsonl", tmp_path / "public.jsonl"
    rows = [
        {
            "id": name,
            "text": "AB CD",
            "kind": name,
            "source": "csv",
            "entities": [asdict(Span(0, 2, "NAME"))],
        }
        for name in ("realistic", "planted")
    ]
    t2.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
    public.write_text(json.dumps(rows[0]), encoding="utf-8")
    out = tmp_path / "out"

    published = _FixtureDetector(report.GLINER2_LABELS)
    # The teacher and fixture checkpoint use exactly the same labels as the target prompt.
    teacher = _FixtureDetector(report.TARGETS)
    checkpoint = _FixtureDetector(report.TARGETS)
    monkeypatch.setattr(
        report, "DETECTORS", {"gliner2": lambda: published, "teacher-v1": lambda: teacher}
    )
    monkeypatch.setattr(report, "set_thread_variables", lambda: None)

    model_dir = tmp_path / "checkpoint"

    def load_checkpoint(path):
        assert path == model_dir
        return checkpoint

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
            f"screen={model_dir}",
            "--report-only",
            f"mid={model_dir},targets,0.55",
        ]
    )
    result = json.loads((out / "candidate-report.json").read_text(encoding="utf-8"))
    assert checkpoint.model.calls == [(["AB CD"], 0.4)] * 3
    assert result["verdict"]["leaders"] == ["screen @ 0.5"]
    assert not result["verdict"]["swept"]
    assert result["results"][2]["labels"] == report.TARGETS
    assert result["results"][2]["model"]["t2_val"]["weighted"]["gold"] == "4/3"
    assert result["results"][2]["regex+model"]["public_val"]["gold"] == "1"
    assert result["results"][3]["model"]["public_val"]["precision"] == "1"
    assert "Leading candidate" in capsys.readouterr().out
    assert "| screen @ 0.5 |" in (out / "candidate-report.md").read_text(encoding="utf-8")
