import hashlib
import io
import tarfile
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from pii_pseudonymizer import client, engine, model_delivery
from pii_pseudonymizer.app import create_app
from pii_pseudonymizer.local_model import LocalModel

PROGRESS = "/api/model/install/progress"
INSTALL = "/api/model/install"
SIGNED_URL = "https://storage.googleapis.com/model?signature=private-signature"
BACKEND_TOKEN = "private-backend-token"
SESSION_TOKEN = "private-session-token"
PRIVATE_PATH = "/private/model/directory"


@pytest.fixture
def installation(tmp_path, monkeypatch):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz") as archive:
        config = tarfile.TarInfo("config.json")
        config.size = 2
        archive.addfile(config, io.BytesIO(b"{}"))
    blob = data.getvalue()
    offer = {
        "channel": "demo",
        "model": "pii-student-demo",
        "version": 1,
        "sha256": hashlib.sha256(blob).hexdigest(),
        "size_bytes": len(blob),
        "gate_run_id": "a" * 32,
        "download_url": SIGNED_URL,
    }
    monkeypatch.setenv("PII_MODEL_STORE", str(tmp_path))
    monkeypatch.setenv("PII_BACKEND_TOKEN", BACKEND_TOKEN)
    monkeypatch.setattr(client, "model_offer", lambda _: offer)
    monkeypatch.setattr(client, "open_model_archive", lambda _: io.BytesIO(blob))
    monkeypatch.setattr(
        engine, "load_installed_model", lambda _: SimpleNamespace(detect=lambda _: [])
    )
    model = LocalModel("demo")
    app = create_app(model=model, load_model=False, token=SESSION_TOKEN)
    with TestClient(app, base_url="http://127.0.0.1:8501") as page:
        yield page, blob, offer


def test_progress_during_a_slow_install(installation, monkeypatch):
    page, blob, _ = installation
    headers = {"X-PII-Session": SESSION_TOKEN}
    assert page.get(PROGRESS, headers=headers).json() is None
    clock = iter([0.0, 1.0, 1.5])
    monkeypatch.setattr(model_delivery, "perf_counter", lambda: next(clock))
    half = len(blob) // 2
    first_chunk = threading.Event()
    finish_download = threading.Event()

    class SlowDownload(io.BytesIO):
        def read(self, _):
            if self.tell() == half:
                first_chunk.set()
                assert finish_download.wait(5)
            return super().read(half + (self.tell() == half))

    monkeypatch.setattr(client, "open_model_archive", lambda _: SlowDownload(blob))
    snapshots = []
    record = model_delivery.InstallTracker.record

    def record_snapshot(tracker, **changes):
        record(tracker, **changes)
        snapshots.append(tracker.snapshot)

    monkeypatch.setattr(model_delivery.InstallTracker, "record", record_snapshot)
    with ThreadPoolExecutor(max_workers=1) as worker:
        install = worker.submit(page.post, INSTALL, headers=headers)
        try:
            assert first_chunk.wait(5)
            progress = page.get(PROGRESS, headers=headers)
            assert progress.headers["cache-control"] == "no-store"
            assert progress.json() == {
                "phase": "download",
                "running": True,
                "failed": False,
                "bytes_received": half,
                "total_bytes": len(blob),
                "bytes_per_second": float(half),
                "seconds_left": (len(blob) - half) / half,
            }
            assert page.get(PROGRESS).status_code == 403
            assert (
                page.get(PROGRESS, headers={**headers, "Origin": "https://elsewhere"}).status_code
                == 403
            )
            assert page.post(INSTALL, headers=headers).status_code == 409
            assert all(
                secret not in progress.text for secret in (SIGNED_URL, BACKEND_TOKEN, SESSION_TOKEN)
            )
        finally:
            finish_download.set()
        result = install.result(timeout=5)

    assert list(dict.fromkeys(s.phase for s in snapshots)) == [
        "download",
        "verify",
        "extract",
        "load",
        "installed",
    ]
    download = [s for s in snapshots if s.phase == "download"]
    assert [s.bytes_received for s in download] == [0, half, len(blob)]
    assert download[-1].bytes_per_second == 0.75 * half + 0.25 * (len(blob) - half) / 0.5
    assert download[-1].seconds_left == 0
    final = page.get(PROGRESS, headers=headers).json()
    assert final == result.json()["install_progress"]
    assert final["phase"] == "installed" and not final["running"]
    assert page.post(INSTALL, headers=headers).json()["install_progress"] is None


@pytest.mark.parametrize(
    ("phase", "message"),
    [
        ("offer", "The backend could not offer a model"),
        ("download", "The download for v1 was interrupted"),
        ("verify", "Download failed its check. It does not match the approved archive"),
        ("extract", "The model archive could not be extracted"),
        ("load", "The downloaded model could not be loaded"),
    ],
)
def test_failure_preserves_the_phase_and_sanitized_message(
    installation, monkeypatch, caplog, phase, message
):
    page, blob, offer = installation
    secrets = (SIGNED_URL, BACKEND_TOKEN, SESSION_TOKEN, PRIVATE_PATH)

    def fail(*_):
        raise OSError(" ".join(secrets))

    if phase == "offer":
        monkeypatch.setattr(client, "model_offer", fail)
    elif phase == "download":
        response = io.BytesIO(blob)
        response.read = fail
        monkeypatch.setattr(client, "open_model_archive", lambda _: response)
    elif phase == "verify":
        offer["sha256"] = "0" * 64
    elif phase == "extract":
        monkeypatch.setattr(model_delivery, "_extract", fail)
    else:
        monkeypatch.setattr(engine, "load_installed_model", fail)

    headers = {"X-PII-Session": SESSION_TOKEN}
    result = page.post(INSTALL, headers=headers)
    assert result.json()["message"].startswith(message + ", so retry")
    progress = page.get(PROGRESS, headers=headers)
    assert progress.json() == result.json()["install_progress"]
    assert progress.json()["phase"] == phase
    assert progress.json()["failed"] and not progress.json()["running"]
    for secret in secrets:
        assert all(secret not in output for output in (progress.text, result.text, caplog.text))
