"""Verify, install and record the approved detection models on this device."""

import gzip
import hashlib
import ntpath
import os
import re
import shutil
import sqlite3
import tarfile
from collections.abc import Callable
from contextlib import ExitStack, closing, contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from http.client import HTTPException
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from typing import Literal
from urllib.error import HTTPError

from pydantic import BaseModel, Field

from pii_pseudonymizer import client
from pii_pseudonymizer.demo_students import REGISTRY_MODEL

Channel = Literal["demo", "release"]
CHANNEL_MODELS = {"demo": REGISTRY_MODEL, "release": "pii-student"}
MAX_ARCHIVE_BYTES = 2 * 1024**3
_MAX_EXTRACTED_BYTES = 4 * 1024**3
_CHUNK = 1024**2
_TAR_OVERHEAD = 16 * _CHUNK
_MAX_MEMBERS = 10_000
_STAGING_LEASE = ".lease.sqlite3"


class ApprovedModel(BaseModel):
    channel: Channel
    model: str
    version: int = Field(strict=True, gt=0, le=2**63 - 1)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    size_bytes: int = Field(strict=True, gt=0, le=MAX_ARCHIVE_BYTES)
    gate_run_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    download_url: str


class InstallError(ValueError):
    """An update could not be verified or installed."""


@dataclass(frozen=True)
class InstallProgress:
    """Only the fields that may be shared with the page."""

    phase: Literal["offer", "download", "verify", "extract", "load", "installed"] = "offer"
    running: bool = True
    failed: bool = False
    bytes_received: int = 0
    total_bytes: int | None = None
    bytes_per_second: float | None = None
    seconds_left: float | None = None


class InstallTracker:
    """Publish whole snapshots from the installer thread for the status endpoint."""

    def __init__(self):
        self.snapshot = InstallProgress()

    def record(self, **changes) -> None:
        self.snapshot = replace(self.snapshot, **changes)


@dataclass(frozen=True)
class InstalledModel:
    version: int
    sha256: str
    size_bytes: int
    gate_run_id: str
    installed_at: str


class _ArchiveReader:
    """Bound all expanded bytes, including tar headers, padding and extended metadata."""

    def __init__(self, stream):
        self.stream = stream
        self.offset = 0
        self.last_read = b""

    def read(self, size):
        if not 0 <= size <= _CHUNK:
            raise InstallError("The model archive metadata is too large")
        limit = _MAX_EXTRACTED_BYTES + _TAR_OVERHEAD
        self.last_read = self.stream.read(min(size, limit - self.offset + 1))
        self.offset += len(self.last_read)
        if self.offset > limit:
            raise InstallError("The expanded model archive is too large")
        return self.last_read

    def tell(self):
        return self.offset

    def seek(self, offset):
        if offset < self.offset:
            raise InstallError("The model archive has overlapping entries")
        while self.offset < offset:
            if not self.read(min(_CHUNK, offset - self.offset)):
                raise InstallError("The model archive ended early")
        return self.offset


def _extract(archive_path: Path, destination: Path) -> None:
    seen = set()
    total = 0
    with gzip.open(archive_path, "rb") as compressed:
        reader = _ArchiveReader(compressed)
        with tarfile.open(fileobj=reader, mode="r:", stream=True) as archive:
            for member in archive:
                name = "." if member.name in (".", "./") else member.name.removeprefix("./")
                is_root = name == "." and member.isdir() and member.size == 0
                parts = [] if is_root else name.split("/")
                if (
                    ":" in name
                    or "\\" in name
                    or any(part in ("", ".", "..") or ntpath.isreserved(part) for part in parts)
                    or name in seen
                    or len(seen) >= _MAX_MEMBERS
                    or member.size < 0
                    or member.issparse()
                ):
                    raise InstallError("The model archive contains an invalid entry")
                seen.add(name)
                if is_root:
                    continue
                path = destination.joinpath(*parts)
                if member.isdir() and member.size == 0:
                    path.mkdir(parents=True, exist_ok=True)
                    continue
                if member.type not in (tarfile.REGTYPE, tarfile.AREGTYPE):
                    raise InstallError("The model archive contains an unsupported entry")
                total += member.size
                if total > _MAX_EXTRACTED_BYTES:
                    raise InstallError("The expanded model archive is too large")
                path.parent.mkdir(parents=True, exist_ok=True)
                with archive.extractfile(member) as source, path.open("xb") as target:
                    shutil.copyfileobj(source, target, _CHUNK)

        # tarfile stops at the first end block. Check the terminator and read to the gzip CRC.
        if reader.last_read != bytes(512) or reader.read(512) != bytes(512):
            raise InstallError("The model archive ended early")
        while trailing := reader.read(_CHUNK):
            if trailing.strip(b"\0"):
                raise InstallError("The model archive has unexpected trailing content")

    if not (destination / "config.json").is_file():
        raise InstallError("The model archive has no configuration file")


def _download(offer: ApprovedModel, archive: Path, progress: InstallTracker) -> None:
    digest = hashlib.sha256()
    count = 0
    with archive.open("xb") as file:
        try:
            response = client.open_model_archive(offer.download_url)
        except (OSError, HTTPException):
            raise InstallError(f"The download for v{offer.version} could not start") from None
        with response:
            sample_time = perf_counter()
            sample_count = 0
            speed = None
            while True:
                try:
                    block = response.read(_CHUNK)
                except (OSError, HTTPException):
                    raise InstallError(
                        f"The download for v{offer.version} was interrupted"
                    ) from None
                if not block:
                    break
                count += len(block)
                if count > offer.size_bytes:
                    raise InstallError("The download is larger than the approved archive")
                digest.update(block)
                file.write(block)
                now = perf_counter()
                elapsed = now - sample_time
                if elapsed >= 0.25:
                    rate = (count - sample_count) / elapsed
                    speed = rate if speed is None else 0.75 * speed + 0.25 * rate
                    sample_time, sample_count = now, count
                progress.record(
                    bytes_received=count,
                    bytes_per_second=speed,
                    seconds_left=(offer.size_bytes - count) / speed if speed else None,
                )
    # The hash is computed as bytes arrive and checked before extraction can begin.
    progress.record(phase="verify", seconds_left=None)
    if count != offer.size_bytes or digest.hexdigest() != offer.sha256:
        raise InstallError("Download failed its check. It does not match the approved archive")


class ModelStore:
    """Keep an install history and active version in one channel's local transaction log."""

    def __init__(self, channel: Channel, root: Path | None = None):
        if channel not in CHANNEL_MODELS:
            raise ValueError("Model channel must be demo or release")
        if root is None:
            root = Path(os.environ.get("PII_MODEL_STORE") or Path.home() / ".pii-anonymizer/models")
        self.channel = channel
        # Keep model version numbers separate from the former teacher demo registry.
        store_name = REGISTRY_MODEL if channel == "demo" else channel
        self.directory = root.expanduser().resolve() / store_name
        self.database = self.directory / "installed.sqlite3"

    def path(self, model: InstalledModel) -> Path:
        return self.directory / "versions" / f"{model.version}-{model.sha256}"

    def installed(self) -> list[InstalledModel]:
        if not self.database.is_file():
            return []
        with closing(sqlite3.connect(self.database)) as db:
            # Another process may be creating the store for the first time.
            if not db.execute("SELECT name FROM sqlite_master WHERE name = 'installed'").fetchone():
                return []
            return [InstalledModel(*row) for row in self._rows(db)]

    @staticmethod
    def _rows(db: sqlite3.Connection):
        return db.execute(
            "SELECT version, sha256, size_bytes, gate_run_id, installed_at "
            "FROM installed ORDER BY version DESC"
        )

    @contextmanager
    def _write_lock(self):
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "CREATE TABLE IF NOT EXISTS installed ("
                "version INTEGER PRIMARY KEY, sha256 TEXT NOT NULL, size_bytes INTEGER NOT NULL, "
                "gate_run_id TEXT NOT NULL, installed_at TEXT NOT NULL)"
            )
            yield db

    def _clean_uncommitted(self, db: sqlite3.Connection) -> None:
        committed = {self.path(InstalledModel(*row)) for row in self._rows(db)}
        versions = self.directory / "versions"
        if versions.is_dir() and not versions.is_symlink():
            for directory in versions.iterdir():
                if (
                    directory not in committed
                    and re.fullmatch(r"[1-9][0-9]*-[0-9a-f]{64}", directory.name)
                    and not directory.is_symlink()
                    and directory.is_dir()
                ):
                    shutil.rmtree(directory, ignore_errors=True)

        for directory in self.directory.glob(".install-*"):
            if directory.is_symlink() or not directory.is_dir():
                continue
            lockfile = directory / _STAGING_LEASE
            if lockfile.exists():
                try:
                    with closing(sqlite3.connect(lockfile, timeout=0)) as lease:
                        lease.execute("BEGIN IMMEDIATE")
                except sqlite3.Error:
                    continue
            shutil.rmtree(directory, ignore_errors=True)

    @contextmanager
    def _staging(self):
        self.directory.mkdir(parents=True, exist_ok=True)
        with ExitStack() as cleanup:
            # Register the staging lease under the same lock used to scan for abandoned work.
            with self._write_lock() as db:
                self._clean_uncommitted(db)
                directory = Path(
                    cleanup.enter_context(
                        TemporaryDirectory(
                            prefix=".install-", dir=self.directory, ignore_cleanup_errors=True
                        )
                    )
                )
                lease = cleanup.enter_context(closing(sqlite3.connect(directory / _STAGING_LEASE)))
                lease.execute("BEGIN IMMEDIATE")
            yield directory

    def _already_installed(
        self,
        offer: ApprovedModel,
        latest: InstalledModel | None,
        validate: Callable[[Path], object],
    ) -> bool:
        if latest is None or latest.version < offer.version:
            return False
        if latest.version > offer.version or (
            latest.sha256,
            latest.size_bytes,
            latest.gate_run_id,
        ) != (offer.sha256, offer.size_bytes, offer.gate_run_id):
            raise InstallError("The backend offered an older or conflicting version")
        directory = self.path(latest)
        if not directory.is_dir():
            return False
        try:
            validate(directory)
        except Exception:  # The same approved offer can repair an unusable local copy.
            return False
        return True

    def _activate(
        self, offer: ApprovedModel, staged: Path, validate: Callable[[Path], object]
    ) -> bool:
        with self._write_lock() as db:
            row = self._rows(db).fetchone()
            if self._already_installed(offer, InstalledModel(*row) if row else None, validate):
                return False
            record = InstalledModel(
                offer.version,
                offer.sha256,
                offer.size_bytes,
                offer.gate_run_id,
                datetime.now(UTC).isoformat(timespec="seconds"),
            )
            version_dir = self.path(record)
            version_dir.parent.mkdir(exist_ok=True)
            if version_dir.is_symlink() or version_dir.is_file():
                version_dir.unlink()
            elif version_dir.is_dir():
                # Replace a broken local copy or a folder left before the database commit.
                shutil.rmtree(version_dir)
            staged.replace(version_dir)
            db.execute(
                "INSERT OR REPLACE INTO installed VALUES (?, ?, ?, ?, ?)",
                (
                    record.version,
                    record.sha256,
                    record.size_bytes,
                    record.gate_run_id,
                    record.installed_at,
                ),
            )
        return True

    def update(
        self, validate: Callable[[Path], object], *, progress: InstallTracker | None = None
    ) -> bool:
        """Install the latest approved model. Return False when it is already active."""
        progress = progress or InstallTracker()
        try:
            try:
                offer = ApprovedModel.model_validate(client.model_offer(self.channel))
            except HTTPError as exc:
                reason = (
                    "The backend has no approved model for this channel"
                    if exc.code == 404
                    else "The backend could not offer a model"
                )
                raise InstallError(reason) from None
            except (OSError, HTTPException, ValueError):
                raise InstallError("The backend could not offer a model") from None
            if offer.channel != self.channel or offer.model != CHANNEL_MODELS[self.channel]:
                raise InstallError("The backend offered a model for a different channel")
            current = self.installed()
            if self._already_installed(offer, current[0] if current else None, validate):
                return False
            progress.record(phase="download", total_bytes=offer.size_bytes)
            with self._staging() as temp:
                archive = temp / "archive.tar.gz"
                staged = temp / "model"
                staged.mkdir()
                _download(offer, archive, progress)
                progress.record(phase="extract")
                try:
                    _extract(archive, staged)
                except InstallError:
                    raise
                except Exception:
                    # Parser and decompressor failures must leave the active model available.
                    raise InstallError("The model archive could not be extracted") from None
                progress.record(phase="load")
                try:
                    validate(staged)
                except Exception:  # Local model libraries raise their own errors.
                    raise InstallError("The downloaded model could not be loaded") from None
                return self._activate(offer, staged, validate)
        except InstallError:
            raise
        except (OSError, ValueError, HTTPException, sqlite3.Error):
            raise InstallError("The approved model could not be installed") from None
