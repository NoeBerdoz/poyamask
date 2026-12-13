"""The feedback of both apps, stored as one JSON file per thumb in Cloud Storage (#222)."""

import io
import json
import re
import shutil
import subprocess
import sys
import types
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pii_pseudonymizer import backend, client

TOKEN = "test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
RESPONSE_ID = "3f2b8c1e-5a4d-4e7f-9b6a-0c1d2e3f4a5b"
MODEL_PREFIX = backend.DEFAULT_WEB_MODEL_PREFIXES
WEB = {
    "response_id": RESPONSE_ID,
    "rating": "down",
    "reasons": ["too_slow", "not_masked", "too_slow"],
    "comment": "Il manque <ADDRESS_1>.",
    "model": MODEL_PREFIX,
    "pseudonymization_time_ms": 412.5,
    "full_response_time_ms": 2310,
}
DESKTOP = {
    "response_id": RESPONSE_ID,
    "rating": "down",
    "reasons": ["wrong_answer"],
    "comment": "<PERSON_1> forgot me",
    "model": "pii-student v3",
    "masking_seconds": 0.16,
    "response_seconds": 3.81,
    "model_sha256": "a" * 64,
    "model_gate_run_id": "b" * 32,
}
NAME = re.compile(r"^(web|desktop)/\d{4}-\d{2}-\d{2}/\d{6}\.\d{3}Z-[0-9a-f]{32}\.json$")


class FakeBucket:
    """Keeps each upload as Cloud Storage would get it."""

    def __init__(self):
        self.objects = {}
        self.failure = None

    def blob(self, name):
        bucket = self

        class Blob:
            def upload_from_string(self, data, content_type, if_generation_match, timeout):
                if bucket.failure:
                    raise bucket.failure
                bucket.objects[name] = {
                    "record": json.loads(data),
                    "content_type": content_type,
                    "if_generation_match": if_generation_match,
                }

        return Blob()


@pytest.fixture
def bucket(monkeypatch):
    fake = FakeBucket()
    monkeypatch.setattr(backend, "_feedback_bucket", lambda: fake)
    monkeypatch.setenv("PII_BACKEND_TOKEN", TOKEN)
    monkeypatch.delenv("PII_WEB_MODEL_PREFIXES", raising=False)
    return fake


@pytest.fixture
def public():
    with TestClient(backend.public_app) as api:
        yield api


@pytest.fixture
def private():
    with TestClient(backend.app) as api:
        yield api


def only(bucket):
    [(name, stored)] = bucket.objects.items()
    return name, stored


def test_a_web_thumb_becomes_one_new_file_with_the_record_only(bucket, public):
    reply = public.post(
        "/api/feedback",
        json=WEB,
        headers={"User-Agent": "agent-marker", "X-Forwarded-For": "203.0.113.77"},
    )
    assert reply.status_code == 204
    assert reply.headers["cache-control"] == "no-store"
    name, stored = only(bucket)
    assert NAME.match(name) and name.startswith("web/")
    assert stored["content_type"] == "application/json"
    assert stored["if_generation_match"] == 0  # never overwrites a file
    record = stored["record"]
    assert record == {
        "time": record["time"],
        "channel": "web",
        "response_id": RESPONSE_ID,
        "rating": "down",
        "reasons": ["not_masked", "too_slow"],
        "comment": "Il manque <ADDRESS_1>.",
        "model": MODEL_PREFIX,
        "pseudonymization_time_ms": 412.5,
        "full_response_time_ms": 2310,
    }
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+00:00", record["time"])
    assert name.split("/")[1] == record["time"][:10]
    assert "agent-marker" not in json.dumps(stored) and "203.0.113.77" not in json.dumps(stored)


def test_reasons_and_comment_count_with_a_thumbs_down_only(bucket, public):
    for rating in ("up", None):
        body = WEB | {"rating": rating}
        del body["pseudonymization_time_ms"], body["full_response_time_ms"]
        assert public.post("/api/feedback", json=body).status_code == 204
    records = sorted(
        (stored["record"] for stored in bucket.objects.values()), key=lambda r: str(r["rating"])
    )
    for record in records:
        assert (record["reasons"], record["comment"]) == ([], None)
        assert record["pseudonymization_time_ms"] is None
    assert {record["rating"] for record in records} == {"up", None}


def test_an_unknown_model_prefix_is_stored_as_unknown(bucket, public):
    assert public.post("/api/feedback", json=WEB | {"model": "0123456789ab"}).status_code == 204
    assert only(bucket)[1]["record"]["model"] == "unknown"


@pytest.mark.parametrize(
    "change",
    [
        {"reasons": ["other"]},
        {"reasons": "too_slow"},
        {"rating": "5"},
        {"rating": 1},
        {"response_id": "private marker"},
        {"response_id": RESPONSE_ID.upper()},
        {"comment": "x" * (backend.MAX_COMMENT + 1)},
        {"comment": 12},
        {"text": "private marker"},
        {"model": "private marker"},
        {"pseudonymization_time_ms": -1},
        {"full_response_time_ms": 100},  # shorter than the masking it includes
    ],
)
def test_wrong_or_unknown_web_fields_are_refused(bucket, public, change):
    reply = public.post("/api/feedback", json=WEB | change)
    assert reply.status_code == 422
    assert "private marker" not in reply.text
    assert bucket.objects == {}


def test_a_comment_of_the_longest_length_in_escaped_form_fits(bucket, public):
    # Every character escaped as a JSON surrogate pair, the largest form of a valid comment.
    comment = "\U0001f600" * backend.MAX_COMMENT
    body = json.dumps(WEB | {"comment": comment}).encode()
    assert len(body) > 12 * backend.MAX_COMMENT
    reply = public.post("/api/feedback", content=body)
    assert reply.status_code == 204
    assert only(bucket)[1]["record"]["comment"] == comment


@pytest.mark.parametrize(
    ("body", "status"),
    [
        (json.dumps(WEB | {"pad": " " * backend.MAX_FEEDBACK_BODY_BYTES}).encode(), 413),
        (b"private marker", 400),
        (b"[1]", 422),
    ],
)
def test_oversized_or_malformed_bodies_are_refused(bucket, public, body, status):
    reply = public.post("/api/feedback", content=body)
    assert reply.status_code == status
    assert "private marker" not in reply.text
    assert bucket.objects == {}


def test_a_storage_failure_is_a_503_without_content(bucket, public, sentry_sent):
    bucket.failure = OSError(f"upload failed for {WEB['comment']}")
    reply = public.post("/api/feedback", json=WEB)
    assert reply.status_code == 503
    assert reply.json() == {"detail": backend.FEEDBACK_UNAVAILABLE}
    sent = sentry_sent()
    assert "OSError" in sent
    for word in ["ADDRESS_1", "Il manque", RESPONSE_ID]:
        assert word not in reply.text
        assert word not in sent


def test_a_retried_upload_that_already_landed_counts_as_stored(bucket, private, sentry_sent):
    from google.api_core.exceptions import PreconditionFailed

    bucket.failure = PreconditionFailed(
        "At least one of the pre-conditions you specified did not hold."
    )
    assert private.post("/feedback", json=DESKTOP, headers=AUTH).status_code == 204
    assert "PreconditionFailed" not in sentry_sent()


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"}])
def test_the_laptop_route_needs_the_token(bucket, private, headers):
    assert private.post("/feedback", json=DESKTOP, headers=headers).status_code == 401
    assert bucket.objects == {}


def test_the_public_app_has_no_laptop_route_and_the_private_app_no_web_route(bucket, public):
    assert public.post("/feedback", json=DESKTOP, headers=AUTH).status_code == 404
    with TestClient(backend.app) as private:
        assert private.post("/api/feedback", json=WEB).status_code == 404
    assert bucket.objects == {}


def test_a_laptop_record_goes_under_desktop(bucket, private):
    assert private.post("/feedback", json=DESKTOP, headers=AUTH).status_code == 204
    name, stored = only(bucket)
    assert NAME.match(name) and name.startswith("desktop/")
    record = stored["record"]
    assert record == {"time": record["time"], "channel": "desktop", **DESKTOP}


def test_a_laptop_record_without_an_installed_model_keeps_its_names(bucket, private):
    body = {key: value for key, value in DESKTOP.items() if not key.startswith("model_")}
    body |= {"rating": "up", "reasons": [], "comment": None}
    assert private.post("/feedback", json=body, headers=AUTH).status_code == 204
    record = only(bucket)[1]["record"]
    assert set(record) == {"time", "channel", *body}


@pytest.mark.parametrize(
    "change",
    [
        {"model_sha256": "A" * 64},
        {"model_sha256": "a" * 63},
        {"model_gate_run_id": "b" * 33},
        {"model": ""},
        {"model": "m" * (backend.MAX_MODEL_LABEL + 1)},
        {"masking_seconds": -1},
        {"response_seconds": "3.8"},
        {"time": "2026-12-13T10:00:00+00:00"},
        {"reasons": ["other"]},
    ],
)
def test_wrong_laptop_fields_are_refused(bucket, private, change):
    assert private.post("/feedback", json=DESKTOP | change, headers=AUTH).status_code == 422
    assert bucket.objects == {}


def test_the_bucket_is_named_in_the_code_and_never_read(monkeypatch):
    import google.cloud

    made = []

    class Client:
        def bucket(self, name):
            made.append(name)
            return f"bucket {name}"

        def get_bucket(self, name):  # needs storage.buckets.get, which the account lacks
            raise AssertionError("get_bucket needs a role the backend does not have")

    storage = types.SimpleNamespace(Client=Client)
    monkeypatch.setitem(sys.modules, "google.cloud.storage", storage)
    monkeypatch.setattr(google.cloud, "storage", storage, raising=False)
    monkeypatch.delenv("PII_FEEDBACK_BUCKET", raising=False)
    backend._feedback_bucket.cache_clear()
    try:
        assert backend._feedback_bucket() == "bucket tsmmachledata-projet-feedback"
        assert backend._feedback_bucket() == "bucket tsmmachledata-projet-feedback"
        backend._feedback_bucket.cache_clear()
        monkeypatch.setenv("PII_FEEDBACK_BUCKET", "local-test-bucket")
        assert backend._feedback_bucket() == "bucket local-test-bucket"
    finally:
        backend._feedback_bucket.cache_clear()
    assert made == ["tsmmachledata-projet-feedback", "local-test-bucket"]


def test_the_client_sends_the_record_without_its_time(monkeypatch):
    monkeypatch.setenv("PII_BACKEND_TOKEN", TOKEN)
    sent = {}

    def urlopen(request, timeout):
        sent["url"], sent["body"] = request.full_url, json.loads(request.data)
        sent["auth"], sent["timeout"] = request.get_header("Authorization"), timeout
        return io.BytesIO(b"")

    monkeypatch.setattr(client.urllib.request, "urlopen", urlopen)
    client.send_feedback({"time": "2026-12-13T10:00:00+00:00", **DESKTOP})
    assert sent == {
        "url": f"{client.BACKEND_URL}/feedback",
        "body": DESKTOP,
        "auth": f"Bearer {TOKEN}",
        "timeout": client.FEEDBACK_TIMEOUT_SECONDS,
    }


def test_the_laptop_record_of_feedback_py_is_accepted(bucket, private, monkeypatch, tmp_path):
    """What save_feedback writes, sent as client.send_feedback sends it, passes the checks."""
    from pii_pseudonymizer.feedback import save_feedback
    from pii_pseudonymizer.model_delivery import InstalledModel

    monkeypatch.chdir(tmp_path)
    installed = InstalledModel(3, "c" * 64, 1, "d" * 32, "2026-12-13T10:00:00+00:00")
    for rating, seconds in (("down", 0), ("up", 1.234)):
        record = save_feedback(
            RESPONSE_ID,
            rating,
            model="pii-student v3",
            model_record=installed,
            masking_seconds=seconds,
            response_seconds=seconds,
            reasons=["not_masked"],
            comment="<PERSON_1>",
        )

        def urlopen(request, timeout):
            reply = private.post("/feedback", content=request.data, headers=AUTH)
            assert reply.status_code == 204, reply.text
            return io.BytesIO(b"")

        monkeypatch.setattr(client.urllib.request, "urlopen", urlopen)
        client.send_feedback(record)
    assert len(bucket.objects) == 2


REPO = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_the_browser_body_is_accepted_and_its_tests_pass(bucket, public):
    script = (
        "import { feedbackPayload } from './web/live/feedback.js';\n"
        "import { APPROVED_ARCHIVE_SHA256 } from './web/browser/src/model.js';\n"
        "console.log(JSON.stringify(feedbackPayload({ responseId: crypto.randomUUID(), "
        "rating: 'down', reasons: ['too_slow', 'not_masked'], comment: 'Il manque <ADDRESS_1>.', "
        "times: { pseudonymizationMs: 412.46, fullResponseMs: 2310.04 } }, "
        "APPROVED_ARCHIVE_SHA256)));\n"
    )
    printed = subprocess.run(
        [NODE, "--input-type=module", "-e", script],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert public.post("/api/feedback", content=printed).status_code == 204
    record = only(bucket)[1]["record"]
    assert (record["model"], record["reasons"]) == (MODEL_PREFIX, ["not_masked", "too_slow"])
    result = subprocess.run(
        [NODE, "--test", "web/browser/test/feedback-payload.mjs"],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout[-2000:] + result.stderr[-2000:]


def test_a_visitor_who_leaves_or_never_ends_the_body_stores_nothing(bucket, monkeypatch):
    import asyncio

    def post(receive):
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/feedback",
            "raw_path": b"/api/feedback",
            "query_string": b"",
            "root_path": "",
            "headers": [(b"host", b"testserver"), (b"content-type", b"application/json")],
            "client": ("203.0.113.77", 5000),
            "server": ("testserver", 80),
        }
        sent = []

        async def send(message):
            sent.append(message)

        asyncio.run(backend.served_public_app(scope, receive, send))
        return next(m["status"] for m in sent if m["type"] == "http.response.start")

    messages = iter(
        [
            {"type": "http.request", "body": b'{"rating', "more_body": True},
            {"type": "http.disconnect"},
        ]
    )

    async def leaves():
        return next(messages)

    assert post(leaves) == 400

    monkeypatch.setattr(backend, "TIMINGS_READ_SECONDS", 0.05)
    first = True

    async def never_ends():
        nonlocal first
        if first:
            first = False
            return {"type": "http.request", "body": b'{"rating', "more_body": True}
        await asyncio.sleep(30)

    assert post(never_ends) == 408
    assert bucket.objects == {}


def test_a_laptop_comment_that_grows_when_masked_still_sends_the_thumb(
    bucket, private, monkeypatch, tmp_path
):
    """An e-mail address becomes <EMAIL_1>, 3 characters longer: a comment of the longest length
    that the app accepts no longer fits the backend once masked."""
    from pii_pseudonymizer import engine
    from pii_pseudonymizer.app import create_app
    from pii_pseudonymizer.feedback import FEEDBACK_FILE, MAX_COMMENT
    from pii_pseudonymizer.local_model import LocalModel

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("PII_MODEL_CHANNEL", raising=False)
    monkeypatch.setattr(engine, "ask_model", lambda text: [])
    monkeypatch.setattr(client, "ask_backend", lambda text: "Ok")
    replies = []

    def urlopen(request, timeout):
        reply = private.post("/feedback", content=request.data, headers=AUTH)
        replies.append(reply.status_code)
        reply.raise_for_status()
        return io.BytesIO(b"")

    monkeypatch.setattr(client.urllib.request, "urlopen", urlopen)
    app = create_app(model=LocalModel(None), load_model=False)
    laptop = TestClient(app, base_url="http://127.0.0.1:8501")
    laptop.headers["X-PII-Session"] = app.state.token
    answer = laptop.post("/api/messages", files={"prompt": (None, "Hello")})
    response_id = next(
        event["response_id"]
        for event in map(json.loads, answer.text.splitlines())
        if event["event"] == "answer"
    )
    comment = "a@b.ch " + "x" * (MAX_COMMENT - 7)
    assert len(comment) == MAX_COMMENT
    reply = laptop.post(
        "/api/feedback",
        json={
            "response_id": response_id,
            "rating": "down",
            "reasons": ["too_slow"],
            "comment": comment,
        },
    ).json()
    assert reply == {
        "saved": True,
        "comment_saved": True,
        "note": "Your thumb reached the team, but not your comment: with its placeholders it is "
        "longer than 2000 characters. It stays on this laptop only.",
    }
    assert replies == [204]
    record = only(bucket)[1]["record"]
    assert (record["rating"], record["reasons"], record["comment"]) == ("down", ["too_slow"], None)
    [line] = [json.loads(text) for text in FEEDBACK_FILE.read_text(encoding="utf-8").splitlines()]
    assert line["comment"] == comment.replace("a@b.ch", "<EMAIL_1>")
    assert len(line["comment"]) == MAX_COMMENT + 3
