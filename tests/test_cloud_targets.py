import json
import subprocess

from pii_anonymizer import cloud_targets
from pii_anonymizer.cloud_training import BUCKET, SERVICE_ACCOUNT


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
