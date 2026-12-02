"""Run the full target build on the worker and log the verified output."""

import json
import os
import shutil
import sys
from pathlib import Path

import mlflow
from google.cloud import secretmanager

from pii_anonymizer.results import sha256_file
from pii_anonymizer.teacher_targets import CACHE, SUBSET, TEACHER_ARCHIVE, run
from pii_anonymizer.tracking import tracked_run

PASSWORD_RESOURCE = "projects/tsmmachledata-projet/secrets/mlflow-training-password/versions/latest"


def main(revision: str, outputs: Path, submission: str) -> None:
    with secretmanager.SecretManagerServiceClient() as client:
        password = client.access_secret_version(request={"name": PASSWORD_RESOURCE})
    os.environ["MLFLOW_TRACKING_PASSWORD"] = password.payload.data.decode("utf-8")

    with tracked_run(
        "training", SUBSET.with_suffix(".jsonl.dvc"), "params.yaml", revision
    ) as tracked:
        cache_output = outputs / CACHE.name
        output_uri = str(cache_output).replace("/gcs/", "gs://", 1)
        mlflow.set_tags(
            {
                "model": "teacher-v2",
                "mode": "targets",
                "submission_id": submission,
                "targets.output_uri": output_uri,
            },
            synchronous=True,
        )
        summary = run(CACHE, Path("checkpoint"), TEACHER_ARCHIVE, revision, "cuda")
        summary.update(
            cache_sha256=sha256_file(CACHE),
            run_id=tracked.info.run_id,
            submission_id=submission,
            output_uri=output_uri,
        )
        point = summary["metadata"]["operating_point"]
        mlflow.log_params(
            {
                "targets.archive_sha256": point["archive_sha256"],
                "targets.files_sha256": point["files_sha256"],
                "targets.mapping_sha256": point["mapping_sha256"],
                "targets.mapping_version": point["mapping_version"],
                "targets.threshold": point["threshold"],
                "targets.subset_md5": summary["metadata"]["subset_md5"],
                "targets.device": summary["metadata"]["runtime"]["device"],
                "targets.cache_sha256": summary["cache_sha256"],
            },
            synchronous=True,
        )
        mlflow.log_metrics(
            {
                "targets.rows": summary["metadata"]["cached_rows"],
                "targets.sampled_rows": summary["metadata"]["verified_rows"],
                "targets.threshold_coverage_differs": summary["metadata"][
                    "threshold_coverage_differs"
                ],
                "targets.cache_bytes": summary["cache_bytes"],
                "targets.build_seconds": summary["build_seconds"],
                "targets.total_seconds": summary["total_seconds"],
            },
            synchronous=True,
        )
        mlflow.log_dict(summary, "teacher-v2-targets.json")
        outputs.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(CACHE, cache_output)
        (outputs / "teacher-v2-targets.json").write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]), sys.argv[3])
