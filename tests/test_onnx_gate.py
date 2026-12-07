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
