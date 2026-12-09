import hashlib
import io
import json
import os
import socket
import sqlite3
import ssl
import subprocess
import tarfile
import threading
from concurrent.futures import wait
from contextlib import closing
from dataclasses import replace
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import build_opener

import pytest
from fastapi.testclient import TestClient
from google.api_core.exceptions import Forbidden, NotFound
from mlflow.tracking import MlflowClient

from pii_pseudonymizer import (
    backend,
    client,
    delivery_service,
    engine,
    model_delivery,
    operating_points,
    registry,
)
from pii_pseudonymizer.app import create_app
from pii_pseudonymizer.demo_students import CONTROL, DELIVERED
from pii_pseudonymizer.feedback import FEEDBACK_FILE
from pii_pseudonymizer.local_model import LocalModel
from pii_pseudonymizer.model_delivery import CHANNEL_MODELS, InstallError, ModelStore
from pii_pseudonymizer.model_identity import verify_archive
from pii_pseudonymizer.spans import Span
from pii_pseudonymizer.student_archive import write_archive
from pii_pseudonymizer.teacher_labels import POLICY31

AUTH = {"Authorization": "Bearer delivery-test"}
TRAINING_ID = "a" * 32
BUCKET = delivery_service.ARTIFACT_BUCKET
TRAINING_URI = f"gs://{BUCKET}/runs/training/{TRAINING_ID}/artifacts"


def checkpoint(version, *, entry=None, extracted_bytes=0):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz") as archive:
        config = json.dumps({"version": version}).encode()
        for name, content in (("config.json", config), ("nested/weights", b"x" * extracted_bytes)):
            member = tarfile.TarInfo(name)
            member.size = len(content)
            archive.addfile(member, io.BytesIO(content))
        if entry is not None:
            archive.addfile(entry)
    return data.getvalue()


@pytest.fixture
def delivery(monkeypatch):
    """Run the real route and installer. Replace MLflow, GCS and both HTTP calls."""
    monkeypatch.setenv("PII_BACKEND_TOKEN", "delivery-test")
    monkeypatch.delenv("PII_MODEL_CHANNEL", raising=False)
    monkeypatch.delenv("PII_DELIVERY_BUCKET", raising=False)
    # Every request asks MLflow unless a test turns the offer memory on.
    monkeypatch.setenv("PII_OFFER_FRESH_SECONDS", "0")
    monkeypatch.delenv("PII_OFFER_STALE_SECONDS", raising=False)
    monkeypatch.delenv("PII_OFFER_BUDGET_SECONDS", raising=False)
    delivery_service.forget_offers()
    # Generated fixture archives stand in for the locked students: no release pin by default.
    monkeypatch.setattr(delivery_service, "_bootstrap", lambda channel: None)
    mlflow = Mock(spec=MlflowClient)
    bucket = Mock()
    credentials = Mock(token="cloud-run-access-token", service_account_email="backend@example.com")
    monkeypatch.setattr(registry, "_client", lambda: mlflow)
    monkeypatch.setattr(
        delivery_service.google.auth, "default", lambda **_: (credentials, "project")
    )
    monkeypatch.setattr(delivery_service.storage, "Client", Mock())
    delivery_service.storage.Client.return_value.bucket.return_value = bucket
    versions, runs, objects, downloads, aliases = {}, {}, {}, {}, {}
    api = TestClient(backend.app)

    def list_versions(filter_string, *, order_by, page_token):
        assert order_by == ["version_number DESC"]
        name = filter_string.split("'")[1]
        sorted_versions = sorted(versions.get(name, []), key=lambda item: -int(item.version))
        offset = int(page_token or 0)

        class Page(list):
            token = str(offset + 1) if len(sorted_versions) > offset + 1 else None

        return Page(sorted_versions[offset : offset + 1])

    mlflow.search_model_versions.side_effect = list_versions
    mlflow.get_registered_model.side_effect = lambda name: SimpleNamespace(
        name=name, aliases=dict(aliases.get(name, {}))
    )
    mlflow.get_model_version.side_effect = lambda name, version: next(
        model for model in versions[name] if model.version == str(version)
    )
    mlflow.get_experiment_by_name.side_effect = lambda name: SimpleNamespace(
        lifecycle_stage="active", experiment_id=name
    )
    mlflow.get_run.side_effect = runs.__getitem__
    mlflow.get_model_version_download_uri.side_effect = lambda name, version: next(
        model.source for model in versions[name] if model.version == version
    )
    bucket.get_blob.side_effect = lambda name, *, generation, **_: objects.get((name, generation))

    def run(experiment, artifact_uri, tags, params):
        return SimpleNamespace(
            info=SimpleNamespace(
                experiment_id=experiment,
                artifact_uri=artifact_uri,
                lifecycle_stage="active",
                status="FINISHED",
            ),
            data=SimpleNamespace(tags=tags, params=params),
        )

    def publish(channel, version, archive=None, *, student=None):
        generated = archive is None
        if generated:
            entry = tarfile.TarInfo("demo-fixture") if channel == "demo" else None
            archive = checkpoint(version, entry=entry)
        policy = registry._approved_policy(Path("params.yaml"), registry._PROFILES[channel])
        name = CHANNEL_MODELS[channel]
        generation = len(objects) + 1
        digest = hashlib.sha256(archive).hexdigest()
        if channel == "demo" and generated:
            # Generic UI fixtures use a stand-in for a locked student archive.
            student = replace(DELIVERED, archive_sha256=digest)
            monkeypatch.setitem(registry.BY_ARCHIVE, digest, student)
        settings = operating_points.MAPPING.get(digest)
        point = operating_points.resolve(
            digest, ["person"], files_sha256=settings.files_sha256 if settings else "f" * 64
        )
        gate_id = f"{generation:032x}"
        train_id = student.training_run_id if student else f"{generation + 100:032x}"
        runs[train_id] = run(
            policy.experiments["training"],
            TRAINING_URI,
            {
                "mlflow.source.git.commit": "a" * 40,
                "params_sha256": "b" * 64,
                "source.name": "org/dataset",
                "source.revision": "c" * 40,
                "source.split": "train",
            },
            {"model_sha256": student.source_checkpoint_sha256 if student else digest},
        )
        runs[gate_id] = run(
            policy.experiments["gate"],
            f"gs://{BUCKET}/runs/gate/{gate_id}/artifacts",
            {
                "mlflow.source.git.commit": "d" * 40,
                "params_sha256": policy.params_sha256,
                "training_run_id": train_id,
                "data.0.dvc_path": "t2-dev.jsonl",
                "data.0.dvc_hash_algorithm": "md5",
                "data.0.dvc_hash": "e" * 32,
                "operating_point": json.dumps(point.provenance()),
                **(student.export_tags() if student else {}),
            },
            {
                "gate_status": "PASS",
                "gate_profile": policy.profile,
                "model_sha256": digest,
                "benchmark_job": "benchmark",
                "quality_gate.t2_dev_sha256": policy.dataset_sha256,
                **policy.thresholds,
            },
        )
        _, _, tags = registry._evidence(mlflow, policy, gate_id, digest)
        bucket_name, object_name = registry._archive_location(
            TRAINING_URI, runs[gate_id].info.artifact_uri, digest
        )
        uri = f"gs://{bucket_name}/{object_name}"
        source = uri.removesuffix("/model.tar.gz")
        tags.update(archive_uri=uri, archive_generation=str(generation))
        versions.setdefault(name, []).append(
            SimpleNamespace(
                tags=tags,
                name=name,
                version=str(version),
                status="READY",
                current_stage="None",
                run_id=train_id,
                source=source,
            )
        )
        url = f"https://storage.googleapis.com/{generation}?signature=fake"
        blob = Mock(generation=generation, size=len(archive))
        blob.generate_signed_url.return_value = url
        objects[urlsplit(uri).path[1:], generation] = blob
        downloads[url] = archive
        return SimpleNamespace(gate=runs[gate_id], blob=blob, url=url, tags=tags, archive=archive)

    def open_(request, *, timeout):
        url = urlsplit(request.full_url)
        if url.path.startswith("/models/"):
            response = api.get(url.path, headers=dict(request.header_items()))
            if response.status_code != 200:
                raise HTTPError(request.full_url, response.status_code, "Unavailable", {}, None)
            return io.BytesIO(response.content)
        assert url.netloc == "storage.googleapis.com"
        assert request.get_header("Authorization") is None
        assert request.get_header("Accept-encoding") == "gzip"
        data = downloads[request.full_url]
        if isinstance(data, Exception):
            raise data
        return io.BytesIO(data)

    monkeypatch.setattr(client._delivery_opener, "open", Mock(side_effect=open_))
    return SimpleNamespace(
        publish=publish,
        downloads=downloads,
        api=api,
        mlflow=mlflow,
        bucket=bucket,
        credentials=credentials,
        aliases=aliases,
    )


def read_config(path):
    return json.loads((path / "config.json").read_text())


def test_latest_pass_is_signed_and_installed_with_its_audit_record(delivery, tmp_path):
    delivery.publish("release", 2)
    weight_bytes = 2 * model_delivery._CHUNK + 3
    selected = delivery.publish("release", 10, checkpoint(10, extracted_bytes=weight_bytes))
    invalid = delivery.publish("release", 11)
    invalid.gate.data.params["gate_status"] = "FAIL"
    store = ModelStore("release", tmp_path)
    assert store.update(read_config)
    [record] = ModelStore("release", tmp_path).installed()
    assert vars(record) == {
        "version": 10,
        "gate_run_id": selected.tags["gate_run_id"],
        "sha256": selected.tags["model_sha256"],
        "size_bytes": len(selected.archive),
        "installed_at": record.installed_at,
    }
    assert datetime.fromisoformat(record.installed_at).utcoffset().total_seconds() == 0
    assert read_config(store.path(record)) == {"version": 10}
    assert (store.path(record) / "nested" / "weights").stat().st_size == weight_bytes
    assert {path.name for path in store.directory.iterdir()} == {"installed.sqlite3", "versions"}
    invalid.blob.generate_signed_url.assert_not_called()
    selected.blob.generate_signed_url.assert_called_once_with(
        version="v4",
        method="GET",
        expiration=delivery_service.URL_LIFETIME,
        generation=selected.blob.generation,
        api_access_endpoint="https://storage.googleapis.com",
        service_account_email=delivery.credentials.service_account_email,
        access_token=delivery.credentials.token,
    )
    delivery.credentials.refresh.assert_called_once()
    delivery.bucket.get_blob.assert_called_once_with(
        urlsplit(selected.tags["archive_uri"]).path[1:],
        generation=selected.blob.generation,
        timeout=10,
        retry=None,
    )
    assert not store.update(read_config)
    assert store.installed() == [record]
    delivery.publish("release", 12)
    assert store.update(read_config)
    active, earlier = store.installed()
    assert read_config(store.path(active)) == {"version": 12}
    assert earlier == record
    assert read_config(store.path(earlier)) == {"version": 10}


@pytest.mark.parametrize("failure", ["network", "hash", "short", "length", "unloadable", "no pass"])
def test_failed_update_keeps_the_previous_version(delivery, tmp_path, failure):
    prior = delivery.publish("release", 1)
    store = ModelStore("release", tmp_path)
    assert store.update(read_config)
    [previous] = store.installed()
    offer = delivery.publish("release", 2)
    validate = read_config
    if failure == "network":
        delivery.downloads[offer.url] = OSError("connection lost")
    elif failure == "hash":
        delivery.downloads[offer.url] = bytes(len(offer.archive))
    elif failure == "short":
        delivery.downloads[offer.url] = offer.archive[:-1]
    elif failure == "length":
        delivery.downloads[offer.url] = offer.archive + b"unexpected"
    elif failure == "no pass":
        prior.gate.info.lifecycle_stage = "deleted"
        offer.gate.data.params.pop("gate_status")
    else:
        validate = Mock(side_effect=RuntimeError("bad model weights"))
    with pytest.raises(InstallError):
        store.update(validate)
    assert store.installed() == [previous]
    assert read_config(store.path(previous)) == {"version": 1}
    assert list((store.directory / "versions").iterdir()) == [store.path(previous)]


@pytest.mark.parametrize(
    "problem",
    ["FAIL", "wrong hash", "demo gate", "wrong generation", "missing", "wrong operating point"],
)
def test_route_refuses_an_unapproved_publication(delivery, problem):
    if problem != "missing":
        offer = delivery.publish("release", 1)
        if problem == "FAIL":
            offer.gate.data.params["gate_status"] = "FAIL"
        elif problem == "wrong hash":
            offer.gate.data.params["model_sha256"] = "f" * 64
        elif problem == "demo gate":
            offer.gate.data.params["gate_profile"] = "demonstration"
        elif problem == "wrong operating point":
            point = json.loads(offer.gate.data.tags["operating_point"])
            offer.gate.data.tags["operating_point"] = json.dumps({**point, "threshold": 0.99})
        else:
            offer.blob.generation += 1
    reply = delivery.api.get("/models/release/latest", headers=AUTH)
    assert reply.status_code == 404
    assert "download_url" not in reply.json()
    if problem != "missing":
        offer.blob.generate_signed_url.assert_not_called()


def test_route_requires_the_token_and_uses_only_the_configured_channel(delivery, monkeypatch):
    delivery.publish("demo", 20)
    delivery.publish("release", 1)
    assert delivery.api.get("/models/release/latest").status_code == 401
    assert delivery.api.get("/models/demo/latest", headers=AUTH).status_code == 404
    delivery.mlflow.search_model_versions.assert_not_called()
    reply = delivery.api.get("/models/release/latest", headers=AUTH)
    assert reply.headers["Cache-Control"] == "no-store"
    assert (reply.json()["model"], reply.json()["version"]) == ("pii-student", 1)
    monkeypatch.setenv("PII_MODEL_CHANNEL", "demo")
    assert delivery.api.get("/models/release/latest", headers=AUTH).status_code == 404
    reply = delivery.api.get("/models/demo/latest", headers=AUTH)
    assert (reply.json()["model"], reply.json()["version"]) == ("pii-student-demo", 20)


def test_route_offers_the_champion_alias_even_when_it_is_an_earlier_version(delivery):
    delivery.publish("release", 1)
    delivery.publish("release", 2)
    path = "/models/release/latest"
    assert delivery.api.get(path, headers=AUTH).json()["version"] == 2
    # A rollback moves the alias back: the offer follows it, not the newest version.
    delivery.aliases["pii-student"] = {"champion": "1"}
    reply = delivery.api.get(path, headers=AUTH)
    assert reply.status_code == 200
    assert reply.json()["version"] == 1
    delivery.mlflow.search_model_versions.assert_called()
    searches = delivery.mlflow.search_model_versions.call_count
    delivery.api.get(path, headers=AUTH)
    assert delivery.mlflow.search_model_versions.call_count == searches


@pytest.mark.parametrize("problem", ["FAIL", "wrong generation"])
def test_a_champion_that_fails_its_checks_is_not_replaced_by_another_version(delivery, problem):
    champion_offer = delivery.publish("release", 1)
    newer = delivery.publish("release", 2)
    delivery.aliases["pii-student"] = {"champion": "1"}
    if problem == "FAIL":
        champion_offer.gate.data.params["gate_status"] = "FAIL"
    else:
        champion_offer.blob.generation += 1
    reply = delivery.api.get("/models/release/latest", headers=AUTH)
    assert reply.status_code == 404
    newer.blob.generate_signed_url.assert_not_called()


def test_route_authenticates_before_rejecting_unknown_channels(delivery, monkeypatch):
    monkeypatch.setenv("PII_MODEL_CHANNEL", "unknown")
    path = "/models/unknown/latest"
    assert delivery.api.get(path).status_code == 401
    reply = delivery.api.get(path, headers=AUTH)
    assert reply.status_code == 404
    assert reply.json() == {"detail": "Model channel unavailable."}
    delivery.mlflow.search_model_versions.assert_not_called()


@pytest.mark.parametrize("unreadable", [Forbidden, NotFound, None])
def test_route_keeps_offering_the_earlier_version_until_the_new_archive_is_readable(
    delivery, unreadable
):
    earlier = delivery.publish("release", 1)
    path = "/models/release/latest"

    def offered_version():
        reply = delivery.api.get(path, headers=AUTH)
        return reply.status_code, reply.json().get("version")

    assert offered_version() == (200, 1)
    newest = delivery.publish("release", 2)
    get_blob = delivery.bucket.get_blob.side_effect
    pending = {urlsplit(newest.tags["archive_uri"]).path.lstrip("/")}

    def read(name, **kwargs):
        if name in pending:
            if unreadable is not None:
                raise unreadable("internal object access details")
            return None
        return get_blob(name, **kwargs)

    delivery.bucket.get_blob.side_effect = read
    assert offered_version() == (200, 1)
    newest.blob.generate_signed_url.assert_not_called()
    pending.clear()
    assert offered_version() == (200, 2)

    pending.update(
        urlsplit(model.tags["archive_uri"]).path.lstrip("/") for model in (earlier, newest)
    )
    reply = delivery.api.get(path, headers=AUTH)
    assert reply.status_code == 503
    assert reply.json() == {"detail": "Model delivery is unavailable."}


@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(delivery_service, "_clock", lambda: now[0])
    return now


def offered(delivery, path="/models/release/latest"):
    reply = delivery.api.get(path, headers=AUTH)
    return reply.status_code, reply.json().get("version", reply.json().get("detail"))


def test_fresh_offer_is_served_from_memory_and_a_new_version_appears_after_it(
    delivery, clock, monkeypatch
):
    monkeypatch.setenv("PII_OFFER_FRESH_SECONDS", "60")
    first = delivery.publish("release", 1)
    assert offered(delivery) == (200, 1)
    delivery.publish("release", 2)
    clock[0] += 59
    searches = delivery.mlflow.search_model_versions.call_count
    assert offered(delivery) == (200, 1)
    assert delivery.mlflow.search_model_versions.call_count == searches
    # The remembered offer still reads the archive and signs a new URL.
    assert first.blob.generate_signed_url.call_count == 2
    clock[0] += 2
    assert offered(delivery) == (200, 2)


def test_a_rollback_reaches_the_next_request_with_the_production_cache(
    delivery, clock, monkeypatch
):
    monkeypatch.delenv("PII_OFFER_FRESH_SECONDS")
    assert delivery_service.FRESH_SECONDS == 60
    delivery.publish("release", 1)
    delivery.publish("release", 2)
    delivery.aliases["pii-student"] = {"champion": "2"}
    assert offered(delivery) == (200, 2)
    clock[0] += 1
    assert offered(delivery) == (200, 2)
    # The rollback workflow moves the alias back. The next request, inside the fresh window,
    # sees it and offers the earlier version.
    delivery.aliases["pii-student"] = {"champion": "1"}
    clock[0] += 1
    assert offered(delivery) == (200, 1)
    # A promotion is picked up the same way.
    delivery.aliases["pii-student"] = {"champion": "2"}
    assert offered(delivery) == (200, 2)


def test_a_changed_alias_drops_the_memory_before_reading_the_version(delivery, clock, monkeypatch):
    monkeypatch.delenv("PII_OFFER_FRESH_SECONDS")
    delivery.publish("release", 1)
    second = delivery.publish("release", 2)
    delivery.aliases["pii-student"] = {"champion": "2"}
    assert offered(delivery) == (200, 2)
    # 61 s later the memory is stale; MLflow answers the alias (now v1) but not the version.
    clock[0] += 61
    delivery.aliases["pii-student"] = {"champion": "1"}
    details = delivery.mlflow.get_model_version.side_effect
    delivery.mlflow.get_model_version.side_effect = ConnectionError("down")
    signed = second.blob.generate_signed_url.call_count
    status, _ = offered(delivery)
    assert status == 503
    assert second.blob.generate_signed_url.call_count == signed
    delivery.mlflow.get_model_version.side_effect = details
    assert offered(delivery) == (200, 1)


def test_the_first_alias_replaces_a_bootstrap_offer_at_once(delivery, clock, monkeypatch):
    monkeypatch.delenv("PII_OFFER_FRESH_SECONDS")
    delivery.publish("release", 1)
    delivery.publish("release", 2)
    assert offered(delivery) == (200, 2)
    delivery.aliases["pii-student"] = {"champion": "1"}
    assert offered(delivery) == (200, 1)


def test_an_unreachable_mlflow_keeps_the_remembered_offer_until_it_answers(
    delivery, clock, monkeypatch
):
    monkeypatch.delenv("PII_OFFER_FRESH_SECONDS")
    monkeypatch.setenv("PII_OFFER_BUDGET_SECONDS", "0.05")
    delivery.publish("release", 1)
    delivery.publish("release", 2)
    delivery.aliases["pii-student"] = {"champion": "2"}
    assert offered(delivery) == (200, 2)
    lookup = delivery.mlflow.get_registered_model.side_effect
    delivery.mlflow.get_registered_model.side_effect = ConnectionError("down")
    delivery.aliases["pii-student"] = {"champion": "1"}
    # The documented outage policy: the remembered offer, until MLflow answers again.
    assert offered(delivery) == (200, 2)
    delivery.mlflow.get_registered_model.side_effect = lookup
    assert offered(delivery) == (200, 1)


def test_without_an_alias_the_demo_offer_is_the_pinned_archive(delivery, monkeypatch):
    monkeypatch.setenv("PII_MODEL_CHANNEL", "demo")
    pinned = delivery.publish("demo", 4)
    delivery.publish("demo", 5)
    digest = pinned.tags["model_sha256"]
    monkeypatch.setattr(delivery_service, "_bootstrap", lambda channel: digest)
    # v5, another archive, is newer but is not the gate's bootstrap champion: v4 is offered.
    assert offered(delivery, "/models/demo/latest") == (200, 4)
    delivery.aliases["pii-student-demo"] = {"champion": "5"}
    assert offered(delivery, "/models/demo/latest") == (200, 5)


def test_the_backend_bootstrap_is_the_gate_bootstrap():
    from pii_pseudonymizer import champion

    assert delivery_service._bootstrap("demo") == champion.bootstrap_sha256("desktop")
    assert delivery_service._bootstrap("release") is None


@pytest.mark.parametrize("problem", ["slow", "failing"])
def test_slow_or_failing_mlflow_serves_the_remembered_offer(
    delivery, clock, monkeypatch, caplog, problem
):
    monkeypatch.setenv("PII_OFFER_BUDGET_SECONDS", "0.05")
    first = delivery.publish("release", 1)
    assert offered(delivery) == (200, 1)
    delivery.publish("release", 2)
    clock[0] += 3600
    search = delivery.mlflow.search_model_versions.side_effect
    released = threading.Event()

    def busy(*args, **kwargs):
        if problem == "failing":
            raise ConnectionError("https://user:secret@tracking.example.invalid")
        released.wait(10)
        return search(*args, **kwargs)

    delivery.mlflow.search_model_versions.side_effect = busy
    with caplog.at_level("WARNING", logger=delivery_service.__name__):
        assert offered(delivery) == (200, 1)
    assert first.blob.generate_signed_url.call_count == 2
    assert "remembered offer of pii-student version 1 confirmed 3600 s ago" in caplog.text
    assert "secret" not in caplog.text
    if problem == "slow":
        # A second request joins the running lookup instead of starting another one.
        assert offered(delivery) == (200, 1)
        assert delivery.mlflow.search_model_versions.call_count == 2
        running = delivery_service._lookups["release"]
        released.set()
        assert running.result(5)[0].publication.version == 2  # the late answer refreshes the memory
    delivery.mlflow.search_model_versions.side_effect = search
    assert offered(delivery) == (200, 2)


@pytest.mark.parametrize("remembered", ["nothing", "too old"])
def test_failing_mlflow_without_a_usable_memory_is_unavailable(
    delivery, clock, monkeypatch, remembered
):
    monkeypatch.setenv("PII_OFFER_STALE_SECONDS", "86400")
    delivery.publish("release", 1)
    if remembered == "too old":
        assert offered(delivery) == (200, 1)
        clock[0] += 86401
    delivery.mlflow.search_model_versions.side_effect = TimeoutError("read timed out")
    assert offered(delivery) == (503, "Model delivery is unavailable.")


def test_memory_is_dropped_when_mlflow_has_no_approved_version(delivery, clock):
    offer = delivery.publish("release", 1)
    assert offered(delivery) == (200, 1)
    offer.gate.data.params["gate_status"] = "FAIL"
    assert offered(delivery) == (404, "No approved model is available.")
    offer.gate.data.params["gate_status"] = "PASS"
    search = delivery.mlflow.search_model_versions.side_effect
    delivery.mlflow.search_model_versions.side_effect = ConnectionError("down")
    assert offered(delivery) == (503, "Model delivery is unavailable.")
    delivery.mlflow.search_model_versions.side_effect = search


def test_a_lookup_that_fails_at_once_does_not_block_delivery(delivery, monkeypatch):
    # A fresh lock and lookup table, so a deadlock stays inside this test.
    monkeypatch.setattr(delivery_service, "_lock", threading.Lock())
    monkeypatch.setattr(delivery_service, "_lookups", {})
    delivery.mlflow.search_model_versions.side_effect = ConnectionError("down")
    submit = delivery_service._executor.submit

    def submit_and_let_the_worker_run_first(*args):
        future = submit(*args)
        wait([future], timeout=0.5)
        return future

    monkeypatch.setattr(delivery_service._executor, "submit", submit_and_let_the_worker_run_first)
    errors = []

    def request():
        try:
            delivery_service.latest_model("release")
        except Exception as error:
            errors.append(type(error))

    thread = threading.Thread(target=request, daemon=True)
    thread.start()
    thread.join(5)
    assert not thread.is_alive()
    assert errors == [ConnectionError]
    assert delivery_service._lookups == {}


def unreadable(delivery, offer):
    read = delivery.bucket.get_blob.side_effect

    def get_blob(name, *, generation, **kwargs):
        if generation == offer.blob.generation:
            return None
        return read(name, generation=generation, **kwargs)

    delivery.bucket.get_blob.side_effect = get_blob


@pytest.mark.parametrize("then", ["new archive unreadable", "mlflow fails"])
def test_a_lookup_that_rejects_the_remembered_version_never_serves_it(delivery, clock, then):
    older = delivery.publish("release", 1)
    remembered = delivery.publish("release", 2)
    assert offered(delivery) == (200, 2)
    remembered.gate.data.params["gate_status"] = "FAIL"
    if then == "new archive unreadable":
        older.gate.data.params["gate_status"] = "FAIL"
        unreadable(delivery, delivery.publish("release", 3))
    else:
        search = delivery.mlflow.search_model_versions.side_effect

        def fails_on_the_next_page(*args, page_token, **kwargs):
            if page_token:
                raise ConnectionError("down")
            return search(*args, page_token=page_token, **kwargs)

        delivery.mlflow.search_model_versions.side_effect = fails_on_the_next_page
    clock[0] += 61
    assert offered(delivery) == (503, "Model delivery is unavailable.")
    assert remembered.blob.generate_signed_url.call_count == 1
    assert "release" not in delivery_service._confirmed


@pytest.mark.parametrize("meanwhile", ["memory cleared", "memory expired"])
def test_fallback_rereads_the_memory_after_the_wait(delivery, clock, monkeypatch, meanwhile):
    monkeypatch.setenv("PII_OFFER_BUDGET_SECONDS", "0.05")
    monkeypatch.setenv("PII_OFFER_STALE_SECONDS", "86400")
    remembered = delivery.publish("release", 1)
    assert offered(delivery) == (200, 1)
    clock[0] += 86399
    search = delivery.mlflow.search_model_versions.side_effect
    released = threading.Event()

    def busy(*args, **kwargs):
        if meanwhile == "memory cleared":
            delivery_service.forget_offers()
        else:
            clock[0] += 2
        released.wait(10)
        return search(*args, **kwargs)

    delivery.mlflow.search_model_versions.side_effect = busy
    assert offered(delivery) == (503, "Model delivery is unavailable.")
    assert remembered.blob.generate_signed_url.call_count == 1
    running = delivery_service._lookups["release"]
    released.set()
    running.result(5)


@pytest.mark.parametrize("path", ["fresh memory", "new lookup"])
def test_an_offer_revoked_while_it_is_signed_is_not_returned(delivery, clock, monkeypatch, path):
    first = delivery.publish("release", 1)
    if path == "fresh memory":
        monkeypatch.setenv("PII_OFFER_FRESH_SECONDS", "60")
        assert offered(delivery) == (200, 1)
        clock[0] += 59
    signing, resume = threading.Event(), threading.Event()

    def slow_sign(**kwargs):
        signing.set()
        resume.wait(10)
        return first.url

    first.blob.generate_signed_url.side_effect = slow_sign
    replies = []
    request = threading.Thread(target=lambda: replies.append(offered(delivery)), daemon=True)
    request.start()
    assert signing.wait(5)
    # A second request sees the failed gate and clears the memory while the first one signs.
    clock[0] += 2
    first.gate.data.params["gate_status"] = "FAIL"
    first.blob.generate_signed_url.side_effect = None
    assert offered(delivery) == (404, "No approved model is available.")
    resume.set()
    request.join(5)
    assert replies == [(404, "No approved model is available.")]


def test_the_stale_limit_is_checked_again_after_fallback_signing(delivery, clock, monkeypatch):
    monkeypatch.setenv("PII_OFFER_STALE_SECONDS", "86400")
    first = delivery.publish("release", 1)
    assert offered(delivery) == (200, 1)
    clock[0] += 86399
    delivery.mlflow.search_model_versions.side_effect = ConnectionError("down")

    def sign_slowly(**kwargs):
        clock[0] += 2
        return first.url

    first.blob.generate_signed_url.side_effect = sign_slowly
    assert offered(delivery) == (503, "Model delivery is unavailable.")


def test_a_version_missing_from_mlflow_is_forgotten_before_older_ones_are_read(delivery, clock):
    delivery.publish("release", 1)
    deleted = delivery.publish("release", 2)
    assert offered(delivery) == (200, 2)
    search = delivery.mlflow.search_model_versions.side_effect

    def without_version_2(*args, **kwargs):
        page = search(*args, **kwargs)
        return type(page)(version for version in page if version.version != "2")

    delivery.mlflow.search_model_versions.side_effect = without_version_2
    delivery.mlflow.get_run.side_effect = ConnectionError("down")
    clock[0] += 61
    assert offered(delivery) == (503, "Model delivery is unavailable.")
    assert deleted.blob.generate_signed_url.call_count == 1
    assert "release" not in delivery_service._confirmed


def test_app_rejects_an_unencrypted_remote_backend(delivery, monkeypatch, tmp_path):
    monkeypatch.setattr(client, "BACKEND_URL", "http://backend.example.invalid")
    store = ModelStore("release", tmp_path)
    with pytest.raises(InstallError, match="backend could not offer a model"):
        store.update(read_config)
    client._delivery_opener.open.assert_not_called()
    assert not store.installed()


def test_demo_and_release_have_separate_folders_and_histories(delivery, tmp_path, monkeypatch):
    delivery.publish("release", 1)
    release = ModelStore("release", tmp_path)
    assert release.update(read_config)
    monkeypatch.setenv("PII_MODEL_CHANNEL", "demo")
    delivery.publish("demo", 1)
    demo = ModelStore("demo", tmp_path)
    assert demo.update(read_config)
    assert demo.path(demo.installed()[0]).parent.parent == tmp_path / "pii-student-demo"
    assert release.path(release.installed()[0]).parent.parent == tmp_path / "release"
    response = delivery.api.get("/models/demo/latest", headers=AUTH).json()
    for spoofed in (response, {**response, "channel": "release"}):
        monkeypatch.setattr(client, "model_offer", lambda _, offer=spoofed: offer)
        with pytest.raises(InstallError, match="different channel"):
            release.update(read_config)
    assert len(release.installed()) == len(demo.installed()) == 1


@pytest.mark.parametrize(
    ("name", "kind"),
    [
        ("../escaped", tarfile.REGTYPE),
        ("./../escaped", tarfile.REGTYPE),
        ("/absolute", tarfile.REGTYPE),
        (".//absolute", tarfile.REGTYPE),
        ("./config.json", tarfile.REGTYPE),
        (r"..\escaped", tarfile.REGTYPE),
        ("C:/absolute", tarfile.REGTYPE),
        ("link", tarfile.SYMTYPE),
        ("hard-link", tarfile.LNKTYPE),
        ("fifo", tarfile.FIFOTYPE),
    ],
)
def test_unsafe_archive_is_refused_even_with_a_passing_gate(delivery, tmp_path, name, kind):
    member = tarfile.TarInfo(name)
    member.type, member.linkname = kind, "../../escaped"
    delivery.publish("release", 1, checkpoint(1, entry=member))
    store = ModelStore("release", tmp_path)
    validate = Mock()
    with pytest.raises(InstallError):
        store.update(validate)
    validate.assert_not_called()
    assert not store.installed()
    assert not list(tmp_path.rglob("escaped"))


def test_installs_the_archive_from_the_documented_tar_command(delivery, tmp_path):
    source = tmp_path / "checkpoint"
    source.mkdir()
    (source / "config.json").write_text('{"version": 1}')
    (source / "nested").mkdir()
    (source / "nested" / "weights").write_bytes(b"weights")
    archive = tmp_path / "model.tar.gz"
    subprocess.run(
        ["tar", "-czf", str(archive), "-C", str(source), "."],
        env={**os.environ, "COPYFILE_DISABLE": "1"},
        check=True,
    )
    delivery.publish("release", 1, archive.read_bytes())
    store = ModelStore("release", tmp_path)
    assert store.update(read_config)
    [record] = store.installed()
    assert read_config(store.path(record)) == {"version": 1}
    assert (store.path(record) / "nested" / "weights").read_bytes() == b"weights"


def test_archive_parser_index_error_preserves_the_installed_model(delivery, tmp_path, monkeypatch):
    delivery.publish("release", 1)
    store = ModelStore("release", tmp_path)
    assert store.update(read_config)
    [previous] = store.installed()
    delivery.publish("release", 2)
    monkeypatch.setattr(tarfile, "open", Mock(side_effect=IndexError("parser detail")))
    with pytest.raises(InstallError, match="The model archive could not be extracted"):
        store.update(read_config)
    assert store.installed() == [previous]
    assert read_config(store.path(previous)) == {"version": 1}
    assert not list(store.directory.glob(".install-*"))


def test_expanded_size_cap_is_checked_before_loading(delivery, tmp_path, monkeypatch):
    delivery.publish("release", 1, checkpoint(1, extracted_bytes=1000))
    monkeypatch.setattr(model_delivery, "_MAX_EXTRACTED_BYTES", 100)
    store = ModelStore("release", tmp_path)
    with pytest.raises(InstallError, match="expanded model archive is too large"):
        store.update(read_config)
    assert not store.installed()


def test_concurrent_older_install_cannot_replace_the_newer_version(delivery, tmp_path):
    delivery.publish("release", 1)
    store = ModelStore("release", tmp_path)

    def concurrent_install(staged):
        delivery.publish("release", 2)
        assert store.update(read_config)
        assert read_config(staged) == {"version": 1}

    with pytest.raises(InstallError):
        store.update(concurrent_install)
    assert [record.version for record in store.installed()] == [2]


def test_next_install_removes_abandoned_staging_and_uncommitted_version(delivery, tmp_path):
    store = ModelStore("release", tmp_path)
    delivery.publish("release", 1)
    assert store.update(read_config)
    [previous] = store.installed()

    interrupted = delivery.publish("release", 2)
    orphan = store.path(previous).parent / f"2-{interrupted.tags['model_sha256']}"
    orphan.mkdir()
    (orphan / "config.json").write_text('{"version": 2}')
    staging = store.directory / ".install-interrupted"
    staging.mkdir()
    (staging / "archive.tar.gz").write_bytes(interrupted.archive)
    with closing(sqlite3.connect(staging / model_delivery._STAGING_LEASE)) as lease:
        lease.execute("BEGIN IMMEDIATE")

    delivery.publish("release", 3)
    assert store.update(read_config)
    assert not list(store.directory.glob(".install-*"))
    assert not orphan.exists()
    assert read_config(store.path(previous)) == {"version": 1}
    assert [record.version for record in store.installed()] == [3, 1]


def app_client(channel):
    """The app as the page sees it, with its token, for a channel or manual mode (None)."""
    app = create_app(model=LocalModel(channel), load_model=False)
    page = TestClient(app, base_url="http://127.0.0.1:8501")
    page.headers["X-PII-Session"] = app.state.token
    return page


def send(page, prompt):
    reply = page.post("/api/messages", files=[("prompt", (None, prompt))])
    if reply.status_code != 200:
        return reply.status_code, {}
    events = {}
    for line in reply.text.splitlines():
        event = json.loads(line)
        events[event["event"]] = event
    return 200, events


def warnings_of(status):
    return [status["message"]] if status["tone"] == "warning" else []


def test_demo_route_skips_a_registered_teacher_before_reading_or_signing(
    delivery, tmp_path, monkeypatch
):
    monkeypatch.setenv("PII_MODEL_CHANNEL", "demo")
    archive = tmp_path / "checkpoint.tar.gz"
    archive.write_bytes(checkpoint(1))
    identity = verify_archive(archive)
    settings = next(
        point for point in operating_points.MAPPING.values() if point.name == "v2-aug-run2-e1"
    )
    monkeypatch.setattr(
        operating_points,
        "MAPPING",
        dict(operating_points.MAPPING)
        | {identity.archive_sha256: replace(settings, files_sha256=identity.files_sha256)},
    )
    teacher = delivery.publish("demo", 2, archive=archive.read_bytes())
    assert teacher.gate.data.params["gate_status"] == "PASS"
    response = delivery.api.get("/models/demo/latest", headers=AUTH)
    assert response.status_code == 404
    assert "download_url" not in response.json()
    delivery.bucket.get_blob.assert_not_called()
    teacher.blob.generate_signed_url.assert_not_called()

    student = delivery.publish("demo", 1)
    response = delivery.api.get("/models/demo/latest", headers=AUTH)
    assert response.status_code == 200
    assert response.json()["sha256"] == student.tags["model_sha256"]
    teacher.blob.generate_signed_url.assert_not_called()
    student.blob.generate_signed_url.assert_called_once()


@pytest.mark.parametrize("student", [DELIVERED, CONTROL])
def test_demo_install_runs_the_locked_int8_operating_point(
    delivery, tmp_path, monkeypatch, student
):
    from pii_pseudonymizer import quantize_gliner2

    root = tmp_path / "store"
    root.mkdir()
    old_store = root / "demo"
    old_store.mkdir()
    (old_store / "installed.sqlite3").write_bytes(b"previous demo registry history")
    monkeypatch.setenv("PII_MODEL_CHANNEL", "demo")
    monkeypatch.setenv("PII_MODEL_STORE", str(root))
    folder = tmp_path / "int8"
    folder.mkdir()
    (folder / "config.json").write_text("{}")
    (folder / "model-int8.pt").write_bytes(b"fixture")
    archive = tmp_path / "int8.tar.gz"
    write_archive(folder, archive)
    identity = verify_archive(archive)
    lock = replace(
        student, archive_sha256=identity.archive_sha256, files_sha256=identity.files_sha256
    )
    digest = lock.archive_sha256
    settings = operating_points.Settings(
        lock.name, tuple(POLICY31), lock.threshold, lock.files_sha256
    )
    monkeypatch.setitem(registry.BY_ARCHIVE, digest, lock)
    monkeypatch.setitem(operating_points.DEMO_STUDENT_MAPPING, digest, settings)
    monkeypatch.setattr(
        operating_points, "MAPPING", dict(operating_points.MAPPING) | {digest: settings}
    )
    extractor = Mock()
    extractor.quantization_runtime.engine = "test"
    extractor.extract_entities_long.return_value = {"entities": {}}
    monkeypatch.setattr(quantize_gliner2, "load_int8_model", Mock(return_value=extractor))

    publication = delivery.publish("demo", 1, archive.read_bytes(), student=lock)
    assert publication.tags["archive_uri"] == f"gs://{BUCKET}/{lock.object_name}"
    offer = delivery.api.get("/models/demo/latest", headers=AUTH).json()
    assert offer["model"] == "pii-student-demo"
    page = app_client("demo")
    status = page.post("/api/model/install").json()
    assert status["can_send"] and status["sha256"] == digest
    model = page.app.state.model.detector()
    assert model.detect("Bonjour") == []
    extractor.extract_entities_long.assert_called_once_with(
        "Bonjour", list(POLICY31), threshold=student.threshold, include_spans=True
    )

    # The next offer is valid, but its download fails before the store is activated.
    update = delivery.publish("demo", 2, archive.read_bytes(), student=lock)
    delivery.downloads[update.url] = TimeoutError()
    status = page.post("/api/model/install").json()
    assert status["can_send"] and status["sha256"] == digest
    assert len(status["history"]) == 1

    installed = ModelStore("demo", root)
    (installed.path(installed.installed()[0]) / "model-int8.pt").write_bytes(b"changed")
    status = page.app.state.model.status()
    assert not status["can_send"]
    assert (old_store / "installed.sqlite3").read_bytes() == b"previous demo registry history"


def test_one_active_record_pins_detection_and_feedback_during_an_update(
    delivery, tmp_path, monkeypatch
):
    monkeypatch.setenv("PII_MODEL_CHANNEL", "demo")
    monkeypatch.setenv("PII_MODEL_STORE", str(tmp_path))
    store = ModelStore("demo")
    for version in (1, 2):
        delivery.publish("demo", version)
        assert store.update(read_config)
    latest, earlier = store.installed()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        engine,
        "load_model",
        lambda path: SimpleNamespace(
            detect=lambda _: [Span(0, read_config(path)["version"], "first_name")]
        ),
    )
    sent = Mock(return_value="Hi <PERSON_1>")
    monkeypatch.setattr(client, "ask_backend", sent)
    page = app_client("demo")
    installed = Mock(side_effect=([earlier], [latest, earlier]))
    monkeypatch.setattr(page.app.state.model.store, "installed", installed)

    code, events = send(page, "Marie")
    assert code == 200
    sent.assert_called_once_with("<PERSON_1>arie")
    installed.assert_called_once_with()
    assert events["answer"]["model"] == "pii-student-demo v1"

    status = page.get("/api/status").json()
    assert (status["version"], status["sha256"]) == ("pii-student-demo v2", latest.sha256)
    response_id = events["answer"]["response_id"]
    assert page.post("/api/feedback", json={"response_id": response_id, "rating": "up"}).json()[
        "saved"
    ]
    saved = json.loads(FEEDBACK_FILE.read_text(encoding="utf-8"))
    assert (saved["model"], saved["model_sha256"], saved["model_gate_run_id"]) == (
        "pii-student-demo v1",
        earlier.sha256,
        earlier.gate_run_id,
    )
    assert installed.call_count == 2


def test_app_uses_the_installed_model_and_shows_a_single_failure(delivery, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PII_MODEL_CHANNEL", "demo")
    monkeypatch.setenv("PII_MODEL_STORE", str(tmp_path / "store"))
    # The server loads its approved configuration relative to its own working directory.
    approved_policy = registry._approved_policy
    params = Path(engine.__file__).resolve().parents[2] / "params.yaml"
    monkeypatch.setattr(
        registry, "_approved_policy", lambda _, profile: approved_policy(params, profile)
    )
    loaded = []

    def load(path):
        loaded.append(path)
        assert read_config(path)["version"] == 1
        return SimpleNamespace(detect=lambda _: [Span(0, 5, "first_name")])

    monkeypatch.setattr(engine, "load_model", load)
    sent = Mock(return_value="Hi <PERSON_1>")
    monkeypatch.setattr(client, "ask_backend", sent)
    page = app_client("demo")
    status = page.get("/api/status").json()
    assert status["action"] == "Install latest approved detection model"
    assert not status["can_send"]
    status = page.post("/api/model/install").json()
    assert warnings_of(status) == [
        "The backend has no approved model for this channel, so retry with Install latest "
        "approved detection model to get the approved model you need before sending."
    ]
    assert not status["can_send"]
    assert send(page, "Marie")[0] == 409
    sent.assert_not_called()
    installed = delivery.publish("demo", 1)
    status = page.post("/api/model/install").json()
    assert not warnings_of(status)
    assert "pii-student-demo v1" in status["caption"]
    assert installed.tags["model_sha256"] in [row["sha256"] for row in status["history"]]
    assert status["action"] == "Install any available model update"
    assert status["can_send"]
    broken = delivery.publish("demo", 2)
    delivery.downloads[broken.url] = TimeoutError("signed URL must not appear")
    status = page.post("/api/model/install").json()
    failure = "The download for v2 could not start, so the app is still using pii-student-demo v1."
    assert warnings_of(status) == [failure]
    assert "signed URL" not in json.dumps(status)
    _, events = send(page, "Marie")
    assert warnings_of(page.get("/api/status").json()) == [failure]
    sent.assert_called_once_with("<PERSON_1>")
    assert "".join(part["text"] for part in events["answer"]["parts"]) == "Hi Marie"
    assert events["answer"]["model"] == "pii-student-demo v1"
    store = ModelStore("demo")
    assert loaded[-1] == store.path(store.installed()[0])


def test_demo_proxy_blocks_only_the_archive_and_keeps_the_installed_model(tmp_path, monkeypatch):
    backend_host = "demo.example.run.app"
    sentry_host = "ingest.example.invalid"
    storage_host = "storage.googleapis.com"
    direct_hosts = {backend_host, sentry_host, "localhost"}
    cert, key = tmp_path / "cert.pem", tmp_path / "key.pem"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            f"/CN={backend_host}",
            "-addext",
            "subjectAltName="
            + ",".join(f"DNS:{host}" for host in sorted(direct_hosts | {storage_host})),
            "-keyout",
            str(key),
            "-out",
            str(cert),
        ],
        capture_output=True,
        check=True,
    )
    archive = checkpoint(1)
    version = 1
    offered = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/models/demo/latest":
                assert self.headers["Authorization"] == "Bearer local-test-token"
                offered.append(version)
                self.reply(
                    json.dumps(
                        {
                            "channel": "demo",
                            "model": CHANNEL_MODELS["demo"],
                            "version": version,
                            "sha256": hashlib.sha256(archive).hexdigest(),
                            "size_bytes": len(archive),
                            "gate_run_id": f"{version:032x}",
                            "download_url": f"https://{storage_host}/archive?signature=fake",
                        }
                    ).encode()
                )
            else:
                self.reply(archive)

        def do_POST(self):
            assert self.path == "/answer"
            assert json.loads(self.rfile.read(int(self.headers["Content-Length"]))) == {
                "text": "<PERSON_1>"
            }
            self.reply(b'{"response":"Hi <PERSON_1>"}')

        def reply(self, body):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(cert, key)
        server.socket = tls.wrap_socket(server.socket, server_side=True)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            with socket.socket() as proxy:
                proxy.bind(("127.0.0.1", 0))
                proxy_port = proxy.getsockname()[1]
            # The released proxy port has no listener. All other connections resolve to this test.
            connections = []
            getaddrinfo = socket.getaddrinfo

            def resolve(host, port, *args, **kwargs):
                connections.append((host, port))
                if host in direct_hosts or host == storage_host:
                    port = server.server_port
                else:
                    assert (host, port) == ("127.0.0.1", proxy_port)
                return getaddrinfo("127.0.0.1", port, *args, **kwargs)

            monkeypatch.setattr(socket, "getaddrinfo", resolve)
            monkeypatch.setenv("SSL_CERT_FILE", str(cert))
            monkeypatch.setenv("PII_BACKEND_TOKEN", "local-test-token")
            monkeypatch.setenv("PII_MODEL_STORE", str(tmp_path / "store"))
            monkeypatch.setattr(
                client, "BACKEND_URL", f"https://{backend_host}:{server.server_port}"
            )
            monkeypatch.setattr(
                engine,
                "load_model",
                lambda _: SimpleNamespace(
                    detect=lambda text: [Span(0, 5, "first_name")] if text == "Marie" else []
                ),
            )
            monkeypatch.setenv("no_proxy", "*")
            monkeypatch.setattr(client, "_delivery_opener", build_opener(client._NoRedirect()))
            page = app_client("demo")
            before = page.post("/api/model/install").json()
            assert before["version"] == "pii-student-demo v1"
            store = page.app.state.model.store
            db_path = store.directory / "installed.sqlite3"
            original_db = db_path.read_bytes()

            version, archive = 2, checkpoint(2)
            proxy_url = f"http://127.0.0.1:{proxy_port}"
            bypass = f"{backend_host},localhost,127.0.0.1,::1,[::1],{sentry_host}"
            for name, value in (("HTTPS_PROXY", proxy_url), ("NO_PROXY", bypass)):
                monkeypatch.setenv(name, value)
                monkeypatch.setenv(name.lower(), value)
            # A fresh process builds both openers with the new environment.
            monkeypatch.setattr(client, "_delivery_opener", build_opener(client._NoRedirect()))
            monkeypatch.setattr(client.urllib.request, "_opener", None)
            for host in ("localhost", sentry_host):
                with client._delivery_opener.open(
                    f"https://{host}:{server.server_port}/health"
                ) as reply:
                    assert reply.status == 200

            real_download = client.open_model_archive

            def refused_download(url):
                with pytest.raises(URLError) as error:
                    real_download(url)
                assert isinstance(error.value.reason, ConnectionRefusedError)
                raise error.value

            monkeypatch.setattr(client, "open_model_archive", refused_download)
            connections.clear()
            after = page.post("/api/model/install").json()
            assert offered == [1, 2]
            assert connections == [(backend_host, server.server_port), ("127.0.0.1", proxy_port)]
            assert after["message"] == (
                "The download for v2 could not start, so the app is still using "
                "pii-student-demo v1."
            )
            assert (after["version"], after["sha256"], after["history"]) == (
                before["version"],
                before["sha256"],
                before["history"],
            )
            assert db_path.read_bytes() == original_db
            code, events = send(page, "Marie")
            assert code == 200 and events["answer"]["model"] == "pii-student-demo v1"
        finally:
            server.shutdown()
            worker.join()


def test_manual_mode_uses_the_model_folder_and_offers_no_install(monkeypatch):
    monkeypatch.delenv("PII_MODEL_CHANNEL", raising=False)
    monkeypatch.setattr(client, "BACKEND_URL", "https://manual-backend.example.invalid")
    monkeypatch.setattr(engine, "MODEL", "manual-checkpoint")
    monkeypatch.setattr(engine, "ask_model", lambda _: [])
    monkeypatch.setattr(client, "ask_backend", lambda _: "Hello")
    page = app_client(None)
    status = page.get("/api/status").json()
    assert status["mode"] == "manual"
    assert status["caption"] == (
        "Personal data is found on this device, with the model manual-checkpoint. "
        "Only the pseudonymized content goes to the backend (https://manual-backend.example.invalid)."
    )
    assert status["version"] == "manual-checkpoint"
    assert status["backend"] == "https://manual-backend.example.invalid"
    assert status["action"] is None and status["history"] == []
    assert status["can_send"]
    assert page.post("/api/model/install").status_code == 409
    code, events = send(page, "Hello")
    assert code == 200 and "error" not in events
    assert events["masked"]["texts"] == ["Hello"]
    assert "".join(part["text"] for part in events["answer"]["parts"]) == "Hello"


@pytest.mark.parametrize("damage", ["missing", "unloadable"])
def test_app_falls_back_and_repairs_the_highest_committed_version(
    delivery, tmp_path, monkeypatch, damage
):
    monkeypatch.setenv("PII_MODEL_CHANNEL", "release")
    monkeypatch.setenv("PII_MODEL_STORE", str(tmp_path))
    store = ModelStore("release")
    delivery.publish("release", 1)
    assert store.update(read_config)
    newest_offer = delivery.publish("release", 2)
    assert store.update(read_config)
    latest, earlier = store.installed()
    loaded = []

    def load(path):
        version = read_config(path)["version"]
        loaded.append(version)
        return SimpleNamespace(detect=lambda _: [Span(0, version, "first_name")])

    monkeypatch.setattr(engine, "load_model", load)
    sent = Mock(return_value="Hi <PERSON_1>")
    monkeypatch.setattr(client, "ask_backend", sent)
    page = app_client("release")
    assert "Using pii-student v2" in page.get("/api/status").json()["caption"]
    if damage == "missing":
        store.path(latest).rename(tmp_path / "missing-version")
    else:
        (store.path(latest) / "config.json").write_text("invalid model configuration")
    status = page.get("/api/status").json()
    assert warnings_of(status) == ["Model v2 is unavailable, so the app is using pii-student v1."]
    assert status["can_send"]

    newest_offer.gate.data.params["gate_status"] = "FAIL"
    status = page.post("/api/model/install").json()
    assert warnings_of(status) == [
        "The backend offered an older or conflicting version, so the app is still using "
        "pii-student v1."
    ]
    # The failed gate leaves both installation records as they were.
    assert store.installed() == [latest, earlier]
    send(page, "Marie")
    sent.assert_called_once_with("<PERSON_1>arie")

    newest_offer.gate.data.params["gate_status"] = "PASS"
    loaded.clear()
    status = page.post("/api/model/install").json()
    assert not warnings_of(status)
    assert "Using pii-student v2" in status["caption"]
    # The repaired v2 configuration loads, and serves the next message.
    assert read_config(store.path(latest)) == {"version": 2}
    assert 2 in loaded
    sent.reset_mock()
    send(page, "Marie")
    sent.assert_called_once_with("<PERSON_1>rie")
    assert [record.version for record in store.installed()] == [2, 1]
    assert [row["version"] for row in status["history"]] == ["pii-student v2", "pii-student v1"]
