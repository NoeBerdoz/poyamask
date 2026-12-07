import hashlib
import json
import runpy
import shutil
import sqlite3
import subprocess
import tarfile
from contextlib import closing
from importlib.metadata import version
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from google.api_core.exceptions import NotFound
from mlflow import MlflowClient
from mlflow.store.artifact.gcs_artifact_repo import GCSArtifactRepository

from pii_pseudonymizer import cloud_targets, target_tracking
from pii_pseudonymizer.cloud_training import BUCKET, SERVICE_ACCOUNT
from pii_pseudonymizer.results import sha256_file
from pii_pseudonymizer.union_targets import open_cache


def test_dry_run_builds_full_l4_job_without_cloud_credentials(monkeypatch, capsys):
    revision = "0" * 40
    monkeypatch.setattr(cloud_targets, "git_sha", lambda: revision)
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "https://mlflow.example")

    def unexpected_auth(**kwargs):
        raise AssertionError("dry run must skip cloud authentication")

    monkeypatch.setattr(cloud_targets.google.auth, "default", unexpected_auth)
    cloud_targets.main(["--id", "fixture", "--flex-start", "--dry-run"])
    payload = json.loads(capsys.readouterr().out)
    assert payload["url"].startswith("https://europe-west4-aiplatform.googleapis.com/")
    job = payload["job"]
    submission = job["labels"]["submission_id"]
    spec = job["jobSpec"]
    assert spec["serviceAccount"] == SERVICE_ACCOUNT
    assert spec["scheduling"] == {
        "timeout": "18000s",
        "disableRetries": True,
        "strategy": "FLEX_START",
        "maxWaitDuration": "86400s",
    }
    [pool] = spec["workerPoolSpecs"]
    assert pool["machineSpec"] == {
        "machineType": "g2-standard-8",
        "acceleratorType": "NVIDIA_L4",
        "acceleratorCount": 1,
    }
    container = pool["containerSpec"]
    assert container["args"] == [
        f"/gcs/{BUCKET}/pipeline/inputs/{submission}",
        f"/gcs/{BUCKET}/pipeline/outputs/{submission}",
        revision,
        "https://mlflow.example",
        submission,
    ]
    assert container["imageUri"].startswith("europe-docker.pkg.dev/vertex-ai/training/")
    assert "scripts/training/cache_targets.py" in container["command"][2]
    subprocess.run(["bash", "-n"], input=container["command"][2], text=True, check=True)


def test_target_worker_pins_the_mlflow_gcs_artifact_dependency(tmp_path):
    job = cloud_targets.target_job("fixture", "0" * 40, "https://mlflow.example", flex_start=False)
    [pool] = job["jobSpec"]["workerPoolSpecs"]
    command = pool["containerSpec"]["command"][2]
    assert f"'google-cloud-storage=={version('google-cloud-storage')}'" in command

    summary = tmp_path / cloud_targets.SUMMARY
    summary.write_text("{}")
    storage = Mock()
    repository = GCSArtifactRepository("gs://fixture/runs/targets", client=storage)
    repository.log_artifact(str(summary))
    storage.bucket.assert_called_once_with("fixture")
    assert storage.bucket.return_value.blob.call_args.args == (f"runs/targets/{summary.name}",)
    assert storage.bucket.return_value.blob.return_value.upload_from_filename.call_args.args == (
        str(summary),
    )


def test_worker_tracking_failure_leaves_outputs_recoverable(tmp_path, monkeypatch):
    worker_main = runpy.run_path("scripts/training/cache_targets.py")["main"]
    monkeypatch.chdir(tmp_path)
    cache_file = Path("data/train/teacher-v2-targets.sqlite")
    cache_file.parent.mkdir(parents=True)
    monkeypatch.setattr(cloud_targets, "CACHE", cache_file)
    monkeypatch.setattr(
        cloud_targets, "open_training_cache", lambda path: closing(open_cache(path))
    )
    revision = "1" * 40
    submission = hashlib.sha256(b"teacher-v2-targets:fixture").hexdigest()[:32]
    outputs = tmp_path / "bucket/pipeline/outputs" / submission

    def build(path, teacher, archive, code_revision, device):
        assert (path, code_revision, device) == (cache_file, revision, "cuda")
        with closing(sqlite3.connect(path)) as cache, cache:
            cache.execute("CREATE TABLE metadata (id INTEGER PRIMARY KEY, json TEXT)")
            metadata = {"code_revision": revision}
            cache.execute("INSERT INTO metadata VALUES (1, ?)", (json.dumps(metadata),))
        return {"metadata": metadata}

    def fail_logging(summary, pointer, params):
        published = json.loads((outputs / cloud_targets.SUMMARY).read_text())
        assert published == summary
        assert published["tracking_status"] == "pending"
        assert published["cache_sha256"] == sha256_file(outputs / cache_file.name)
        raise RuntimeError("tracking service unavailable")

    monkeypatch.setitem(worker_main.__globals__, "run", build)
    monkeypatch.setitem(worker_main.__globals__, "configure_tracking", lambda: None)
    monkeypatch.setitem(worker_main.__globals__, "log_tracking", fail_logging)
    with pytest.raises(RuntimeError, match="tracking service unavailable"):
        worker_main(revision, outputs, submission)
    assert not (outputs / cloud_targets.TRACKING_RECEIPT).exists()
    cache_file.unlink()  # The worker's temporary directory is removed on failure.

    class Blob:
        def __init__(self, path):
            self.path = path

        def download_as_text(self, *, timeout):
            if not self.path.exists():
                raise NotFound("fixture object missing")
            return self.path.read_text()

        def download_to_filename(self, path, *, timeout):
            shutil.copyfile(self.path, path)

        def upload_from_string(self, data, *, if_generation_match, timeout, retry):
            assert if_generation_match == 0
            with self.path.open("x") as handle:
                handle.write(data)

    bucket = SimpleNamespace(blob=lambda key: Blob(tmp_path / "bucket" / key))
    monkeypatch.setattr(cloud_targets, "_cloud_bucket", lambda: (None, bucket))
    monkeypatch.delenv("MLFLOW_TRACKING_URI", raising=False)

    cloud_targets.main(["--id", "fixture", "--recover"])
    local_path = Path(".pipeline/targets") / submission / cloud_targets.SUMMARY
    assert json.loads(local_path.read_text())["tracking_status"] == "pending"
    assert cache_file.read_bytes() == (outputs / cache_file.name).read_bytes()

    inputs = tmp_path / "bucket/pipeline/inputs" / submission
    inputs.mkdir(parents=True)
    params_file = tmp_path / "params.yaml"
    params_file.write_text("staged parameters")
    with tarfile.open(inputs / "source.tar", "w") as source:
        source.add(params_file, arcname="params.yaml")
    (inputs / cloud_targets.POINTER.name).write_text("staged pointer")

    def finish_logging(summary, pointer, params, *, retry):
        assert retry
        assert summary["metadata"]["code_revision"] == revision
        assert params.read_text() == "staged parameters"
        assert pointer.read_text() == "staged pointer"
        return {
            "submission_id": submission,
            "cache_sha256": summary["cache_sha256"],
            "run_id": "example-run",
        }

    log = Mock(side_effect=finish_logging)
    monkeypatch.setattr(cloud_targets, "log_tracking", log)
    cloud_targets.main(["--id", "fixture", "--retry-tracking"])
    cloud_targets.main(["--id", "fixture", "--retry-tracking"])
    assert log.call_count == 1
    summary = json.loads(local_path.read_text())
    assert summary["tracking_status"] == "finished"
    assert summary["run_id"] == "example-run"
    assert (outputs / cloud_targets.TRACKING_RECEIPT).exists()


def test_tracking_retry_reuses_a_finished_run_if_receipt_was_lost(tmp_path, monkeypatch):
    monkeypatch.setenv("MLFLOW_ALLOW_FILE_STORE", "true")
    client = MlflowClient((tmp_path / "tracking").as_uri())
    experiment = client.create_experiment("tsm-training")
    submission, checksum = "a" * 32, "b" * 64
    for status in ("FINISHED", "FAILED"):
        run = client.create_run(experiment, tags={"submission_id": submission})
        client.log_param(run.info.run_id, "targets.cache_sha256", checksum)
        client.set_terminated(run.info.run_id, status)
        if status == "FINISHED":
            expected = run.info.run_id

    params = tmp_path / "params.yaml"
    params.write_text("tracking:\n  experiments:\n    training: tsm-training\n")
    monkeypatch.setattr(target_tracking, "_tracking_client", lambda: client)
    summary = {
        "metadata": {"operating_point": {}},
        "cache_sha256": checksum,
        "submission_id": submission,
    }
    receipt = target_tracking.log_tracking(summary, tmp_path / "unused.dvc", params, retry=True)
    assert receipt["run_id"] == expected
