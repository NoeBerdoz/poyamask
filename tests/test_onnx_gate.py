"""The variant rule and the paired champion checks of the ONNX gate (#148)."""

import json
import subprocess

import pytest

from pii_anonymizer import onnx_gate
from pii_anonymizer.onnx_gate import OnnxGateError, choose_variant, meets, pooled

CHAMPION = {"n_protected": 950, "n_entities": 1000, "correct_chars": 900, "predicted_chars": 1000}


def row(protected, correct, predicted=1000):
    return {
        "n_protected": protected,
        "n_entities": 1000,
        "correct_chars": correct,
        "predicted_chars": predicted,
    }


def test_a_tie_passes_and_one_entity_less_fails():
    assert meets(row(950, 900), CHAMPION) == {"recall": True, "char_precision": True}
    assert meets(row(949, 900), CHAMPION) == {"recall": False, "char_precision": True}
    # 1799/2001 < 900/1000 although more characters are right.
    assert meets(row(950, 1799, 2001), CHAMPION)["char_precision"] is False


def test_meets_refuses_different_gold_counts():
    other = dict(row(950, 900), n_entities=999)
    with pytest.raises(OnnxGateError, match="n_entities"):
        meets(other, CHAMPION)


def test_pooled_adds_both_sets():
    assert pooled([row(1, 2, 3), row(4, 5, 6)]) == {
        "n_protected": 5,
        "n_entities": 2000,
        "correct_chars": 7,
        "predicted_chars": 9,
    }


@pytest.mark.parametrize(
    ("per_tensor", "per_channel", "chosen"),
    [
        (row(950, 900), row(960, 950), "per-tensor"),
        (row(949, 900), row(950, 900), "per-channel"),
        (row(949, 900), row(948, 990), "per-tensor"),
        (row(940, 990), row(945, 800), "per-channel"),
        (row(945, 880), row(945, 890), "per-channel"),
        (row(945, 890), row(945, 890), "per-tensor"),
    ],
)
def test_variant_rule(per_tensor, per_channel, chosen):
    variants = {"per-tensor": per_tensor, "per-channel": per_channel}
    assert choose_variant(variants, CHAMPION) == chosen


def test_variant_rule_needs_both_variants():
    with pytest.raises(OnnxGateError, match="exactly"):
        choose_variant({"per-tensor": row(1, 1)}, CHAMPION)


def test_validation_never_reads_development_or_final_sets():
    assert all("val" in path.name for path in onnx_gate.VALIDATION)
    with pytest.raises(OnnxGateError, match="never read"):
        onnx_gate._verified_dataset(onnx_gate.T2_DEV.with_name("t2-final.jsonl"))


def test_dataset_must_match_its_dvc_pointer(tmp_path):
    data = tmp_path / "set.jsonl"
    data.write_text("{}\n", encoding="utf-8")
    pointer = tmp_path / "set.jsonl.dvc"
    pointer.write_text(
        "outs:\n- md5: 0123456789abcdef0123456789abcdef\n  hash: md5\n  path: set.jsonl\n",
        encoding="utf-8",
    )
    with pytest.raises(OnnxGateError, match="DVC pointer"):
        onnx_gate._verified_dataset(data)


def git(path, *args):
    subprocess.run(["git", *args], cwd=path, check=True, capture_output=True)


def test_a_t2_dev_score_needs_the_committed_choice(tmp_path, monkeypatch):
    git(tmp_path, "init", "-q")
    monkeypatch.chdir(tmp_path)
    choice = tmp_path / "choice.json"
    choice.write_text(json.dumps({"chosen": {"archive_sha256": "a" * 64}}), encoding="utf-8")
    with pytest.raises(OnnxGateError, match="commit"):
        onnx_gate._frozen_choice(choice.relative_to(tmp_path))
    git(tmp_path, "add", "choice.json")
    git(tmp_path, "-c", "user.name=t", "-c", "user.email=t@example.org", "commit", "-qm", "c")
    assert onnx_gate._frozen_choice(choice.relative_to(tmp_path))["chosen"]
    choice.write_text("{}", encoding="utf-8")
    with pytest.raises(OnnxGateError, match="differs"):
        onnx_gate._frozen_choice(choice.relative_to(tmp_path))


def test_results_are_never_overwritten(tmp_path):
    verdict = tmp_path / "verdict.json"
    verdict.write_text("{}", encoding="utf-8")
    with pytest.raises(OnnxGateError, match="every result is kept"):
        onnx_gate._new_file(verdict)


SMALL, LARGE = {"weight-only-per-tensor": 100}, {"weight-only-per-channel": 101}


@pytest.mark.parametrize(
    ("per_tensor", "per_channel", "chosen"),
    [
        # Exactly one meets the champion: it wins, whatever the other's recall.
        (row(950, 900), row(960, 890), "weight-only-per-tensor"),
        (row(960, 890), row(950, 900), "weight-only-per-channel"),
        # Both meet: the higher pooled recall.
        (row(950, 900), row(951, 900), "weight-only-per-channel"),
        # Neither meets: the higher pooled recall, whatever the precision.
        (row(949, 990), row(948, 999), "weight-only-per-tensor"),
        (row(940, 990), row(945, 800), "weight-only-per-channel"),
        # Equal recall: the smaller file.
        (row(945, 880), row(945, 899), "weight-only-per-tensor"),
        (row(950, 900), row(950, 990), "weight-only-per-tensor"),
    ],
)
def test_weight_only_rule(per_tensor, per_channel, chosen):
    variants = {"weight-only-per-tensor": per_tensor, "weight-only-per-channel": per_channel}
    assert onnx_gate.choose_weight_only(variants, CHAMPION, {**SMALL, **LARGE}) == chosen


def test_weight_only_rule_breaks_a_size_tie_with_per_tensor_and_prefers_a_smaller_file():
    variants = {"weight-only-per-tensor": row(945, 880), "weight-only-per-channel": row(945, 880)}
    sizes = {"weight-only-per-tensor": 100, "weight-only-per-channel": 100}
    assert onnx_gate.choose_weight_only(variants, CHAMPION, sizes) == "weight-only-per-tensor"
    sizes["weight-only-per-channel"] = 99
    assert onnx_gate.choose_weight_only(variants, CHAMPION, sizes) == "weight-only-per-channel"


def test_weight_only_rule_needs_both_variants_and_their_sizes():
    with pytest.raises(OnnxGateError, match="exactly"):
        onnx_gate.choose_weight_only({"weight-only-per-tensor": row(1, 1)}, CHAMPION, SMALL)
    both = {"weight-only-per-tensor": row(1, 1), "weight-only-per-channel": row(1, 1)}
    with pytest.raises(OnnxGateError, match="exactly"):
        onnx_gate.choose_weight_only(both, CHAMPION, SMALL)


def test_weight_only_rule_sets_aside_a_file_over_the_size_limit():
    variants = {"weight-only-per-tensor": row(940, 880), "weight-only-per-channel": row(960, 990)}
    sizes = {"weight-only-per-tensor": 100, "weight-only-per-channel": 155_555_554}
    assert onnx_gate.choose_weight_only(variants, CHAMPION, sizes) == "weight-only-per-tensor"
    sizes["weight-only-per-tensor"] = 155_555_554
    with pytest.raises(OnnxGateError, match="size limit"):
        onnx_gate.choose_weight_only(variants, CHAMPION, sizes)


def test_the_first_candidate_keeps_its_rule():
    variants, rule, _ = onnx_gate.CANDIDATES["dynamic"]
    assert variants == ("per-tensor", "per-channel")
    assert rule == onnx_gate.VARIANT_RULE
    assert onnx_gate.CANDIDATES["weight-only"][1] == onnx_gate.WEIGHT_ONLY_RULE


# The browser-port amendment, 7 December 2026.
REFERENCE = onnx_gate.EQUIVALENCE_REFERENCE


def ported(protected, correct, predicted):
    return {
        "n_protected": protected,
        "n_entities": 1080,
        "correct_chars": correct,
        "predicted_chars": predicted,
    }


def test_the_band_is_the_champion_spread_across_cpus():
    from fractions import Fraction

    recall, precision = (
        onnx_gate.EQUIVALENCE_BAND["recall"],
        onnx_gate.EQUIVALENCE_BAND["char_precision"],
    )
    assert recall == (Fraction(951 - 954, 1080), Fraction(958 - 954, 1080))
    assert precision == (
        Fraction(12082, 12818) - Fraction(12052, 12724),
        Fraction(12083, 12735) - Fraction(12052, 12724),
    )
    assert onnx_gate.CHAMPION_ACROSS_CPUS[0][:2] == ((954, 1080), (12052, 12724))


@pytest.mark.parametrize(
    ("protected", "passed"), [(951, True), (950, False), (954, True), (958, True), (959, False)]
)
def test_recall_band_edges(protected, passed):
    result = onnx_gate.equivalent(ported(protected, 12052, 12724), REFERENCE)
    assert result == {"recall": passed, "char_precision": True}


@pytest.mark.parametrize(
    ("correct", "predicted", "passed"),
    [
        (12082, 12818, True),  # the lowest recorded champion precision: the lower edge
        (12081, 12818, False),
        (12083, 12735, True),  # the highest recorded champion precision: the upper edge
        (12084, 12735, False),
    ],
)
def test_precision_band_edges(correct, predicted, passed):
    result = onnx_gate.equivalent(ported(954, correct, predicted), REFERENCE)
    assert result == {"recall": True, "char_precision": passed}


def test_the_band_moves_with_the_same_run_champion():
    champion = ported(950, 12000, 12700)
    assert onnx_gate.equivalent(ported(947, 12000, 12700), champion)["recall"] is True
    assert onnx_gate.equivalent(ported(946, 12000, 12700), champion)["recall"] is False


def test_equivalence_refuses_different_gold_counts():
    with pytest.raises(OnnxGateError, match="n_entities"):
        onnx_gate.equivalent(dict(REFERENCE, n_entities=1079), REFERENCE)


def score_args(tmp_path, *extra):
    parser_args = [
        "score",
        str(tmp_path / "a.tar.gz"),
        "--choice",
        "choice.json",
        "--out",
        str(tmp_path / "verdict.json"),
        *extra,
    ]
    return parser_args


@pytest.mark.parametrize("level", ["all", "extended", "disabled"])
def test_the_amendment_scores_only_the_browser_level(tmp_path, monkeypatch, capsys, level):
    monkeypatch.setattr(
        onnx_gate, "_frozen_choice", lambda path: {"chosen": {"archive_sha256": "a"}}
    )
    with pytest.raises(SystemExit):
        onnx_gate.main(
            score_args(tmp_path, "--rule", onnx_gate.EQUIVALENCE, "--graph-optimization", level)
        )
    assert "--graph-optimization basic" in capsys.readouterr().err


def test_the_amendment_runs_only_on_the_reference_cpu(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(
        onnx_gate, "_frozen_choice", lambda path: {"chosen": {"archive_sha256": "a"}}
    )
    monkeypatch.setattr(onnx_gate, "cpu_name", lambda: "Other CPU")
    with pytest.raises(SystemExit):
        onnx_gate.main(
            score_args(tmp_path, "--rule", onnx_gate.EQUIVALENCE, "--graph-optimization", "basic")
        )
    assert "Apple M5 Max" in capsys.readouterr().err


def test_the_amendment_applies_once_per_archive(tmp_path):
    earlier = {"rule": onnx_gate.EQUIVALENCE, "candidate": {"archive_sha256": "a" * 64}}
    (tmp_path / "earlier.json").write_text(json.dumps(earlier), encoding="utf-8")
    (tmp_path / "old-rule.json").write_text(
        json.dumps({"candidate": {"archive_sha256": "b" * 64}}), encoding="utf-8"
    )
    with pytest.raises(OnnxGateError, match="already scores"):
        onnx_gate._scored_once("a" * 64, [tmp_path])
    # A verdict under the original rule does not block the amendment.
    onnx_gate._scored_once("b" * 64, [tmp_path, tmp_path / "missing"])


def test_the_two_earlier_verdicts_are_kept_and_do_not_block_the_amendment():
    for name in ("onnx-gate-t2dev.json", "onnx-gate-t2dev-2.json"):
        report = json.loads((onnx_gate.RESULTS / name).read_text(encoding="utf-8"))
        assert report["verdict"] == "FAIL" and "rule" not in report
    onnx_gate._scored_once("0" * 64, [onnx_gate.RESULTS])


def test_the_default_rule_is_the_original_one(monkeypatch):
    seen = {}
    monkeypatch.setattr(onnx_gate, "score", lambda args: seen.update(vars(args)))
    onnx_gate.main(["score", "a.tar.gz", "--choice", "c.json", "--out", "v.json"])
    assert (seen["rule"], seen["graph_optimization"]) == ("champion", "all")
