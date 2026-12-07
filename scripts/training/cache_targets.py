"""Build and publish the verified target cache, then log it to MLflow."""

import json
import os
import shutil
import sys
from pathlib import Path

from pii_pseudonymizer.results import sha256_file
from pii_pseudonymizer.target_tracking import SUMMARY, TRACKING_RECEIPT, log_tracking
from pii_pseudonymizer.teacher_targets import CACHE, SUBSET, TEACHER_ARCHIVE, run

PASSWORD_RESOURCE = "projects/tsmmachledata-projet/secrets/mlflow-training-password/versions/latest"


def configure_tracking() -> None:
    from google.cloud import secretmanager

    with secretmanager.SecretManagerServiceClient() as client:
        password = client.access_secret_version(request={"name": PASSWORD_RESOURCE})
    os.environ["MLFLOW_TRACKING_PASSWORD"] = password.payload.data.decode("utf-8")


def main(revision: str, outputs: Path, submission: str) -> None:
    summary = run(CACHE, Path("checkpoint"), TEACHER_ARCHIVE, revision, "cuda")
    cache_output = outputs / CACHE.name
    summary.update(
        cache_sha256=sha256_file(CACHE),
        submission_id=submission,
        output_uri=str(cache_output).replace("/gcs/", "gs://", 1),
        tracking_status="pending",
    )

    outputs.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(CACHE, cache_output)
    # The checksum-bearing summary marks the cache as ready for recovery.
    (outputs / SUMMARY).write_text(json.dumps(summary, indent=2) + "\n")

    configure_tracking()
    receipt = log_tracking(summary, SUBSET.with_suffix(".jsonl.dvc"), Path("params.yaml"))
    (outputs / TRACKING_RECEIPT).write_text(json.dumps(receipt, indent=2) + "\n")


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]), sys.argv[3])
