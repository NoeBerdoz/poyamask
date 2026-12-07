import hashlib
import json
import subprocess
import sys
from fractions import Fraction
from io import BytesIO
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import pytest
import requests
from google.auth.credentials import AnonymousCredentials
from google.auth.transport.requests import AuthorizedSession
from google.cloud import storage
from urllib3.response import HTTPResponse

from pii_pseudonymizer import demo_publish as demo
from pii_pseudonymizer import operating_points, training_pipeline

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
    monkeypatch.setattr(demo, "T2_DEV_SHA256", hashlib.sha256(DATASET).hexdigest())
    demo.PIPELINE.mkdir()
    if not scenario.student:
        record = scenario.archive.with_name("training.json")
        record.parent.mkdir(parents=True)
        record.write_bytes((ROOT / record).read_bytes())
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
        "pii_pseudonymizer.gate"
        if scenario.protected is None
        else "pii_pseudonymizer.training_pipeline"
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


STUDENTS = ["publish-delivered-student", "publish-control-student"]


def student_report(name, count):
    scenario = demo.SCENARIOS[name]
    point = operating_points.MAPPING[scenario.sha256]
    return {
        "profile": "demonstration",
        "synthetic_proof": False,
        "verdict": "PASS",
        "model_sha256": scenario.sha256,
        "dataset_sha256": demo.T2_DEV_SHA256,
        "run_id": RUN_ID,
        "git_sha": REVISION,
        "metrics": {"n_protected": str(count), "n_entities": "1080", "strict_recall": "0.8"},
        "operating_point": operating_points.resolve(
            scenario.sha256, point.prompts, files_sha256=point.files_sha256
        ).provenance(),
        "checks": [
            {
                "name": "demonstration recall",
                "passed": True,
                "detail": f"{count}/1080 >= 31/40",
            }
        ],
    }


@pytest.mark.parametrize("name", STUDENTS)
@pytest.mark.parametrize("count", [837, 889, 951, 1080])
def test_student_pass_is_accepted_at_any_count_above_the_floor(name, count):
    scenario = demo.SCENARIOS[name]
    check = demo.check_outcome(scenario, student_report(name, count), 0, 0, "")
    assert check == f"demonstration recall: PASS - {count}/1080 >= 31/40"


@pytest.mark.parametrize("name", STUDENTS)
@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda r: r["metrics"].pop("n_protected"), "missing or invalid"),
        (lambda r: r["metrics"].update(n_protected=""), "missing or invalid"),
        (lambda r: r["metrics"].update(n_entities="1079"), "missing or invalid"),
        (lambda r: r["metrics"].update(n_protected="836"), "below the demonstration floor"),
        (lambda r: r["metrics"].update(n_protected="1081"), "below the demonstration floor"),
        (lambda r: r.update(dataset_sha256="f" * 64), "frozen T2-dev"),
        (lambda r: r.update(dataset_sha256=None), "frozen T2-dev"),
        (lambda r: r.update(model_sha256="f" * 64), "identity or verdict"),
        (lambda r: r.update(verdict="FAIL"), "identity or verdict"),
        (lambda r: r["checks"][0].update(passed=False), "expected check"),
        (lambda r: r["checks"][0].update(detail="836/1080 >= 31/40"), "expected check"),
        (lambda r: r["checks"].append(r["checks"][0]), "expected check"),
    ],
)
def test_student_without_complete_pass_evidence_is_refused(name, change, message):
    report = student_report(name, 889)
    change(report)
    with pytest.raises(demo.DemoError, match=message):
        demo.check_outcome(demo.SCENARIOS[name], report, 0, 0, "")


@pytest.mark.parametrize("name", STUDENTS)
def test_student_gate_failure_or_refusal_is_not_a_success(name):
    scenario = demo.SCENARIOS[name]
    report = student_report(name, 889)
    with pytest.raises(demo.DemoError, match="unexpected exit"):
        demo.check_outcome(scenario, report, 0, 1, demo.REFUSAL)
    with pytest.raises(demo.DemoError, match="unexpected exit"):
        demo.check_outcome(scenario, report, 1, 0, "")
    with pytest.raises(demo.DemoError, match="unexpected exit"):
        demo.check_outcome(scenario, report, 0, 0, "could not record the gate")


def test_degraded_refusal_still_needs_its_exact_count(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    dataset = demo.DATA_POINTER.with_suffix("")
    dataset.parent.mkdir(parents=True)
    dataset.write_bytes(DATASET)
    scenario = demo.SCENARIOS["degraded-epoch-1"]
    report = report_for(scenario)
    assert demo.check_outcome(scenario, report, 0, 1, demo.REFUSAL) == (
        "demonstration recall: FAIL - 806/1080 >= 31/40"
    )
    report["metrics"]["n_protected"] = "805"
    report["checks"][0]["detail"] = "805/1080 >= 31/40"
    with pytest.raises(demo.DemoError, match="differ from the expected counts"):
        demo.check_outcome(scenario, report, 0, 1, demo.REFUSAL)


def test_floor_and_dataset_match_params():
    import yaml

    settings = yaml.safe_load((ROOT / "params.yaml").read_bytes())["quality_gate"]
    assert demo.T2_DEV_SHA256 == settings["t2_dev_sha256"]
    assert demo.FLOOR == Fraction(settings["demonstration"]["min_recall"])


@pytest.mark.parametrize(
    ("runtime", "engine"),
    [
        ("torch 2.9.1 int8 onednn activation_range=reduced", "onednn"),
        ("torch 2.9.1 int8 qnnpack activation_range=full", "qnnpack"),
        ("torch 2.9.1 int8 `unknown` activation_range=full", "not recorded"),
        (None, "not recorded"),
    ],
)
def test_student_record_writes_measured_count_and_engine(runtime, engine, tmp_path, monkeypatch):
    name = "publish-control-student"
    scenario = demo.SCENARIOS[name]
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "output"))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary"))
    monkeypatch.setenv("GITHUB_SHA", REVISION)
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "https://mlflow.example")
    monkeypatch.setenv("MLFLOW_TRACKING_PASSWORD", "private")
    monkeypatch.setattr(training_pipeline, "git_sha", lambda: REVISION)
    monkeypatch.setattr(demo, "T2_DEV_SHA256", hashlib.sha256(DATASET).hexdigest())
    demo.DATA_POINTER.parent.mkdir(parents=True)
    demo.DATA_POINTER.with_suffix("").write_bytes(DATASET)
    training_pipeline.RESULTS.mkdir(parents=True)
    if runtime:
        (training_pipeline.RESULTS / "results.csv").write_text(
            "model,model_sha256,runtime\n"
            f"teacher,{scenario.sha256},torch int8 fbgemm x\n"
            f"checkpoint,{scenario.sha256},{runtime}\n"
        )
    Path("dvc.yaml").write_text(demo.DVC_PIPELINE)
    Path("dvc.lock").write_text("stages: {}\n")
    report = student_report(name, 889)

    def run(command, **kwargs):
        if command[-1] != "verdict":
            training_pipeline.REPORT.write_text(json.dumps(report))
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(demo.subprocess, "run", run)
    demo.record(scenario)

    summary = Path("summary").read_text()
    assert "Measured recall on this runner: `889/1080`" in summary
    assert "floor `837/1080`" in summary
    assert "Apple silicon reference `895/1080`" in summary
    assert f"int8 quantized engine: `{engine}`" in summary
    evidence = json.loads((demo.EVIDENCE / "gate.json").read_text())
    assert evidence["measured_recall"] == "889/1080"
    assert evidence["demonstration_floor"] == "837/1080"
    assert evidence["quantized_engine"] == engine
    log = (demo.EVIDENCE / "gate.log").read_text()
    assert "demonstration recall: PASS - 889/1080 >= 31/40" in log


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
def test_scenarios_match_committed_pointers_and_training_records(name, monkeypatch):
    monkeypatch.chdir(ROOT)
    scenario = demo.SCENARIOS[name]
    assert (ROOT / f"{scenario.archive}.dvc").is_file()
    training = scenario.training_record
    expected = (
        training["epoch_1"]["sha256"] if name == "degraded-epoch-1" else training["model_sha256"]
    )
    if scenario.student:
        selection = json.loads(scenario.student.selection.read_bytes())
        assert selection["source_checkpoint_sha256"] == expected
        assert scenario.sha256 == scenario.student.archive_sha256
    else:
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


def write_pointer(path, payload):
    digest = hashlib.md5(payload, usedforsecurity=False).hexdigest()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.with_name(f"{path.name}.dvc").write_text(
        f"outs:\n- md5: {digest}\n  size: {len(payload)}\n  hash: md5\n  path: {path.name}\n"
    )
    return f"dvcstore/files/md5/{digest[:2]}/{digest[2:]}"


def install_exact_get_transport(monkeypatch, objects):
    bucket = "tsm-machledata-anonymizer-dvc"
    prefix = f"/download/storage/v1/b/{bucket}/o/"
    requests_seen = []
    credentials = AnonymousCredentials()
    session = AuthorizedSession(credentials)

    def send(request, **kwargs):
        url = urlsplit(request.url)
        assert request.method == "GET"
        assert url.netloc == "storage.googleapis.com"
        assert url.path.startswith(prefix)
        assert parse_qs(url.query) == {"alt": ["media"]}
        name = unquote(url.path.removeprefix(prefix))
        assert name in objects
        requests_seen.append(name)
        payload = objects[name]
        response = requests.Response()
        response.status_code = 200
        response.headers["Content-Length"] = str(len(payload))
        response.raw = HTTPResponse(
            body=BytesIO(payload), headers=response.headers, preload_content=False
        )
        return response

    monkeypatch.setattr(session, "send", send)
    client = storage.Client(project="test-project", credentials=credentials, _http=session)
    monkeypatch.setattr(storage, "Client", lambda: client)
    return requests_seen


@pytest.mark.parametrize("include_dataset", [True, False])
def test_cold_input_fetch_uses_only_exact_object_gets(tmp_path, monkeypatch, include_dataset):
    monkeypatch.chdir(tmp_path)
    scenario = demo.SCENARIOS["publish-delivered-student"]
    archive = b"student archive fixture"
    dataset = demo.DATA_POINTER.with_suffix("")
    objects = {}
    if include_dataset:
        objects[write_pointer(dataset, DATASET)] = DATASET
    objects[write_pointer(scenario.archive, archive)] = archive
    calls = install_exact_get_transport(monkeypatch, objects)
    argv = ["demo_publish", "publish-delivered-student", "fetch"]
    if include_dataset:
        argv.append("--with-dataset")
    monkeypatch.setattr(sys, "argv", argv)

    demo.main()

    assert calls == list(objects)
    assert scenario.archive.read_bytes() == archive
    assert dataset.exists() == include_dataset
    if include_dataset:
        assert dataset.read_bytes() == DATASET
    assert not Path(".dvc/cache").exists()


@pytest.mark.parametrize(("payload", "field"), [(b"short", "size"), (b"wrong bytes", "MD5")])
def test_input_fetch_rejects_wrong_size_or_md5(tmp_path, monkeypatch, capsys, payload, field):
    monkeypatch.chdir(tmp_path)
    scenario = demo.SCENARIOS["publish-delivered-student"]
    name = write_pointer(scenario.archive, b"right bytes")
    calls = install_exact_get_transport(monkeypatch, {name: payload})
    monkeypatch.setattr(sys, "argv", ["demo_publish", "publish-delivered-student", "fetch"])

    with pytest.raises(SystemExit) as error:
        demo.main()

    assert error.value.code == 1
    assert calls == [name]
    assert f"does not match the DVC pointer {field}" in capsys.readouterr().err
    assert not scenario.archive.exists()
    assert sorted(scenario.archive.parent.iterdir()) == [
        scenario.archive.with_name(f"{scenario.archive.name}.dvc")
    ]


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
        "model": "pii-student-demo",
        "version": 5,
        "sha256": demo.V2_SHA256,
        "gate_run_id": RUN_ID,
        "download_url": "https://signed.example",
    }
    demo.verify_offer(offer, 5, demo.V2_SHA256, RUN_ID)
    with pytest.raises(demo.DemoError, match="did not offer"):
        demo.verify_offer({**offer, key: value}, 5, demo.V2_SHA256, RUN_ID)


def test_dispatch_choices_and_publisher_match_the_scenarios():
    import yaml

    workflow = yaml.load(
        (ROOT / ".github/workflows/demo-publish.yml").read_bytes(), Loader=yaml.BaseLoader
    )
    options = workflow["on"]["workflow_dispatch"]["inputs"]["scenario"]["options"]
    assert options == list(demo.SCENARIOS)
    publish = workflow["jobs"]["publish"]
    assert "needs.gate.outputs.verdict == 'PASS'" in publish["if"]
    assert publish["environment"] == "demo-publish"
    for name, scenario in demo.SCENARIOS.items():
        assert (f"inputs.scenario == '{name}'" in publish["if"]) == (scenario.student is not None)
    assert any("--model student --target demo" in step.get("run", "") for step in publish["steps"])
    assert any("verify-publication" in step.get("run", "") for step in publish["steps"])
