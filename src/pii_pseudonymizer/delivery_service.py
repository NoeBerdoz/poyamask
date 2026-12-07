"""Find the latest approved publication and sign its exact GCS generation.

MLflow runs on a small VM and can take several seconds per call when it is busy. The backend
keeps the last publication it confirmed in memory, per process: it answers from it without
asking MLflow for a short time, and when MLflow is slow or failing for a bounded time. Each
answer reads the archive again and signs a new URL, so a cached publication never hands out an
expired URL or an archive that is gone.
"""

import logging
import os
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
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

# Defaults of the offer cache, in seconds. Each one can be changed with its environment variable.
FRESH_SECONDS = 60  # PII_OFFER_FRESH_SECONDS: answer from memory without asking MLflow
STALE_SECONDS = 24 * 3600  # PII_OFFER_STALE_SECONDS: never answer from older memory
BUDGET_SECONDS = 3  # PII_OFFER_BUDGET_SECONDS: wait for MLflow this long when memory can answer

log = logging.getLogger(__name__)


class NoApprovedModel(LookupError):
    """The configured channel has no deliverable version."""


@dataclass(frozen=True)
class Publication:
    """A version MLflow confirmed as approved, and the exact archive it points to."""

    channel: Channel
    model: str
    version: int
    sha256: str
    gate_run_id: str
    bucket: str
    object_name: str
    generation: int


@dataclass(frozen=True)
class _Confirmed:
    publication: Publication
    at: float  # time.monotonic() of the MLflow answer


_clock = time.monotonic
_lock = threading.Lock()
_confirmed: dict[Channel, _Confirmed] = {}
_lookups: dict[Channel, Future] = {}
_executor = ThreadPoolExecutor(max_workers=len(CHANNEL_MODELS), thread_name_prefix="offer")


def _seconds(name: str, default: float) -> float:
    return float(os.environ.get(name) or default)


def _open_bucket(bucket_name: str):
    credentials, project = google.auth.default(
        scopes=["https://www.googleapis.com/auth/cloud-platform"]
    )
    return credentials, storage.Client(project=project, credentials=credentials).bucket(bucket_name)


def _read_blob(bucket, object_name: str, generation: int):
    """Return the archive's exact generation, or None when it cannot be read."""
    try:
        return bucket.get_blob(object_name, generation=generation, timeout=10, retry=None)
    except (Forbidden, NotFound):
        return None


def _deliverable(blob, generation: int) -> bool:
    return (
        blob.generation == generation
        and blob.size is not None
        and 0 < blob.size <= MAX_ARCHIVE_BYTES
    )


def _sign(publication: Publication, blob, credentials) -> ApprovedModel:
    # Cloud Run ADC has no private key. Supply its refreshed token to IAM signBlob.
    credentials.refresh(Request())
    email = getattr(credentials, "service_account_email", None)
    if not email or not credentials.token:
        raise registry.PublicationError("URL signing requires service account credentials")
    return ApprovedModel(
        channel=publication.channel,
        model=publication.model,
        version=publication.version,
        sha256=publication.sha256,
        size_bytes=blob.size,
        gate_run_id=publication.gate_run_id,
        download_url=blob.generate_signed_url(
            version="v4",
            method="GET",
            expiration=URL_LIFETIME,
            generation=publication.generation,
            api_access_endpoint="https://storage.googleapis.com",
            service_account_email=email,
            access_token=credentials.token,
        ),
    )


def _lookup(channel: Channel) -> tuple[Publication, object, object]:
    """Ask MLflow for the newest deliverable version. Return it with its archive and signer."""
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
                credentials, bucket = _open_bucket(bucket_name)
            blob = _read_blob(bucket, object_name, generation)
            if blob is None:
                archive_unavailable = True
                continue
            if not _deliverable(blob, generation):
                continue
            publication = Publication(
                channel=channel,
                model=name,
                version=int(version.version),
                sha256=version.tags["model_sha256"],
                gate_run_id=version.tags["gate_run_id"],
                bucket=bucket_name,
                object_name=object_name,
                generation=generation,
            )
            return publication, blob, credentials
        token = versions.token
        if not token:
            if archive_unavailable:
                raise OSError("No approved model archive is readable")
            raise NoApprovedModel


def _confirm(channel: Channel) -> tuple[Publication, object, object]:
    """Run one lookup and remember what MLflow answered."""
    try:
        found = _lookup(channel)
    except NoApprovedModel:
        # MLflow answered: nothing is deliverable now, so memory must not offer anything.
        with _lock:
            _confirmed.pop(channel, None)
        raise
    with _lock:
        _confirmed[channel] = _Confirmed(found[0], _clock())
    return found


def _start_lookup(channel: Channel) -> Future:
    """Start a lookup, or join the one already running, so a slow MLflow gets one at a time."""
    with _lock:
        future = _lookups.get(channel)
        if future is None:
            future = _executor.submit(_confirm, channel)
            _lookups[channel] = future
            future.add_done_callback(lambda done: _forget_lookup(channel, done))
        return future


def _forget_lookup(channel: Channel, future: Future) -> None:
    with _lock:
        if _lookups.get(channel) is future:
            del _lookups[channel]


def _sign_again(publication: Publication) -> ApprovedModel:
    credentials, bucket = _open_bucket(publication.bucket)
    blob = _read_blob(bucket, publication.object_name, publication.generation)
    if blob is None or not _deliverable(blob, publication.generation):
        raise OSError("The remembered model archive is not readable")
    return _sign(publication, blob, credentials)


def latest_model(channel: Channel) -> ApprovedModel:
    """Offer the newest approved version with a fresh signed URL.

    Raises NoApprovedModel when MLflow says no version is deliverable. Any other exception
    means delivery is unavailable.
    """
    with _lock:
        remembered = _confirmed.get(channel)
    age = None if remembered is None else _clock() - remembered.at
    if age is not None and age < _seconds("PII_OFFER_FRESH_SECONDS", FRESH_SECONDS):
        return _sign_again(remembered.publication)
    usable = age is not None and age <= _seconds("PII_OFFER_STALE_SECONDS", STALE_SECONDS)
    future = _start_lookup(channel)
    try:
        publication, blob, credentials = future.result(
            timeout=_seconds("PII_OFFER_BUDGET_SECONDS", BUDGET_SECONDS) if usable else None
        )
    except NoApprovedModel:
        raise
    except Exception as error:
        if not usable:
            raise
        # Only the version, the age and the kind of error: messages can carry credentials.
        reason = "too slow" if isinstance(error, TimeoutError) else type(error).__name__
        log.warning(
            "MLflow lookup failed (%s), served the remembered offer of %s version %d "
            "confirmed %d s ago",
            reason,
            remembered.publication.model,
            remembered.publication.version,
            age,
        )
        return _sign_again(remembered.publication)
    return _sign(publication, blob, credentials)


def forget_offers() -> None:
    """Drop every remembered publication. For tests."""
    with _lock:
        _confirmed.clear()
