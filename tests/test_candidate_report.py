import json
import shutil
import tarfile
from dataclasses import asdict, replace
from fractions import Fraction
from hashlib import md5
from pathlib import Path

import pytest
import yaml

from pii_pseudonymizer import augmented_v2 as aug
from pii_pseudonymizer import candidate_report as report
from pii_pseudonymizer import t2_dev_check as dev
from pii_pseudonymizer import v2_promotion as promotion
from pii_pseudonymizer.spans import Example, Span
from pii_pseudonymizer.training_settings import settings_for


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


@pytest.mark.parametrize("region", ["europe-west3", "us-east4", "us-west1"])
@pytest.mark.parametrize("v3", [False, True])
def test_augmented_screens_accept_l4_capacity_regions(tmp_path, region, v3):
    name = aug.V3_NAME if v3 else aug.RUN2_NAME
    run = _screen_fixture(tmp_path, name)
    record_path = run / "training.json"
    record = json.loads(record_path.read_text())
    settings = record["settings"].copy()
    record["settings"].update(region=region, scheduling_strategy="FLEX_START")
    record["job"] = f"projects/123/locations/{region}/customJobs/456"
    record_path.write_text(json.dumps(record))

    candidate = report.Candidate(name, run / "final", "policy31")
    assert (
        report.verify_augmented_screen(candidate, record_path, settings, v3=v3)
        == record["model_sha256"]
    )
    with pytest.raises(ValueError, match="Round 3 allows"):
        report.round3_recorded_training_settings(record)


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
    monkeypatch.setattr(promotion, "MARKER_DIR", tmp_path / "promotion-markers")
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


def _augmented_point(epoch=1, threshold=0.50, protected=870, precision=95, lost=5):
    row = _result(
        aug.NAMES[epoch - 1], protected, threshold=threshold, precision=precision, lost=lost
    )
    row.model.t2.weighted.gold = Fraction(933)
    return row


def test_augmented_validation_floors_pass_at_equality():
    row = _augmented_point()
    t2, public = row.model.t2, row.model.public
    t2.weighted.correct_chars = aug.FLOORS["T2-val precision"] * t2.weighted.predicted_chars
    public.protected = aug.FLOORS["Public recall"] * public.gold
    for source, name in (("csv", "CSV recall"), ("txt", "Plain-text recall")):
        counts = t2.by_format[source]
        counts.protected = aug.FLOORS[name] * counts.gold
    assert all(gate["passed"] for gate in aug.point_checks(row).values())
    t2.by_format["csv"].gold = Fraction(0)
    t2.weighted.predicted_chars = Fraction(0)
    assert [name for name, gate in aug.point_checks(row).items() if not gate["passed"]] == [
        "T2-val precision",
        "CSV recall",
    ]


@pytest.mark.parametrize("qualifies", [True, False])
def test_augmented_sweeps_only_when_neither_epoch_qualifies_at_half(qualifies):
    calls = []

    def measure(thresholds):
        calls.append(thresholds)
        return [
            _augmented_point(
                epoch,
                t,
                precision=(95 if (epoch == 2 and t == 0.50 and qualifies) or t == 0.40 else 80),
            )
            for epoch in (1, 2)
            for t in thresholds
        ]

    winner, points, swept = aug.select(measure)
    assert calls == [(0.50,)] + ([] if qualifies else [(0.40, 0.45, 0.55, 0.60, 0.65)])
    assert swept is not qualifies
    assert len(points) == (2 if qualifies else 12)
    assert (winner.name, winner.threshold) == (
        (aug.NAMES[1], 0.50) if qualifies else (aug.NAMES[0], 0.40)
    )


@pytest.mark.parametrize(
    ("first", "second", "winner"),
    [
        (dict(protected=870), dict(protected=867, precision=100), 0),
        (dict(protected=870), dict(protected=868, precision=100), 1),
        (dict(lost=5), dict(lost=4), 1),
        (dict(threshold=0.60), dict(epoch=2, threshold=0.55), 1),
        (dict(epoch=2, threshold=0.45), dict(epoch=1, threshold=0.55), 1),
        (dict(threshold=0.55), dict(threshold=0.45), 1),
    ],
)
def test_augmented_tie_breaks(first, second, winner):
    initial = [_augmented_point(epoch, precision=80) for epoch in (1, 2)]
    sweep = [_augmented_point(**kwargs) for kwargs in (first, second)]
    selected, _, _ = aug.select(lambda thresholds: initial if thresholds == (0.50,) else sweep)
    assert selected is sweep[winner]


def test_augmented_promotion_floors_at_equality_and_old_bar(tmp_path):
    fraction = Fraction
    totals = {
        "t2-dev": report.Counts(fraction(959), fraction(1080), fraction(12064), fraction(13072)),
        "t1-openpii-1m": report.Counts(fraction(6851), fraction(7275)),
        "t1-swiss": report.Counts(fraction(4625), fraction(5614)),
        "t1-open-pii-500k": report.Counts(fraction(1901), fraction(2324)),
    }
    swiss = {"AVS": report.Recall(fraction(697), fraction(781))}
    model = promotion.DevelopmentScores(totals, {}, {"t1-swiss": swiss})
    gates = promotion.promotion_checks(model.gate_counts(), promotion.GATES)
    assert all(gate["passed"] for gate in gates)
    out = tmp_path / "promotion"
    lock = {
        "name": aug.NAMES[0],
        "threshold": 0.50,
        "archive_sha256": "synthetic",
        "t2_val_precision": "18931/21100",
        "t2_val_precision_counts": "18931 / 21100",
    }
    assert (
        promotion.write_promotion(
            out,
            lock,
            "fixture",
            {},
            "dataset-md5",
            "stage1-sha",
            {"model": model, "regex+model": model},
        )
        == "PROMOTE"
    )
    payload = json.loads((out / promotion.JSON_REPORT).read_text())
    assert payload["old_verdict"] == "NO PROMOTION"
    assert [gate["floor"] for gate in payload["old_gates"]] == [
        "980/1080",
        "12064/13072",
        "95/100",
        "94/100",
    ]
    assert [row["protected_gain"] for row in payload["justifications"][:3]] == ["984", "232", "35"]
    markdown = (out / promotion.MARKDOWN_REPORT).read_text()
    assert "| PROMOTE | NO PROMOTION |" in markdown
    assert all(text in markdown for text in ("40285/49274", "12775/14128", "t1-open-pii-500k"))
    totals["t2-dev"].predicted_chars = fraction(0)
    swiss["AVS"].protected -= 1
    assert [
        gate["dataset"]
        for gate in promotion.promotion_checks(model.gate_counts(), promotion.GATES)
        if not gate["passed"]
    ] == ["t2-dev", promotion.SWISS_TYPES]


@pytest.mark.parametrize(
    "case",
    [
        "success",
        "reference-mismatch",
        "data-mismatch",
        "archive-change",
        "replace-selection",
        "replace-promotion",
    ],
)
def test_augmented_cli_selection_and_promotion(tmp_path, monkeypatch, promotion_inputs, case):
    _, t1, swiss, _ = promotion_inputs
    base = _full_run_fixture(tmp_path / "original", "v1-fixed")
    run = _full_run_fixture(tmp_path / "augmented", "v1-fixed")
    data_md5 = "a" * 32
    params = yaml.safe_load((Path(__file__).resolve().parents[1] / "params.yaml").read_bytes())
    training = params["training"]
    training["runs"]["v2-aug"] = {**training["runs"]["v1-fixed"], "data": str(aug.DATA_POINTER)}
    params.update(yaml.safe_load(dev.PARAMS.read_text()))
    dev.PARAMS.write_text(yaml.safe_dump(params), encoding="utf-8")
    aug.DATA_POINTER.parent.mkdir(parents=True)
    aug.DATA_POINTER.write_text(
        yaml.safe_dump({"outs": [{"md5": data_md5, "path": aug.DATA_POINTER.stem, "hash": "md5"}]}),
        encoding="utf-8",
    )
    record_path = run / "training.json"
    record = json.loads(record_path.read_text())
    record["settings"].update(
        {
            "run_profile": "v2-aug",
            "data": str(aug.DATA_POINTER),
            "data_md5": "b" * 32 if case == "data-mismatch" else data_md5,
        }
    )
    record_path.write_text(json.dumps(record), encoding="utf-8")
    monkeypatch.setattr(
        aug,
        "ROUND3_ARCHIVES",
        tuple(report.sha256_file(base / name) for name in ("epoch-1.tar.gz", "model.tar.gz")),
    )
    val, public = _validation_fixture(tmp_path, monkeypatch)
    monkeypatch.setattr(promotion, "VALIDATION_SHA256", report.VALIDATION_SHA256)
    monkeypatch.setattr(aug, "FROZEN_FLOORS", report.Floors(Fraction(1), Fraction(95, 100)))
    monkeypatch.setattr(aug, "FROZEN_PUBLISHED_42_PRECISION", Fraction(1))
    monkeypatch.setattr(report, "FROZEN_TEACHER_31_PRECISION", Fraction(1))
    monkeypatch.setattr(report, "FROZEN_TEACHER_31_RECALL", Fraction(1))
    monkeypatch.delenv("TEACHER_V1_DIR", raising=False)

    class Detector:
        runtime = "synthetic"

        def __init__(self, end):
            self.end = end

        def detect_at(self, text, labels, threshold):
            assert tuple(labels) in tuple(
                map(tuple, (report.GLINER2_LABELS, report.TARGETS, report.POLICY31))
            )
            assert threshold == 0.50
            return [Span(0, min(len(text), self.end), "NAME")] if self.end else []

    monkeypatch.setitem(
        aug.DETECTORS, "gliner2", lambda: Detector(4 if case == "reference-mismatch" else 2)
    )
    monkeypatch.setitem(aug.DETECTORS, "teacher-v1", lambda: Detector(2))
    validation_loads = []

    def validation_detector(path):
        weights = (path / "model.safetensors").read_text()
        if weights == "replacement":
            return Detector(0)
        return Detector(1 if weights.startswith(f"{base} ") else 2)

    def load_validation(path):
        validation_loads.append(path)
        return validation_detector(path)

    monkeypatch.setattr(aug, "load_gliner2_checkpoint", load_validation)
    monkeypatch.setattr(aug, "set_thread_variables", lambda: None)
    sets = report.ValidationSets(val, public, official=True)
    sets.set_published([[Span(0, 2, "NAME")]] * 2)
    original = [
        aug.measure_checkpoint(
            sets,
            validation_detector(base / aug.EPOCH_DIRS[epoch - 1]),
            f"v1-fixed-e{epoch}",
            (0.50,),
        )[0][0]
        for epoch in (1, 2)
    ]
    round3 = tmp_path / "round3.json"
    round3.write_text(
        json.dumps({"results": [report.result_payload(row) for row in original]}, default=str)
    )
    monkeypatch.setattr(aug, "ROUND3_REPORT_SHA256", report.sha256_file(round3))

    def replace_after_verification(targets):
        verify = report._verified_model_sha256
        replaced = []

        def verify_then_replace(archive, checkpoints):
            digest = verify(archive, checkpoints)
            original = archive.parent / ("epoch-1" if archive.name == "epoch-1.tar.gz" else "final")
            if original in targets:
                previous = original.with_name(original.name + "-previous")
                original.rename(previous)
                original.mkdir()
                shutil.copyfile(previous / "labels.json", original / "labels.json")
                (original / "model.safetensors").write_text("replacement")
                replaced.append(original)
            return digest

        monkeypatch.setattr(report, "_verified_model_sha256", verify_then_replace)
        return replaced

    if case == "replace-selection":
        originals = [base / "epoch-1", run / "epoch-1"]
        replaced = replace_after_verification(originals)

    out = tmp_path / "selection"
    args = [
        "--augmented-v2",
        "--run-dir",
        str(run),
        "--data-md5",
        data_md5,
        "--round3-report",
        str(round3),
        "--round3-run-dir",
        str(base),
        "--t2-val",
        str(val),
        "--public-val",
        str(public),
        "--out-dir",
        str(out),
    ]
    if case in ("reference-mismatch", "data-mismatch"):
        with pytest.raises(SystemExit) as error:
            report.main(args)
        if case == "reference-mismatch":
            assert error.value.code == 1
            payload = json.loads((out / report.JSON_REPORT).read_text())
            assert payload["status"] == "withheld"
            assert payload["lock"] is None and payload["points"] == []
        else:
            assert error.value.code == 2
            assert not out.exists()
        return

    report.main(args)
    stage1 = out / report.JSON_REPORT
    selected = json.loads(stage1.read_text())
    assert selected["status"] == "locked"
    assert selected["lock"]["epoch"] == 1
    assert len(selected["points"]) == 2
    assert selected["paired_changes"]["v2-aug-e1 @ 0.5"]["weighted_gold_gained"] == "4/3"
    assert selected["paired_changes"]["v2-aug-e1 @ 0.5"]["public_gold_gained"] == 1
    assert len(validation_loads) == 4
    assert all(not path.exists() for path in validation_loads)
    if case == "replace-selection":
        assert replaced == originals
        assert selected["lock"]["archive_sha256"] == report.sha256_file(run / "epoch-1.tar.gz")
        assert selected["points"][0]["model"]["t2_val"]["weighted"]["recall"] == "1"
        return

    dev_out = tmp_path / "promotion"
    with pytest.raises(ValueError, match="not the checkpoint locked"):
        promotion.run_promotion(dev_out, stage1, run / "final")
    assert not dev_out.exists()
    if case == "archive-change":
        (run / "epoch-1" / "model.safetensors").write_text("tampered")
        with pytest.raises(ValueError, match="model archive differs"):
            promotion.run_promotion(dev_out, stage1, run / "epoch-1")
        return

    swiss.write_text(
        json.dumps({"id": "swiss", "text": "CH", "entities": [asdict(Span(0, 2, "AVS"))]})
    )
    monkeypatch.setattr(dev, "AUX_DATASETS", {p: report.sha256_file(p) for p in (t1, swiss)})
    promotion.T1_500K.write_bytes(t1.read_bytes())
    monkeypatch.setattr(promotion, "T1_500K_SHA256", report.sha256_file(promotion.T1_500K))
    calls = []

    def load(checkpoint):
        calls.append(checkpoint)
        weights = (checkpoint / "model.safetensors").read_text()
        return Detector(0 if weights == "replacement" else 4)

    monkeypatch.setattr(promotion, "load_gliner2_checkpoint", load)
    monkeypatch.setattr(promotion, "set_thread_variables", lambda: None)
    promotion_args = [
        "--out-dir",
        str(dev_out),
        "--stage1",
        str(stage1),
        "--checkpoint",
        str(run / "epoch-1"),
    ]
    repeats = 2
    if case == "replace-promotion":
        replaced = replace_after_verification([run / "epoch-1"])
        repeats = 1
    for _ in range(repeats):
        promotion.main(promotion_args)
    payload = json.loads((dev_out / promotion.JSON_REPORT).read_text())
    assert payload["verdict"] == "PROMOTE"
    assert payload["scores"]["model"]["by_swiss_type"]["t1-swiss"]["AVS"]["recall"] == "1"
    assert len(calls) == 1
    assert all(path != run / "epoch-1" and not path.exists() for path in calls)
    if case == "replace-promotion":
        assert replaced == [run / "epoch-1"]
        assert payload["candidate"]["archive_sha256"] == selected["lock"]["archive_sha256"]


@pytest.mark.parametrize("alias", ["direct", "symlink", "hardlink"])
def test_augmented_commands_refuse_final_paths_before_reading(tmp_path, monkeypatch, alias):
    monkeypatch.chdir(tmp_path)
    final = Path("data/test/t2-final.jsonl")
    final.parent.mkdir(parents=True)
    final.touch()
    source = Path("report.json")
    if alias == "symlink":
        source.symlink_to(final)
    elif alias == "hardlink":
        source.hardlink_to(final)
    else:
        source = final
    with pytest.raises(ValueError, match="Holdout paths|protected holdout"):
        promotion.run_promotion(Path("promotion"), source, Path("checkpoint"))
    with pytest.raises(ValueError, match="Holdout paths|protected holdout"):
        aug.run_selection(Path("selection"), Path("run"), "a" * 32, source, Path("round3"))
    with pytest.raises(ValueError, match="Holdout paths|protected holdout"):
        aug.run_selection(
            Path("selection"),
            source,
            "a" * 32,
            Path("run1.json"),
            Path("screen"),
            protocol=aug.RUN2_PROTOCOL,
        )


@pytest.mark.parametrize(
    "case",
    [
        "pass",
        "sweep",
        "stop",
        "epochs",
        "data_md5",
        "unpinned-md5",
        "step",
        "mode",
        "archive",
        "milestone",
        "baseline",
        "run1",
        "comparison-score",
        "reference",
    ],
)
def test_amendment7_selection_and_promotion(tmp_path, monkeypatch, promotion_inputs, case, capsys):
    baseline, t1, swiss, _ = promotion_inputs
    run = _screen_fixture(tmp_path, "v2-aug")
    (run / "mid").rename(run / "rows-10000")
    params = yaml.safe_load((Path(__file__).resolve().parents[1] / "params.yaml").read_bytes())
    params.update(yaml.safe_load(dev.PARAMS.read_text()))
    dev.PARAMS.write_text(yaml.safe_dump(params))
    pinned_md5 = "4a131158bdd933649e08f663bb65650b"
    data_md5 = "0" * 32 if case == "unpinned-md5" else pinned_md5
    if case != "unpinned-md5":
        aug.DATA_POINTER.parent.mkdir(parents=True)
        aug.DATA_POINTER.write_text(
            yaml.safe_dump(
                {"outs": [{"md5": data_md5, "path": aug.DATA_POINTER.stem, "hash": "md5"}]}
            )
        )
    record_path = run / "training.json"
    record = json.loads(record_path.read_text())
    record["settings"] = settings_for(params, "screen", "v2-aug") | {
        "data_md5": data_md5,
        "machine": "l4",
        "scheduling_strategy": "FLEX_START",
        "region": "europe-west4",
        "max_wait_seconds": 1800,
    }
    milestone = run / "rows-10000.tar.gz"
    if case == "milestone":
        shutil.copyfile(milestone, run / "model.tar.gz")
        shutil.copytree(run / "rows-10000", run / "final", dirs_exist_ok=True)
        digest = record["checkpoints"]["rows-10000.tar.gz"]["sha256"]
        record["checkpoints"]["model.tar.gz"]["sha256"] = record["model_sha256"] = digest
    else:
        # Verification requires the milestone metadata and only opens the final archive.
        milestone.write_text("not an archive")
    if case == "sweep":
        record.pop("mode")
    if case == "epochs":
        record["settings"]["epochs"] = 2
    if case == "data_md5":
        record["settings"]["data_md5"] = "b" * 32
    if case == "step":
        record["checkpoints"]["model.tar.gz"]["step"] -= 1
    if case == "mode":
        record["mode"] = "full"
    if case == "archive":
        record["checkpoints"]["model.tar.gz"]["sha256"] = record["model_sha256"] = "0" * 64
    record_path.write_text(json.dumps(record))
    monkeypatch.setattr(aug, "SCREEN_SHA256", "0" * 64 if case == "baseline" else dev.SCREEN_SHA256)
    monkeypatch.setattr(aug, "set_thread_variables", lambda: None)
    monkeypatch.delenv("TEACHER_V1_DIR", raising=False)

    val, public = _validation_fixture(tmp_path, monkeypatch)
    monkeypatch.setattr(promotion, "VALIDATION_SHA256", report.VALIDATION_SHA256)
    monkeypatch.setattr(aug, "FROZEN_FLOORS", report.Floors(Fraction(1), Fraction(19, 20)))
    monkeypatch.setattr(aug, "FROZEN_PUBLISHED_42_PRECISION", Fraction(1))
    monkeypatch.setattr(report, "FROZEN_TEACHER_31_PRECISION", Fraction(1))
    monkeypatch.setattr(report, "FROZEN_TEACHER_31_RECALL", Fraction(1))
    events = []

    class Model:
        architecture = "span"

        def __init__(self, name):
            self.name = name

        def batch_extract(self, texts, *, threshold):
            spans = []
            if self.name != "v1-fixed" and case != "stop":
                predictions = [(0, 2, 0.48), (3, 5, 0.42)] if case == "sweep" else [(0, 2, 1.0)]
                spans = [
                    {"start": start, "end": end, "confidence": confidence}
                    for start, end, confidence in predictions
                    if confidence >= threshold
                ]
            return [{"entities": {"NAME": spans}} for _ in texts]

    class Detector:
        runtime = "synthetic"

        def __init__(self, name):
            self.name = name
            self.model = Model(name)

        def detect_at(self, text, labels, threshold):
            if self.name in ("published", "teacher"):
                assert threshold == 0.50
                if self.name == "published" and case == "reference":
                    return []
                return [Span(0, 2, "NAME")]
            assert labels == report.POLICY31
            events.append((self.name, threshold))
            entities = self.model.batch_extract([text], threshold=threshold)[0]["entities"]
            return [Span(span["start"], span["end"], "NAME") for span in entities["NAME"]]

    monkeypatch.setitem(aug.DETECTORS, "gliner2", lambda: Detector("published"))
    monkeypatch.setitem(aug.DETECTORS, "teacher-v1", lambda: Detector("teacher"))
    snapshot_paths = []

    def load(path):
        snapshot_paths.append(path)
        assert path.parent != run and path.parent != baseline
        name, step = (path / "model.safetensors").read_text().split()
        if case == "comparison-score" and name == "v1-fixed":
            raise ValueError("synthetic comparison failure")
        assert step == "6237"
        return Detector(name)

    monkeypatch.setattr(aug, "load_gliner2_checkpoint", load)
    sets = report.ValidationSets(val, public, official=True)
    sets.set_published([[Span(0, 2, "NAME")]] * 2)
    aggregate = aug.validation_payload(
        aug.measure_checkpoint(sets, Detector("teacher"), aug.NAMES[0], (0.50,))[0][0]
    )
    run1 = tmp_path / "run1.json"
    run1.write_text(json.dumps({"points": [aggregate]}, default=str))
    monkeypatch.setattr(
        aug, "RUN1_REPORT_SHA256", "0" * 64 if case == "run1" else report.sha256_file(run1)
    )

    out = tmp_path / "selection"
    args = [
        "--augmented-v2-run2",
        "--run-dir",
        str(run),
        "--data-md5",
        data_md5,
        "--round2-run-dir",
        str(baseline),
        "--run1-report",
        str(run1),
        "--t2-val",
        str(val),
        "--public-val",
        str(public),
        "--out-dir",
        str(out),
    ]
    errors = {
        "epochs": "epochs",
        "data_md5": "data_md5",
        "unpinned-md5": "Amendment 7 training data MD5",
        "step": "completed one-epoch screen",
        "mode": "completed one-epoch screen",
        "archive": "archive SHA-256 differs",
        "milestone": "matches the recorded rows-10000",
    }
    capsys.readouterr()
    if case in errors:
        with pytest.raises(SystemExit) as error:
            report.main(args)
        assert error.value.code == 2
        assert errors[case] in capsys.readouterr().err
        assert not out.exists()
        assert not snapshot_paths
        return

    stage1 = out / report.JSON_REPORT
    if case == "reference":
        with pytest.raises(SystemExit) as error:
            report.main(args)
        assert error.value.code == 1
        selected = json.loads(stage1.read_text())
        assert selected["status"] == "withheld" and selected["lock"] is None
        assert selected["reasons"]
        assert not snapshot_paths
        return

    report.main(args)
    selected = json.loads(stage1.read_text())
    assert selected["protocol"] == aug.RUN2_PROTOCOL
    swept = case in ("sweep", "stop")
    studied = [0.50, *(t for t in report.SWEEP if t != 0.50 and swept)]
    assert selected["swept"] is swept
    assert [row["threshold"] for row in selected["points"]] == studied
    assert {row["name"] for row in selected["points"]} == {aug.RUN2_NAME}
    output = capsys.readouterr().out
    assert all(f"{aug.RUN2_NAME} @ {threshold} ·" in output for threshold in studied)
    comparison_errors = {
        "baseline": "frozen screen",
        "run1": "frozen report",
        "comparison-score": "synthetic comparison failure",
    }
    if case in comparison_errors:
        assert selected["reasons"] == []
        (message,) = selected["comparison_errors"]
        assert comparison_errors[case] in message
        assert message in (out / report.MARKDOWN_REPORT).read_text()
        assert message in output
    assert selected["run1_aggregate_points"] == (
        [] if case == "run1" else json.loads(run1.read_text())["points"]
    )
    paired = case not in ("baseline", "comparison-score")
    assert {t for name, t in events if name == "v1-fixed"} == (set(studied) if paired else set())
    assert list(dict.fromkeys(t for name, t in events if name == "v2-aug")) == studied
    assert all(not path.exists() for path in snapshot_paths)
    if case == "stop":
        assert selected["status"] == "stopped"
        assert selected["lock"] is None
        with pytest.raises(ValueError, match="checkpoint lock"):
            promotion.run_promotion(tmp_path / "promotion", stage1, run / "final")
        return

    threshold = 0.45 if swept else 0.50
    assert selected["status"] == "locked"
    lock = selected["lock"]
    archive = report.sha256_file(run / "model.tar.gz")
    assert lock["protocol"] == aug.RUN2_PROTOCOL
    assert lock["archive_sha256"] == archive
    assert lock["run_archives"] == [archive]
    assert lock["threshold"] == threshold
    if paired:
        pair = selected["paired_changes"][f"{aug.RUN2_NAME} @ {threshold}"]
        assert pair["reference"] == f"v1-fixed @ {threshold}"
        assert pair["weighted_gold_gained"] == "4/3"
        assert pair["public_gold_gained"] == 1
    else:
        assert selected["paired_changes"] == {}

    dev_out = tmp_path / "promotion"
    with pytest.raises(ValueError, match="not the checkpoint locked"):
        promotion.run_promotion(dev_out, stage1, run / "rows-10000")
    assert not dev_out.exists()
    altered = tmp_path / "altered.json"
    if case == "pass":
        wrong_md5 = "0" * 32
        wrong_settings = settings_for(params, "screen", "v2-aug") | {
            "data_md5": wrong_md5,
            "machine": "l4",
        }
        tampered = {
            **lock,
            "data_md5": wrong_md5,
            "settings_sha256": aug.settings_digest(wrong_settings),
        }
        altered.write_text(json.dumps({**selected, "lock": tampered}))
        aug.DATA_POINTER.unlink()
        record_path.write_text(json.dumps({**record, "settings": wrong_settings}))
        with pytest.raises(ValueError, match="Amendment 7 training data MD5"):
            promotion.run_promotion(dev_out, altered, run / "final")
        record_path.write_text(json.dumps(record))
        assert not dev_out.exists()
    for change in ({"protocol": aug.PROTOCOL}, {"run_archives": [archive, archive]}):
        altered.write_text(json.dumps({**selected, "lock": {**lock, **change}}))
        with pytest.raises(ValueError, match="checkpoint lock|archives differ"):
            promotion.run_promotion(dev_out, altered, run / "final")
    assert not dev_out.exists()

    swiss.write_text(
        json.dumps({"id": "swiss", "text": "CH", "entities": [asdict(Span(0, 2, "AVS"))]})
    )
    monkeypatch.setattr(dev, "AUX_DATASETS", {p: report.sha256_file(p) for p in (t1, swiss)})
    promotion.T1_500K.write_bytes(t1.read_bytes())
    monkeypatch.setattr(promotion, "T1_500K_SHA256", report.sha256_file(promotion.T1_500K))
    monkeypatch.setattr(promotion, "set_thread_variables", lambda: None)

    class PromotionDetector:
        runtime = "synthetic"

        def detect_at(self, text, labels, selected_threshold):
            assert labels == report.POLICY31 and selected_threshold == threshold
            return [Span(0, len(text), "NAME")]

    def load_promotion(path):
        load(path)
        return PromotionDetector()

    monkeypatch.setattr(promotion, "load_gliner2_checkpoint", load_promotion)
    promotion.main(
        [
            "--out-dir",
            str(dev_out),
            "--stage1",
            str(stage1),
            "--checkpoint",
            str(run / "final"),
        ]
    )
    payload = json.loads((dev_out / promotion.JSON_REPORT).read_text())
    assert payload["protocol"] == aug.RUN2_PROTOCOL
    assert payload["verdict"] == payload["old_verdict"] == "PROMOTE"
    assert all(not path.exists() for path in snapshot_paths)


@pytest.fixture
def amendment8(tmp_path, monkeypatch, promotion_inputs):
    _, t1, _, _ = promotion_inputs
    params = yaml.safe_load((Path(__file__).resolve().parents[1] / "params.yaml").read_bytes())
    params["training"]["runs"]["v3-aug"] = params["training"]["runs"]["v2-aug"] | {
        "data": str(aug.V3_DATA_POINTER)
    }
    params.update(yaml.safe_load(dev.PARAMS.read_text()))
    dev.PARAMS.write_text(yaml.safe_dump(params))
    data_md5 = "3" * 32
    monkeypatch.setattr(aug, "V3_DATA_MD5", data_md5)

    def checkpoint(profile, digest, region):
        run = _screen_fixture(tmp_path, profile)
        record_path = run / "training.json"
        record = json.loads(record_path.read_text())
        record["settings"] = settings_for(params, "screen", profile) | {
            "data_md5": digest,
            "machine": "l4",
            "region": region,
        }
        record_path.write_text(json.dumps(record))
        return run

    v3 = checkpoint("v3-aug", data_md5, "europe-west3")
    incumbent = checkpoint("v2-aug", aug.RUN2_DATA_MD5, "europe-west4") / "final"
    archive_sha = report.sha256_file(incumbent.parent / "model.tar.gz")
    monkeypatch.setattr(aug, "RUN2_ARCHIVE_SHA256", archive_sha)
    monkeypatch.setattr(promotion, "RUN2_ARCHIVE_SHA256", archive_sha)
    val, public = _validation_fixture(tmp_path, monkeypatch)
    monkeypatch.setattr(promotion, "VALIDATION_SHA256", report.VALIDATION_SHA256)
    monkeypatch.delenv("TEACHER_V1_DIR", raising=False)
    monkeypatch.setattr(aug, "set_thread_variables", lambda: None)
    monkeypatch.setattr(aug, "measure_references", lambda _: ([], []))
    monkeypatch.setattr(aug, "load_gliner2_checkpoint", lambda path: path)
    promotion.T1_500K.write_bytes(t1.read_bytes())
    monkeypatch.setattr(promotion, "T1_500K_SHA256", report.sha256_file(promotion.T1_500K))
    monkeypatch.setattr(promotion, "set_thread_variables", lambda: None)

    source = tmp_path / "run2-stage1.json"
    point = replace(_augmented_point(threshold=0.40), name=aug.RUN2_NAME, labels=report.POLICY31)
    point.model.public.protected, point.model.public.gold = Fraction(6214), Fraction(6870)
    datasets = report.ValidationSets(val, public, official=True).datasets
    source.write_text(
        json.dumps(
            {
                "protocol": aug.RUN2_PROTOCOL,
                "status": "stopped",
                "lock": None,
                "datasets": datasets,
                "points": [{**aug.validation_payload(point), "gates": aug.point_checks(point)}],
            },
            default=str,
        )
    )
    monkeypatch.setattr(promotion, "RUN2_STAGE1_SHA256", report.sha256_file(source))
    out = tmp_path / "v3-stage1"
    args = [
        "--augmented-v3",
        "--run-dir",
        str(v3),
        "--data-md5",
        data_md5,
        "--v2-run2-checkpoint",
        str(incumbent),
        "--out-dir",
        str(out),
        "--t2-val",
        str(val),
        "--public-val",
        str(public),
    ]
    return v3, incumbent, source, out / report.JSON_REPORT, args


def stub_v3_measurement(monkeypatch, case):
    calls = []

    def measure(sets, path, name, thresholds):
        calls.append((name, tuple(thresholds)))
        # The private checkpoint copy, rather than a mutable run directory, reaches scoring.
        assert path.name == name
        assert (path / "model.safetensors").read_text().endswith("6237")
        rows = []
        for threshold in thresholds:
            precision = 95
            if case == "floor" or (case == "sweep" and threshold != 0.45 and name == aug.V3_NAME):
                precision = 80
            row = _augmented_point(threshold=threshold, precision=precision)
            row.model.t2.weighted.protected = Fraction(2559 if case == "weighted" else 2560, 3)
            csv = row.model.t2.by_format["csv"]
            csv.protected, csv.gold = Fraction(389 if case == "csv" else 390), Fraction(459)
            row.model.t2.protected_by_row = [set()] * len(sets.t2)
            rows.append(replace(row, name=name, labels=report.POLICY31))
        return rows, {threshold: [set()] * len(sets.public) for threshold in thresholds}

    monkeypatch.setattr(aug, "measure_checkpoint", measure)
    return calls


@pytest.mark.parametrize(
    "case", ["half", "sweep", "floor", "weighted", "csv", "baseline", "reference"]
)
def test_amendment8_v3_stage1(amendment8, monkeypatch, case):
    _, _, _, stage1, args = amendment8
    calls = stub_v3_measurement(monkeypatch, case)
    if case == "baseline":
        monkeypatch.setattr(aug, "RUN2_ARCHIVE_SHA256", "0" * 64)
    if case == "reference":
        monkeypatch.setattr(aug, "measure_references", lambda _: ([], ["reference mismatch"]))
    report.main(args)
    payload = json.loads(stage1.read_text())
    if case == "reference":
        assert payload["status"] == "stopped" and payload["lock"] is None
        assert payload["reasons"] == ["reference mismatch"]
        assert not calls
        return
    assert calls[0] == (aug.V3_NAME, (0.50,))
    if case in ("sweep", "floor"):
        assert calls[1] == (aug.V3_NAME, (0.40, 0.45, 0.55, 0.60, 0.65))
    if case == "baseline":
        assert len(calls) == 1
        assert "frozen Amendment 8 incumbent" in payload["comparison_errors"][0]
    else:
        assert calls[-1] == (aug.RUN2_NAME, (0.40,))
        assert all(
            pair["reference"] == f"{aug.RUN2_NAME} @ {aug.RUN2_THRESHOLD}"
            for pair in payload["paired_changes"].values()
        )
    if case in ("half", "sweep", "baseline"):
        assert payload["status"] == "locked"
        assert payload["lock"]["threshold"] == (0.45 if case == "sweep" else 0.50)
        assert all(check["passed"] for check in payload["replacement_bar"].values())
    else:
        assert payload["status"] == "stopped" and payload["lock"] is None
        assert payload["reasons"]
        assert payload["swept"] is (case == "floor")
        if case != "floor":
            assert not payload["replacement_bar"][
                "T2-val recall" if case == "weighted" else "CSV recall"
            ]["passed"]


@pytest.mark.parametrize(
    "case",
    [
        "unpinned",
        "wrong-md5",
        "pointer",
        "milestone",
        "missing-milestone",
        "late-step",
        "bad-digest",
    ],
)
def test_amendment8_v3_refuses_unverified_inputs(amendment8, monkeypatch, capsys, case):
    run, _, _, stage1, args = amendment8
    calls = stub_v3_measurement(monkeypatch, "half")
    if case == "unpinned":
        monkeypatch.setattr(aug, "V3_DATA_MD5", None)
    elif case == "wrong-md5":
        monkeypatch.setattr(aug, "V3_DATA_MD5", "0" * 32)
    elif case == "pointer":
        aug.V3_DATA_POINTER.parent.mkdir(parents=True, exist_ok=True)
        aug.V3_DATA_POINTER.write_text("outs: []")
    else:
        shutil.copyfile(run / "rows-10000.tar.gz", run / "model.tar.gz")
        shutil.copytree(run / "mid", run / "final", dirs_exist_ok=True)
        record_path = run / "training.json"
        record = json.loads(record_path.read_text())
        milestone = record["checkpoints"]["rows-10000.tar.gz"]
        digest = milestone["sha256"]
        record["checkpoints"]["model.tar.gz"]["sha256"] = record["model_sha256"] = digest
        if case == "missing-milestone":
            del record["checkpoints"]["rows-10000.tar.gz"]
        elif case == "late-step":
            milestone["step"] = record["metrics"]["total_steps"]
        elif case == "bad-digest":
            milestone["sha256"] = "invalid"
        record_path.write_text(json.dumps(record))
    with pytest.raises(SystemExit) as error:
        report.main(args)
    assert error.value.code == 2
    assert {
        "unpinned": "has not been pinned",
        "wrong-md5": "training data MD5 must be",
        "pointer": "Training data MD5 does not match",
        "milestone": "matches the recorded rows-10000",
        "missing-milestone": "must contain the rows-10000 checkpoint metadata",
        "late-step": "needs a valid SHA-256 and an earlier step",
        "bad-digest": "needs a valid SHA-256 and an earlier step",
    }[case] in capsys.readouterr().err
    assert not stage1.exists() and not calls


@pytest.mark.parametrize(
    "case", ["digest", "status", "threshold", "prompts", "extra-miss", "v3-lock", "archive"]
)
def test_amendment8_refuses_invalid_exception(amendment8, monkeypatch, tmp_path, case):
    _, incumbent, source, v3_stage1, _ = amendment8
    payload = json.loads(source.read_text())
    point = payload["points"][0]
    v3 = None
    if case == "v3-lock":
        v3 = v3_stage1
        v3.parent.mkdir()
        v3.write_text(json.dumps({"protocol": aug.V3_PROTOCOL, "status": "locked"}))
    elif case == "archive":
        monkeypatch.setattr(aug, "RUN2_ARCHIVE_SHA256", "0" * 64)
    else:
        if case in ("digest", "status"):
            payload["status"] = "locked"
        elif case == "threshold":
            point["threshold"] = 0.45
        elif case == "prompts":
            point["labels"].reverse()
        else:
            point["model"]["t2_val"]["by_format"]["csv"]["protected"] = "0"
        source.write_text(json.dumps(payload))
        if case != "digest":
            monkeypatch.setattr(promotion, "RUN2_STAGE1_SHA256", report.sha256_file(source))
    message = {
        "digest": "Stage 1 SHA-256 differs",
        "v3-lock": "v3 has a Stage 1 lock",
        "archive": "archive differs from the frozen",
    }.get(case, "only its public recall miss")
    with pytest.raises(ValueError, match=message):
        promotion.create_exception_lock(tmp_path / "exception", source, incumbent, v3)
    assert not (tmp_path / "exception").exists()


@pytest.mark.parametrize("first", ["v3", "exception", "exception-miss", "interrupted"])
def test_amendment8_stage2_claim_and_reports(amendment8, monkeypatch, tmp_path, first):
    run, incumbent, source, stage1, args = amendment8
    exception_out = tmp_path / "exception"
    promotion.main(
        [
            "--create-exception-lock",
            str(source),
            "--checkpoint",
            str(incumbent),
            "--out-dir",
            str(exception_out),
        ]
    )
    exception = exception_out / promotion.EXCEPTION_REPORT
    locked = json.loads(exception.read_text())
    assert (locked["exception"], locked["stage1"], locked["threshold"]) == (
        "amendment-8",
        "stopped",
        0.40,
    )
    assert locked["prompts"] == report.POLICY31
    stub_v3_measurement(monkeypatch, "half")
    report.main(args)

    promotions = []
    totals = {
        dev.T2_DEV.stem: report.Counts(
            Fraction(959), Fraction(1080), Fraction(12064), Fraction(13072)
        ),
        promotion.T1: report.Counts(Fraction(6851), Fraction(7275)),
        promotion.SWISS: report.Counts(Fraction(4625), Fraction(5614)),
    }
    swiss = {"AVS": report.Recall(Fraction(697), Fraction(781))}
    measured = promotion.DevelopmentScores(totals, {}, {promotion.SWISS: swiss})
    if first == "exception-miss":
        totals[promotion.T1].protected -= 1

    def load(path):
        assert path.parent != run and path.parent != incumbent.parent
        return (path / "model.safetensors").read_text().split()[0]

    def score_sets(datasets, detector, threshold):
        promotions.append((detector, threshold))
        if first == "interrupted":
            raise ValueError("interrupted scoring")
        return "synthetic", {"model": measured, "regex+model": measured}

    monkeypatch.setattr(promotion, "load_gliner2_checkpoint", load)
    monkeypatch.setattr(promotion, "score_development", score_sets)
    out = tmp_path / "stage2"
    use_exception = first.startswith("exception")
    if use_exception:
        chosen, checkpoint, other, other_checkpoint = exception, incumbent, stage1, run / "final"
    else:
        chosen, checkpoint, other, other_checkpoint = stage1, run / "final", exception, incumbent
    if first == "interrupted":
        with pytest.raises(ValueError, match="interrupted scoring"):
            promotion.run_promotion(out, chosen, checkpoint)
    else:
        verdict = "NO PROMOTION" if first == "exception-miss" else "PROMOTE"
        assert promotion.run_promotion(out, chosen, checkpoint) == verdict
        payload = json.loads((out / promotion.JSON_REPORT).read_text())
        assert payload["verdict"] == verdict and payload["old_verdict"] == "NO PROMOTION"
        assert len(payload["gates"]) == 5
        if use_exception:
            assert payload["exception"] == "amendment-8"
            assert payload["stage1"] == "stopped"
            markdown = (out / promotion.MARKDOWN_REPORT).read_text()
            assert payload["union_m_stage1_miss"]["minimum"] == "18173/21949"
            expected = ("6214/6870", "6236/6870", "40285/49274", "18173/21949", "266")
            assert all(x in markdown for x in expected)
        assert promotion.run_promotion(out, chosen, checkpoint) == verdict
        identical = tmp_path / "identical"
        shutil.copytree(out, identical)
        assert promotion.run_promotion(identical, chosen, checkpoint) == verdict
        (identical / promotion.MARKDOWN_REPORT).write_text("edited")
        with pytest.raises(ValueError, match="already started"):
            promotion.run_promotion(identical, chosen, checkpoint)

    for lock, path in ((chosen, checkpoint), (other, other_checkpoint)):
        with pytest.raises(ValueError, match="already started"):
            promotion.run_promotion(tmp_path / "other-stage2", lock, path)
    assert promotions == ([("v2-aug", 0.40)] if use_exception else [("v3-aug", 0.50)])


def test_amendment8_stage2_refuses_unlocked_or_edited_point(amendment8, monkeypatch, tmp_path):
    run, incumbent, source, stage1, args = amendment8
    stub_v3_measurement(monkeypatch, "weighted")
    report.main(args)
    monkeypatch.setattr(
        promotion, "verify_datasets", lambda: pytest.fail("opened development data")
    )
    with pytest.raises(ValueError, match="checkpoint lock"):
        promotion.run_promotion(tmp_path / "stage2", stage1, run / "final")
    exception_path = promotion.create_exception_lock(
        tmp_path / "exception", source, incumbent, stage1
    )
    edited = json.loads(exception_path.read_text())
    edited["threshold"] = 0.45
    exception_path.write_text(json.dumps(edited))
    with pytest.raises(ValueError, match="checkpoint lock"):
        promotion.run_promotion(tmp_path / "stage2", exception_path, incumbent)
    assert not promotion.MARKER_DIR.exists()


@pytest.mark.parametrize(
    ("slice_name", "field", "below_floor"),
    [
        ("weighted", "correct_chars", "80"),
        ("public", "protected", "0"),
        ("csv", "protected", "300"),
        ("txt", "protected", "0"),
        ("weighted", "protected", "853"),
        ("csv", "protected", "389"),
    ],
)
def test_amendment8_stage2_recomputes_floors(
    amendment8, monkeypatch, tmp_path, slice_name, field, below_floor
):
    run, _, _, stage1, args = amendment8
    stub_v3_measurement(monkeypatch, "half")
    report.main(args)
    payload = json.loads(stage1.read_text())
    point = payload["points"][0]
    assert all(check["passed"] for check in point["gates"].values())
    assert all(check["passed"] for check in payload["replacement_bar"].values())
    model = point["model"]
    t2 = model["t2_val"]
    counts = {**t2["by_format"], "weighted": t2["weighted"], "public": model["public_val"]}
    counts[slice_name][field] = below_floor
    if field == "correct_chars":
        payload["lock"]["t2_val_precision"] = "4/5"
    stage1.write_text(json.dumps(payload))
    monkeypatch.setattr(
        promotion, "verify_datasets", lambda: pytest.fail("opened development data")
    )
    with pytest.raises(ValueError, match="checkpoint lock"):
        promotion.run_promotion(tmp_path / "stage2", stage1, run / "final")
    assert not promotion.MARKER_DIR.exists()
