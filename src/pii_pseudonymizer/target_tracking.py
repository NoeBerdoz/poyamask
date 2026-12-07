"""Log the published target cache in the training experiment."""

import mlflow
import yaml

from pii_pseudonymizer.tracking import _tracking_client, tracked_run

SUMMARY = "teacher-v2-targets.json"
TRACKING_RECEIPT = "teacher-v2-targets-tracking.json"


def log_tracking(summary: dict, pointer, params, *, retry: bool = False) -> dict:
    metadata = summary["metadata"]
    point = metadata["operating_point"]
    submission = summary["submission_id"]
    checksum = summary["cache_sha256"]

    if retry:
        # Reuse a completed run if its receipt failed to publish.
        client = _tracking_client()
        name = yaml.safe_load(params.read_bytes())["tracking"]["experiments"]["training"]
        experiment = client.get_experiment_by_name(name)
        if experiment is not None:
            finished = client.search_runs(
                [experiment.experiment_id],
                filter_string=(
                    f"attributes.status = 'FINISHED' AND tags.submission_id = '{submission}' "
                    f"AND params.`targets.cache_sha256` = '{checksum}'"
                ),
                max_results=1,
            )
            if finished:
                return _receipt(summary, finished[0].info.run_id)

    with tracked_run("training", pointer, params, metadata["code_revision"]) as tracked:
        mlflow.set_tags(
            {
                "model": "teacher-v2",
                "mode": "targets",
                "submission_id": submission,
                "targets.output_uri": summary["output_uri"],
            },
            synchronous=True,
        )
        mlflow.log_params(
            {
                "targets.archive_sha256": point["archive_sha256"],
                "targets.files_sha256": point["files_sha256"],
                "targets.mapping_sha256": point["mapping_sha256"],
                "targets.mapping_version": point["mapping_version"],
                "targets.threshold": point["threshold"],
                "targets.subset_md5": metadata["subset_md5"],
                "targets.device": metadata["runtime"]["device"],
                "targets.cache_sha256": checksum,
            },
            synchronous=True,
        )
        mlflow.log_metrics(
            {
                "targets.rows": metadata["cached_rows"],
                "targets.sampled_rows": metadata["verified_rows"],
                "targets.threshold_coverage_differs": metadata["threshold_coverage_differs"],
                "targets.cache_bytes": summary["cache_bytes"],
                "targets.build_seconds": summary["build_seconds"],
                "targets.total_seconds": summary["total_seconds"],
            },
            synchronous=True,
        )
        receipt = _receipt(summary, tracked.info.run_id)
        mlflow.log_dict({**summary, **receipt, "tracking_status": "finished"}, SUMMARY)
    return receipt


def _receipt(summary: dict, run_id: str) -> dict:
    return {
        "submission_id": summary["submission_id"],
        "cache_sha256": summary["cache_sha256"],
        "run_id": run_id,
    }
