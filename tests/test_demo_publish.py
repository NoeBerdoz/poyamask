import json
import subprocess
from pathlib import Path

import pytest

from pii_anonymizer import demo_publish as demo
from pii_anonymizer import operating_points, training_pipeline

ROOT = Path(__file__).resolve().parents[1]
RUN_ID = "1" * 32
REVISION = "2" * 40
DATASET = b"example dataset"


def report_for(scenario):
    missing = scenario.protected is None
    point = operating_points.MAPPING[scenario.sha256]
    return {
        "profile": "demonstration",
        "synthetic_proof": False,
        "verdict": scenario.verdict,
        "model_sha256": scenario.sha256,
        "dataset_sha256": None if missing else demo.sha256_file(demo.DATA_POINTER.with_suffix("")),
        "run_id": RUN_ID,
        "git_sha": REVISION,
        "metrics": {}
        if missing
        else {
            "n_protected": str(scenario.protected),
            "n_entities": "1080",
            "strict_recall": "0.75",
        },
        "operating_point": None
        if missing
        else operating_points.resolve(
            scenario.sha256, point.prompts, files_sha256=point.files_sha256
        ).provenance(),
        "checks": [
            {
                "name": "T2-dev evaluation" if missing else "demonstration recall",
                "passed": scenario.verdict == "PASS",
                "detail": demo.MISSING if missing else f"{scenario.protected}/1080 >= 31/40",
            }
        ],
        "unknown_field": "https://signed.example/hidden",
    }


@pytest.mark.parametrize("name", demo.SCENARIOS)
def test_record_uses_the_expected_gate_and_sanitizes_evidence(name, tmp_path, monkeypatch):
    scenario = demo.SCENARIOS[name]
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "output"))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary"))
    monkeypatch.setenv("GITHUB_SHA", REVISION)
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "https://mlflow.example")
    monkeypatch.setenv("MLFLOW_TRACKING_PASSWORD", "private")
    monkeypatch.setattr(training_pipeline, "git_sha", lambda: REVISION)
    demo.PIPELINE.mkdir()
    scenario.training.parent.mkdir(parents=True)
    scenario.training.write_bytes((ROOT / scenario.training).read_bytes())
    demo.DATA_POINTER.parent.mkdir(parents=True)
    demo.DATA_POINTER.with_suffix("").write_bytes(DATASET)
    Path("dvc.yaml").write_text(demo.DVC_PIPELINE)
    Path("dvc.lock").write_text("stages: {}\n")
    report = report_for(scenario)
    commands = []

    def run(command, **kwargs):
        commands.append(command)
        if command[-1] != "verdict":
            training_pipeline.REPORT.write_text(json.dumps(report))
            return subprocess.CompletedProcess(command, 0, "private", "")
        passed = scenario.verdict == "PASS"
        return subprocess.CompletedProcess(
            command, int(not passed), "", "" if passed else demo.REFUSAL
        )

    monkeypatch.setattr(demo.subprocess, "run", run)
    demo.record(scenario)
    expected_module = (
        "pii_anonymizer.gate" if scenario.protected is None else "pii_anonymizer.training_pipeline"
    )
    assert commands[0][2] == expected_module
    assert commands[1][-1] == "verdict"
    assert set(path.name for path in demo.EVIDENCE.iterdir()) == {
        "gate.json",
        "gate.log",
        "verdict.log",
        "dvc.yaml",
        "dvc.lock",
    }
    for path in demo.EVIDENCE.iterdir():
        assert "private" not in path.read_text()
        assert "signed.example" not in path.read_text()
    assert ("gate_run_id=" in Path("output").read_text()) == (scenario.verdict == "PASS")
    summary = Path("summary").read_text()
    assert RUN_ID in summary
    assert scenario.sha256 in summary
    assert demo.PARAMS_SHA256 in summary
    assert scenario.verdict in summary


@pytest.mark.parametrize("name", ["degraded-epoch-1", "missing-evaluation"])
def test_infrastructure_errors_and_wrong_refusals_fail(name, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    dataset = demo.DATA_POINTER.with_suffix("")
    dataset.parent.mkdir(parents=True)
    dataset.write_bytes(DATASET)
    scenario = demo.SCENARIOS[name]
    report = report_for(scenario)
    with pytest.raises(demo.DemoError, match="unexpected exit"):
        demo.check_outcome(scenario, report, 1, 1, demo.REFUSAL)
    with pytest.raises(demo.DemoError, match="unexpected exit"):
        demo.check_outcome(scenario, report, 0, 2, demo.REFUSAL)
    with pytest.raises(demo.DemoError, match="unexpected exit"):
        demo.check_outcome(scenario, report, 0, 1, "could not record the gate")
    report["checks"][0]["detail"] = "wrong failure"
    with pytest.raises(demo.DemoError, match="expected check"):
        demo.check_outcome(scenario, report, 0, 1, demo.REFUSAL)


@pytest.mark.parametrize("name", demo.SCENARIOS)
def test_scenarios_match_committed_pointers_and_training_records(name):
    scenario = demo.SCENARIOS[name]
    assert (ROOT / f"{scenario.archive}.dvc").is_file()
    training = json.loads((ROOT / scenario.training).read_bytes())
    expected = (
        training["epoch_1"]["sha256"] if name == "degraded-epoch-1" else training["model_sha256"]
    )
    assert scenario.sha256 == expected
    assert demo.sha256_file(ROOT / "params.yaml") == demo.PARAMS_SHA256


def test_verify_archive_checks_both_expected_digest_and_bytes(tmp_path):
    archive = tmp_path / "archive"
    archive.write_bytes(b"archive")
    digest = demo.sha256_file(archive)
    scenario = demo.Scenario(archive, digest, "PASS", 991)
    demo.verify_archive(scenario, digest)
    with pytest.raises(demo.DemoError, match="SHA-256"):
        demo.verify_archive(scenario, "a" * 64)
    archive.write_bytes(b"changed")
    with pytest.raises(demo.DemoError, match="SHA-256"):
        demo.verify_archive(scenario, digest)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("channel", "release"),
        ("model", "pii-student"),
        ("version", 4),
        ("version", "5"),
        ("sha256", "f" * 64),
        ("gate_run_id", "3" * 32),
    ],
)
def test_offer_requires_the_exact_version_hash_and_gate(key, value):
    offer = {
        "channel": "demo",
        "model": "pii-teacher-demo",
        "version": 5,
        "sha256": demo.V2_SHA256,
        "gate_run_id": RUN_ID,
        "download_url": "https://signed.example",
    }
    demo.verify_offer(offer, 5, demo.V2_SHA256, RUN_ID)
    with pytest.raises(demo.DemoError, match="did not offer"):
        demo.verify_offer({**offer, key: value}, 5, demo.V2_SHA256, RUN_ID)
