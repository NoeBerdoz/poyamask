import io
import json
import logging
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
