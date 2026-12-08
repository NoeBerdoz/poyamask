"""Only the app's own page can use the app, and nothing it reads reaches a disk or a log."""

import logging
import re
import tempfile

import pytest
from fastapi.testclient import TestClient
from test_app import post_message

from pii_pseudonymizer import __main__ as start
from pii_pseudonymizer import app as app_module
from pii_pseudonymizer import client, engine
from pii_pseudonymizer.app import WEB, create_app
from pii_pseudonymizer.local_model import LocalModel
from pii_pseudonymizer.spans import Span

MARKER = "Zorbaweg-4711"


@pytest.fixture
def backend_calls(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    calls = []
    monkeypatch.setattr(engine, "ask_model", lambda text: [])
    monkeypatch.setattr(client, "ask_backend", lambda text: calls.append(text) or "Oui.")
    return calls


@pytest.fixture
def app(monkeypatch):
    monkeypatch.delenv("PII_MODEL_CHANNEL", raising=False)
    return create_app(model=LocalModel(None), load_model=False)


@pytest.fixture
def api(app):
    page = TestClient(app, base_url="http://127.0.0.1:8501")
    page.headers["X-PII-Session"] = app.state.token
    return page


@pytest.mark.parametrize("path", ["/", "/static/app.css", "/api/status"])
@pytest.mark.parametrize("host", ["evil.example:8501", "127.0.0.1:9999", "localhost"])
def test_another_host_name_is_refused_everywhere(app, path, host):
    page = TestClient(app, base_url=f"http://{host}")
    page.headers["X-PII-Session"] = app.state.token
    assert page.get(path).status_code == 400


def test_localhost_with_the_port_is_this_app(app):
    page = TestClient(app, base_url="http://localhost:8501")
    page.headers["X-PII-Session"] = app.state.token
    assert page.get("/api/status").status_code == 200


@pytest.mark.parametrize("token", [None, "", "wrong"])
def test_the_api_needs_the_token_of_this_start(app, token):
    page = TestClient(app, base_url="http://127.0.0.1:8501")
    if token is not None:
        page.headers["X-PII-Session"] = token
    for method, path in [
        ("get", "/api/status"),
        ("get", "/api/metrics"),
        ("post", "/api/feedback"),
    ]:
        assert getattr(page, method)(path).status_code == 403


def test_each_start_has_its_own_token_and_the_page_carries_it(app, api):
    other = create_app(model=LocalModel(None), load_model=False)
    assert other.state.token != app.state.token
    page = api.get("/")
    assert f'content="{app.state.token}"' in page.text
    assert page.headers["cache-control"] == "no-store"


def test_another_origin_is_refused(api):
    reply = api.get("/api/status", headers={"Origin": "https://evil.example"})
    assert reply.status_code == 403
    assert api.get("/api/status", headers={"Origin": "http://127.0.0.1:8501"}).status_code == 200


def test_a_preflight_gets_no_cors_grant(api):
    reply = api.options(
        "/api/messages",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "x-pii-session",
        },
    )
    assert reply.status_code == 403
    assert "access-control-allow-origin" not in reply.headers


def test_a_form_from_another_site_is_refused_before_it_is_read(app, backend_calls, monkeypatch):
    read = []
    monkeypatch.setattr(app_module, "read_message_form", lambda request: read.append(1))
    page = TestClient(app, base_url="http://127.0.0.1:8501")
    reply = page.post(
        "/api/messages",
        files=[("prompt", (None, "hello"))],
        headers={"Origin": "https://evil.example"},
    )
    assert reply.status_code == 403
    reply = page.post("/api/messages", files=[("prompt", (None, "hello"))])
    assert reply.status_code == 403
    assert read == [] and backend_calls == []


def test_every_response_carries_the_security_headers(api):
    for path in ["/", "/static/app.js", "/api/status"]:
        headers = api.get(path).headers
        policy = headers["content-security-policy"]
        assert "default-src 'none'" in policy and "frame-ancestors 'none'" in policy
        assert "img-src 'self'" in policy and "connect-src 'self'" in policy
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["referrer-policy"] == "no-referrer"


def test_the_server_listens_on_this_machine_only(monkeypatch):
    monkeypatch.delenv("PII_MODEL_CHANNEL", raising=False)
    monkeypatch.setattr(app_module.LocalModel, "start", lambda self: None)
    config = start.server_config(8765)
    assert config.host == "127.0.0.1"
    assert not config.access_log and not config.proxy_headers and not config.server_header
    # Sentry's instrumentation never sees the trace headers of a request.
    assert config.app.__qualname__.startswith("without_trace_headers")


def test_the_page_loads_nothing_from_elsewhere():
    for path in WEB.rglob("*"):
        if path.suffix in {".html", ".css", ".js", ".svg"}:
            text = path.read_text(encoding="utf-8")
            assert not re.search(r"(src|href|url)\s*[=(]\s*[\"']?\s*(https?:)?//", text), path
            assert "@import" not in text, path


class NoTempFiles:
    """Fails the test if anything opens a temporary file."""

    def __init__(self, monkeypatch):
        self.opened = []
        for name in ("SpooledTemporaryFile", "NamedTemporaryFile", "TemporaryFile", "mkstemp"):
            monkeypatch.setattr(tempfile, name, self.record(name))

    def record(self, name):
        def opened(*args, **kwargs):
            self.opened.append(name)
            raise AssertionError(f"{name} opened")

        return opened


def docx_above_one_mebibyte(text: str) -> bytes:
    """A DOCX with a short text and 2 MiB of other content, as a document with a photo."""
    import io
    import os
    import zipfile

    from docx import Document

    data = io.BytesIO()
    document = Document()
    document.add_paragraph(text)
    document.save(data)
    with zipfile.ZipFile(data, "a", zipfile.ZIP_STORED) as archive:
        archive.writestr("word/media/photo.bin", os.urandom(2 * 1024**2))
    return data.getvalue()


def test_a_file_above_one_mebibyte_is_read_in_memory_only(api, backend_calls, monkeypatch):
    spy = NoTempFiles(monkeypatch)
    document = docx_above_one_mebibyte("Une lettre courte.")
    assert len(document) > 2 * 1024**2
    reply, events = post_message(api, "", files=[("lettre.docx", document)])
    assert reply.status_code == 200 and "answer" in events
    assert backend_calls == ["Une lettre courte."]
    assert spy.opened == []


@pytest.mark.parametrize(
    ("files", "status"),
    [
        ([("big.txt", b"x" * (app_module.MAX_FILE_BYTES + 1))], 413),
        ([(f"f{i}.txt", b"x") for i in range(app_module.MAX_FILES + 1)], 413),
        ([("photo.png", b"x")], 415),
    ],
)
def test_too_large_or_too_many_files_are_refused_as_they_arrive(
    api, backend_calls, monkeypatch, files, status
):
    spy = NoTempFiles(monkeypatch)
    reply, _ = post_message(api, "Bonjour", files=files)
    assert reply.status_code == status
    assert spy.opened == [] and backend_calls == []


def test_the_aggregate_limit_counts_only_file_bytes(api, backend_calls, monkeypatch):
    monkeypatch.setattr(app_module, "MAX_UPLOAD_BYTES", 10)
    monkeypatch.setattr(app_module, "MAX_FILE_BYTES", 6)
    files = [("one.txt", b"abcdef"), ("two.txt", b"ghij")]
    assert post_message(api, "Bonjour", files=files)[0].status_code == 200
    assert backend_calls == ["Bonjour\n\nabcdef\n\nghij"]
    files[1] = ("two.txt", b"ghijk")
    reply, _ = post_message(api, "Bonjour", files=files)
    assert reply.status_code == 413
    assert backend_calls == ["Bonjour\n\nabcdef\n\nghij"]


def test_a_second_message_waits_for_the_first(app, api, backend_calls):
    with app.state.busy:
        reply, _ = post_message(api, "deux")
        assert reply.status_code == 409
        assert api.get("/api/status").json()["busy"] is True
    assert post_message(api, "trois")[0].status_code == 200
    assert backend_calls == ["trois"]


def test_no_content_reaches_the_logs(api, backend_calls, monkeypatch, caplog, capfd):
    caplog.set_level(logging.DEBUG)
    # A broken PDF whose first bytes are the marker: pypdf would quote them in a warning.
    post_message(api, "Bonjour", files=[("scan.pdf", f"{MARKER} not a pdf".encode())])

    def fail(text):
        raise RuntimeError(f"model failed on {text}")

    monkeypatch.setattr(engine, "ask_model", fail)
    _, events = post_message(api, f"Bonjour {MARKER}")
    assert MARKER in events["error"]["message"]  # the page itself may say it (manual mode)
    out, err = capfd.readouterr()
    for text in [caplog.text, out, err]:
        assert MARKER[:5] not in text
    assert "stage=detect error=RuntimeError" in caplog.text


def test_the_model_label_of_a_message_comes_from_the_server(api, backend_calls, monkeypatch):
    monkeypatch.setattr(engine, "MODEL", "gliner2-pii")
    monkeypatch.setattr(engine, "ask_model", lambda text: [Span(0, 3, "PERSON")])
    _, events = post_message(api, "Léa écrit.")
    assert events["answer"]["model"] == "gliner2-pii"


def test_a_port_in_use_stops_the_start_with_one_sentence(monkeypatch):
    import socket

    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        other.listen()
        monkeypatch.setenv("PII_APP_PORT", str(other.getsockname()[1]))
        monkeypatch.setattr(start, "init_sentry", lambda: None)
        with pytest.raises(SystemExit, match="is in use. Close the other app or set PII_APP_PORT"):
            start.main()
