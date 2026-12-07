from pii_pseudonymizer import operating_points as points
from pii_pseudonymizer.teacher_labels import POLICY31, TARGETS


def test_mapping_matches_teacher_records():
    import json
    from pathlib import Path

    models = Path(__file__).resolve().parents[1] / "models"
    v1 = json.loads((models / "teacher-v1/training.json").read_text())
    v2 = json.loads((models / "teacher-v2/training.json").read_text())

    for sha, prompts, threshold, name in [
        (v1["model_sha256"], TARGETS, 0.50, "teacher-v1"),
        (v1["epoch_1"]["sha256"], TARGETS, 0.50, "teacher-v1-epoch-1"),
        (v2["model_sha256"], POLICY31, 0.40, "v2-aug-run2-e1"),
    ]:
        assert points.resolve(sha, ["person"]).provenance() == {
            "mapping_version": points.MAPPING_VERSION,
            "mapping_sha256": points.MAPPING_SHA256,
            "archive_sha256": sha,
            "files_sha256": None,
            "name": name,
            "prompts": prompts,
            "threshold": threshold,
            "prompts_source": "mapping",
            "threshold_source": "mapping",
        }


def test_unknown_archive_preserves_fallback():
    sha = "e" * 64
    point = points.resolve(sha, ["person"]).provenance()
    assert point["archive_sha256"] == sha
    assert point["name"] is None
    assert point["prompts"] == ["person"]
    assert point["threshold"] == 0.50
    assert point["prompts_source"] == point["threshold_source"] == "fallback"


def test_overrides_are_independent():
    sha = next(sha for sha, point in points.MAPPING.items() if point.threshold == 0.40)
    point = points.resolve(sha, [], prompts=["date", "person"]).provenance()
    assert point["prompts"] == ["date", "person"]
    assert point["prompts_source"] == "override"
    assert point["threshold"] == 0.40
    assert point["threshold_source"] == "mapping"
    point = points.resolve(sha, [], threshold=0).provenance()
    assert point["prompts"] == POLICY31
    assert point["prompts_source"] == "mapping"
    assert point["threshold"] == 0
    assert point["threshold_source"] == "override"
