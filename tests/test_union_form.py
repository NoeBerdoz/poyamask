import json
from dataclasses import replace
from fractions import Fraction

import pytest

from pii_pseudonymizer import union_form
from pii_pseudonymizer.baselines import GLINER2_LABELS
from pii_pseudonymizer.candidate_report import (
    FORMATS,
    PUBLISHED,
    TEACHER,
    Counts,
    ModeScores,
    Recall,
    Result,
    T2Scores,
)
from pii_pseudonymizer.spans import Span
from pii_pseudonymizer.teacher_labels import TARGETS
from pii_pseudonymizer.union_form import (
    FLOORS,
    RECALL_BAND,
    SWEEP,
    Verdict,
    choose,
    failed_floors,
    main,
    write_report,
)
from pii_pseudonymizer.union_scores import (
    CARD_GROUPS,
    CandidateWindow,
    ScoredSpan,
    ScoredWindow,
    decode,
    fuse_window,
    mask_target,
    sparse_window,
)


def test_mask_target_retains_either_vote_and_ignores_whitespace():
    text = "AB CD E\tF G"
    published = [Span(0, 4, "published"), Span(6, 8, "published")]
    teacher = [Span(3, 5, "teacher"), Span(8, 9, "teacher")]
    assert mask_target(text, published, teacher) == [
        Span(0, 2, "mask"),
        Span(3, 5, "mask"),
        Span(6, 7, "mask"),
        Span(8, 9, "mask"),
    ]


def test_fuse_joins_offsets_before_thresholding_and_projects_card_scores():
    torch = pytest.importorskip("torch")
    from gliner2.inference.chunking import TextChunk

    chunk = TextChunk("Ab Cd Ef", 10, 18, 0, 3)
    card = torch.zeros((3, len(GLINER2_LABELS)), dtype=torch.float64)
    v1 = torch.zeros((3, len(TARGETS)), dtype=torch.float64)
    full_name = TARGETS.index("full_name")
    employee = TARGETS.index("employee_id")
    date = TARGETS.index("date")
    card[0, GLINER2_LABELS.index("person")] = 0.9
    card[0, GLINER2_LABELS.index("full_name")] = 0.7
    card[0, GLINER2_LABELS.index("country")] = 1.0
    card[1, GLINER2_LABELS.index("transaction_date")] = 0.6
    card[2, GLINER2_LABELS.index("full_name")] = 0.8
    v1[0, date] = 0.4
    v1[1, full_name] = 0.2
    v1[2, full_name] = 0.9
    v1[2, employee] = 0.7
    fused = fuse_window(
        ScoredWindow(chunk, [(10, 12), (13, 15), (10, 15)], card),
        ScoredWindow(chunk, [(13, 15), (10, 12), (16, 18)], v1),
    )
    assert sum(bool(group) for group in CARD_GROUPS.values()) == 24
    assert sum(map(len, CARD_GROUPS.values())) == 39
    assert sparse_window(fused, 0.4).spans == [
        ScoredSpan(10, 12, full_name, 0.55),
        ScoredSpan(10, 15, full_name, 0.4),
        ScoredSpan(13, 15, date, 0.5),
        ScoredSpan(16, 18, employee, 0.7),
        ScoredSpan(16, 18, full_name, 0.45),
    ]
    at_half = sparse_window(fused, 0.5)
    assert at_half.spans == [
        ScoredSpan(10, 12, full_name, 0.55),
        ScoredSpan(13, 15, date, 0.5),
        ScoredSpan(16, 18, employee, 0.7),
    ]
    with pytest.raises(ValueError, match="identical windows"):
        fuse_window(fused, replace(fused, chunk=replace(chunk, start_char=11)))


def test_decode_greedy_by_label_then_weighted_cross_window_merge_and_clip():
    pytest.importorskip("gliner2")
    from gliner2.inference.chunking import TextChunk

    text = "A B C"
    first = TextChunk("A B C", 0, 5, 0, 3)
    second = TextChunk("B C", 2, 5, 1, 3)
    windows = [
        CandidateWindow(
            first,
            [
                ScoredSpan(0, 3, 0, 0.9),
                ScoredSpan(0, 1, 0, 0.7),
                ScoredSpan(0, 1, 1, 0.7),
                ScoredSpan(4, 6, 0, 0.55),
            ],
        ),
        CandidateWindow(second, [ScoredSpan(2, 3, 0, 0.6), ScoredSpan(4, 5, 0, 0.65)]),
    ]
    assert decode(text, windows, ["first", "second"], 0.5) == [
        Span(0, 1, "second"),
        Span(0, 3, "first"),
        Span(4, 5, "first"),
    ]
    assert decode(text, windows[:1], ["first", "second"], 0.5)[-1] == Span(4, 5, "first")
    # Removing the long candidate at the chunk stage is distinct from a
    # cross-window merge where two non-overlapping shorter spans can win.
    windows[0] = replace(windows[0], spans=[ScoredSpan(0, 5, 0, 0.9)])
    windows[1] = replace(windows[1], spans=[ScoredSpan(2, 3, 0, 0.6), ScoredSpan(4, 5, 0, 0.6)])
    assert decode(text, windows, ["first"], 0.5) == [Span(2, 3, "first"), Span(4, 5, "first")]


def point(
    form,
    threshold,
    *,
    recall=Fraction(900, 933),
    precision=FLOORS[1][2],
    public=FLOORS[2][2],
    csv=FLOORS[3][2],
    plain=FLOORS[4][2],
    lost=0,
):
    weighted = Counts(
        recall, Fraction(1), precision or Fraction(0), Fraction(precision is not None)
    )
    t2 = T2Scores(
        weighted,
        {"realistic": weighted, "planted": weighted},
        {
            **dict.fromkeys(FORMATS, weighted),
            "csv": Counts(csv, Fraction(1)),
            "txt": Counts(plain, Fraction(1)),
        },
        {"Swiss": Recall(), "Other": Recall()},
        Fraction(lost),
    )
    mode = ModeScores(t2, Counts(public, Fraction(1)))
    return Result(form, (), threshold, "fixture", mode, mode)


def test_exact_floors_and_undefined_precision():
    assert failed_floors(point("P", 0.5)) == []
    row = point("P", 0.5, recall=FLOORS[0][2], precision=None, public=0, csv=0, plain=0)
    assert failed_floors(row) == [floor[0] for floor in FLOORS]


def test_rank_at_half_prefers_precision_within_inclusive_recall_band():
    def measure(form, threshold):
        assert threshold == 0.5
        if form == "M":
            return point(form, threshold)
        return point(
            form, threshold, recall=Fraction(900, 933) - RECALL_BAND, precision=Fraction(9, 10)
        )

    verdict, examined = choose(measure)
    assert (verdict.form, verdict.threshold, verdict.swept) == ("P", 0.5, False)
    assert [row.name for row in examined] == ["M", "P"]


def test_rank_excludes_recall_outside_band_and_prefers_fewer_losses():
    def measure(form, threshold):
        if form == "M":
            return point(form, threshold, lost=4)
        return point(form, threshold, recall=Fraction(897, 933), precision=Fraction(9, 10))

    verdict, _ = choose(measure)
    assert verdict.form == "M"

    verdict, _ = choose(lambda form, cutoff: point(form, cutoff, lost=1 if form == "M" else 0))
    assert verdict.form == "P"


def test_sweep_uses_closest_then_lower_threshold_and_records_each_point():
    def measure(form, threshold):
        public = Fraction(1) if form == "P" and threshold != 0.5 else Fraction(0)
        return point(form, threshold, public=public)

    verdict, examined = choose(measure)
    assert (verdict.form, verdict.threshold, verdict.swept) == ("P", 0.45, True)
    assert len(examined) == 12
    assert {(row.name, row.threshold) for row in examined} == {
        (form, threshold) for form in ("M", "P") for threshold in SWEEP
    }


def test_form_tie_prefers_m_and_empty_sweep_defaults_to_m_with_failures():
    chosen, _ = choose(point)
    assert chosen == Verdict("M", 0.5, "met all five floors")
    fallback, examined = choose(lambda form, cutoff: point(form, cutoff, public=Fraction(0)))
    assert fallback == Verdict("M", 0.5, "neither detector met all floors", True)
    assert all(failed_floors(row) == [FLOORS[2][0]] for row in examined)


def test_reports_include_exact_counts_slices_and_failed_floors(tmp_path):
    published = point("gliner2-card", 0.5)
    fallback = point("M", 0.5, public=Fraction(0))
    verdict = Verdict("M", 0.5, "neither detector met all floors", True)
    write_report(tmp_path, {}, [published], [fallback], verdict, [])
    payload = json.loads((tmp_path / "union-form.json").read_text())
    row = payload["examined"][0]
    assert row["failed_floors"] == [FLOORS[2][0]]
    assert row["model"]["t2_val"]["weighted"]["protected"] == "300/311"
    assert payload["published_42_precision"] == "18931/21100"
    markdown = (tmp_path / "union-form.md").read_text()
    assert "neither detector met all floors" in markdown
    assert all(name in markdown for name in (*FORMATS.values(), "Swiss", "Other", "Public"))
    assert "Weighted entities gained" in markdown
    assert "Weighted entities lost" in markdown


@pytest.mark.parametrize("name", ["t2-dev.jsonl", "T2-final-manifest.jsonl"])
def test_cli_refuses_holdout_alias_before_loading(name, tmp_path, capsys):
    alias = tmp_path / "validation.jsonl"
    alias.symlink_to(tmp_path / name)
    args = [
        "--out-dir",
        str(tmp_path),
        "--teacher-dir",
        str(tmp_path),
        "--teacher-archive",
        str(tmp_path / "missing.tar.gz"),
        "--public-val",
        str(alias),
    ]
    with pytest.raises(SystemExit, match="1"):
        main(args)
    assert "Holdout paths are unavailable" in capsys.readouterr().err


def test_evaluate_forms_withholds_then_scores_both_forms_on_synthetic_rows(tmp_path, monkeypatch):
    torch = pytest.importorskip("torch")
    from gliner2.inference.chunking import TextChunk

    from pii_pseudonymizer.candidate_report import ValidationSets

    text = "Ab Cd"
    chunk = TextChunk(text, 0, len(text), 0, 2)
    card = torch.zeros((2, len(GLINER2_LABELS)))
    v1 = torch.zeros((2, len(TARGETS)))
    card[0, GLINER2_LABELS.index("person")] = 0.9
    v1[0, TARGETS.index("full_name")] = 0.3
    v1[1, TARGETS.index("employee_id")] = 0.9

    class Detector:
        def __init__(self, labels, native, scores):
            self.labels = labels
            self.native = native
            self.scores = scores
            self.runtime = "fixture"

        def capture(self):
            return self.native, [ScoredWindow(chunk, [(0, 2), (3, 5)], self.scores)]

    published = Detector(GLINER2_LABELS, [Span(0, 2, "person")], card)
    teacher = Detector(TARGETS, [Span(3, 5, "employee_id")], v1)
    monkeypatch.setattr(union_form, "capture_scores", lambda detector, text: detector.capture())

    def row(id, **meta):
        return {
            "id": id,
            "text": text,
            "entities": [
                {"start": 0, "end": 2, "label": "full_name"},
                {"start": 3, "end": 5, "label": "employee_id"},
            ],
            **meta,
        }

    t2_path = tmp_path / "t2-val.jsonl"
    t2_path.write_text(
        "\n".join(
            json.dumps(row(id, kind=kind, source=source))
            for id, kind, source in (("1", "realistic", "csv"), ("2", "planted", "txt"))
        )
    )
    public_path = tmp_path / "validation.jsonl"
    public_path.write_text(json.dumps(row("3")))
    datasets = ValidationSets(t2_path, public_path)
    references, examined, verdict, differences = union_form.evaluate_forms(
        datasets, published, teacher, references_only=False
    )
    assert not examined
    assert verdict.form is None and verdict.threshold is None
    assert differences

    synthetic_counts = {
        (ref.name, name): (
            *(union_form.count_string(c) for c in union_form.metric_groups(mode).values()),
            str(mode.t2.lost),
        )
        for ref in references
        for name, mode in (("model", ref.model), ("regex+model", ref.combined))
    }
    monkeypatch.setattr(union_form, "ROUND2_COUNTS", synthetic_counts)
    synthetic_positives = {
        (ref.name, name): {
            dataset: {label: str(count) for label, count in positives.items()}
            for dataset, positives in (
                ("t2_val", mode.t2.false_positive_chars_by_label),
                ("public_val", mode.public_false_positive_chars_by_label),
            )
        }
        for ref in references
        for name, mode in (("model", ref.model), ("regex+model", ref.combined))
    }
    monkeypatch.setattr(union_form, "ROUND2_FALSE_POSITIVES", synthetic_positives)
    references, examined, verdict, differences = union_form.evaluate_forms(
        datasets, published, teacher, references_only=False
    )
    assert not differences
    assert verdict.form == "M" and verdict.threshold == 0.5
    assert [(row.name, row.threshold) for row in examined] == [("M", 0.5), ("P", 0.5)]
    for target in examined:
        assert target.model.t2.weighted.protected == Fraction(8, 3)
        assert union_form.gained_vs_published(target.model, references[0]) == Fraction(4, 3)
        assert target.model.t2.lost == 0
        assert target.combined.public.recall == 1


def test_reference_mismatches_catches_a_character_moved_between_labels(monkeypatch):
    def mode(t2_positives, public_positives):
        base = point("fixture", 0.5).model
        return replace(
            base,
            t2=replace(base.t2, false_positive_chars_by_label=dict(t2_positives)),
            public_false_positive_chars_by_label=dict(public_positives),
        )

    rows = [
        Result(
            PUBLISHED,
            (),
            0.5,
            "fixture",
            mode({"person": Fraction(34), "city": Fraction(392)}, {"email": Fraction(150)}),
            mode({"person": Fraction(34)}, {"email": Fraction(150), "city": Fraction(392)}),
        ),
        Result(
            TEACHER,
            (),
            0.5,
            "fixture",
            mode({"date": Fraction("1204/3")}, {}),
            mode({}, {"company": Fraction(1091)}),
        ),
    ]
    frozen_counts, frozen_positives = {}, {}
    for row in rows:
        for name, scores in (("model", row.model), ("regex+model", row.combined)):
            frozen_counts[(row.name, name)] = (
                *(
                    union_form.count_string(counts)
                    for counts in union_form.metric_groups(scores).values()
                ),
                str(scores.t2.lost),
            )
            frozen_positives[(row.name, name)] = {
                dataset: {label: str(value) for label, value in positives.items()}
                for dataset, positives in (
                    ("t2_val", scores.t2.false_positive_chars_by_label),
                    ("public_val", scores.public_false_positive_chars_by_label),
                )
            }
    monkeypatch.setattr(union_form, "ROUND2_COUNTS", frozen_counts)
    monkeypatch.setattr(union_form, "ROUND2_FALSE_POSITIVES", frozen_positives)
    assert union_form.reference_mismatches(rows) == []

    # Moving one character between labels leaves every frozen count untouched.
    positives = rows[0].model.t2.false_positive_chars_by_label
    positives["person"] -= 1
    positives["full_name"] = Fraction(1)
    assert union_form.reference_mismatches(rows) == [
        f"{PUBLISHED} model, false positives t2_val person (Round 2 [34], measured [33])",
        f"{PUBLISHED} model, false positives t2_val full_name (Round 2 [0], measured [1])",
    ]
