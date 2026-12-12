import hashlib
import json
import sys
from fractions import Fraction
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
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


CHAMPION = {
    "channel": "desktop",
    "registered_model": "pii-student-demo",
    "version": 4,
    "archive_sha256": demo.DELIVERED.archive_sha256,
    "archive_uri": f"gs://bucket/{demo.DELIVERED.object_name}",
    "archive_generation": "1796431177793180",
    "gate_run_id": "f" * 32,
    "source": "alias",
}
COUNTS = {
    "degraded-epoch-1": 806,
    "missing-evaluation": None,
    "publish-delivered-student": 951,
    "publish-control-student": 893,
}
JOB = "benchmark-job"
INT8 = {
    "precision": "int8",
    "quantized_engine": "onednn",
    "activation_range": "reduced",
    "float_activation_layers": "()",
    "torch_version": "2.15.0+cpu",
}


def point_of(digest):
    mapped = operating_points.MAPPING[digest]
    point = operating_points.resolve(digest, mapped.prompts, files_sha256=mapped.files_sha256)
    return json.dumps(point.provenance())


def write_rows(path, rows):
    import csv

    columns = sorted({key for row in rows for key in row})
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, columns)
        writer.writeheader()
        writer.writerows(rows)


def stage_results(name, dataset_sha256, *, champion_count=951, recall=None):
    """Write the rows the paired evaluation writes, with the counts of this scenario."""
    scenario = demo.SCENARIOS[name]
    results = training_pipeline.RESULTS
    results.mkdir(parents=True, exist_ok=True)
    count = COUNTS[name] if recall is None else recall
    if count is None:
        (results / "results.csv").write_text("model,dataset,benchmark_job\n")
        return
    common = {
        "dataset": "t2-dev",
        "dataset_sha256": dataset_sha256,
        "cpu": "AMD EPYC",
        "threads": "4",
        "n_entities": "1080",
        "benchmark_job": JOB,
    }
    latency = {
        "latency_inputs": "30",
        "latency_calls": "300",
        "latency_ids_sha256": "e" * 64,
    }
    size = "154172538" if scenario.student else "1244444426"
    rows = [
        common
        | latency
        | {
            "model": "checkpoint",
            "n_protected": str(count),
            "correct_chars": "12050",
            "predicted_chars": "12754",
            "size_bytes": size,
            "latency_p95_ms_raw": "90",
            "model_sha256": scenario.sha256,
            "operating_point": point_of(scenario.sha256),
        },
        common
        | {
            "model": "champion",
            "n_protected": str(champion_count),
            "correct_chars": "12050",
            "predicted_chars": "12754",
            "size_bytes": "154172538",
            "model_sha256": CHAMPION["archive_sha256"],
        },
        common
        | latency
        | {
            "model": "teacher",
            "n_protected": "990",
            "correct_chars": "12000",
            "predicted_chars": "12500",
            "size_bytes": "1244444426",
            "latency_p95_ms_raw": "150",
            "model_sha256": operating_points.TEACHER_V1_SHA256,
        },
    ]
    write_rows(results / "results.csv", rows)
    per_type = [
        {
            "model": "regex+checkpoint",
            "dataset": "t2-dev",
            "label": label,
            "n_protected": "40",
            "n_entities": "40",
            "dataset_sha256": dataset_sha256,
            "benchmark_job": JOB,
            "model_sha256": scenario.sha256,
        }
        for label in ("AVS", "IBAN", "PHONE")
    ]
    write_rows(results / "recall_per_type.csv", per_type)
    candidate = INT8 if scenario.student else {"precision": "fp32", "torch_version": "2.15.0"}
    runtime = {"benchmark_job": JOB, "models": {"checkpoint": candidate, "champion": INT8}}
    (results / "runtime.json").write_text(json.dumps(runtime))
    (results / "origin.json").write_text(json.dumps({"git_sha": REVISION, "benchmark_job": JOB}))


@pytest.fixture
def gate_dir(tmp_path, monkeypatch):
    """A checkout with frozen T2-dev, the champion record and a recording MLflow."""
    import yaml

    from pii_pseudonymizer import tracking

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "output"))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary"))
    monkeypatch.setenv("GITHUB_SHA", REVISION)
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "https://mlflow.example")
    monkeypatch.setenv("MLFLOW_TRACKING_PASSWORD", "private")
    monkeypatch.setattr(training_pipeline, "git_sha", lambda: REVISION)
    dataset_sha256 = hashlib.sha256(DATASET).hexdigest()
    config = yaml.safe_load((ROOT / "params.yaml").read_text())
    config["quality_gate"]["t2_dev_sha256"] = dataset_sha256
    Path("params.yaml").write_text(yaml.safe_dump(config))
    write_pointer(demo.DATA_POINTER.with_suffix(""), DATASET)
    demo.DATA_POINTER.with_suffix("").write_bytes(DATASET)
    demo.PIPELINE.mkdir()
    demo.CHAMPION_RECORD.write_text(json.dumps(CHAMPION))
    Path("dvc.yaml").write_text(demo.DVC_PIPELINE)
    Path("dvc.lock").write_text("stages: {}\n")
    logged = {"params": {}, "tags": {}, "metrics": {}}

    class Run:
        info = SimpleNamespace(run_id=RUN_ID)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(tracking, "tracked_run", lambda *args, **kwargs: Run())
    import mlflow

    monkeypatch.setattr(mlflow, "set_tags", lambda tags, **_: logged["tags"].update(tags))
    monkeypatch.setattr(mlflow, "log_params", lambda values, **_: logged["params"].update(values))
    monkeypatch.setattr(
        mlflow, "log_param", lambda key, value, **_: logged["params"].update({key: value})
    )
    monkeypatch.setattr(mlflow, "log_metrics", lambda values, **_: logged["metrics"].update(values))
    return SimpleNamespace(path=tmp_path, dataset_sha256=dataset_sha256, logged=logged)


def prepare(name):
    scenario = demo.SCENARIOS[name]
    if not scenario.student:
        record = scenario.archive.with_name("training.json")
        record.parent.mkdir(parents=True, exist_ok=True)
        record.write_bytes((ROOT / record).read_bytes())
    return scenario


EXPECTED = {
    "degraded-epoch-1": ("FAIL", "challenger 806/1080 < champion 951/1080"),
    "missing-evaluation": ("FAIL", None),
    "publish-delivered-student": ("PASS", "challenger 951/1080 >= champion 951/1080"),
    "publish-control-student": ("FAIL", "challenger 893/1080 < champion 951/1080"),
}


@pytest.mark.parametrize("name", demo.SCENARIOS)
def test_each_scenario_records_its_champion_verdict(name, gate_dir):
    scenario = prepare(name)
    stage_results(name, gate_dir.dataset_sha256)
    demo.record(scenario)
    verdict, detail = EXPECTED[name]
    assert scenario.verdict == verdict
    evidence = json.loads((demo.EVIDENCE / "gate.json").read_text())
    assert evidence["verdict"] == verdict
    assert evidence["champion"]["version"] == 4
    if detail:
        assert evidence["checks"][0]["detail"] == detail
        assert evidence["fractions"]["champion recall"]["champion"] == "951/1080"
    else:
        assert evidence["checks"] == [
            {"name": "T2-dev evaluation", "passed": False, "detail": demo.MISSING}
        ]
    params = gate_dir.logged["params"]
    assert params["gate_status"] == verdict
    assert params["gate_rule"] == "champion-challenger"
    assert params["gate_channel"] == "desktop"
    assert params["gate_profile"] == "demonstration"
    assert params["champion.version"] == "4"
    assert params["champion.archive_sha256"] == CHAMPION["archive_sha256"]
    assert params["model_sha256"] == scenario.sha256
    if scenario.student:
        assert gate_dir.logged["tags"]["training_run_id"] == scenario.student.training_run_id
        assert gate_dir.logged["tags"]["operating_point"]
    output = Path("output").read_text()
    assert f"verdict={verdict}" in output and f"gate_run_id={RUN_ID}" in output
    assert evidence["expectation_differences"] == []
    summary = Path("summary").read_text()
    for text in (RUN_ID, scenario.sha256, demo.PARAMS_SHA256, verdict, "| Champion |"):
        assert text in summary
    for path in demo.EVIDENCE.iterdir():
        assert "private" not in path.read_text()


def test_the_control_student_passed_the_old_floor_but_fails_against_the_champion(gate_dir):
    scenario = prepare("publish-control-student")
    # On 7 December the control protected 895/1080 on a laptop, above the 837/1080 floor.
    assert scenario.protected == 895 and Fraction(895, 1080) >= Fraction(837, 1080)
    stage_results("publish-control-student", gate_dir.dataset_sha256)
    demo.record(scenario)
    assert json.loads((demo.EVIDENCE / "gate.json").read_text())["verdict"] == "FAIL"


@pytest.mark.parametrize(
    ("name", "changes", "verdict", "note"),
    [
        ("publish-control-student", {"recall": 951}, "PASS", "scenario expects FAIL"),
        ("publish-delivered-student", {"recall": 950}, "FAIL", "scenario expects PASS"),
        ("degraded-epoch-1", {"recall": 805}, "FAIL", "the scenario expects 806/1080"),
    ],
)
def test_an_unexpected_verdict_is_reported_and_the_measured_verdict_decides(
    name, changes, verdict, note, gate_dir
):
    scenario = prepare(name)
    stage_results(name, gate_dir.dataset_sha256, **changes)
    demo.record(scenario)
    evidence = json.loads((demo.EVIDENCE / "gate.json").read_text())
    assert evidence["verdict"] == verdict
    assert any(note in difference for difference in evidence["expectation_differences"])
    assert f"verdict={verdict}" in Path("output").read_text()
    assert note in Path("summary").read_text()


def test_a_challenger_that_beats_the_champion_passes(gate_dir):
    scenario = prepare("publish-delivered-student")
    stage_results("publish-delivered-student", gate_dir.dataset_sha256, recall=960)
    demo.record(scenario)
    assert gate_dir.logged["params"]["gate_status"] == "PASS"


def test_evaluation_from_another_checkout_is_refused(gate_dir):
    scenario = prepare("publish-delivered-student")
    stage_results("publish-delivered-student", gate_dir.dataset_sha256)
    origin = training_pipeline.RESULTS / "origin.json"
    origin.write_text(json.dumps({"git_sha": "3" * 40, "benchmark_job": JOB}))
    with pytest.raises(demo.DemoError, match="different checkout"):
        demo.record(scenario)


@pytest.mark.parametrize("name", ["publish-control-student", "degraded-epoch-1"])
def test_stage_names_the_champion_archive_and_teacher_as_dependencies(name, gate_dir, monkeypatch):
    import shutil

    import yaml

    scenario = prepare(name)
    scenario.archive.parent.mkdir(parents=True, exist_ok=True)
    scenario.archive.write_bytes(b"archive fixture")
    monkeypatch.setattr(demo, "verify_archive", lambda *_: None)
    record = Path(".champion.json")
    record.write_text(json.dumps(CHAMPION))
    shutil.rmtree(demo.PIPELINE)
    demo.stage(scenario, record)
    evaluate = yaml.safe_load(Path("dvc.yaml").read_text())["stages"]["evaluate"]
    assert evaluate["cmd"] == f"python -m pii_pseudonymizer.demo_publish {name} evaluate"
    for dependency in (
        str(demo.DELIVERED.archive),
        str(demo.DELIVERED.selection),
        "models/teacher-v1/model.tar.gz",
        ".pipeline/champion.json",
        ".pipeline/model.tar.gz",
    ):
        assert dependency in evaluate["deps"]
    assert json.loads(demo.CHAMPION_RECORD.read_text()) == CHAMPION


def test_stage_refuses_a_champion_that_is_not_a_locked_student(gate_dir, monkeypatch):
    import shutil

    scenario = prepare("publish-control-student")
    scenario.archive.parent.mkdir(parents=True, exist_ok=True)
    scenario.archive.write_bytes(b"archive fixture")
    monkeypatch.setattr(demo, "verify_archive", lambda *_: None)
    record = Path(".champion.json")
    record.write_text(json.dumps(CHAMPION | {"archive_sha256": "9" * 64}))
    shutil.rmtree(demo.PIPELINE)
    with pytest.raises(demo.DemoError, match="not a locked demonstration student"):
        demo.stage(scenario, record)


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


def test_dataset_matches_params():
    import yaml

    settings = yaml.safe_load((ROOT / "params.yaml").read_bytes())["quality_gate"]
    assert demo.T2_DEV_SHA256 == settings["t2_dev_sha256"]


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
    assert options == [*demo.SCENARIOS, "check-web-runtime"]
    publish = workflow["jobs"]["publish"]
    assert "needs.gate.outputs.verdict == 'PASS'" in publish["if"]
    assert publish["environment"] == "model-publish"
    for name, scenario in demo.SCENARIOS.items():
        assert (f"inputs.scenario == '{name}'" in publish["if"]) == (scenario.student is not None)
    assert any("--model student --target demo" in step.get("run", "") for step in publish["steps"])
    assert any("verify-publication" in step.get("run", "") for step in publish["steps"])


class _Offers:
    """A backend that answers each request with the next reply: a status or an offer."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.requests = []

    def open(self, request, timeout):
        from urllib.error import HTTPError

        self.requests.append(request)
        reply = self.replies.pop(0)
        if isinstance(reply, int):
            raise HTTPError(request.full_url, reply, "status", {}, BytesIO(b"secret detail"))
        if isinstance(reply, Exception):
            raise reply
        return BytesIO(json.dumps(reply).encode())


def _offer(version=5):
    return {
        "channel": "demo",
        "model": "pii-student-demo",
        "version": version,
        "sha256": demo.V2_SHA256,
        "gate_run_id": RUN_ID,
    }


def _check(monkeypatch, replies):
    backend = _Offers(replies)
    monkeypatch.setattr(demo, "build_opener", lambda *handlers: backend)
    waits = []
    try:
        demo.check_offer(
            "https://demo.example", "tok3n", 5, demo.V2_SHA256, RUN_ID, sleep=waits.append
        )
    finally:
        backend.waits = waits
    return backend


def test_offer_check_retries_a_503_then_passes(monkeypatch, capsys):
    from urllib.error import URLError

    backend = _check(monkeypatch, [503, URLError(ConnectionRefusedError()), _offer()])
    assert backend.waits == list(demo.OFFER_RETRY_DELAYS[:2])
    assert backend.requests[0].get_header("Authorization") == "Bearer tok3n"
    out = capsys.readouterr().out
    assert "(503)" in out and "tok3n" not in out and "demo.example" not in out


def test_offer_check_fails_after_the_bound_of_503(monkeypatch):
    from urllib.error import HTTPError

    attempts = len(demo.OFFER_RETRY_DELAYS) + 1
    assert attempts == 6 and sum(demo.OFFER_RETRY_DELAYS) == 90
    with pytest.raises(HTTPError) as failed:
        _check(monkeypatch, [503] * attempts + [_offer()])
    assert failed.value.code == 503


@pytest.mark.parametrize("reply", [401, 404, _offer(version=4)])
def test_offer_check_fails_at_once_on_a_client_error_or_another_version(monkeypatch, reply):
    from urllib.error import HTTPError

    backend = _Offers([reply, _offer()])
    monkeypatch.setattr(demo, "build_opener", lambda *handlers: backend)
    waits = []
    with pytest.raises((HTTPError, demo.DemoError)):
        demo.check_offer(
            "https://demo.example", "tok3n", 5, demo.V2_SHA256, RUN_ID, sleep=waits.append
        )
    assert waits == [] and len(backend.requests) == 1
