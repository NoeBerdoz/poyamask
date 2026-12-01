import json
import shutil
import tarfile
from dataclasses import asdict, replace
from fractions import Fraction
from hashlib import md5
from pathlib import Path

import pytest
import yaml

from pii_anonymizer import candidate_report as report
from pii_anonymizer import t2_dev_check as dev
from pii_anonymizer.spans import Example, Span
from pii_anonymizer.training_settings import settings_for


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
    floors = report.Floors(Fraction(9, 10), Fraction(19, 20))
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


def _validation_fixture(tmp_path, monkeypatch):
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
    monkeypatch.setattr(report, "DEFAULT_DATASET", t2)
    monkeypatch.setattr(report, "PUBLIC_DATASET", public)
    monkeypatch.setattr(
        report, "VALIDATION_SHA256", {p: report.sha256_file(p) for p in (t2, public)}
    )
    return t2, public


def _screen_fixture(tmp_path, name):
    run = tmp_path / name
    checks = {}
    for directory, archive, step in (
        ("final", "model.tar.gz", 6237),
        ("mid", "rows-10000.tar.gz", 1247),
    ):
        checkpoint = run / directory
        checkpoint.mkdir(parents=True)
        (checkpoint / "labels.json").write_text(json.dumps(report.TARGETS), encoding="utf-8")
        (checkpoint / "model.safetensors").write_text(f"{name} {step}", encoding="utf-8")
        with tarfile.open(run / archive, "w:gz") as packed:
            for path in sorted(checkpoint.iterdir()):
                packed.add(path, arcname=path.name)
        checks[archive] = {"sha256": report.sha256_file(run / archive), "step": step, "epoch": 1}
    checks["rows-10000.tar.gz"]["rows_seen"] = 10_000
    record = {
        "mode": "screen",
        "settings": {"run_profile": name, "epochs": 1, "rows": 50_000},
        "metrics": {"total_steps": 6237, "train_rows": 50_000},
        "model_sha256": checks["model.tar.gz"]["sha256"],
        "checkpoints": checks,
    }
    (run / "training.json").write_text(json.dumps(record), encoding="utf-8")
    return run


@pytest.mark.parametrize(
    "case",
    [
        "initial",
        "sweep",
        "unofficial",
        "missing",
        "report-only",
        "wrong-labels",
        "10k",
        "v1-legacy-10k",
        "v1-fixed-10k",
        "mismatch",
    ],
)
def test_cli_only_issues_verdict_for_complete_official_inputs(tmp_path, monkeypatch, capsys, case):
    _validation_fixture(tmp_path, monkeypatch)
    published = _FixtureDetector(report.GLINER2_LABELS, 0.45)
    teacher = _FixtureDetector(report.TARGETS, 0.48 if case == "sweep" else 0.52)
    screen = _FixtureDetector(report.TARGETS, 0.62 if case == "sweep" else 0.52)
    monkeypatch.setattr(
        report, "DETECTORS", {"gliner2": lambda: published, "teacher-v1": lambda: teacher}
    )
    monkeypatch.setattr(report, "set_thread_variables", lambda: None)
    substituted_control = {
        "v1-legacy-10k": "v1-legacy",
        "v1-fixed-10k": "v1-fixed",
    }.get(case)
    mid_control = _FixtureDetector(report.TARGETS, 0.48)

    def load_checkpoint(path):
        if path.name == "mid" and path.parent.name == substituted_control:
            return mid_control
        return screen

    monkeypatch.setattr(report, "load_gliner2_checkpoint", load_checkpoint)
    if case != "mismatch":
        precision = Fraction(1) if case == "sweep" else Fraction(1, 2)
        monkeypatch.setattr(report, "FROZEN_FLOORS", report.Floors(precision, Fraction(95, 100)))

    order = ("lora", "v1-fixed", "low-lr", "v1-legacy")
    out = tmp_path / "out"
    args = ["--out-dir", str(out)]
    if case != "unofficial":
        args += ["--official"]
    for name in order:
        if case == "missing" and name == "low-lr":
            continue
        run = _screen_fixture(tmp_path, name)
        use_mid = (case == "10k" and name == "lora") or name == substituted_control
        checkpoint = run / ("mid" if use_mid else "final")
        labels = "card" if case == "wrong-labels" and name == "v1-legacy" else "targets"
        extra_threshold = ",0.55" if name == "lora" else ""
        flag = "--report-only" if case == "report-only" and name == "v1-fixed" else "--candidate"
        args += [flag, f"{name}={checkpoint},{labels}{extra_threshold}"]
        args += ["--training-record", f"{name}={run / 'training.json'}"]
        if name == "lora":
            args += ["--report-only", f"lora-10k={run / 'mid'},targets"]

    if case == "mismatch":
        with pytest.raises(SystemExit) as error:
            report.main(args)
        assert error.value.code == 1
    else:
        report.main(args)
    result = json.loads((out / "candidate-report.json").read_text(encoding="utf-8"))
    markdown = (out / "candidate-report.md").read_text(encoding="utf-8")
    console = capsys.readouterr().out
    verdict = result["verdict"]
    assert result["published_42_precision"] == "1"
    assert "T2-dev informed" in markdown
    assert "before any screen was scored" in markdown
    assert "T2-final is the independent evaluation" in markdown

    if case in {"initial", "sweep"}:
        swept = case == "sweep"
        threshold = 0.65 if swept else 0.50
        considered = report.SWEEP if swept else (0.50,)
        assert verdict["official"] and verdict["swept"] is swept
        assert verdict["leaders"] == [f"lora @ {threshold}"]
        assert verdict["considered"] == [
            f"{name} @ {value}" for name in order for value in considered
        ]
        assert "Official screen verdict" in console
        assert screen.model.calls.count((["AB CD"], 0.4)) == 12
    else:
        assert not verdict["official"] and not verdict["swept"]
        assert not verdict["leaders"] and not verdict["considered"]
        assert (
            "Partial report. No official verdict." in markdown and "No official verdict" in console
        )
        assert "Leading candidate" not in console and "Hold the full run" not in console

    if case in {"missing", "report-only"}:
        assert "Missing --candidate entries" in console
    if case == "wrong-labels":
        assert "must use the 35 target labels" in console
    if case == "10k":
        assert "model archive differs from model.safetensors" in console
        assert any(row["name"] == "lora" for row in result["results"])
    if substituted_control:
        assert f"{substituted_control} cannot enter official selection" in console
        assert "model archive differs from model.safetensors" in console
        control = next(row for row in result["results"] if row["name"] == substituted_control)
        assert control["model"]["t2_val"]["weighted"]["precision"] == "1"
        assert f"| {substituted_control} @ 0.5 |" in markdown

    if substituted_control or case in {"unofficial", "report-only", "wrong-labels"}:
        assert result["v1_fixed_minus_legacy"] == {}
        assert "## Effect of the supervision fix" not in markdown
    else:
        assert result["v1_fixed_minus_legacy"]["T2-val weighted character precision"] == "0"
        assert "## Effect of the supervision fix" in markdown

    if case == "mismatch":
        assert result["floors"] == {"precision": "18173/21949", "public_recall": "10393/11450"}
        assert result["measured_teacher_floors"] == {"precision": "1/2", "public_recall": "19/20"}
        assert "measured 1/2, frozen 18173/21949" in console
        assert "measured 19/20, frozen 10393/11450" in console

    mid = next(row["model"] for row in result["results"] if row["name"] == "lora-10k")
    assert mid["t2_val"]["weighted"]["gold"] == "4/3"
    assert mid["t2_val"]["false_positive_chars_by_label"] == {"name": "8/3"}
    assert mid["public_val"]["false_positive_chars_by_label"] == {"name": "2"}


@pytest.mark.parametrize("alias", ["literal", "symlink", "hardlink", "named"])
def test_protected_validation_inputs_never_open(tmp_path, monkeypatch, alias):
    monkeypatch.chdir(tmp_path)
    protected = report.Path("data/test/t2-final-holdout.json")
    protected.parent.mkdir(parents=True)
    protected.write_text("synthetic fixture", encoding="utf-8")
    path = report.Path("other.jsonl")
    if alias == "literal":
        path = report.Path("data/test/t2-dev-override.jsonl")
    elif alias == "named":
        path = report.Path("scratch/Holdout_alias/public.jsonl")
    elif alias == "symlink":
        path.symlink_to(protected)
    else:
        path.hardlink_to(protected)

    def forbidden(_):
        pytest.fail("a validation input was opened before checking both paths")

    monkeypatch.setattr(report, "sha256_file", forbidden)
    monkeypatch.setattr(report, "load_dataset", forbidden)
    with pytest.raises(ValueError, match="Holdout paths"):
        report.ValidationSets(report.Path("valid.jsonl"), path)


def test_official_checks_default_paths_and_hash_before_scoring(tmp_path, monkeypatch):
    t2, public = _validation_fixture(tmp_path, monkeypatch)
    alt = tmp_path / "alt.jsonl"
    alt.symlink_to(public)

    def forbidden(_):
        pytest.fail("a validation input was read for scoring")

    monkeypatch.setattr(report, "load_dataset", forbidden)
    with pytest.raises(ValueError, match="requires the default validation path"):
        report.ValidationSets(t2, alt, official=True)
    public.write_text("wrong bytes", encoding="utf-8")
    with pytest.raises(ValueError, match="SHA-256 .* differs"):
        report.ValidationSets(t2, public, official=True)


@pytest.mark.parametrize(
    ("precision", "recall", "precision_source", "recall_source"),
    [
        (89, 96, report.PUBLISHED, report.TEACHER_31),
        (90, 95, report.TEACHER_31, report.TEACHER),
    ],
)
def test_round2_floors_take_exact_maxima_independently(
    precision, recall, precision_source, recall_source
):
    teacher = _result("teacher-31", 90, precision=precision, public=recall)
    terms = report.round2_floor_terms(teacher)
    assert terms["precision"].baseline == Fraction(37862, 42200)
    assert terms["public_recall"].baseline == Fraction(6564, 6870)
    assert terms["precision"].maximum_source == precision_source
    assert terms["public_recall"].maximum_source == recall_source
    assert report.RoundTwoDetails(terms, []).floors == report.Floors(
        max(Fraction(37862, 42200), Fraction(precision, 100)),
        Fraction(95, 100) * max(Fraction(6564, 6870), Fraction(recall, 100)),
    )


def test_prompt_comparison_keeps_removed_gold_types_and_tracks_separate_gains_and_losses(tmp_path):
    labels = ("company", "first_name", "time", "coordinates", "swift_bic_code")
    spans = [Span(start * 3, start * 3 + 2, label) for start, label in enumerate(labels)]
    rows = [
        {
            "id": kind,
            "kind": kind,
            "source": "csv",
            "text": "AB CD EF GH IJ",
            "entities": [asdict(span) for span in spans],
        }
        for kind in ("realistic", "planted")
    ]
    dataset = tmp_path / "validation.jsonl"
    dataset.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
    sets = report.ValidationSets(dataset, dataset)
    old = [[spans[0]], [spans[0]]]
    new = [[spans[1]], [spans[1], replace(spans[2], label="date")]]
    sets.set_published(old)
    original = sets.measure("screen-targets", report.TARGETS, 0.5, "fixture", old, old)
    policy31 = sets.measure("screen", report.POLICY31, 0.5, "fixture", new, new)

    for row in (original, policy31):
        assert row.model.t2.weighted.gold == Fraction(20, 3)
        assert row.model.public.gold == 10
    change = report.compare_prompts(sets.slices, original, policy31)
    assert change.weighted_gold_gained == Fraction(5, 3)
    assert change.weighted_gold_lost == Fraction(4, 3)
    assert change.weighted_recall == Fraction(1, 20)
    assert change.weighted_precision == 0
    assert change.public_recall == Fraction(1, 10)


class _Round2Detector(_FixtureDetector):
    def __init__(self, labels, policy31_confidence=0.52):
        super().__init__(labels)
        self.policy31_confidence = policy31_confidence
        self.prompts_and_thresholds = []

    def detect_at(self, text, labels, threshold):
        self.prompts_and_thresholds.append((tuple(labels), threshold))
        if labels == report.POLICY31 and self.policy31_confidence is None:
            return []
        self.model.false_positive_confidence = (
            self.policy31_confidence if labels == report.POLICY31 else 0.52
        )
        return super().detect_at(text, labels, threshold)


@pytest.mark.parametrize(
    "case",
    ["initial", "sweep", "missing", "10k", "wrong-prompts", "published", "teacher", "undefined-31"],
)
def test_official_round2_scores_frozen_configurations(tmp_path, monkeypatch, capsys, case):
    _validation_fixture(tmp_path, monkeypatch)
    published = _Round2Detector(report.GLINER2_LABELS)
    teacher = _Round2Detector(report.TARGETS, {"sweep": 0.48, "undefined-31": None}.get(case, 0.52))
    screen = _Round2Detector(report.TARGETS, 0.62 if case == "sweep" else 0.52)
    monkeypatch.setattr(
        report, "DETECTORS", {"gliner2": lambda: published, "teacher-v1": lambda: teacher}
    )
    monkeypatch.setattr(report, "set_thread_variables", lambda: None)
    monkeypatch.setattr(report, "load_gliner2_checkpoint", lambda _: screen)
    monkeypatch.setattr(report, "FROZEN_TEACHER_35_RECALL", Fraction(1))
    monkeypatch.setattr(
        report,
        "FROZEN_PUBLISHED_42_PRECISION",
        Fraction(3, 4) if case == "published" else Fraction(1, 2),
    )
    monkeypatch.setattr(
        report,
        "FROZEN_FLOORS",
        report.Floors(Fraction(3, 4) if case == "teacher" else Fraction(1, 2), Fraction(95, 100)),
    )

    order = ("low-lr", "v1-legacy", "lora", "v1-fixed")
    out = tmp_path / "out"
    args = ["--out-dir", str(out), "--official-round2"]
    for name in order:
        if case == "missing" and name == "v1-fixed":
            continue
        run = _screen_fixture(tmp_path, name)
        checkpoint = run / ("mid" if case == "10k" and name == "lora" else "final")
        label_option = "" if name == "lora" else ",policy31"
        if case == "wrong-prompts" and name == "v1-fixed":
            label_option = ",targets"
        args += ["--candidate", f"{name}={checkpoint}{label_option}"]
        args += ["--training-record", f"{name}={run / 'training.json'}"]

    if case in {"published", "teacher", "undefined-31"}:
        with pytest.raises(SystemExit) as error:
            report.main(args)
        assert error.value.code == 1
    else:
        report.main(args)
    payload = json.loads((out / report.JSON_REPORT).read_text(encoding="utf-8"))
    markdown = (out / report.MARKDOWN_REPORT).read_text(encoding="utf-8")
    console = capsys.readouterr().out
    verdict = payload["verdict"]
    results = {(row["name"], row["threshold"]): row for row in payload["results"]}
    assert set(published.prompts_and_thresholds) == {
        (tuple(labels), 0.50) for labels in (report.GLINER2_LABELS, report.TARGETS, report.POLICY31)
    }
    assert set(teacher.prompts_and_thresholds) == {
        (tuple(labels), 0.50) for labels in (report.TARGETS, report.POLICY31)
    }

    pairs = payload["round2"]["paired_prompt_changes"]
    assert [(pair["original"], pair["policy31"]) for pair in pairs[:3]] == [
        (report.TEACHER, report.TEACHER_31),
        (report.PUBLISHED_TARGETS, report.PUBLISHED_31),
        (report.PUBLISHED, report.PUBLISHED_31),
    ]
    assert "## Round 2 provenance" in markdown
    assert "after inspection of Round 1 false-positive" in markdown
    assert "T2-val scores are tuning results" in markdown
    assert "Only T2-final provides an unbiased evaluation" in markdown
    assert "## Round 2 selection floors" in markdown

    if case in {"initial", "sweep"}:
        chosen = 0.50 if case == "initial" else 0.65
        assert verdict["official"]
        assert verdict["swept"] is (case == "sweep")
        assert verdict["leaders"] == [f"low-lr @ {chosen}"]
        assert len(pairs) == 7
        assert payload["floors"] == {
            "precision": "1/2" if case == "initial" else "1",
            "public_recall": "19/20",
        }
        for name in order:
            assert results[(f"{name}-targets", 0.50)]["labels"] == report.TARGETS
            for threshold in report.SWEEP:
                assert results[(name, threshold)]["labels"] == report.POLICY31
        assert screen.model.calls.count((["AB CD"], 0.40)) == 12
        assert payload["v1_fixed_minus_legacy"]["T2-val weighted character precision"] == "0"
    else:
        assert not verdict["official"] and not verdict["leaders"] and not verdict["swept"]
        assert "No official verdict" in console
        if case == "missing":
            assert "Missing --candidate entries: v1-fixed" in console
        elif case == "10k":
            assert "lora cannot enter official selection" in console
            assert "model archive differs from model.safetensors" in console
            assert ("lora", 0.50) in results and ("lora-targets", 0.50) not in results
        elif case == "wrong-prompts":
            assert "v1-fixed cannot enter official selection" in console
            assert "must use the 31 policy31 prompts" in console
        elif case == "published":
            assert "Published-42 precision measured 1/2, frozen 3/4." in console
        elif case == "undefined-31":
            assert payload["floors"] is None
            assert "Teacher v1 with policy31 has an undefined floor term" in console
        else:
            assert "Teacher v1 reference disagrees with the frozen floors" in console


def test_round3_ties_use_epoch_before_frozen_recipe_order():
    floors = report.Floors(Fraction(9, 10), Fraction(19, 20))
    fixed_e2 = _result("v1-fixed-e2", 90)
    lora_e1 = _result("lora-e1", 90)
    low_lr_e1 = _result("low-lr-e1", 90)
    assert report.pick([fixed_e2, low_lr_e1, lora_e1], floors, full_run=True) == [lora_e1]
    fixed_closer = replace(fixed_e2, threshold=0.5)
    lora_farther = replace(lora_e1, threshold=0.55)
    assert report.pick([lora_farther, fixed_closer], floors, full_run=True) == [fixed_closer]


def test_round3_format_guard_uses_frozen_round2_recalls():
    assert report.ROUND3_SLICE_RECALL == {"csv": Fraction(314, 459), "txt": Fraction(89, 102)}
    floors = report.Floors(Fraction(9, 10), Fraction(19, 20))
    permissive_full_run = _result("v1-fixed-e1", 80, csv=10, plain=10)
    low_csv = _result("lora-e1", 95, csv=65, plain=85)
    low_plain = _result("low-lr-e1", 96, csv=66, plain=84)
    exact_boundary = _result(
        "v1-fixed-e2",
        81,
        csv=100 * report.ROUND3_SLICE_RECALL["csv"] - 3,
        plain=100 * report.ROUND3_SLICE_RECALL["txt"] - 3,
    )
    verdict = report.choose(
        [low_csv, low_plain, exact_boundary], [], floors, permissive_full_run, full_run=True
    )
    assert verdict.leaders == [exact_boundary]
    assert verdict.slice_flags == {
        "lora-e1 @ 0.5": {"csv": Fraction(314, 459) - Fraction(65, 100)},
        "low-lr-e1 @ 0.5": {"txt": Fraction(89, 102) - Fraction(84, 100)},
    }


REMOVE_SETTING = object()


def test_round3_expected_settings_reject_later_profile_changes(tmp_path, monkeypatch):
    params = yaml.safe_load((Path(__file__).resolve().parents[1] / "params.yaml").read_bytes())
    params["training"]["batch_size"] = 8
    (tmp_path / "params.yaml").write_text(yaml.safe_dump(params), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError, match="params.yaml does not match the frozen Round 3 settings"):
        report.round3_expected_settings("v1-fixed")


def _full_run_fixture(
    tmp_path, recipe, setting_change=None, *, launch_settings=None, job_region=None
):
    run = tmp_path / recipe
    checkpoints = {}
    for epoch, directory, archive, step in (
        (1, "epoch-1", "epoch-1.tar.gz", 6237),
        (2, "final", "model.tar.gz", 12474),
    ):
        checkpoint = run / directory
        checkpoint.mkdir(parents=True)
        (checkpoint / "labels.json").write_text(json.dumps(report.TARGETS), encoding="utf-8")
        (checkpoint / "model.safetensors").write_text(f"{run} {epoch}", encoding="utf-8")
        with tarfile.open(run / archive, "w:gz") as packed:
            for path in sorted(checkpoint.iterdir()):
                packed.add(path, arcname=path.name)
        checkpoints[archive] = {
            "sha256": report.sha256_file(run / archive),
            "step": step,
            "epoch": epoch,
        }
    params = yaml.safe_load((Path(__file__).resolve().parents[1] / "params.yaml").read_bytes())
    settings = (
        settings_for(params, "full", recipe)
        | {
            "rows": 50_000,
            "data_md5": "6bd031a7829dc8913c41b4a21d889c11",
            "machine": "l4",
            "scheduling_strategy": "STANDARD",
        }
        | (launch_settings or {})
    )
    if setting_change is not None:
        field, value = setting_change
        if value is REMOVE_SETTING:
            del settings[field]
        elif field == "lora":
            settings["lora"]["lr"] = value
        else:
            settings[field] = value
    record = {
        "mode": "full",
        "settings": settings,
        "metrics": {"total_steps": 12474, "train_rows": 50_000},
        "model_sha256": checkpoints["model.tar.gz"]["sha256"],
        "epoch_1": checkpoints["epoch-1.tar.gz"],
        "checkpoints": checkpoints,
    }
    if job_region is not None:
        record["job"] = f"projects/123/locations/{job_region}/customJobs/456"
    (run / "training.json").write_text(json.dumps(record), encoding="utf-8")
    return run


ROUND3_SETTING_CHANGES = {
    "base-model-mismatch": ("v1-fixed", "base_model", "fastino/gliner2-base-v1"),
    "model-revision-mismatch": ("v1-fixed", "model_revision", "0" * 40),
    "batch-size-mismatch": ("v1-fixed", "batch_size", 8),
    "gradient-accumulation-mismatch": ("v1-fixed", "gradient_accumulation_steps", 1),
    "scheduling-mismatch": ("v1-fixed", "scheduling_strategy", "UNSUPPORTED"),
    "region-mismatch": ("v1-fixed", "region", "asia-east1"),
    "flex-batch-mismatch": ("v1-fixed", "batch_size", 8),
    "missing-setting": ("v1-fixed", "checkpoint_rows", REMOVE_SETTING),
    "extra-setting": ("v1-fixed", "unexpected_setting", True),
    "seed-mismatch": ("v1-fixed", "seed", 2),
    "data-mismatch": ("v1-fixed", "data_md5", "0" * 32),
    "row-count-mismatch": ("v1-fixed", "rows", 49_999),
    "epoch-count-mismatch": ("v1-fixed", "epochs", 1),
    "recipe-mismatch": ("v1-fixed", "recipe", "lora"),
    "encoder-rate-mismatch": ("low-lr", "encoder_lr", 1e-5),
    "task-rate-mismatch": ("v1-fixed", "task_lr", 1e-4),
    "adapter-rate-mismatch": ("lora", "lora", 2e-4),
    "supervision-mismatch": ("v1-fixed", "supervision", "all_targets"),
    "machine-mismatch": ("v1-fixed", "machine", "t4"),
}


@pytest.mark.parametrize(
    "case",
    [
        "initial",
        "mixed-launches",
        "sweep",
        "fallback",
        "missing",
        "missing-files",
        "swapped",
        "mixed-runs",
        "wrong-prompts",
        "job-region-mismatch",
        "published-mismatch",
        "teacher35-mismatch",
        "teacher31-precision",
        "teacher31-recall",
        *ROUND3_SETTING_CHANGES,
    ],
)
def test_official_round3_checks_full_run_epochs_and_references(tmp_path, monkeypatch, capsys, case):
    _validation_fixture(tmp_path, monkeypatch)
    published = _Round2Detector(report.GLINER2_LABELS)
    teacher = _Round2Detector(report.TARGETS, 0.48)
    confidence = {"fallback": 0.9, "sweep": 0.62}.get(case, 0.48)
    checkpoint = _Round2Detector(report.TARGETS, confidence)
    changed_epoch = _Round2Detector(report.TARGETS, 0.52)
    monkeypatch.setattr(
        report, "DETECTORS", {"gliner2": lambda: published, "teacher-v1": lambda: teacher}
    )
    monkeypatch.setattr(report, "set_thread_variables", lambda: None)

    def load_checkpoint(path):
        assert path.is_dir()
        if case == "initial" and path.parent.name == "v1-fixed" and path.name == "final":
            return changed_epoch
        return checkpoint

    monkeypatch.setattr(report, "load_gliner2_checkpoint", load_checkpoint)
    monkeypatch.setattr(
        report,
        "FROZEN_PUBLISHED_42_PRECISION",
        Fraction(3, 4) if case == "published-mismatch" else Fraction(1, 2),
    )
    monkeypatch.setattr(
        report,
        "FROZEN_FLOORS",
        report.Floors(
            Fraction(3, 4) if case == "teacher35-mismatch" else Fraction(1, 2), Fraction(95, 100)
        ),
    )
    monkeypatch.setattr(
        report,
        "FROZEN_TEACHER_31_PRECISION",
        Fraction(3, 4) if case == "teacher31-precision" else Fraction(1),
    )
    monkeypatch.setattr(
        report,
        "FROZEN_TEACHER_31_RECALL",
        Fraction(9, 10) if case == "teacher31-recall" else Fraction(1),
    )
    floor = Fraction(1) if case in {"sweep", "fallback"} else Fraction(1, 2)
    monkeypatch.setattr(report, "ROUND3_FLOORS", report.Floors(floor, Fraction(95, 100)))

    out = tmp_path / "out"
    args = ["--out-dir", str(out), "--official-round3"]
    changed_recipe, field, value = ROUND3_SETTING_CHANGES.get(case, (None, None, None))
    mixed_launches = {
        "v1-fixed": (
            {"scheduling_strategy": "FLEX_START", "max_wait_seconds": 86_400},
            "europe-west4",
        ),
        "lora": ({"region": "us-central1"}, "us-central1"),
        "low-lr": ({"scheduling_strategy": "FLEX_START", "queue_wait_seconds": 0}, "europe-west1"),
    }
    for recipe in reversed(report.FULL_RUN_RECIPES):
        setting_change = (field, value) if recipe == changed_recipe else None
        launch_settings, job_region = (None, None)
        if case in {"mixed-launches", "flex-batch-mismatch"}:
            launch_settings, job_region = mixed_launches[recipe]
        if case == "job-region-mismatch" and recipe == "v1-fixed":
            job_region = "asia-east1"
        run = _full_run_fixture(
            tmp_path, recipe, setting_change, launch_settings=launch_settings, job_region=job_region
        )
        for epoch in (2, 1):
            name = f"{recipe}-e{epoch}"
            if case == "missing" and name == "low-lr-e2":
                continue
            actual_epoch = 3 - epoch if case == "swapped" and recipe == "lora" else epoch
            directory = "epoch-1" if actual_epoch == 1 else "final"
            checkpoint_run = run
            if case == "mixed-runs" and name == "lora-e1":
                checkpoint_run = _full_run_fixture(tmp_path / "duplicate", recipe)
            path = checkpoint_run / directory
            if case == "missing-files" and name == "low-lr-e2":
                path /= "missing-directory"
            prompt = "targets" if case == "wrong-prompts" and name == "lora-e1" else "policy31"
            args += ["--candidate", f"{name}={path},{prompt}"]
            args += ["--training-record", f"{name}={checkpoint_run / 'training.json'}"]

    if case in {
        "published-mismatch",
        "teacher35-mismatch",
        "teacher31-precision",
        "teacher31-recall",
    }:
        with pytest.raises(SystemExit) as error:
            report.main(args)
        assert error.value.code == 1
    else:
        report.main(args)
    payload = json.loads((out / report.JSON_REPORT).read_text(encoding="utf-8"))
    markdown = (out / report.MARKDOWN_REPORT).read_text(encoding="utf-8")
    console = capsys.readouterr().out
    verdict = payload["verdict"]
    details = payload["round3"]
    assert "extension to two epochs was decided after Round 2" in markdown
    assert "tuning results. Only T2-final" in markdown
    assert "## Paired epoch changes" in markdown
    assert details["fixed_slice_reference"]["weighted_recall"] == {
        "csv": "314/459",
        "txt": "89/102",
    }
    assert set(published.prompts_and_thresholds) == {(tuple(report.GLINER2_LABELS), 0.50)}
    assert set(teacher.prompts_and_thresholds) == {
        (tuple(labels), 0.50) for labels in (report.TARGETS, report.POLICY31)
    }

    if case in {"initial", "mixed-launches", "sweep", "fallback"}:
        assert verdict["official"] and verdict["checked_slices"]
        assert verdict["swept"] is (case in {"sweep", "fallback"})
        assert len(details["paired_epoch_changes"]) == 18
        assert {
            (row["name"], row["threshold"])
            for row in payload["results"]
            if row["name"] in report.FULL_RUN_ORDER
        } == {(name, threshold) for name in report.FULL_RUN_ORDER for threshold in report.SWEEP}
        if case == "fallback":
            assert not verdict["leaders"]
            assert details["round2_winner_for_t2_dev_check"] == {
                "candidate": "v1-fixed",
                "prompts": "policy31",
                "threshold": 0.40,
            }
            assert "No full-run checkpoint qualifies." in console
            assert (
                "the Round 2 v1-fixed screen with policy31 at 0.40 to the single T2-dev check"
                in markdown
            )
            assert "Leading candidate" not in console
        else:
            threshold = 0.65 if case == "sweep" else 0.50
            assert verdict["leaders"] == [f"v1-fixed-e1 @ {threshold}"]
            assert "the single T2-dev check" in console
            assert "round2_winner_for_t2_dev_check" not in details
        if case == "initial":
            pair = next(
                pair
                for pair in details["paired_epoch_changes"]
                if pair["recipe"] == "v1-fixed" and pair["threshold"] == 0.50
            )
            assert pair["weighted_precision"] == "-1/2"
    else:
        assert not verdict["official"] and not verdict["leaders"] and not verdict["swept"]
        assert "No official verdict" in console
        assert "round2_winner_for_t2_dev_check" not in details
        if case == "missing":
            assert "Missing --candidate entries: low-lr-e2." in console
        elif case == "missing-files":
            assert "detector file is missing" in console
        elif case == "swapped":
            assert "lora-e1 cannot enter official selection" in console
            assert "lora-e2 cannot enter official selection" in console
            assert "model archive differs from model.safetensors" in console
        elif case == "mixed-runs":
            assert "both epochs must come from the same full run" in console
        elif case == "wrong-prompts":
            assert "must use the 31 policy31 prompts in order" in console
        elif case == "job-region-mismatch":
            assert "Launch setting region is 'asia-east1'" in console
        elif changed_recipe:
            for epoch in (1, 2):
                name = f"{changed_recipe}-e{epoch}"
                assert any(
                    name in reason and f"setting {field}" in reason
                    for reason in verdict["partial_reasons"]
                )
                assert all(row["name"] != name for row in payload["results"])
        elif case == "published-mismatch":
            assert "Published-42 precision measured 1/2, frozen 3/4." in console
        elif case == "teacher35-mismatch":
            assert "Teacher v1 reference disagrees with the frozen floors" in console
        else:
            assert "Teacher v1 with policy31 disagrees with Round 2" in console


@pytest.fixture
def promotion_inputs(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    screen = _screen_fixture(tmp_path / "screens", report.V1_FIXED)
    monkeypatch.setattr(dev, "SCREEN_SHA256", report.sha256_file(screen / "model.tar.gz"))

    def record(uid, text, end, **metadata):
        return {"id": uid, "text": text, "entities": [asdict(Span(0, end, "company"))], **metadata}

    def write(path, *rows):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")

    write(
        dev.T2_DEV,
        record("csv", "A B", 3, source="csv", kind="realistic"),
        record("txt", "TEST", 4, source="txt", kind="planted"),
    )
    t1, swiss = dev.AUX_DATASETS
    write(t1, record("t1", "T1", 2))
    write(swiss, record("swiss", "CH", 2))
    monkeypatch.setattr(dev, "AUX_DATASETS", {p: report.sha256_file(p) for p in (t1, swiss)})
    dev.PARAMS.write_text(
        yaml.safe_dump({"quality_gate": {"t2_dev_sha256": report.sha256_file(dev.T2_DEV)}}),
        encoding="utf-8",
    )
    pointer = dev.T2_DEV.with_suffix(".jsonl.dvc")
    pointer.write_text(
        yaml.safe_dump(
            {
                "outs": [
                    {
                        "hash": "md5",
                        "md5": md5(dev.T2_DEV.read_bytes()).hexdigest(),
                        "path": dev.T2_DEV.name,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    return screen, t1, swiss, pointer


@pytest.mark.parametrize("miss_t1", [False, True])
def test_t2_dev_check_scores_once_with_locked_inputs(
    promotion_inputs, monkeypatch, capsys, miss_t1
):
    screen, _, _, _ = promotion_inputs
    calls = []

    class Detector:
        runtime = "synthetic"

        def detect_at(self, text, labels, threshold):
            assert labels == report.POLICY31
            assert threshold == 0.40
            calls.append(text)
            if text == "A B":
                return [Span(0, 1, "city"), Span(2, 3, "date")]
            if miss_t1 and text == "T1":
                return []
            return [Span(0, len(text), "city")]

    class Regex:
        def detect(self, text):
            return [Span(0, 2, "RULE")] if text == "T1" else []

    def load(checkpoint):
        assert checkpoint == screen / "final"
        return Detector()

    monkeypatch.setattr(dev, "load_gliner2_checkpoint", load)
    monkeypatch.setattr(dev, "load_regex", Regex)
    monkeypatch.setattr(dev, "set_thread_variables", lambda: None)
    out = Path("reports")
    argv = ["--out-dir", str(out), "--screen-dir", str(screen)]
    dev.main(argv)
    assert calls == ["A B", "TEST", "T1", "CH"]
    payload = json.loads((out / dev.JSON_REPORT).read_text())
    verdict = "NO PROMOTION" if miss_t1 else "PROMOTE"
    assert payload["verdict"] == verdict
    assert payload["candidate"]["archive_sha256"] == dev.SCREEN_SHA256
    assert [gate["passed"] for gate in payload["gates"]] == [True, True, not miss_t1, True]
    assert payload["scores"]["model"]["t2-dev"]["protected"] == "2"
    assert payload["scores"]["model"]["t1-openpii-1m"]["gold"] == "1"
    assert payload["scores"]["regex+model"]["t1-openpii-1m"]["recall"] == "1"
    assert payload["t2_dev_by_format"]["model"]["csv"]["correct_chars"] == "2"
    assert payload["t2_dev_by_format"]["model"]["txt"]["protected"] == "1"
    assert not payload["published_comparison"]["passed"]
    assert f"**{verdict}**" in (out / dev.MARKDOWN_REPORT).read_text()
    assert verdict in capsys.readouterr().out.splitlines()

    monkeypatch.setattr(dev, "verify_datasets", lambda: pytest.fail("verified twice"))
    with pytest.raises(SystemExit) as result:
        dev.main(argv)
    assert result.value.code == 2
    assert "report already exists" in capsys.readouterr().err
    assert calls == ["A B", "TEST", "T1", "CH"]


def test_t2_dev_exact_floors_and_secondary_comparison():
    t2 = report.Counts(*map(Fraction, (980, 1080, 12064, 13072)))
    model = {
        "t2-dev": t2,
        "t1-openpii-1m": report.Counts(Fraction(95), Fraction(100)),
        "t1-swiss": report.Counts(Fraction(94), Fraction(100)),
    }
    gates, secondary = dev.promotion_checks(model)
    assert all(gate["passed"] for gate in gates)
    assert secondary

    t2.protected = Fraction(960)
    gates, secondary = dev.promotion_checks(model)
    assert [gate["passed"] for gate in gates] == [False, True, True, True]
    assert secondary
    t2.protected = Fraction(959)
    assert not dev.promotion_checks(model)[1]

    t2.protected = Fraction(980)
    t2.correct_chars -= 1
    gates, secondary = dev.promotion_checks(model)
    assert [gate["passed"] for gate in gates] == [True, False, True, True]
    assert not secondary


@pytest.mark.parametrize(
    "option", ["--candidate", "--training-record", "--t2-val", "--threshold", "--prompts"]
)
def test_t2_dev_check_refuses_configuration_overrides(monkeypatch, capsys, option):
    monkeypatch.setattr(dev, "run_check", lambda *_: pytest.fail("accepted an override"))
    with pytest.raises(SystemExit) as result:
        dev.main(["--out-dir", "reports", "--screen-dir", "screen", option, "substitute"])
    assert result.value.code == 2
    assert "unrecognized arguments" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("changed", "message"),
    [
        ("t2-dev", "SHA-256 of .*t2-dev"),
        ("t1", "SHA-256 of .*t1-openpii-1m"),
        ("swiss", "SHA-256 of .*t1-swiss"),
        ("pointer", "MD5 of .*t2-dev"),
        ("unpacked", "model archive differs"),
        ("paired-screen", "differs from the locked v1-fixed checkpoint"),
    ],
)
def test_t2_dev_check_refuses_substitutions_before_loading(
    promotion_inputs, monkeypatch, changed, message
):
    screen, t1, swiss, pointer = promotion_inputs
    if changed == "pointer":
        data = yaml.safe_load(pointer.read_text())
        data["outs"][0]["md5"] = "0" * 32
        pointer.write_text(yaml.safe_dump(data))
    elif changed == "paired-screen":
        monkeypatch.setattr(dev, "SCREEN_SHA256", "0" * 64)
    else:
        paths = {
            "t2-dev": dev.T2_DEV,
            "t1": t1,
            "swiss": swiss,
            "unpacked": screen / "final/model.safetensors",
        }
        paths[changed].write_text("substitute", encoding="utf-8")
    monkeypatch.setattr(dev, "load_dataset", lambda _: pytest.fail("loaded unverified data"))
    monkeypatch.setattr(dev, "load_gliner2_checkpoint", lambda _: pytest.fail("loaded model"))
    with pytest.raises(ValueError, match=message):
        dev.run_check(Path("reports"), screen)
    assert list(Path("reports").iterdir()) == []


@pytest.mark.parametrize("alias", ["symlink", "hardlink"])
def test_t2_dev_check_refuses_holdout_aliases_before_hashing(promotion_inputs, monkeypatch, alias):
    final = dev.T2_DEV.with_name("t2-final-holdout.json")
    final.write_text("synthetic holdout", encoding="utf-8")
    dev.T2_DEV.unlink()
    if alias == "symlink":
        dev.T2_DEV.symlink_to(final.name)
    else:
        dev.T2_DEV.hardlink_to(final)
    monkeypatch.setattr(dev, "sha256_file", lambda _: pytest.fail("opened a holdout file"))
    screen = promotion_inputs[0]
    with pytest.raises(ValueError, match="[Hh]oldout"):
        dev.run_check(Path("reports"), screen)


def test_t2_dev_check_refuses_an_in_progress_run(monkeypatch, tmp_path):
    (tmp_path / ".t2-dev-check-in-progress").mkdir()
    monkeypatch.setattr(dev, "verify_datasets", lambda: pytest.fail("ran concurrently"))
    with pytest.raises(ValueError, match="already in progress"):
        dev.run_check(tmp_path, tmp_path / "screen")


@pytest.fixture(autouse=True)
def t2_dev_marker_dir(tmp_path, monkeypatch):
    """Keep the permanent T2-dev marker inside the test folder, never in the home cache."""
    monkeypatch.setattr(dev, "MARKER_DIR", tmp_path / ".t2-dev-check-marker")


def fake_scoring(monkeypatch, screen, calls, *, fail_on=None):
    """Score with a synthetic detector that records every text it is asked about."""

    class Detector:
        runtime = "synthetic"

        def detect_at(self, text, labels, threshold):
            assert labels == report.POLICY31
            assert threshold == 0.40
            if fail_on is not None and text == fail_on:
                raise RuntimeError("detector failed")
            calls.append(text)
            return [Span(0, len(text), "city")]

    class Regex:
        def detect(self, text):
            return []

    def load(checkpoint):
        assert checkpoint == screen / "final"
        return Detector()

    monkeypatch.setattr(dev, "load_gliner2_checkpoint", load)
    monkeypatch.setattr(dev, "load_regex", Regex)
    monkeypatch.setattr(dev, "set_thread_variables", lambda: None)
    return calls


def t2_dev_marker():
    return dev.MARKER_DIR / f"{dev.SCREEN_SHA256}.started"


def test_t2_dev_check_refuses_a_second_out_dir(promotion_inputs, monkeypatch):
    screen, _, _, _ = promotion_inputs
    calls: list[str] = []
    fake_scoring(monkeypatch, screen, calls)
    first, second = Path("reports-first"), Path("reports-second")
    verdict, failed = dev.run_check(first, screen)
    assert verdict == "PROMOTE"
    assert failed == []
    assert calls == ["A B", "TEST", "T1", "CH"]

    calls.clear()
    with pytest.raises(ValueError, match="already scored"):
        dev.run_check(second, screen)
    assert calls == []
    assert not (second / dev.MARKDOWN_REPORT).exists()
    assert not (second / dev.JSON_REPORT).exists()
    assert json.loads(t2_dev_marker().read_text(encoding="utf-8"))["out_dir"] == str(
        first.resolve()
    )


def test_t2_dev_check_refuses_a_retry_after_a_failed_run(promotion_inputs, monkeypatch):
    screen, _, _, _ = promotion_inputs
    calls: list[str] = []
    fake_scoring(monkeypatch, screen, calls, fail_on="T1")
    out = Path("reports")
    with pytest.raises(RuntimeError, match="detector failed"):
        dev.run_check(out, screen)
    assert calls == ["A B", "TEST"]
    marker = t2_dev_marker()
    assert json.loads(marker.read_text(encoding="utf-8"))["out_dir"] == str(out.resolve())

    monkeypatch.setattr(dev, "load_gliner2_checkpoint", lambda _: pytest.fail("scored twice"))
    with pytest.raises(ValueError, match="already scored"):
        dev.run_check(out, screen)
    assert marker.exists()


def test_t2_dev_check_leaves_no_marker_when_verification_fails(promotion_inputs, monkeypatch):
    _, t1, _, _ = promotion_inputs
    t1.write_text("substitute", encoding="utf-8")
    monkeypatch.setattr(dev, "load_dataset", lambda _: pytest.fail("loaded unverified data"))
    with pytest.raises(ValueError, match="SHA-256 of .*t1-openpii-1m"):
        dev.run_check(Path("reports"), promotion_inputs[0])
    assert not dev.MARKER_DIR.exists()


def test_t2_dev_check_main_refuses_an_unrelated_screen_dir(promotion_inputs, capsys):
    screen, _, _, _ = promotion_inputs
    rival = screen.parent / "rival"
    shutil.copytree(screen, rival)
    (rival / "final" / "model.safetensors").write_text("substitute weights", encoding="utf-8")
    with tarfile.open(rival / "model.tar.gz", "w:gz") as packed:
        for path in sorted((rival / "final").iterdir()):
            packed.add(path, arcname=path.name)
    record = json.loads((rival / "training.json").read_text(encoding="utf-8"))
    digest = report.sha256_file(rival / "model.tar.gz")
    record["model_sha256"] = digest
    record["checkpoints"]["model.tar.gz"]["sha256"] = digest
    (rival / "training.json").write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(SystemExit) as result:
        dev.main(["--out-dir", "reports", "--screen-dir", str(rival)])
    assert result.value.code == 2
    assert "differs from the locked v1-fixed checkpoint" in capsys.readouterr().err
