import hashlib
import io
import json
import tarfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import mlflow
import pytest
import yaml
from google.api_core.exceptions import NotFound, PreconditionFailed
from mlflow.exceptions import MlflowException
from mlflow.tracking import MlflowClient

from pii_pseudonymizer import gate, operating_points, registry, tracking
from pii_pseudonymizer.model_identity import verify_archive
from pii_pseudonymizer.results import RESULT_COLUMNS, replace_rows

# The publisher's current-champion check. The fixture stands it in; one test runs it.
REQUIRE_CURRENT = registry._require_current_champion


def _fixture_archive():
    target = io.BytesIO()
    data = b"small test archive"
    member = tarfile.TarInfo("weights.bin")
    member.size = len(data)
    with tarfile.open(fileobj=target, mode="w:gz") as archive:
        archive.addfile(member, io.BytesIO(data))
    return target.getvalue()


ARCHIVE = _fixture_archive()
DIGEST = hashlib.sha256(ARCHIVE).hexdigest()
DATASET_SHA = "e" * 64
GATE_TAGS = {
    "mlflow.source.git.commit": "a" * 40,
    "data.0.dvc_path": "t2-dev.jsonl",
    "data.0.dvc_hash_algorithm": "md5",
    "data.0.dvc_hash": "c" * 32,
}
TRAINING_TAGS = {
    "mlflow.source.git.commit": "d" * 40,
    "params_sha256": "f" * 64,
    "source.name": "org/dataset",
    "source.revision": "1" * 40,
    "source.split": "train",
    "source.sample_sha256": "2" * 64,
}


class FixtureBucket:
    """Emulate the GCS object operations used by the publisher and MLflow reader."""

    def __init__(self, path):
        self.path = path
        self.generation = 123
        self.uploads = []
        self.downloads = []
        self.retained = {}

    def object(self, name):
        return self.path / name

    def get_blob(self, name):
        if self.object(name).is_file():
            return SimpleNamespace(generation=self.generation)
        return None

    def replace(self, name, contents, *, retain):
        if retain:
            self.retained[name, self.generation] = self.object(name).read_bytes()
        self.object(name).write_bytes(contents)
        self.generation += 1

    def blob(self, name, generation=None, **kwargs):
        path = self.object(name)

        def upload(filename, *, content_type, if_generation_match):
            assert content_type == "application/gzip"
            assert if_generation_match == 0
            self.uploads.append(name)
            if path.exists():
                raise PreconditionFailed("object already exists")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(Path(filename).read_bytes())

        def reserve(contents, *, content_type, if_generation_match, timeout, retry):
            assert content_type == "application/json"
            assert if_generation_match == 0
            assert timeout and retry is None
            assert json.loads(contents)["gate_run_id"] == path.stem
            path.parent.mkdir(parents=True, exist_ok=True)
            try:
                with path.open("x") as handle:
                    handle.write(contents)
            except FileExistsError:
                raise PreconditionFailed("reservation already exists") from None

        def download(filename, *, if_generation_match=None, raw_download=False, timeout=None):
            if generation is not None:
                assert generation == if_generation_match
                assert raw_download
            self.downloads.append((name, generation))
            if generation in (None, self.generation):
                contents = path.read_bytes()
            elif (name, generation) in self.retained:
                contents = self.retained[name, generation]
            else:
                raise NotFound("generation is gone")
            Path(filename).write_bytes(contents)

        return SimpleNamespace(
            upload_from_filename=upload,
            upload_from_string=reserve,
            download_to_filename=download,
        )

    def list_blobs(self, *, prefix, delimiter):
        # MLflow lists a prefix when checking whether its requested file is a directory.
        assert delimiter == "/"
        assert prefix.endswith("/model.tar.gz/")

        class EmptyListing(list):
            pages = [SimpleNamespace(prefixes=[])]

        return EmptyListing()


@pytest.fixture
def publication(tmp_path, monkeypatch):
    uri = (tmp_path / "mlruns").as_uri()
    monkeypatch.setenv("MLFLOW_ALLOW_FILE_STORE", "true")
    monkeypatch.setenv("MLFLOW_TRACKING_URI", uri)
    monkeypatch.setenv("MLFLOW_REGISTRY_URI", uri)
    monkeypatch.setenv("MLFLOW_ENABLE_TELEMETRY", "false")
    monkeypatch.setenv("MLFLOW_SUPPRESS_PRINTING_URL_TO_STDOUT", "true")
    client = MlflowClient(tracking_uri=uri, registry_uri=uri)
    params = tmp_path / "params.yaml"
    config = yaml.safe_load((Path(__file__).resolve().parents[1] / "params.yaml").read_text())
    config["quality_gate"]["t2_dev_sha256"] = DATASET_SHA
    config["quality_gate"]["demonstration"]["min_recall"] = "1/2"
    params.write_text(yaml.safe_dump(config))
    params_sha = hashlib.sha256(params.read_bytes()).hexdigest()
    experiments = config["tracking"]["experiments"]
    ids = {
        kind: client.create_experiment(
            experiments[kind], artifact_location=f"gs://test-bucket/runs/{kind}"
        )
        for kind in ("gate", "gate_proof")
    }
    training_id = client.create_experiment(
        experiments["training"], artifact_location="gs://test-bucket/runs/training"
    )
    training = client.create_run(training_id, tags=TRAINING_TAGS)
    client.log_param(training.info.run_id, "model_sha256", DIGEST)
    client.set_terminated(training.info.run_id, "FINISHED")

    archive = tmp_path / "candidate.tar.gz"
    archive.write_bytes(ARCHIVE)
    identity = verify_archive(archive)
    point = operating_points.resolve(DIGEST, ["person"], files_sha256=identity.files_sha256)
    bucket = FixtureBucket(tmp_path / "gcs")
    monkeypatch.setattr(
        registry.storage, "Client", lambda: SimpleNamespace(bucket=lambda _: bucket)
    )
    registered_models = ("pii-student", "pii-student-demo")
    for name in registered_models:
        client.create_registered_model(name)
    # The current-champion check has its own test below.
    monkeypatch.setattr(registry, "_require_current_champion", lambda *args: None)

    def record_gate(
        profile="release",
        status="FINISHED",
        verdict="PASS",
        kind="gate",
        extra_tags=None,
        extra_params=None,
    ):
        tags = (
            GATE_TAGS
            | {
                "params_sha256": params_sha,
                "training_run_id": training.info.run_id,
                "operating_point": json.dumps(point.provenance()),
            }
            | (extra_tags or {})
        )
        run_id = client.create_run(ids[kind], tags=tags).info.run_id
        for key, value in {
            "gate_profile": profile,
            "gate_status": verdict,
            "model_sha256": DIGEST,
            "benchmark_job": "evaluation-job",
            "quality_gate.t2_dev_sha256": DATASET_SHA,
            **{
                f"quality_gate.{profile}.{key}": value
                for key, value in config["quality_gate"][profile].items()
            },
            # The demo channel's gate is the champion/challenger rule (champion.py).
            **(
                {"gate_rule": "champion-challenger", "gate_channel": "desktop"}
                if profile == "demonstration"
                else {}
            ),
            **(extra_params or {}),
        }.items():
            client.log_param(run_id, key, value)
        if status != "RUNNING":
            client.set_terminated(run_id, status)
        return run_id

    def publish(run_id, target="release", approved_params=params, *, model="student"):
        return registry._publish(client, archive, run_id, target, model, approved_params)

    object_name = f"runs/training/{training.info.run_id}/artifacts/models/{DIGEST}/model.tar.gz"
    return SimpleNamespace(
        client=client,
        archive=archive,
        params=params,
        params_sha=params_sha,
        training=training,
        gate_id=ids["gate"],
        bucket=bucket,
        object_name=object_name,
        record_gate=record_gate,
        publish=publish,
    )


def test_release_round_trip_and_retry(publication, tmp_path):
    p = publication
    run_id = p.record_gate()
    gate_tags = p.client.get_run(run_id).data.tags
    version = p.publish(run_id)
    assert version.name == "pii-student"
    assert version.run_id == p.training.info.run_id
    expected_uri = f"gs://test-bucket/{p.object_name}"
    assert version.source == expected_uri.removesuffix("/model.tar.gz")
    assert version.tags == {
        "archive_generation": "123",
        "archive_uri": expected_uri,
        "benchmark_job": "evaluation-job",
        "gate_status": "PASS",
        "gate_profile": "release",
        "gate_run_id": run_id,
        "gate.git_sha": GATE_TAGS["mlflow.source.git.commit"],
        "gate.params_sha256": p.params_sha,
        "gate.data.0.dvc_path": "t2-dev.jsonl",
        "gate.data.0.dvc_hash": GATE_TAGS["data.0.dvc_hash"],
        "gate.data.0.dvc_hash_algorithm": "md5",
        "gate.dataset_sha256": DATASET_SHA,
        "gate.operating_point": gate_tags["operating_point"],
        "model_sha256": DIGEST,
        "training_run_id": p.training.info.run_id,
        "training.git_sha": TRAINING_TAGS["mlflow.source.git.commit"],
        "training.params_sha256": TRAINING_TAGS["params_sha256"],
        **{f"training.{k}": v for k, v in TRAINING_TAGS.items() if k.startswith("source.")},
    }
    assert p.bucket.downloads == [(p.object_name, 123)]
    fetched = mlflow.artifacts.download_artifacts(
        artifact_uri=f"models:/{version.name}/{version.version}/model.tar.gz",
        dst_path=str(tmp_path),
    )
    assert Path(fetched).read_bytes() == ARCHIVE

    assert p.publish(run_id).version == version.version
    assert p.bucket.uploads == [p.object_name]
    assert len(p.client.search_model_versions()) == 1
    unchanged_gate = p.client.get_run(run_id)
    assert unchanged_gate.info.status == "FINISHED"
    assert unchanged_gate.data.tags == gate_tags
    marker = p.bucket.object(f"runs/registry-publications/pii-student/{run_id}.json")
    assert json.loads(marker.read_text())["archive_generation"] == "123"


def test_demo_cli_refuses_teacher_with_an_actual_gate_pass(
    publication, tmp_path, monkeypatch, capsys
):
    p = publication
    monkeypatch.setattr(tracking, "_tracking_client", lambda: p.client)
    monkeypatch.setattr(registry, "_client", lambda: p.client)
    monkeypatch.setenv("MLFLOW_HTTP_REQUEST_MAX_RETRIES", "7")
    monkeypatch.setenv("MLFLOW_ALLOW_HTTP_REDIRECTS", "true")
    identity = verify_archive(p.archive)
    teacher = next(
        point for point in operating_points.MAPPING.values() if point.name == "v2-aug-run2-e1"
    )
    monkeypatch.setattr(
        operating_points,
        "MAPPING",
        dict(operating_points.MAPPING)
        | {DIGEST: replace(teacher, files_sha256=identity.files_sha256)},
    )

    replace_rows(
        tmp_path / "results.csv",
        RESULT_COLUMNS,
        [
            {
                "dataset": "t2-dev",
                "benchmark_job": "job-1",
                "model": "checkpoint",
                "dataset_sha256": DATASET_SHA,
                "model_sha256": DIGEST,
                "operating_point": json.dumps(
                    operating_points.resolve(
                        DIGEST, ["person"], files_sha256=identity.files_sha256
                    ).provenance()
                ),
                "n_protected": "2",
                "n_entities": "3",
            }
        ],
    )
    pointer = tmp_path / "t2-dev.jsonl.dvc"
    pointer.write_text(f"outs: [{{path: t2-dev.jsonl, md5: {GATE_TAGS['data.0.dvc_hash']}}}]\n")
    lock = tmp_path / "dvc.lock"
    lock.write_text(
        "stages:\n"
        "  train:\n"
        "    outs: [{path: .pipeline/model.tar.gz, hash: md5, md5: train-digest}]\n"
        "  evaluate:\n"
        "    outs: [{path: .pipeline/evaluation, hash: md5, md5: evaluate-digest}]\n"
    )
    training_metadata = tmp_path / "training.json"
    training_metadata.write_text(json.dumps({"run_id": p.training.info.run_id}))
    gate.main(
        [
            "checkpoint",
            "--model-file",
            str(p.archive),
            "--thresholds",
            "demonstration",
            "--benchmark-job",
            "job-1",
            "--git-sha",
            GATE_TAGS["mlflow.source.git.commit"],
            "--data-pointer",
            str(pointer),
            "--params",
            str(p.params),
            "--results-dir",
            str(tmp_path),
            "--report",
            str(tmp_path / "gate.json"),
            "--dvc-lock",
            str(lock),
            "--training-metadata",
            str(training_metadata),
        ]
    )
    [run] = p.client.search_runs([p.gate_id])
    policy = registry._approved_policy(p.params, "demonstration")
    _, _, tags = registry._evidence(p.client, policy, run.info.run_id, DIGEST, identity=identity)
    assert tags["dvc.train..pipeline/model.tar.gz.md5"] == "train-digest"
    assert tags["dvc.evaluate..pipeline/evaluation.md5"] == "evaluate-digest"
    assert tags["gate.params_sha256"] == hashlib.sha256(p.params.read_bytes()).hexdigest()

    def unexpected_storage():
        pytest.fail("The publisher opened storage for a refused teacher")

    monkeypatch.setattr(registry.storage, "Client", unexpected_storage)
    capsys.readouterr()
    with pytest.raises(SystemExit) as error:
        registry.main(
            [
                "--archive",
                str(p.archive),
                "--gate-run-id",
                run.info.run_id,
                "--target",
                "demo",
                "--model",
                "student",
                "--params",
                str(p.params),
            ]
        )
    assert error.value.code == 1
    assert "student demo registry requires a locked student archive" in capsys.readouterr().err
    assert not p.client.search_model_versions()
    assert not p.bucket.uploads


@pytest.mark.parametrize(
    ("options", "target", "message"),
    [
        ({"verdict": "FAIL"}, "release", "did not record PASS"),
        ({"status": "FAILED"}, "release", "must be active and FINISHED"),
        ({"status": "RUNNING"}, "release", "must be active and FINISHED"),
        ({"kind": "gate_proof", "profile": "demonstration"}, "demo", "outside the configured gate"),
        ({"extra_tags": {"synthetic_proof": "true"}}, "release", "Synthetic proof"),
        ({"profile": "demonstration"}, "release", "requires the release gate"),
        ({}, "demo", "requires the demonstration gate"),
        ({"extra_tags": {"training_run_id": ""}}, "release", "training run ID"),
        ({"extra_tags": {"params_sha256": ""}}, "release", "needs Git and params"),
        ({"extra_tags": {"data.0.dvc_hash": ""}}, "release", "Invalid run DVC"),
        (
            {"extra_params": {"quality_gate.release.champion_threshold": "0.5"}},
            "release",
            "gate thresholds differ",
        ),
        (
            {
                "extra_params": {"quality_gate.demonstration.min_recall": "1/10"},
                "profile": "demonstration",
            },
            "demo",
            "gate thresholds differ",
        ),
        (
            {"extra_params": {"quality_gate.t2_dev_sha256": "9" * 64}},
            "release",
            "gate T2-dev SHA-256 differs",
        ),
        ({"extra_tags": {"params_sha256": "b" * 64}}, "release", "differs from the approved file"),
        (
            {"profile": "demonstration", "extra_params": {"gate_rule": "floor"}},
            "demo",
            "requires a champion/challenger desktop gate run",
        ),
        (
            {"profile": "demonstration", "extra_params": {"gate_channel": "web"}},
            "demo",
            "requires a champion/challenger desktop gate run",
        ),
    ],
)
def test_refuses_unsuitable_gate_without_creating_version(publication, options, target, message):
    p = publication
    with pytest.raises(registry.PublicationError, match=message):
        p.publish(
            p.record_gate(**options), target, model="teacher" if target == "demo" else "student"
        )
    assert not p.client.search_model_versions()
    assert not p.bucket.uploads


@pytest.mark.parametrize("failure", ["missing", "deleted", "changed_bytes", "wrong_training"])
def test_refuses_missing_or_changed_evidence(publication, failure):
    p = publication
    run_id = p.record_gate()
    if failure == "missing":
        run_id, message = "0" * 32, "gate run does not exist"
    elif failure == "deleted":
        p.client.delete_run(run_id)
        message = "must be active and FINISHED"
    elif failure == "changed_bytes":
        p.archive.write_bytes(ARCHIVE + b" changed")
        message = "does not match the gate"
    else:
        other = p.client.create_run(p.training.info.experiment_id, tags=TRAINING_TAGS)
        p.client.log_param(other.info.run_id, "model_sha256", "f" * 64)
        p.client.set_terminated(other.info.run_id, "FINISHED")
        p.client.set_tag(run_id, "training_run_id", other.info.run_id)
        message = "did not record this archive SHA-256"
    with pytest.raises(registry.PublicationError, match=message):
        p.publish(run_id)
    assert not p.client.search_model_versions()
    assert not p.bucket.uploads


def test_refuses_existing_object_with_wrong_bytes(publication):
    p = publication
    path = p.bucket.object(p.object_name)
    path.parent.mkdir(parents=True)
    path.write_bytes(b"wrong bytes")
    with pytest.raises(registry.PublicationError, match="stored archive SHA-256"):
        p.publish(p.record_gate())
    assert not p.client.search_model_versions()
    assert not p.bucket.uploads
    assert path.read_bytes() == b"wrong bytes"


@pytest.mark.parametrize("retain", [True, False])
def test_retry_reads_recorded_generation_after_live_object_replacement(publication, retain):
    p = publication
    run_id = p.record_gate()
    first = p.publish(run_id)
    p.bucket.replace(p.object_name, ARCHIVE if not retain else b"replacement", retain=retain)
    if retain:
        second = p.publish(run_id)
        assert first.version == second.version
        assert second.tags["archive_generation"] == "123"
    else:
        with pytest.raises(registry.PublicationError, match="archive generation is unavailable"):
            p.publish(run_id)
    assert p.bucket.downloads == [(p.object_name, 123), (p.object_name, 123)]
    assert len(p.client.search_model_versions()) == 1
    assert p.bucket.uploads == [p.object_name]


@pytest.mark.parametrize("committed", [False, True])
def test_retry_after_registry_creation_error(publication, monkeypatch, committed):
    p = publication
    run_id = p.record_gate()
    create_version = p.client.create_model_version

    def failed_response(*args, **kwargs):
        if committed:
            create_version(*args, **kwargs)
        raise MlflowException("simulated lost registry response")

    with monkeypatch.context() as patch:
        patch.setattr(p.client, "create_model_version", failed_response)
        with pytest.raises(registry.PublicationError, match="Check whether the request finished"):
            p.publish(run_id)
    assert len(p.client.search_model_versions()) == int(committed)
    if not committed:
        with pytest.raises(registry.PublicationError, match="Publication is pending"):
            p.publish(run_id)
        assert not p.client.search_model_versions()
        # Simulate admin reconciliation after establishing the create never reached MLflow.
        p.bucket.object(f"runs/registry-publications/pii-student/{run_id}.json").unlink()
    assert p.publish(run_id).version == 1
    assert len(p.client.search_model_versions()) == 1
    assert p.bucket.uploads == [p.object_name]


def test_concurrent_publishers_share_one_registry_creation(publication, monkeypatch):
    p = publication
    run_id = p.record_gate()
    create_version = p.client.create_model_version
    claimed = Event()
    finish = Event()
    calls = []

    def hold_create(*args, **kwargs):
        calls.append(args[0])
        claimed.set()
        assert finish.wait(5)
        return create_version(*args, **kwargs)

    monkeypatch.setattr(p.client, "create_model_version", hold_create)
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(p.publish, run_id)
        try:
            assert claimed.wait(5)
            with pytest.raises(registry.PublicationError, match="Publication is pending"):
                p.publish(run_id)
            assert p.client.search_model_versions() == []
        finally:
            finish.set()
        version = first.result(timeout=5)
    assert p.publish(run_id).version == version.version
    assert calls == ["pii-student"]
    assert len(p.client.search_model_versions()) == 1


@pytest.mark.parametrize(
    ("key", "new_value"),
    [
        ("champion_threshold", 0.5),
        ("champion_files_sha256", "f" * 64),
        ("champion_artifact_sha256", "f" * 64),
    ],
)
def test_publish_with_historical_approved_params(publication, tmp_path, key, new_value):
    p = publication
    run_id = p.record_gate()
    historical = tmp_path / "approved-at-gate.yaml"
    historical.write_bytes(p.params.read_bytes())
    config = yaml.safe_load(p.params.read_bytes())
    config["quality_gate"]["release"][key] = new_value
    p.params.write_text(yaml.safe_dump(config))

    with pytest.raises(registry.PublicationError, match="gate thresholds differ"):
        p.publish(run_id)
    assert not p.client.search_model_versions()
    assert not p.bucket.uploads
    assert p.publish(run_id, approved_params=historical).tags["gate.params_sha256"] == p.params_sha


@pytest.mark.parametrize(
    ("provenance", "message"),
    [
        ("missing", "operating point provenance"),
        ("wrong-files", "operating point provenance"),
        ("wrong-cutoff", "operating point provenance"),
        ("override", "mapped serving settings"),
        ("mapped", None),
    ],
)
def test_mapped_publication_requires_matching_gate_operating_point(
    publication, monkeypatch, provenance, message
):
    p = publication
    identity = verify_archive(p.archive)
    mapped = operating_points.Settings("fixture", ("person",), 0.4, identity.files_sha256)
    monkeypatch.setattr(operating_points, "MAPPING", {DIGEST: mapped})
    point = operating_points.resolve(DIGEST, [], files_sha256=identity.files_sha256).provenance()
    if provenance == "wrong-files":
        point["files_sha256"] = "a" * 64
    if provenance in ("wrong-cutoff", "override"):
        point["threshold"] = 0.5
    if provenance == "override":
        point["threshold_source"] = "override"
    tags = {} if provenance == "missing" else {"operating_point": json.dumps(point)}
    run_id = p.record_gate(extra_tags=tags)
    if provenance == "missing":
        p.client.delete_tag(run_id, "operating_point")

    if message:
        with pytest.raises(registry.PublicationError, match=message):
            p.publish(run_id)
    else:
        result = p.publish(run_id)
        assert json.loads(result.tags["gate.operating_point"]) == point


@pytest.mark.parametrize(
    "change",
    [
        None,
        {"prompts_source": "mapping"},
        {"threshold_source": "mapping"},
        {"files_sha256": "a" * 64},
    ],
)
def test_unmapped_publication_requires_valid_archive_provenance(publication, change):
    p = publication
    run_id = p.record_gate()
    if change is None:
        p.client.delete_tag(run_id, "operating_point")
    else:
        point = json.loads(p.client.get_run(run_id).data.tags["operating_point"])
        p.client.set_tag(run_id, "operating_point", json.dumps(point | change))

    with pytest.raises(registry.PublicationError, match="operating point provenance"):
        p.publish(run_id)
    assert not p.bucket.uploads
    assert not p.client.search_model_versions()


def test_unmapped_publication_retains_explicit_overrides(publication):
    p = publication
    point = operating_points.resolve(
        DIGEST,
        [],
        files_sha256=verify_archive(p.archive).files_sha256,
        prompts=["person", "iban"],
        threshold=0.3,
    ).provenance()
    run_id = p.record_gate(extra_tags={"operating_point": json.dumps(point)})
    assert json.loads(p.publish(run_id).tags["gate.operating_point"]) == point


def test_int8_publication_binds_archive_gate_selection_and_parent_run(publication, monkeypatch):
    from pii_pseudonymizer.demo_students import CONTROL

    p = publication
    parent = p.client.create_run(p.training.info.experiment_id, tags=TRAINING_TAGS)
    parent_id = parent.info.run_id
    p.client.log_param(parent_id, "model_sha256", CONTROL.source_checkpoint_sha256)
    p.client.set_terminated(parent_id, "FINISHED")
    identity = verify_archive(p.archive)
    student = replace(
        CONTROL,
        training_run_id=parent_id,
        archive_sha256=DIGEST,
        files_sha256=identity.files_sha256,
    )
    monkeypatch.setitem(registry.BY_ARCHIVE, DIGEST, student)
    point = operating_points.resolve(
        DIGEST, ["person"], files_sha256=identity.files_sha256
    ).provenance()
    for altered in (
        {"export.selection_sha256": "0" * 64},
        {"export.artifact_sha256": "0" * 64},
        {"training_run_id": p.training.info.run_id},
    ):
        wrong_gate = p.record_gate(
            "demonstration",
            extra_tags=student.export_tags() | {"training_run_id": parent_id} | altered,
        )
        with pytest.raises(registry.PublicationError, match="locked export and training run"):
            p.publish(wrong_gate, "demo")
    tags = student.export_tags() | {
        "training_run_id": parent_id,
        "operating_point": json.dumps(point),
    }
    gate_id = p.record_gate("demonstration", extra_tags=tags)
    version = p.publish(gate_id, "demo")
    policy = registry._approved_policy(p.params, "demonstration")
    assert version.run_id == parent_id
    assert version.tags["model_sha256"] == DIGEST
    assert version.tags["export.source_checkpoint_sha256"] != DIGEST
    assert version.tags["export.selection_sha256"] == student.selection_sha256
    assert registry._verify_published_version(p.client, version, policy) == (
        "test-bucket",
        student.object_name,
        123,
    )
    assert p.publish(gate_id, "demo").version == version.version
    assert p.bucket.uploads == [student.object_name]

    with pytest.raises(registry.PublicationError, match="student demo registry"):
        p.publish(gate_id, "release")
    p.client.set_tag(gate_id, "export.selection_sha256", "0" * 64)
    with pytest.raises(registry.PublicationError, match="locked export and training run"):
        registry._verify_published_version(p.client, version, policy)


def test_every_demo_publication_checks_the_current_champion_first(publication, monkeypatch):
    from pii_pseudonymizer import champion

    p = publication
    calls = []

    def stale(client, channel, gate_run_id, params):
        calls.append((channel, gate_run_id))
        raise champion.ChampionError("this gate scored v4. Run the gate again")

    monkeypatch.setattr(registry, "_require_current_champion", REQUIRE_CURRENT)
    monkeypatch.setattr(champion, "check_current", stale)
    gate = p.record_gate("demonstration")
    with pytest.raises(registry.PublicationError, match="Run the gate again"):
        p.publish(gate, "demo", model="teacher")
    assert calls == [("desktop", gate)]
    assert not p.client.search_model_versions()
    assert not p.bucket.uploads
    # The release target is not a demo channel and has no champion check.
    calls.clear()
    p.publish(p.record_gate(), "release")
    assert calls == []
