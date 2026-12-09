"""Find the channel's approved publication and sign its exact GCS generation.

The offer follows the registered model's `champion` alias when it is set (champion.py): the
demo workflow moves it after an automatic champion/challenger PASS and a person moves it back
with the rollback workflow. Every request confirms the alias with MLflow before it signs a
remembered offer, within the same short budget; when MLflow does not answer in time, the
outage policy below applies, so a rollback takes effect as soon as MLflow answers. Without an
alias, the demo channel offers the newest approved version of the archive pinned in
quality_gate.release, as the gate resolves its champion, and the release channel the newest
approved version.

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

from pii_pseudonymizer import champion, registry
from pii_pseudonymizer.champion import ALIAS
from pii_pseudonymizer.model_delivery import (
    CHANNEL_MODELS,
    MAX_ARCHIVE_BYTES,
    ApprovedModel,
    Channel,
)

ARTIFACT_BUCKET = "tsmmachledata-projet-mlflow"
# The delivery this code implements. 2: the offer follows the `champion` alias, with the
# gate's bootstrap resolver before the first promotion, and the site's code deployment keeps
# the exact web champion (web_delivery fetch-current --live). deploy.yml refuses to deploy a
# commit without it, so a code rollback cannot bring back a backend that ignores the alias.
DELIVERY_PROTOCOL = 2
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
    alias: int | None = None  # the champion alias when MLflow confirmed it, None if not set


_clock = time.monotonic
_lock = threading.Lock()
_confirmed: dict[Channel, _Confirmed] = {}
_lookups: dict[Channel, Future] = {}
_executor = ThreadPoolExecutor(max_workers=len(CHANNEL_MODELS), thread_name_prefix="offer")
_alias_executor = ThreadPoolExecutor(max_workers=len(CHANNEL_MODELS), thread_name_prefix="alias")
_UNKNOWN = object()


def _bootstrap(channel: Channel) -> str | None:
    """The archive the gate takes as champion while no alias exists, or None for any version."""
    return champion.bootstrap_sha256("desktop", Path("params.yaml")) if channel == "demo" else None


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


def _examine(channel: Channel, client, policy, version, opened: dict):
    """Return (publication, blob, credentials) for a deliverable version, "unreadable" when
    MLflow approves it but its archive cannot be read, or None."""
    name = CHANNEL_MODELS[channel]
    if version.status != "READY" or version.current_stage == "Archived":
        return None
    try:
        artifact_bucket, object_name, generation = registry._verify_published_version(
            client, version, policy
        )
    except registry.PublicationError:
        return None
    if artifact_bucket != opened["name"]:
        return None
    if "bucket" not in opened:
        opened["credentials"], opened["bucket"] = _open_bucket(opened["name"])
    blob = _read_blob(opened["bucket"], object_name, generation)
    if blob is None:
        return "unreadable"
    if not _deliverable(blob, generation):
        return None
    publication = Publication(
        channel=channel,
        model=name,
        version=int(version.version),
        sha256=version.tags["model_sha256"],
        gate_run_id=version.tags["gate_run_id"],
        bucket=opened["name"],
        object_name=object_name,
        generation=generation,
    )
    return publication, blob, opened["credentials"]


def _alias(client, name: str) -> int | None:
    number = (client.get_registered_model(name).aliases or {}).get(ALIAS)
    return None if number is None else int(number)


def _alias_now(channel: Channel):
    """The alias as MLflow says it now, or _UNKNOWN when MLflow does not answer in the budget."""
    future = _alias_executor.submit(lambda: _alias(registry._client(), CHANNEL_MODELS[channel]))
    try:
        return future.result(timeout=_seconds("PII_OFFER_BUDGET_SECONDS", BUDGET_SECONDS))
    except Exception:
        return _UNKNOWN


def _confirm(channel: Channel) -> tuple[_Confirmed, object, object]:
    """Ask MLflow for the champion, or the newest deliverable version, and remember it.

    When the alias is set, only its version is offered: a version that fails its checks is not
    replaced by another one, so a rollback cannot be undone by a newer version.

    Runs on the lookup thread. Versions come newest first, so once the scan has passed the
    remembered version without offering it, MLflow no longer confirms that version: the memory
    is dropped at once, even if the lookup then fails for another reason. A remembered version
    whose archive is unreadable is dropped too: the fallback could not sign it anyway.
    """
    with _lock:
        remembered = _confirmed.get(channel)

    def forget() -> None:
        with _lock:
            if _confirmed.get(channel) is remembered:
                _confirmed.pop(channel, None)

    try:
        client = registry._client()
        policy = registry._approved_policy(Path("params.yaml"), registry._PROFILES[channel])
        name = CHANNEL_MODELS[channel]
        opened = {"name": os.environ.get("PII_DELIVERY_BUCKET", ARTIFACT_BUCKET)}
        alias = _alias(client, name)
        # A changed alias drops the memory at once, before any other call that may fail.
        if remembered is not None and alias != remembered.alias:
            forget()
        if alias is not None:
            aliased = client.get_model_version(name, str(alias))
            found = _examine(channel, client, policy, aliased, opened)
            if isinstance(found, tuple):
                publication, blob, credentials = found
                entry = _Confirmed(publication, _clock(), alias)
                with _lock:
                    _confirmed[channel] = entry
                return entry, blob, credentials
            forget()
            if found == "unreadable":
                raise OSError("The champion's model archive is not readable")
            raise NoApprovedModel
        pinned = _bootstrap(channel)
        token = None
        archive_unavailable = False
        while True:
            versions = client.search_model_versions(
                f"name = '{name}'", order_by=["version_number DESC"], page_token=token
            )
            for version in versions:
                if version.name != name:
                    continue
                number = int(version.version)
                if remembered is not None and number < remembered.publication.version:
                    forget()  # before any call for this version, which may fail
                if pinned and version.tags.get("model_sha256") != pinned:
                    continue  # not the gate's bootstrap champion
                found = _examine(channel, client, policy, version, opened)
                if isinstance(found, tuple):
                    publication, blob, credentials = found
                    entry = _Confirmed(publication, _clock())
                    with _lock:
                        _confirmed[channel] = entry
                    return entry, blob, credentials
                if remembered is not None and number == remembered.publication.version:
                    forget()
                archive_unavailable |= found == "unreadable"
            token = versions.token
            if not token:
                # MLflow listed every version and none is deliverable, the remembered one too.
                forget()
                if archive_unavailable:
                    raise OSError("No approved model archive is readable")
                raise NoApprovedModel
    finally:
        # The worker ends its own lookup, so no callback ever runs on a request thread.
        with _lock:
            _lookups.pop(channel, None)


def _start_lookup(channel: Channel) -> Future:
    """Start a lookup, or join the one already running, so a slow MLflow gets one at a time."""
    with _lock:
        future = _lookups.get(channel)
        if future is None:
            # The worker removes this entry under the same lock, so it waits until it is set.
            future = _lookups[channel] = _executor.submit(_confirm, channel)
        return future


def _sign_again(publication: Publication) -> ApprovedModel:
    credentials, bucket = _open_bucket(publication.bucket)
    blob = _read_blob(bucket, publication.object_name, publication.generation)
    if blob is None or not _deliverable(blob, publication.generation):
        raise OSError("The remembered model archive is not readable")
    return _sign(publication, blob, credentials)


def _remembered(channel: Channel) -> tuple[_Confirmed | None, float | None]:
    with _lock:
        entry = _confirmed.get(channel)
    return entry, None if entry is None else _clock() - entry.at


class _Superseded(Exception):
    """The offer was signed from an entry that is no longer current."""


def _still_current(channel: Channel, entry: _Confirmed, stale_limit: float) -> bool:
    """True while the entry is the remembered one and not older than the stale limit."""
    with _lock:
        return _confirmed.get(channel) is entry and _clock() - entry.at <= stale_limit


def latest_model(channel: Channel) -> ApprovedModel:
    """Offer the newest approved version with a fresh signed URL.

    Raises NoApprovedModel when MLflow says no version is deliverable. Any other exception
    means delivery is unavailable.
    """
    try:
        return _offer(channel)
    except _Superseded:
        # Another request changed the memory while this one signed: answer from the new state.
        try:
            return _offer(channel)
        except _Superseded:
            raise OSError("The model offer kept changing while it was signed") from None


def _offer(channel: Channel) -> ApprovedModel:
    """Sign an offer, then check that its entry is still current, on every path."""
    stale_limit = _seconds("PII_OFFER_STALE_SECONDS", STALE_SECONDS)
    remembered, age = _remembered(channel)
    if age is not None and age < _seconds("PII_OFFER_FRESH_SECONDS", FRESH_SECONDS):
        alias = _alias_now(channel)
        if alias is not _UNKNOWN and alias != remembered.alias:
            # The champion moved (a promotion or a rollback): forget, and ask MLflow again.
            with _lock:
                if _confirmed.get(channel) is remembered:
                    _confirmed.pop(channel, None)
            return _offer(channel)
        offer = _sign_again(remembered.publication)
        if not _still_current(channel, remembered, stale_limit):
            raise _Superseded
        return offer
    usable = age is not None and age <= stale_limit
    future = _start_lookup(channel)
    try:
        entry, blob, credentials = future.result(
            timeout=_seconds("PII_OFFER_BUDGET_SECONDS", BUDGET_SECONDS) if usable else None
        )
    except NoApprovedModel:
        raise
    except Exception as error:
        if not usable:
            raise
        # The lookup may have dropped or replaced the memory while this request waited, and
        # time has passed: only the entry as it is now, and only if it is not too old.
        if not _still_current(channel, remembered, stale_limit):
            raise error
        offer = _sign_again(remembered.publication)
        if not _still_current(channel, remembered, stale_limit):
            raise _Superseded from None
        # Only the version, the age and the kind of error: messages can carry credentials.
        reason = "too slow" if isinstance(error, TimeoutError) else type(error).__name__
        log.warning(
            "MLflow lookup failed (%s), served the remembered offer of %s version %d "
            "confirmed %d s ago",
            reason,
            remembered.publication.model,
            remembered.publication.version,
            _clock() - remembered.at,
        )
        return offer
    offer = _sign(entry.publication, blob, credentials)
    if not _still_current(channel, entry, stale_limit):
        raise _Superseded
    return offer


def forget_offers() -> None:
    """Drop every remembered publication. For tests."""
    with _lock:
        _confirmed.clear()
