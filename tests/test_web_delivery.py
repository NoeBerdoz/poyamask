"""The web delivery: archive checks, the web gate rule, publication and fetch refusals."""

import hashlib
import io
import json
import re
import shutil
import subprocess
import tarfile
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from google.api_core.exceptions import NotFound, PreconditionFailed
from mlflow.tracking import MlflowClient

from pii_pseudonymizer import champion, onnx_student, registry
from pii_pseudonymizer import web_delivery as web
from pii_pseudonymizer.demo_students import DELIVERED
from pii_pseudonymizer.teacher_labels import POLICY31

ROOT = Path(__file__).resolve().parents[1]
# The publisher's current-champion check. The fixture stands it in; one test runs it for real.
REQUIRE_CURRENT = web._require_current_champion
DATASET_SHA = "e" * 64


def build(tmp_path: Path, *, variant=web.VARIANT, model=b"graph", name="web.tar.gz") -> Path:
    folder = tmp_path / f"files-{name}"
    folder.mkdir()
    (folder / "model.onnx").write_bytes(model)
    (folder / "tokenizer.json").write_text('{"tokenizer": true}')
    (folder / "labels.json").write_text(json.dumps(list(POLICY31)))
    out = tmp_path / name
    onnx_student.build_archive(
        folder / "model.onnx",
        folder / "tokenizer.json",
        folder / "labels.json",
        out,
        details={
            "variant": variant,
            "threshold": DELIVERED.threshold,
            "source_checkpoint_sha256": DELIVERED.source_checkpoint_sha256,
            "fp32_onnx_sha256": "f" * 64,
        },
    )
    return out


def test_archive_layout_matches_the_onnx_student_module():
    assert web.ARCHIVE_FILES == onnx_student.ARCHIVE_FILES
    assert web.MANIFEST_FORMAT == onnx_student.MANIFEST_FORMAT
    assert (web.MODEL_FILE, web.TOKENIZER_FILE, web.LABELS_FILE, web.MANIFEST_FILE) == (
        onnx_student.MODEL_FILE,
        onnx_student.TOKENIZER_FILE,
        onnx_student.LABELS_FILE,
        onnx_student.MANIFEST_FILE,
    )


def test_two_builds_of_the_same_files_give_the_same_archive(tmp_path):
    first = build(tmp_path, name="a.tar.gz")
    second = build(tmp_path, name="b.tar.gz")
    assert first.read_bytes() == second.read_bytes()
    manifest = web.read_manifest(first, web.sha256_file(first))
    assert manifest["variant"] == web.VARIANT
    assert sorted(manifest["files"]) == ["labels.json", "model.onnx", "tokenizer.json"]


def test_read_manifest_refuses_a_different_digest_variant_or_entry(tmp_path):
    archive = build(tmp_path)
    with pytest.raises(web.WebDeliveryError, match="SHA-256 differs"):
        web.read_manifest(archive, "0" * 64)
    other = build(tmp_path, variant="weight-only-per-tensor", name="tensor.tar.gz")
    with pytest.raises(web.WebDeliveryError, match="documented export"):
        web.read_manifest(other, web.sha256_file(other))
    extra = tmp_path / "extra.tar.gz"
    with tarfile.open(archive) as source, tarfile.open(extra, "w:gz") as target:
        for member in source.getmembers():
            target.addfile(member, source.extractfile(member))
        info = tarfile.TarInfo("notes.txt")
        info.size = 0
        target.addfile(info)
    with pytest.raises(web.WebDeliveryError, match="Unexpected web archive entries"):
        web.read_manifest(extra, web.sha256_file(extra))


def test_read_manifest_refuses_a_file_that_differs_from_the_manifest(tmp_path):
    archive = build(tmp_path)
    changed = tmp_path / "changed.tar.gz"
    with tarfile.open(archive) as source, tarfile.open(changed, "w:gz") as target:
        for member in source.getmembers():
            data = source.extractfile(member).read()
            if member.name == "model.onnx":
                data = b"grapH"
            member.size = len(data)
            target.addfile(member, io.BytesIO(data))
    with pytest.raises(web.WebDeliveryError, match="model.onnx differs"):
        web.read_manifest(changed, web.sha256_file(changed))


def test_object_names_are_content_addressed():
    assert web.object_name("a" * 64) == f"runs/web-students/models/{'a' * 64}/model.tar.gz"
    with pytest.raises(web.WebDeliveryError):
        web.object_name("../x")


def test_frozen_t2_dev_is_the_committed_params_dataset():
    assert (
        web.frozen_t2_dev(ROOT / "params.yaml")
        == yaml.safe_load((ROOT / "params.yaml").read_text())["quality_gate"]["t2_dev_sha256"]
    )


ARCHIVE_SHA = "a" * 64
CHAMPION_SHA = "b" * 64
RUNTIME = "onnxruntime 1.32.0 CPUExecutionProvider intra_op_threads=4 graph_optimization=basic"


def score(protected=952, entities=1080, sha256=ARCHIVE_SHA, **changes):
    return {
        "archive_sha256": sha256,
        "dataset_sha256": DATASET_SHA,
        "graph_optimization": "basic",
        "counts": {
            "n_protected": protected,
            "n_entities": entities,
            "correct_chars": 1,
            "predicted_chars": 2,
        },
        "runtime": f"{RUNTIME} onnx@{sha256}",
        "cpu": "CPU",
        "machine": "x86_64",
        "size_bytes": 154729303,
    } | changes


def parity(matched=105, **changes):
    return {
        "archive_sha256": ARCHIVE_SHA,
        "t2_dev_sha256": DATASET_SHA,
        "native_ort": {"version": "1.32.0", "graph_optimization": "basic"},
        "ort_web": {"version": "1.31.1", "execution_provider": "wasm"},
        "text_ids": {"invented": ["i"] * 5, "t2_dev": ["t"] * 100},
        "span_agreement": {"matched": matched, "total": 105},
    } | changes


@pytest.fixture
def params(tmp_path):
    config = yaml.safe_load((ROOT / "params.yaml").read_text())
    config["quality_gate"]["t2_dev_sha256"] = DATASET_SHA
    path = tmp_path / "params.yaml"
    path.write_text(yaml.safe_dump(config))
    return path


def decide(scored, parity_record, params, champion_protected=952):
    champion_score = score(champion_protected, sha256=CHAMPION_SHA)
    record = {"archive_sha256": CHAMPION_SHA, "version": 1}
    return web.decide(scored, champion_score, parity_record, ARCHIVE_SHA, record, params)


@pytest.mark.parametrize(
    ("protected", "verdict", "detail"),
    [
        (951, "FAIL", "challenger 951/1080 < champion 952/1080"),
        (952, "PASS", "challenger 952/1080 >= champion 952/1080"),
    ],
)
def test_the_web_rule_compares_with_the_champion_and_equality_passes(
    protected, verdict, detail, params
):
    result, checks = decide(score(protected), parity(), params)
    assert result == verdict
    assert checks[0] == {
        "name": "web champion recall",
        "passed": verdict == "PASS",
        "detail": detail,
    }
    assert checks[-1]["name"] == "browser parity" and checks[-1]["passed"]


@pytest.mark.parametrize(
    ("scored", "parity_record", "failed"),
    [
        (score(entities=1079), parity(), "web champion recall"),
        (score(sha256="c" * 64), parity(), "web champion recall"),
        (score(dataset_sha256="d" * 64), parity(), "web champion recall"),
        (score(graph_optimization="all"), parity(), "web champion recall"),
        (score(), parity(matched=104), "browser parity"),
        (score(), parity(archive_sha256="b" * 64), "browser parity"),
        (
            score(),
            parity(ort_web={"version": "1.31.0", "execution_provider": "wasm"}),
            "browser parity",
        ),
        (
            score(),
            parity(native_ort={"version": "1.32.0", "graph_optimization": "all"}),
            "browser parity",
        ),
        (score(), parity(text_ids={"invented": [], "t2_dev": ["t"] * 100}), "browser parity"),
    ],
)
def test_any_failed_check_fails_the_verdict(scored, parity_record, failed, params):
    verdict, checks = decide(scored, parity_record, params)
    assert verdict == "FAIL"
    assert failed in [check["name"] for check in checks if not check["passed"]]


def test_export_refuses_another_checkpoint_before_running_anything(tmp_path, monkeypatch):
    source = tmp_path / "other.tar.gz"
    source.write_bytes(b"not the student")
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("export ran"))
    with pytest.raises(web.WebDeliveryError, match="not the delivered fp32"):
        web.export(source, tmp_path / "out.tar.gz")


def test_committed_tokenizer_config_matches_the_page_pin():
    pin = re.search(
        r"tokenizerConfig: \{ bytes: (\d+), sha256: '([0-9a-f]{64})' \}",
        (ROOT / "web/browser/src/approved.js").read_text(),
    )
    config = ROOT / web.TOKENIZER_CONFIG
    assert (int(pin[1]), pin[2]) == (config.stat().st_size, web.sha256_file(config))


# Publication


class Bucket:
    """The GCS object operations the publisher, the registry and the fetch use."""

    def __init__(self, path):
        self.path = path
        self.generation = 7
        self.uploads = []

    def get_blob(self, name):
        return SimpleNamespace(generation=self.generation) if (self.path / name).is_file() else None

    def blob(self, name, generation=None, **kwargs):
        path = self.path / name

        def upload(filename, *, content_type, if_generation_match):
            if path.exists():
                raise PreconditionFailed("exists")
            self.uploads.append(name)
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(filename, path)

        def reserve(contents, *, content_type, if_generation_match, timeout, retry):
            path.parent.mkdir(parents=True, exist_ok=True)
            try:
                with path.open("x") as handle:
                    handle.write(contents)
            except FileExistsError:
                raise PreconditionFailed("reserved") from None

        def download(filename, *, if_generation_match=None, raw_download=False, timeout=None):
            if generation not in (None, self.generation) or not path.is_file():
                raise NotFound("gone")
            shutil.copyfile(path, filename)

        return SimpleNamespace(
            upload_from_filename=upload, upload_from_string=reserve, download_to_filename=download
        )


@pytest.fixture
def setup(tmp_path, monkeypatch):
    uri = (tmp_path / "mlruns").as_uri()
    monkeypatch.setenv("MLFLOW_ALLOW_FILE_STORE", "true")
    monkeypatch.setenv("MLFLOW_TRACKING_URI", uri)
    monkeypatch.setenv("MLFLOW_REGISTRY_URI", uri)
    monkeypatch.setenv("MLFLOW_ENABLE_TELEMETRY", "false")
    client = MlflowClient(tracking_uri=uri, registry_uri=uri)
    params = tmp_path / "params.yaml"
    config = yaml.safe_load((ROOT / "params.yaml").read_text())
    config["quality_gate"]["t2_dev_sha256"] = DATASET_SHA
    params.write_text(yaml.safe_dump(config))
    params_sha = hashlib.sha256(params.read_bytes()).hexdigest()
    experiments = config["tracking"]["experiments"]
    gate_id = client.create_experiment(
        experiments["gate"], artifact_location="gs://test-bucket/runs/gate"
    )
    client.create_experiment(
        experiments["gate_proof"], artifact_location="gs://test-bucket/runs/proof"
    )
    training_id = client.create_experiment(
        experiments["training"], artifact_location="gs://test-bucket/runs/training"
    )
    training = client.create_run(
        training_id,
        tags={
            "mlflow.source.git.commit": "d" * 40,
            "params_sha256": "f" * 64,
            "data.0.dvc_path": "train.jsonl",
            "data.0.dvc_hash_algorithm": "md5",
            "data.0.dvc_hash": "c" * 32,
        },
    )
    client.log_param(training.info.run_id, "model_sha256", DELIVERED.source_checkpoint_sha256)
    client.set_terminated(training.info.run_id, "FINISHED")
    student = replace(DELIVERED, training_run_id=training.info.run_id)
    monkeypatch.setattr(web, "STUDENT", student)
    archive = build(tmp_path)
    digest = web.sha256_file(archive)
    bucket = Bucket(tmp_path / "gcs")
    monkeypatch.setattr(
        registry.storage, "Client", lambda: SimpleNamespace(bucket=lambda _: bucket)
    )
    client.create_registered_model(web.REGISTRY_MODEL)
    checked = []
    monkeypatch.setattr(web, "_require_current_champion", lambda *args: checked.append(args[1]))

    def record_gate(verdict="PASS", params_=None, tags=None, status="FINISHED"):
        run_tags = {
            "mlflow.source.git.commit": "a" * 40,
            "params_sha256": params_sha,
            "data.0.dvc_path": "t2-dev.jsonl",
            "data.0.dvc_hash_algorithm": "md5",
            "data.0.dvc_hash": "c" * 32,
            "training_run_id": training.info.run_id,
            "export.source_checkpoint_sha256": DELIVERED.source_checkpoint_sha256,
            "web.variant": web.VARIANT,
            "web.graph_optimization": "basic",
            "web.browser_parity": "105/105",
            "web.pytorch_archive_sha256": DELIVERED.archive_sha256,
        } | (tags or {})
        run_id = client.create_run(gate_id, tags=run_tags).info.run_id
        for key, value in (
            {
                "gate_status": verdict,
                "gate_profile": "demonstration",
                "gate_channel": "web",
                "model_sha256": digest,
                "benchmark_job": "web-gate-job",
                "quality_gate.t2_dev_sha256": DATASET_SHA,
                "quality_gate.demonstration.min_recall": "837/1080",
                "gate_rule": "champion-challenger",
                "champion.registered_model": "pii-student-web",
                "champion.version": "1",
                "champion.archive_sha256": digest,
                "champion.source": "bootstrap",
            }
            | (params_ or {})
        ).items():
            if value is not None:
                client.log_param(run_id, key, value)
        client.set_terminated(run_id, status)
        return run_id

    return SimpleNamespace(
        client=client,
        params=params,
        archive=archive,
        digest=digest,
        bucket=bucket,
        record_gate=record_gate,
        training=training,
        publish=lambda run_id, archive=archive: web.publish(client, archive, run_id, params),
    )


def test_a_web_pass_is_published_once_with_its_evidence(setup):
    run_id = setup.record_gate()
    version, record = setup.publish(run_id)
    name = web.object_name(setup.digest)
    assert version.name == "pii-student-web"
    assert version.run_id == setup.training.info.run_id
    assert version.source == f"gs://test-bucket/{name}".removesuffix("/model.tar.gz")
    tags = version.tags
    assert tags["gate_run_id"] == run_id
    assert tags["gate_channel"] == "web"
    assert tags["model_sha256"] == setup.digest
    assert tags["archive_uri"] == f"gs://test-bucket/{name}"
    assert tags["archive_generation"] == "7"
    assert tags["web.browser_parity"] == "105/105"
    assert tags["gate_rule"] == "champion-challenger"
    assert "web.pytorch_gate_run_id" not in tags
    assert record["archive_sha256"] == setup.digest
    assert record["version"] == int(version.version)
    assert sorted(record["files"]) == ["labels.json", "model.onnx", "tokenizer.json"]
    assert setup.bucket.uploads == [name]
    again, _ = setup.publish(run_id)
    assert again.version == version.version
    assert len(setup.client.search_model_versions(f"name = '{web.REGISTRY_MODEL}'")) == 1


@pytest.mark.parametrize(
    ("gate", "message"),
    [
        ({"verdict": "FAIL"}, "did not record PASS"),
        ({"params_": {"model_sha256": "b" * 64}}, "does not match the web gate"),
        ({"params_": {"gate_channel": None}}, "web demonstration gate run"),
        ({"params_": {"gate_profile": "release"}}, "web demonstration gate run"),
        ({"params_": {"quality_gate.demonstration.min_recall": "836/1080"}}, "thresholds differ"),
        ({"tags": {"web.browser_parity": "104/105"}}, "delivered student's export"),
        ({"tags": {"web.variant": "weight-only-per-tensor"}}, "delivered student's export"),
        ({"params_": {"gate_rule": None}}, "champion/challenger web gate run"),
        ({"params_": {"champion.version": None}}, "champion/challenger web gate run"),
        ({"tags": {"web.pytorch_gate_run_id": "not-a-run"}}, "invalid desktop gate run"),
        ({"status": "FAILED"}, "active and FINISHED"),
    ],
)
def test_publication_refuses_anything_but_a_web_pass_for_the_same_digest(setup, gate, message):
    run_id = setup.record_gate(**gate)
    with pytest.raises(web.WebDeliveryError, match=message):
        setup.publish(run_id)
    assert setup.bucket.uploads == []
    assert setup.client.search_model_versions(f"name = '{web.REGISTRY_MODEL}'") == []


def test_publication_refuses_another_archive_than_the_gated_one(setup, tmp_path):
    run_id = setup.record_gate()
    other = build(tmp_path, model=b"other graph", name="other.tar.gz")
    with pytest.raises(web.WebDeliveryError, match="does not match the web gate"):
        setup.publish(run_id, other)


def test_fetch_published_returns_the_recorded_bytes_only(setup, tmp_path):
    _, record = setup.publish(setup.record_gate())
    out = tmp_path / "fetched" / "model.tar.gz"
    web.fetch_published(record, out)
    assert web.sha256_file(out) == setup.digest
    for change, message in (
        ({"archive_sha256": "b" * 64}, "does not name"),
        ({"archive_uri": "gs://test-bucket/runs/other/model.tar.gz"}, "does not name"),
        ({"registered_model": "pii-student-demo"}, "does not name"),
        ({"archive_generation": "0"}, "does not name"),
    ):
        with pytest.raises(web.WebDeliveryError, match=message):
            web.fetch_published(record | change, tmp_path / "x" / "model.tar.gz")
    files = json.loads(json.dumps(record["files"]))
    files["model.onnx"]["sha256"] = "0" * 64
    with pytest.raises(web.WebDeliveryError, match="differ from the record"):
        web.fetch_published(record | {"files": files}, tmp_path / "y" / "model.tar.gz")
    setup.bucket.generation += 1
    with pytest.raises(NotFound):
        web.fetch_published(record, tmp_path / "z" / "model.tar.gz")


# The published version, for the code deployment


def publish_second(setup, tmp_path):
    """A second archive, gated and published after the first."""
    other = build(tmp_path, model=b"second graph", name="second.tar.gz")
    digest = web.sha256_file(other)
    run_id = setup.record_gate(params_={"model_sha256": digest})
    version, _ = setup.publish(run_id, other)
    return digest, run_id, version


def test_a_code_deploy_keeps_the_champion_and_never_chooses_one(pinned, tmp_path):
    setup = pinned
    first_run = setup.record_gate()
    first, _ = setup.publish(first_run)
    digest, _, second = publish_second(setup, tmp_path)
    # No alias yet: the champion is the bootstrap version, even with a newer approved version.
    served = web.served_publication(setup.client, setup.digest, params=setup.params)
    assert served == {
        "registered_model": "pii-student-web",
        "version": int(first.version),
        "archive_sha256": setup.digest,
        "archive_uri": f"gs://test-bucket/{web.object_name(setup.digest)}",
        "archive_generation": "7",
        "gate_run_id": first_run,
        "gate_git_sha": "a" * 40,
        "source": "bootstrap",
    }
    with pytest.raises(web.WebDeliveryError, match="champion is version 1"):
        web.served_publication(setup.client, digest, params=setup.params)
    with pytest.raises(web.WebDeliveryError, match="champion is version 1"):
        web.served_publication(setup.client, "b" * 64, params=setup.params)
    with pytest.raises(web.WebDeliveryError, match="SHA-256 of the archive"):
        web.served_publication(setup.client, "abc", params=setup.params)
    # A web gate that no longer shows its evidence stops the deploy of the archive it gated.
    setup.client.set_tag(first_run, "web.browser_parity", "104/105")
    with pytest.raises(web.WebDeliveryError, match="no verified version.*Nothing was deployed"):
        web.served_publication(setup.client, setup.digest, params=setup.params)
    assert int(second.version) == 2


def test_the_champion_alias_names_the_exact_version_the_site_must_serve(pinned, tmp_path):
    setup = pinned
    first, _ = setup.publish(setup.record_gate())
    digest, _, second = publish_second(setup, tmp_path)
    # A third version of the first archive's bytes, from another gate run.
    third, _ = setup.publish(setup.record_gate())
    setup.client.set_registered_model_alias(web.REGISTRY_MODEL, "champion", first.version)
    served = web.served_publication(setup.client, setup.digest, params=setup.params)
    assert (served["version"], served["source"]) == (int(first.version), "alias")
    with pytest.raises(web.WebDeliveryError, match="champion is version 1"):
        web.served_publication(setup.client, digest, params=setup.params)
    # The site serves the same bytes but its release names v3: the alias says v1.
    live = {
        "message": f"commit {'c' * 40}. Actions run 1. pii-student-web v{third.version}, archive x"
    }
    with pytest.raises(web.WebDeliveryError, match="live release names pii-student-web version 3"):
        web.served_publication(setup.client, setup.digest, params=setup.params, live=live)
    live["message"] = live["message"].replace(f"v{third.version}", f"v{first.version}")
    assert web.served_publication(setup.client, setup.digest, params=setup.params, live=live)[
        "version"
    ] == int(first.version)
    setup.client.set_registered_model_alias(web.REGISTRY_MODEL, "champion", second.version)
    assert web.served_publication(setup.client, digest, params=setup.params)["version"] == int(
        second.version
    )


def test_fetch_current_downloads_the_registered_bytes_and_records_their_files(pinned, tmp_path):
    setup = pinned
    _, published = setup.publish(setup.record_gate())
    out, record = tmp_path / "site" / "web.tar.gz", tmp_path / "record.json"
    written = web.fetch_current(setup.client, out, record, setup.digest, params=setup.params)
    assert web.sha256_file(out) == setup.digest
    assert json.loads(record.read_text()) == written
    assert written["files"] == published["files"]
    assert {key: written[key] for key in published} == published
    with pytest.raises(web.WebDeliveryError, match="exists"):
        web.fetch_current(
            setup.client, tmp_path / "other.tar.gz", record, setup.digest, params=setup.params
        )


def test_fetch_published_still_needs_the_file_list(setup, tmp_path):
    _, record = setup.publish(setup.record_gate())
    without = {key: value for key, value in record.items() if key != "files"}
    with pytest.raises(web.WebDeliveryError, match="does not list"):
        web.fetch_published(without, tmp_path / "x" / "model.tar.gz")


# The workflow


def test_workflow_gates_publishes_and_deploys_the_web_archive_without_approval():
    workflow = yaml.load(
        (ROOT / ".github/workflows/demo-publish.yml").read_bytes(), Loader=yaml.BaseLoader
    )
    jobs = workflow["jobs"]
    web_gate, deliver = jobs["web-gate"], jobs["publish-web"]
    assert web_gate["environment"] == "training-gate"
    assert web_gate["needs"] == "revision"
    assert "inputs.scenario == 'publish-delivered-student'" in web_gate["if"]
    runs = "\n".join(step.get("run", "") for step in web_gate["steps"])
    for command in (
        "web_delivery fetch",
        "web_delivery export",
        "web_delivery score",
        "web_delivery score --champion",
    ):
        assert command in runs
    assert "browser-parity.mjs" in runs and "web_delivery record" in runs
    assert deliver["environment"] == "model-publish"
    assert deliver["needs"] == ["revision", "web-gate"]
    assert "needs.web-gate.outputs.web_verdict == 'PASS'" in deliver["if"]
    deliver_runs = "\n".join(step.get("run", "") for step in deliver["steps"])
    for command in (
        "web_delivery publish",
        "web_delivery fetch-published",
        "champion check",
        "champion web-plan",
        "champion promote",
        "champion web-recover",
    ):
        assert command in deliver_runs
    # Staging, the dry run, the deploy and the live check: the action deploy.yml shares.
    assert any(
        step.get("uses") == "./approved/.github/actions/deploy-site" for step in deliver["steps"]
    )
    accounts = [
        step["with"]["service_account"]
        for step in deliver["steps"]
        if step.get("uses", "").startswith("google-github-actions/auth")
    ]
    assert accounts == [
        "${{ vars[env.PUBLISH_ACCOUNT_VAR] }}",
        "${{ vars[env.WEB_DEPLOY_ACCOUNT_VAR] }}",
    ]


# The web champion in a real (file) registry


def publish_version(setup, client=None):
    _, record = setup.publish(setup.record_gate())
    return record


@pytest.fixture
def pinned(setup, monkeypatch):
    monkeypatch.setattr(champion, "WEB_BOOTSTRAP_SHA256", setup.digest)
    # The git comparison of the browser runtime has its own test in test_champion.py.
    monkeypatch.setattr(champion, "browser_runtime_changes", lambda *args: [])
    return setup


ROLLBACK = {"repository": ROOT, "commit": "c" * 40}


def test_web_champion_bootstraps_moves_and_rolls_back_in_the_registry(pinned, tmp_path):
    setup = pinned
    first = publish_version(setup)
    assert first["version"] == 1
    bootstrap = champion.resolve(
        setup.client, "web", champion.bootstrap_sha256("web"), setup.params
    )
    assert (bootstrap["version"], bootstrap["source"]) == (1, "bootstrap")
    assert bootstrap["archive_uri"] == first["archive_uri"]

    gate = setup.record_gate(params_={"champion.version": "1"})
    version, _ = setup.publish(gate)
    moved = champion.promote(setup.client, "web", int(version.version), gate, setup.params)
    assert (moved["version"], moved["previous"]) == (2, None)
    current = champion.resolve(setup.client, "web", None, setup.params)
    assert (current["version"], current["source"]) == (2, "alias")

    record = champion.prepare_rollback(
        setup.client, "web", 1, setup.digest, tmp_path / "rollback.tar.gz", setup.params, **ROLLBACK
    )
    assert web.sha256_file(tmp_path / "rollback.tar.gz") == setup.digest
    assert sorted(record["files"]) == ["labels.json", "model.onnx", "tokenizer.json"]
    assert champion.current_alias(setup.client, "web") == 2
    assert champion.move(setup.client, record) == 2
    assert champion.current_alias(setup.client, "web") == 1


def test_web_rollback_refuses_an_archive_that_does_not_verify(pinned, tmp_path):
    setup = pinned
    publish_version(setup)
    publish_version(setup)
    setup.client.set_registered_model_alias(web.REGISTRY_MODEL, champion.ALIAS, "2")
    setup.bucket.generation += 1
    with pytest.raises(NotFound):
        champion.prepare_rollback(
            setup.client, "web", 1, setup.digest, tmp_path / "gone.tar.gz", setup.params, **ROLLBACK
        )
    assert champion.current_alias(setup.client, "web") == 2
    assert not (tmp_path / "gone.tar.gz").exists()


def test_web_promotion_refuses_a_gate_against_another_champion(pinned):
    setup = pinned
    publish_version(setup)
    gate = setup.record_gate(params_={"champion.version": "7"})
    with pytest.raises(champion.ChampionError, match="this gate scored v7"):
        champion.check_current(setup.client, "web", gate, setup.params)
    version, _ = setup.publish(gate)
    with pytest.raises(champion.ChampionError, match="changed since it was read"):
        champion.promote(setup.client, "web", int(version.version), gate, setup.params)
    assert champion.current_alias(setup.client, "web") is None


def test_a_rerun_publication_after_a_rollback_stops_before_it_registers(pinned):
    setup = pinned
    publish_version(setup)
    gate = setup.record_gate(params_={"champion.version": "1"})
    champion.check_current(setup.client, "web", gate, setup.params)
    version, _ = setup.publish(gate)
    champion.promote(setup.client, "web", int(version.version), gate, setup.params)
    # A later run promoted v3, then someone rolled back to v2; the first run is rerun.
    later = setup.record_gate(params_={"champion.version": "2", "champion.source": "alias"})
    third, _ = setup.publish(later)
    champion.promote(setup.client, "web", int(third.version), later, setup.params)
    setup.client.set_registered_model_alias(web.REGISTRY_MODEL, champion.ALIAS, "2")
    stale = setup.record_gate(params_={"champion.version": "3", "champion.source": "alias"})
    with pytest.raises(champion.ChampionError, match="Run the gate again"):
        champion.check_current(setup.client, "web", stale, setup.params)
    # The gate of v2 itself was not stale: its alias move was already done.
    assert champion.check_current(setup.client, "web", gate, setup.params)["version"] == 2


def test_node_staging_and_deploy_checks_when_node_is_available():
    node = shutil.which("node")
    if not node or not (ROOT / "web/browser/node_modules/onnxruntime-web").is_dir():
        pytest.skip("needs node and npm ci in web/browser")
    result = subprocess.run(
        [node, "--test", str(ROOT / "web/test/hosting.test.mjs")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout[-2000:] + result.stderr[-2000:]


def test_every_web_publication_refuses_a_stale_pass(pinned, monkeypatch):
    setup = pinned
    first, _ = setup.publish(setup.record_gate())
    setup.client.set_registered_model_alias(web.REGISTRY_MODEL, champion.ALIAS, first.version)
    monkeypatch.setattr(web, "_require_current_champion", REQUIRE_CURRENT)
    # Scored against the bootstrap v1, but v1 is now the alias: another champion, refused.
    stale = setup.record_gate()
    with pytest.raises(web.WebDeliveryError, match="Run the gate again"):
        setup.publish(stale)
    names = f"name = '{web.REGISTRY_MODEL}'"
    assert len(setup.client.search_model_versions(names)) == 1
    current = setup.record_gate(params_={"champion.source": "alias"})
    version, _ = setup.publish(current)
    assert int(version.version) == 2
