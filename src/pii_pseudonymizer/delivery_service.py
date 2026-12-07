"""Find the latest approved publication and sign its exact GCS generation."""

import os
from datetime import timedelta
from pathlib import Path

import google.auth
from google.api_core.exceptions import Forbidden, NotFound
from google.auth.transport.requests import Request
from google.cloud import storage

from pii_pseudonymizer import registry
from pii_pseudonymizer.model_delivery import (
    CHANNEL_MODELS,
    MAX_ARCHIVE_BYTES,
    ApprovedModel,
    Channel,
)

ARTIFACT_BUCKET = "tsmmachledata-projet-mlflow"
URL_LIFETIME = timedelta(minutes=15)


class NoApprovedModel(LookupError):
    """The configured channel has no deliverable version."""


def latest_model(channel: Channel) -> ApprovedModel:
    client = registry._client()
    policy = registry._approved_policy(Path("params.yaml"), registry._PROFILES[channel])
    name = CHANNEL_MODELS[channel]
    bucket_name = os.environ.get("PII_DELIVERY_BUCKET", ARTIFACT_BUCKET)
    bucket = None
    token = None
    archive_unavailable = False
    while True:
        versions = client.search_model_versions(
            f"name = '{name}'", order_by=["version_number DESC"], page_token=token
        )
        for version in versions:
            if (
                version.name != name
                or version.status != "READY"
                or version.current_stage == "Archived"
            ):
                continue
            try:
                artifact_bucket, object_name, generation = registry._verify_published_version(
                    client, version, policy
                )
            except registry.PublicationError:
                continue
            if artifact_bucket != bucket_name:
                continue

            if bucket is None:
                credentials, project = google.auth.default(
                    scopes=["https://www.googleapis.com/auth/cloud-platform"]
                )
                bucket = storage.Client(project=project, credentials=credentials).bucket(
                    bucket_name
                )
            try:
                blob = bucket.get_blob(object_name, generation=generation, timeout=10, retry=None)
            except (Forbidden, NotFound):
                blob = None
            if blob is None:
                archive_unavailable = True
                continue
            if (
                blob.generation != generation
                or blob.size is None
                or not 0 < blob.size <= MAX_ARCHIVE_BYTES
            ):
                continue
            # Cloud Run ADC has no private key. Supply its refreshed token to IAM signBlob.
            credentials.refresh(Request())
            email = getattr(credentials, "service_account_email", None)
            if not email or not credentials.token:
                raise registry.PublicationError("URL signing requires service account credentials")
            return ApprovedModel(
                channel=channel,
                model=name,
                version=int(version.version),
                sha256=version.tags["model_sha256"],
                size_bytes=blob.size,
                gate_run_id=version.tags["gate_run_id"],
                download_url=blob.generate_signed_url(
                    version="v4",
                    method="GET",
                    expiration=URL_LIFETIME,
                    generation=generation,
                    api_access_endpoint="https://storage.googleapis.com",
                    service_account_email=email,
                    access_token=credentials.token,
                ),
            )
        token = versions.token
        if not token:
            if archive_unavailable:
                raise OSError("No approved model archive is readable")
            raise NoApprovedModel
