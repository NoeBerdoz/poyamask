import io
import json
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError

import pytest
from fastapi.testclient import TestClient

from pii_pseudonymizer import backend, client

TOKEN = "test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
ASK_LLM = backend.ask_llm  # the real one, before fake_llm replaces it


@pytest.fixture(autouse=True)
def fake_llm(monkeypatch):
    """Replace the LLM and record what it receives."""
    monkeypatch.setenv("PII_BACKEND_TOKEN", TOKEN)
    received = []

    def answer(text):
        received.append(text)
        return "Bonjour <PERSON_1>, votre IBAN <IBAN_1> est noté."

    monkeypatch.setattr(backend, "ask_llm", answer)
    return received


@pytest.fixture
def api():
    return TestClient(backend.app)


def test_returns_the_response_with_its_placeholders_unchanged(api, fake_llm):
    reply = api.post("/answer", json={"text": "<PERSON_1>, <IBAN_1>"}, headers=AUTH)
    assert reply.status_code == 200
    assert reply.json() == {"response": "Bonjour <PERSON_1>, votre IBAN <IBAN_1> est noté."}
    assert fake_llm == ["<PERSON_1>, <IBAN_1>"]


@pytest.mark.parametrize(
    "headers", [{}, {"Authorization": "Bearer wrong"}, {"Authorization": TOKEN}]
)
def test_refuses_a_request_without_the_right_token(api, fake_llm, headers):
    assert api.post("/answer", json={"text": "x"}, headers=headers).status_code == 401
    assert fake_llm == []


def test_refuses_everything_when_no_token_is_configured(api, fake_llm, monkeypatch):
    monkeypatch.delenv("PII_BACKEND_TOKEN")
    assert (
        api.post("/answer", json={"text": "x"}, headers={"Authorization": "Bearer "}).status_code
        == 401
    )
    assert fake_llm == []


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (backend.ContentTooLong("too long (9 of 8 characters)"), 413),
        (OSError("down"), 502),
        (ValueError("any other error"), 502),
    ],
)
def test_llm_errors_become_http_errors(api, monkeypatch, error, status):
    def fail(_):
        raise error

    monkeypatch.setattr(backend, "ask_llm", fail)
    assert api.post("/answer", json={"text": "x"}, headers=AUTH).status_code == status


def test_logs_hold_no_content(api, monkeypatch, caplog):
    secret = "<PERSON_1> lives at Rue Secrète 12"

    def fail(_):
        raise OSError("down")

    with caplog.at_level(logging.DEBUG):
        api.post("/answer", json={"text": secret}, headers=AUTH)
        monkeypatch.setattr(backend, "ask_llm", fail)
        reply = api.post("/answer", json={"text": secret}, headers=AUTH)
    assert "Secrète" not in caplog.text
    assert "Secrète" not in reply.text


@pytest.mark.parametrize(
    ("upstream", "status", "attempts"),
    [([503, 429, 200], 200, 3), ([429, 503, 429], 429, 3), ([403], 502, 1)],
)
def test_public_answer_retries_only_busy_upstream_responses(
    monkeypatch, caplog, upstream, status, attempts
):
    calls = []

    def llm(text, *, model, timeout, system_prompt):
        calls.append((text, timeout))
        code = upstream[len(calls) - 1]
        if code != 200:
            raise HTTPError("https://llm.example", code, "private upstream detail", None, None)
        return "<PERSON_1> replied."

    monkeypatch.setattr(backend, "ask_llm", llm)
    monkeypatch.setattr(backend.time, "sleep", lambda _: None)
    with TestClient(backend.public_app) as api, caplog.at_level(logging.DEBUG):
        reply = api.post("/api/answer", json={"text": "Private marker <PERSON_1>"})
    assert reply.status_code == status
    assert calls == [("Private marker <PERSON_1>", 6)] * attempts
    assert "private upstream detail" not in reply.text + caplog.text
    assert "Private marker" not in reply.text + caplog.text
    if status == 429:
        assert reply.json() == {"detail": backend.BUSY_MESSAGE}
    elif status == 200:
        assert reply.json() == {"response": "<PERSON_1> replied."}


def test_public_answer_rejects_invalid_input_and_has_no_private_routes(fake_llm):
    with TestClient(backend.public_app) as api:
        assert api.post("/answer", json={"text": "x"}).status_code == 404
        assert api.get("/models/demo/latest").status_code == 404
        invalid = api.post("/api/answer", json={"text": {"private marker": 1}})
        assert invalid.status_code == 400
        assert "private marker" not in invalid.text
        assert (
            api.post("/api/answer", json={"text": "x" * (backend.MAX_ANSWER_CHARS + 1)}).status_code
            == 413
        )
        assert (
            api.post("/api/answer", content=b"x" * (backend.MAX_PUBLIC_BODY_BYTES + 1)).status_code
            == 413
        )
    assert fake_llm == []


@pytest.mark.parametrize(
    ("codes", "expected_status", "expected_models"),
    [
        ([200], 200, ["primary"]),
        ([429, 429, 200], 200, ["primary"] * 3),
        ([429, 429, 429, 200], 200, ["primary"] * 3 + ["fallback"]),
        ([429, 429, 429, 429, 429, 429], 429, ["primary"] * 3 + ["fallback"] * 3),
        ([503, 503, 503, 200], 200, ["primary"] * 3 + ["fallback"]),
        ([403], 502, ["primary"]),
    ],
)
def test_public_answer_uses_models_in_order(monkeypatch, codes, expected_status, expected_models):
    calls = []

    def llm(text, *, model=None, timeout, system_prompt=None):
        calls.append((model, system_prompt))
        code = codes[len(calls) - 1]
        if code != 200:
            raise HTTPError("https://llm.example", code, "private upstream detail", None, None)
        return "<PERSON_1> replied."

    monkeypatch.setenv("LLM_MODELS", "primary, fallback")
    monkeypatch.setattr(backend, "ask_llm", llm)
    monkeypatch.setattr(backend.time, "sleep", lambda _: None)
    with TestClient(backend.public_app) as api:
        reply = api.post("/api/answer", json={"text": "Hello <PERSON_1>."})
    assert calls == [
        (model, backend.ANSWER_PROMPT if model == "primary" else backend.FALLBACK_ANSWER_PROMPT)
        for model in expected_models
    ]
    assert reply.status_code == expected_status
    if expected_status == 429:
        assert reply.json() == {"detail": backend.BUSY_MESSAGE}
        assert reply.headers["Retry-After"] == "3"


@pytest.mark.parametrize("wrapped", [False, True])
def test_public_answer_recovers_from_upstream_timeout(monkeypatch, caplog, wrapped):
    monkeypatch.setattr(backend, "ask_llm", ASK_LLM)
    calls = []

    def open_(request, timeout):
        calls.append(timeout)
        if len(calls) == 1:
            error = TimeoutError("upstream diagnostic must stay private")
            raise URLError(error) if wrapped else error
        return io.BytesIO(b'{"choices": [{"message": {"content": "<PERSON_1> replied."}}]}')

    monkeypatch.setattr(backend._opener, "open", open_)
    monkeypatch.setattr(backend.time, "sleep", lambda _: None)
    with TestClient(backend.public_app) as api, caplog.at_level(logging.DEBUG):
        reply = api.post("/api/answer", json={"text": "Private marker <PERSON_1>"})
    assert reply.status_code == 200
    assert len(calls) == 2
    assert "upstream diagnostic must stay private" not in caplog.text + reply.text
    assert "Private marker" not in caplog.text + reply.text


def test_client_sends_the_text_with_the_token(monkeypatch):
    sent = {}

    def urlopen(request, timeout):
        sent["url"], sent["body"] = request.full_url, json.loads(request.data)
        sent["auth"] = request.get_header("Authorization")
        return io.BytesIO(b'{"response": "Bonjour <PERSON_1>"}')

    monkeypatch.setattr(client.urllib.request, "urlopen", urlopen)
    assert client.ask_backend("<PERSON_1>") == "Bonjour <PERSON_1>"
    assert sent == {
        "url": f"{client.BACKEND_URL}/answer",
        "body": {"text": "<PERSON_1>"},
        "auth": f"Bearer {TOKEN}",
    }


@pytest.fixture
def endpoint(monkeypatch):
    """Use the real LLM call, replace only its HTTP request, and record what it would send."""
    monkeypatch.setattr(backend, "ask_llm", ASK_LLM)
    sent = {}

    def reply_with(body):
        def open_(request, timeout):
            sent["url"], sent["body"] = request.full_url, json.loads(request.data)
            sent["auth"] = request.get_header("Authorization")
            return io.BytesIO(body)

        monkeypatch.setattr(backend._opener, "open", open_)

    return sent, reply_with


def test_asks_the_configured_endpoint_in_the_chat_completions_format(endpoint, monkeypatch):
    sent, reply_with = endpoint
    reply_with(b'{"choices": [{"message": {"content": "Bonjour <PERSON_1>", "reasoning": "x"}}]}')
    monkeypatch.setattr(backend, "LLM_BASE_URL", "https://llm.example/v1/")
    monkeypatch.setattr(backend, "LLM_MODEL", "some-model")
    monkeypatch.setattr(backend, "LLM_API_KEY", "")

    assert backend.ask_llm("<PERSON_1>") == "Bonjour <PERSON_1>"
    assert sent["url"] == "https://llm.example/v1/chat/completions"
    assert sent["body"]["model"] == "some-model"
    assert sent["body"]["messages"][-1] == {"role": "user", "content": "<PERSON_1>"}
    assert sent["auth"] is None


def test_sends_the_key_only_when_one_is_set(endpoint, monkeypatch):
    sent, reply_with = endpoint
    reply_with(b'{"choices": [{"message": {"content": "ok"}}]}')
    monkeypatch.setattr(backend, "LLM_API_KEY", "sk-test")
    backend.ask_llm("x")
    assert sent["auth"] == "Bearer sk-test"


@pytest.mark.parametrize(
    "body",
    [b"not json", b"{}", b'{"choices": []}', b'{"choices": [{"message": {"content": null}}]}'],
)
def test_a_reply_without_response_text_becomes_a_502(api, endpoint, body):
    endpoint[1](body)
    assert api.post("/answer", json={"text": "x"}, headers=AUTH).status_code == 502


def test_too_long_content_is_refused_before_the_llm_can_cut_it(endpoint):
    sent, reply_with = endpoint
    with pytest.raises(backend.ContentTooLong, match="too long"):
        backend.ask_llm("x" * (backend.MAX_ANSWER_CHARS + 1))
    assert sent == {}


def test_an_invalid_key_never_reaches_the_app(api, monkeypatch):
    # Python's HTTP client refuses this header with a ValueError that holds the whole key.
    monkeypatch.setattr(backend, "ask_llm", ASK_LLM)
    monkeypatch.setattr(backend, "LLM_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setattr(backend, "LLM_API_KEY", "sk-secret-key\n")

    reply = api.post("/answer", json={"text": "x"}, headers=AUTH)
    assert reply.status_code == 502
    assert "sk-secret-key" not in reply.text


SENTRY_TEXT = "<PERSON_1> wohnt am Zorbaweg 17"


def test_sentry_gets_llm_errors_without_content(api, monkeypatch, sentry_sent):
    def llm_down(text):
        raise OSError(f"LLM down while answering {text}")

    monkeypatch.setattr(backend, "ask_llm", llm_down)
    assert api.post("/answer", json={"text": SENTRY_TEXT}, headers=AUTH).status_code == 502
    sent = sentry_sent()
    assert "OSError" in sent
    for word in ["PERSON_1", "wohnt", "Zorbaweg", TOKEN]:
        assert word not in sent


MODEL_PREFIX = backend.DEFAULT_WEB_MODEL_PREFIXES  # the archive in web/browser/src/model.js
TIMINGS = {
    "pseudonymization_time_ms": 412.5,
    "full_response_time_ms": 2310,
    "model": MODEL_PREFIX,
}


@pytest.fixture
def recorded_metrics(monkeypatch):
    recorded = []

    def record(name, value, unit, attributes):
        recorded.append((name, value, unit, attributes))

    monkeypatch.setattr(backend.sentry_sdk.metrics, "distribution", record)
    return recorded


def test_public_timings_become_the_desktop_metrics_with_channel_web(recorded_metrics):
    with TestClient(backend.public_app) as api:
        reply = api.post("/api/timings", json=TIMINGS)
        assert reply.status_code == 204
        assert reply.content == b""
        partial = {key: TIMINGS[key] for key in ("pseudonymization_time_ms", "model")}
        assert api.post("/api/timings", json=partial).status_code == 204
    web = {"channel": "web", "model": MODEL_PREFIX}
    assert recorded_metrics == [
        ("pseudonymization_time", 412.5, "millisecond", web),
        ("full_response_time", 2310.0, "millisecond", web),
        ("pseudonymization_time", 412.5, "millisecond", web),
    ]


@pytest.mark.parametrize(
    "change",
    [
        {"pseudonymization_time_ms": -1},
        {"full_response_time_ms": -0.5},
        {"pseudonymization_time_ms": backend.MAX_TIMING_MS + 1},
        {"pseudonymization_time_ms": "412"},
        {"pseudonymization_time_ms": True},
        {"pseudonymization_time_ms": None},
        {"full_response_time_ms": 100},  # shorter than the masking it includes
        {"model": "154BDCF565B7"},
        {"model": "154bdcf565b7" * 2},
        {"model": "private marker"},
        {"model": 123},
        {"text": "private marker"},
        {"by_type": {"PERSON": 1}},
    ],
)
def test_public_timings_refuse_wrong_or_unknown_fields(recorded_metrics, change):
    with TestClient(backend.public_app) as api:
        reply = api.post("/api/timings", json=TIMINGS | change)
    assert reply.status_code == 422
    assert "private marker" not in reply.text
    assert recorded_metrics == []


@pytest.mark.parametrize(
    ("body", "status"),
    [
        (b'{"pseudonymization_time_ms": NaN, "model": "154bdcf565b7"}', 422),
        (b'{"pseudonymization_time_ms": Infinity, "model": "154bdcf565b7"}', 422),
        (b'{"pseudonymization_time_ms": -Infinity, "model": "154bdcf565b7"}', 422),
        (b'{"pseudonymization_time_ms": 1e999, "model": "154bdcf565b7"}', 422),
        (b'{"model": "154bdcf565b7"}', 422),
        (b"[412.5]", 422),
        (b"private marker", 400),
        (b"", 400),
        (json.dumps(TIMINGS | {"pad": " " * backend.MAX_TIMINGS_BODY_BYTES}).encode(), 413),
    ],
)
def test_public_timings_refuse_non_finite_missing_malformed_and_oversize(
    recorded_metrics, body, status
):
    with TestClient(backend.public_app) as api:
        reply = api.post("/api/timings", content=body, headers={"Content-Type": "application/json"})
    assert reply.status_code == status
    assert "private marker" not in reply.text
    assert recorded_metrics == []


def test_public_timings_reach_sentry_without_request_details(sentry_sent):
    with TestClient(backend.public_app) as api:
        reply = api.post(
            "/api/timings?q=query-marker",
            json=TIMINGS,
            headers={"User-Agent": "agent-marker", "X-Forwarded-For": "203.0.113.77"},
        )
    assert reply.status_code == 204
    sent = sentry_sent()
    for expected in ["pseudonymization_time", "full_response_time", '"web"', MODEL_PREFIX]:
        assert expected in sent
    for word in ["query-marker", "agent-marker", "203.0.113.77", "testclient", "/api/timings"]:
        assert word not in sent


PUBLIC_PROMPT = "Élise Burnier wohnt am Zorbaweg 17"


def test_public_errors_reach_sentry_without_the_request(monkeypatch, sentry_sent):
    def crash(text, model, system_prompt, deadline):
        raise RuntimeError(f"crashed on {text}")

    monkeypatch.setattr(backend, "_try_public_model", crash)
    with TestClient(backend.public_app, raise_server_exceptions=False) as api:
        reply = api.post(
            "/api/answer?q=query-marker",
            json={"text": PUBLIC_PROMPT},
            headers={
                "User-Agent": "agent-marker",
                "X-Forwarded-For": "203.0.113.77",
                "Cookie": "visit=cookie-marker",
                "X-Extra": "header-marker",
            },
        )
    assert reply.status_code == 500
    assert "Zorbaweg" not in reply.text
    sent = sentry_sent()
    assert "RuntimeError" in sent
    for word in [
        "Élise",
        "\\u00c9lise",
        "Burnier",
        "Zorbaweg",
        "query-marker",
        "agent-marker",
        "203.0.113.77",
        "cookie-marker",
        "header-marker",
    ]:
        assert word not in sent


@pytest.mark.parametrize("dsn", ["https://public@sentry.example/1", None])
def test_public_mode_starts_sentry_only_with_a_dsn(dsn):
    env = {key: value for key, value in os.environ.items() if key != "SENTRY_DSN"}
    env |= {"PII_BACKEND_PUBLIC": "1"} | ({"SENTRY_DSN": dsn} if dsn else {})
    script = (
        "import sentry_sdk\n"
        "from pii_pseudonymizer import backend\n"
        "assert backend.PUBLIC_DEMO\n"
        "print(sentry_sdk.get_client().transport is not None)\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script], env=env, capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == str(bool(dsn))


REPO = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_the_browser_body_is_accepted_and_its_tests_pass(recorded_metrics):
    # The page's own approved archive, so that the default prefix list follows model.js.
    script = (
        "import { timingsPayload } from './web/live/timings.js';\n"
        "import { APPROVED_ARCHIVE_SHA256 } from './web/browser/src/model.js';\n"
        "console.log(JSON.stringify(timingsPayload("
        "{ pseudonymizationMs: 412.46, fullResponseMs: 2310.04 }, APPROVED_ARCHIVE_SHA256)));\n"
    )
    printed = subprocess.run(
        [NODE, "--input-type=module", "-e", script],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    with TestClient(backend.public_app) as api:
        assert api.post("/api/timings", content=printed).status_code == 204
    assert [(name, attributes) for name, _, _, attributes in recorded_metrics] == [
        ("pseudonymization_time", {"channel": "web", "model": MODEL_PREFIX}),
        ("full_response_time", {"channel": "web", "model": MODEL_PREFIX}),
    ]
    subprocess.run(
        [NODE, "--test", "web/browser/test/timings-payload.mjs"],
        cwd=REPO,
        capture_output=True,
        check=True,
    )


def test_null_full_response_time_means_no_answer(recorded_metrics):
    with TestClient(backend.public_app) as api:
        reply = api.post("/api/timings", json=TIMINGS | {"full_response_time_ms": None})
    assert reply.status_code == 204
    assert [name for name, *_ in recorded_metrics] == ["pseudonymization_time"]


@pytest.mark.parametrize(
    ("configured", "sent", "label"),
    [
        (None, "0123456789ab", "unknown"),
        ("", MODEL_PREFIX, MODEL_PREFIX),
        ("0123456789ab, 154bdcf565b7", "0123456789ab", "0123456789ab"),
        ("0123456789ab", MODEL_PREFIX, "unknown"),
        ("not-a-prefix,0123456789AB", "0123456789ab", "unknown"),
    ],
)
def test_the_model_label_comes_from_the_server_list(
    monkeypatch, recorded_metrics, configured, sent, label
):
    if configured is None:
        monkeypatch.delenv("PII_WEB_MODEL_PREFIXES", raising=False)
    else:
        monkeypatch.setenv("PII_WEB_MODEL_PREFIXES", configured)
    with TestClient(backend.public_app) as api:
        reply = api.post("/api/timings", json=TIMINGS | {"model": sent})
    assert reply.status_code == 204  # an unknown model keeps its times
    assert {attributes["model"] for *_, attributes in recorded_metrics} == {label}


def call_asgi(asgi_app, receive):
    """One POST /api/timings straight through ASGI, with the given receive. Returns the status."""
    import asyncio

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/api/timings",
        "raw_path": b"/api/timings",
        "query_string": b"",
        "root_path": "",
        "headers": [(b"host", b"testserver"), (b"content-type", b"application/json")],
        "client": ("203.0.113.77", 5000),
        "server": ("testserver", 80),
    }
    sent = []

    async def send(message):
        sent.append(message)

    asyncio.run(asgi_app(scope, receive, send))
    return next(m["status"] for m in sent if m["type"] == "http.response.start")


def test_a_body_that_never_ends_stops_at_the_deadline(monkeypatch, recorded_metrics, sentry_sent):
    import asyncio

    monkeypatch.setattr(backend, "TIMINGS_READ_SECONDS", 0.05)
    first = True

    async def receive():
        nonlocal first
        if first:
            first = False
            return {"type": "http.request", "body": b'{"pseudo', "more_body": True}
        await asyncio.sleep(30)

    assert call_asgi(backend.served_public_app, receive) == 408
    assert recorded_metrics == []
    assert '"type":"event"' not in sentry_sent()


def test_a_visitor_who_leaves_ends_the_request_quietly(recorded_metrics, sentry_sent):
    messages = iter(
        [
            {"type": "http.request", "body": b'{"pseudo', "more_body": True},
            {"type": "http.disconnect"},
        ]
    )

    async def receive():
        return next(messages)

    assert call_asgi(backend.served_public_app, receive) == 400
    assert recorded_metrics == []
    sent = sentry_sent()
    assert '"type":"event"' not in sent
    assert "ClientDisconnect" not in sent


ATTACKER_TRACE = "a77ac4e2a77ac4e2a77ac4e2a77ac4e2"
ATTACKER_HEADERS = {
    "sentry-trace": f"{ATTACKER_TRACE}-b0b0b0b0b0b0b0b0-1",
    "baggage": (
        f"sentry-trace_id={ATTACKER_TRACE},sentry-release=attacker-release,"
        "sentry-environment=attacker-env,sentry-transaction=attacker-transaction,"
        "sentry-public_key=attacker-key,sentry-sample_rate=1,sentry-sampled=true,"
        "thirdparty=attacker-third"
    ),
    "traceparent": f"00-{ATTACKER_TRACE}-c0c0c0c0c0c0c0c0-01",
    "tracestate": "vendor=attacker-state",
}
ATTACKER_MARKERS = [
    ATTACKER_TRACE,
    "b0b0b0b0b0b0b0b0",
    "c0c0c0c0c0c0c0c0",
    "attacker-",
]


@pytest.mark.parametrize("served", [True, False], ids=["served", "hooks-only"])
def test_visitor_trace_headers_reach_no_envelope(monkeypatch, sentry_sent, served):
    """The served app drops the headers, and without that layer the hooks still drop the trace
    context: the whole serialized envelopes, headers and items, hold none of the values."""

    def crash(text, model, system_prompt, deadline):
        raise RuntimeError("crashed")

    monkeypatch.setattr(backend, "_try_public_model", crash)
    asgi_app = backend.served_public_app if served else backend.public_app
    with TestClient(asgi_app, raise_server_exceptions=False) as api:
        assert api.post("/api/timings", json=TIMINGS, headers=ATTACKER_HEADERS).status_code == 204
        failed = api.post("/api/answer", json={"text": "x"}, headers=ATTACKER_HEADERS)
        assert failed.status_code == 500
    sent = sentry_sent()
    assert "pseudonymization_time" in sent and "RuntimeError" in sent
    for marker in ATTACKER_MARKERS:
        assert marker not in sent


def test_the_served_apps_drop_only_the_trace_headers():
    import asyncio

    from pii_pseudonymizer.monitoring import without_trace_headers

    seen = []

    async def inner(scope, receive, send):
        seen.append(scope.get("headers"))

    headers = [(name.encode(), b"x") for name in ATTACKER_HEADERS] + [(b"Baggage", b"x")]
    headers += [(b"content-type", b"application/json")]
    asyncio.run(without_trace_headers(inner)({"type": "http", "headers": headers}, None, None))
    asyncio.run(without_trace_headers(inner)({"type": "lifespan"}, None, None))
    assert seen == [[(b"content-type", b"application/json")], None]


def test_the_shared_hooks_drop_a_continued_trace(sentry_sent):
    """Even when the SDK continues a visitor's trace, in the backend or in the desktop app,
    neither the metric nor the error envelope carries its IDs or its baggage."""
    import sentry_sdk

    with sentry_sdk.isolation_scope():
        sentry_sdk.continue_trace(ATTACKER_HEADERS)
        assert sentry_sdk.get_traceparent().startswith(ATTACKER_TRACE)  # the SDK did continue
        sentry_sdk.metrics.distribution("pseudonymization_time", 1.0, "millisecond")
        try:
            raise RuntimeError("crashed")
        except RuntimeError:
            sentry_sdk.capture_exception()
    sent = sentry_sent()
    assert "pseudonymization_time" in sent and "RuntimeError" in sent
    for marker in ATTACKER_MARKERS:
        assert marker not in sent
