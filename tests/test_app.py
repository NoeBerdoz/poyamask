import json
import shutil
import socket
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from google.protobuf import json_format
from google.protobuf.empty_pb2 import Empty

from pii_pseudonymizer import client, engine
from pii_pseudonymizer.app import WEB, create_app
from pii_pseudonymizer.feedback import FEEDBACK_FILE
from pii_pseudonymizer.local_model import LocalModel, model_name
from pii_pseudonymizer.monitoring import injected_slowdown
from pii_pseudonymizer.spans import Span

SENTRY_PROMPT = "Marie Dupont, Zorbaweg 17, Zuckerkrankheit"
SENTRY_FORBIDDEN = ["Marie", "Dupont", "Zorbaweg", "Zuckerkrankheit", "Bonjour", "PERSON_1"]
BASE_URL = "http://127.0.0.1:8501"


def find(*names):
    """A fake model that finds these names when they are in the text."""
    return lambda text: [
        Span(text.index(name), text.index(name) + len(name), "PERSON")
        for name in names
        if name in text
    ]


@pytest.fixture(autouse=True)
def fake_model(monkeypatch, tmp_path):
    """Replace the local model and the backend, record what the backend receives, and keep the
    feedback file out of the repo."""
    monkeypatch.chdir(tmp_path)
    received = []

    def answer(text):
        received.append(text)
        return "Bonjour <PERSON_1>"

    monkeypatch.setattr(engine, "ask_model", find("Marie Dupont"))
    monkeypatch.setattr(client, "ask_backend", answer)
    monkeypatch.setattr(client, "send_feedback", lambda record: None)
    return received


@pytest.fixture
def sent_feedback(monkeypatch):
    """The records that the app sends to the backend, after its feedback.jsonl line."""
    sent = []
    monkeypatch.setattr(client, "send_feedback", sent.append)
    return sent


@pytest.fixture
def api(monkeypatch):
    """The app in manual mode, as started with PII_MODEL_DIR, with the token of the page."""
    monkeypatch.delenv("PII_MODEL_CHANNEL", raising=False)
    app = create_app(model=LocalModel(None), load_model=False)
    test_client = TestClient(app, base_url=BASE_URL)
    test_client.headers["X-PII-Session"] = app.state.token
    return test_client


def post_message(api, prompt, files=(), conversation_id=""):
    """Post a message as the page does (multipart) and return the response and its events."""
    form = [("prompt", (None, prompt)), ("conversation_id", (None, conversation_id))]
    form += [("files", (name, data)) for name, data in files]
    response = api.post("/api/messages", files=form)
    events = {}
    if response.headers["content-type"].startswith("application/x-ndjson"):
        for line in response.text.splitlines():
            event = json.loads(line)
            events[event["event"]] = event
    return response, events


def answer_text(events):
    return "".join(part["text"] for part in events["answer"]["parts"])


def found_values(events):
    return [
        (segment["value"], segment["placeholder"])
        for source in events["detected"]["sources"]
        for segment in source["segments"]
        if "value" in segment
    ]


def test_shows_pseudonymized_content_response_and_mapping(api):
    _, events = post_message(api, "Marie Dupont, marie@example.ch")
    assert events["masked"]["texts"] == ["<PERSON_1>, <EMAIL_1>"]
    assert answer_text(events) == "Bonjour Marie Dupont"
    assert events["answer"]["unknown"] == [] and not events["answer"]["warning"]
    assert events["answer"]["round_trip_s"] >= 0 and events["detected"]["masking_ms"] >= 0
    # The masking list of the page replaces the mapping table.
    assert found_values(events) == [
        ("Marie Dupont", "<PERSON_1>"),
        ("marie@example.ch", "<EMAIL_1>"),
    ]


def test_the_backend_only_receives_pseudonymized_content(api, fake_model):
    post_message(api, "Marie Dupont, marie@example.ch")
    assert fake_model == ["<PERSON_1>, <EMAIL_1>"]


def test_rating_keeps_the_result_and_records_no_content(api):
    _, events = post_message(api, "Marie Dupont")
    response_id = events["answer"]["response_id"]
    reply = api.post("/api/feedback", json={"response_id": response_id, "rating": "up"})
    assert reply.json()["saved"]
    turns = api.get(f"/api/conversations/{events['read']['conversation_id']}").json()["turns"]
    assert [turn["response_id"] for turn in turns] == [response_id]

    line = FEEDBACK_FILE.read_text(encoding="utf-8")
    assert json.loads(line)["rating"] == "up"
    assert "PERSON" not in line
    assert "Marie" not in line

    # The comment of a thumbs down is the only field that may hold a placeholder.
    reply = api.post(
        "/api/feedback",
        json={
            "response_id": response_id,
            "rating": "down",
            "reasons": ["wrong_answer"],
            "comment": "Marie Dupont forgot me",
        },
    )
    assert reply.json()["comment_saved"]
    last = json.loads(FEEDBACK_FILE.read_text(encoding="utf-8").splitlines()[-1])
    assert (last["rating"], last["reasons"], last["comment"]) == (
        "down",
        ["wrong_answer"],
        "<PERSON_1> forgot me",
    )
    assert "Marie" not in FEEDBACK_FILE.read_text(encoding="utf-8")


def test_each_saved_thumb_is_sent_to_the_backend_as_written(api, sent_feedback):
    _, events = post_message(api, "Marie Dupont")
    response_id = events["answer"]["response_id"]
    api.post("/api/feedback", json={"response_id": response_id, "rating": None})
    assert sent_feedback == []  # nothing was saved, so nothing is sent
    reply = api.post(
        "/api/feedback",
        json={
            "response_id": response_id,
            "rating": "down",
            "reasons": ["wrong_answer"],
            "comment": "Marie Dupont forgot me",
        },
    )
    assert reply.json() == {"saved": True, "comment_saved": True, "note": ""}
    api.post("/api/feedback", json={"response_id": response_id, "rating": None})
    lines = [json.loads(line) for line in FEEDBACK_FILE.read_text(encoding="utf-8").splitlines()]
    assert sent_feedback == lines
    assert sent_feedback[0]["comment"] == "<PERSON_1> forgot me"
    assert "Marie" not in json.dumps(sent_feedback)


def test_a_backend_that_cannot_be_reached_keeps_the_thumb_on_the_laptop(api, monkeypatch):
    def unreachable(record):
        raise OSError("connection refused")

    monkeypatch.setattr(client, "send_feedback", unreachable)
    _, events = post_message(api, "Marie Dupont")
    response_id = events["answer"]["response_id"]
    reply = api.post("/api/feedback", json={"response_id": response_id, "rating": "up"})
    assert reply.status_code == 200
    assert reply.json() == {
        "saved": True,
        "comment_saved": False,
        "note": "Saved on this laptop only: the project's server could not be reached.",
    }
    assert json.loads(FEEDBACK_FILE.read_text(encoding="utf-8"))["rating"] == "up"
    # The thumb counts as saved: taking it back writes a line again.
    api.post("/api/feedback", json={"response_id": response_id, "rating": None})
    assert len(FEEDBACK_FILE.read_text(encoding="utf-8").splitlines()) == 2


def test_a_comment_left_out_and_a_backend_out_of_reach_are_both_told(api, monkeypatch):
    def unreachable(record):
        raise OSError("connection refused")

    def broken(text):
        raise RuntimeError("model stopped")

    monkeypatch.setattr(client, "send_feedback", unreachable)
    _, events = post_message(api, "Marie Dupont")
    monkeypatch.setattr(engine, "ask_model", broken)
    reply = api.post(
        "/api/feedback",
        json={
            "response_id": events["answer"]["response_id"],
            "rating": "down",
            "comment": "Marie Dupont forgot me",
        },
    )
    assert reply.json() == {
        "saved": True,
        "comment_saved": False,
        "note": "Saved on this laptop only: the project's server could not be reached. Your "
        "comment was not kept: the local model could not check it for personal data.",
    }
    assert json.loads(FEEDBACK_FILE.read_text(encoding="utf-8"))["comment"] is None


def test_removing_a_rating_records_nothing(api):
    _, events = post_message(api, "Marie Dupont")
    response_id = events["answer"]["response_id"]
    api.post("/api/feedback", json={"response_id": response_id, "rating": None})
    assert not FEEDBACK_FILE.exists()


@pytest.mark.parametrize(
    "error",
    [
        pytest.param(FileNotFoundError("local model is missing"), id="missing-model"),
        pytest.param(OSError("connection refused"), id="connection-error"),
        pytest.param(TimeoutError("timed out"), id="timeout"),
        pytest.param(ValueError("cut answer"), id="malformed-output"),
        pytest.param(RuntimeError("torch failed"), id="runtime-error"),
    ],
)
def test_nothing_is_sent_when_the_engine_fails(monkeypatch, api, fake_model, error):
    def fail(_):
        raise error

    monkeypatch.setattr(engine, "ask_model", fail)
    _, events = post_message(api, "marie@example.ch")
    message = events["error"]["message"]
    assert events["error"]["stage"] == "detect"
    assert "The local model could not finish, so nothing was sent" in message
    assert str(error) in message
    assert not {"detected", "masked", "sent", "answer"} & set(events)
    assert fake_model == []


def test_shows_nothing_when_the_backend_fails(monkeypatch, api):
    def fail(_):
        raise OSError("HTTP Error 401: Unauthorized")

    monkeypatch.setattr(client, "ask_backend", fail)
    # The fake model finds "Marie Dupont": it must be in the prompt, or nothing is sent at all.
    _, events = post_message(api, "Marie Dupont")
    assert events["error"]["stage"] == "send"
    assert "401" in events["error"]["message"]
    assert "answer" not in events
    assert api.get("/api/conversations").json() == []


def test_a_failed_run_removes_the_previous_result(monkeypatch, api, fake_model):
    _, first = post_message(api, "Marie Dupont")
    conversation = first["read"]["conversation_id"]

    def fail(text):
        fake_model.append(text)
        raise OSError("connection refused")

    monkeypatch.setattr(client, "ask_backend", fail)
    _, failed = post_message(api, "Ceci échoue", conversation_id=conversation)
    assert failed["error"]["stage"] == "send"
    assert "answer" not in failed

    # The failed turn never goes out again with the next message.
    monkeypatch.setattr(client, "ask_backend", lambda text: fake_model.append(text) or "Oui.")
    post_message(api, "Et maintenant ?", conversation_id=conversation)
    assert "Ceci échoue" in fake_model[-2]
    assert "Ceci échoue" not in fake_model[-1]
    assert len(api.get(f"/api/conversations/{conversation}").json()["turns"]) == 2


def test_asks_for_input_when_empty(api, fake_model):
    response, _ = post_message(api, "  ")
    assert response.status_code == 400
    assert response.json()["detail"] == "Write a message or attach a file first."
    assert fake_model == []


def test_response_with_an_image_is_shown_as_plain_text(monkeypatch, api):
    """Markdown would load the image, and send the restored name in its address."""
    image = "![](https://example.com/x.png?q=<PERSON_1>)"
    monkeypatch.setattr(client, "ask_backend", lambda _: image)
    response, events = post_message(api, "Marie Dupont")
    assert answer_text(events) == "![](https://example.com/x.png?q=Marie Dupont)"
    # The page builds the answer from text nodes only (answer.js reads a little Markdown, never
    # links or images), and could not load an image from elsewhere.
    for name in ("app.js", "answer.js"):
        script = (WEB / name).read_text(encoding="utf-8")
        for sink in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "<img"):
            assert sink not in script
    page = (WEB / "index.html").read_text(encoding="utf-8")
    assert page.index('src="/static/answer.js" defer') < page.index('src="/static/app.js" defer')
    assert "img-src 'self'" in response.headers["content-security-policy"]


def test_answer_markdown_and_restored_values_when_node_is_available():
    """web/test/answer.test.mjs: the Markdown subset, and a broken name shown on one line."""
    node = shutil.which("node")
    if not node:
        pytest.skip("needs node")
    test = Path(__file__).resolve().parents[1] / "web/test/answer.test.mjs"
    result = subprocess.run(
        [node, "--test", str(test)], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stdout[-2000:] + result.stderr[-2000:]


@pytest.mark.parametrize(
    "token",
    [
        pytest.param("<PERSON_3>", id="unknown-number"),
        pytest.param("PERSON_1", id="missing-brackets"),
        pytest.param("<person_1>", id="changed-case"),
        pytest.param("<PERSON_1", id="missing-closing-bracket"),
        pytest.param("[PERSON_2]", id="square-brackets"),
        pytest.param("<PERSON-1>", id="hyphen-separator"),
        pytest.param("<PERSON 1>", id="space-separator"),
        pytest.param("< PERSON_1 >", id="inner-spaces"),
        pytest.param("<email-1>", id="email-case-and-separator"),
    ],
)
def test_response_corruption_is_shown_with_a_warning(monkeypatch, api, token):
    monkeypatch.setattr(engine, "ask_model", find("Marie Dupont", "Hans Müller"))
    monkeypatch.setattr(client, "ask_backend", lambda _: f"<PERSON_1> et {token}.")
    _, events = post_message(api, "Marie Dupont, Hans Müller, marie@example.ch")
    assert events["masked"]["texts"] == ["<PERSON_1>, <PERSON_2>, <EMAIL_1>"]
    assert answer_text(events) == f"Marie Dupont et {token}."
    assert events["answer"]["unknown"] == [token.strip("[]")]
    warning = events["answer"]["warning"]
    assert warning.startswith("The response contains placeholders")
    assert warning.partition("They are shown as they are: ")[2] == f"`{token.strip('[]')}`"


@pytest.mark.parametrize("data", [b"   ", b"%PDF-broken"])
def test_nothing_is_sent_when_a_file_is_skipped_or_unreadable(api, fake_model, data):
    name = "scan.pdf" if data.startswith(b"%PDF") else "empty.txt"
    _, events = post_message(api, "Marie Dupont", files=[(name, data)])
    assert events["error"]["stage"] == "read"
    assert name in events["error"]["message"]
    assert not {"detected", "masked", "answer"} & set(events)
    assert fake_model == []


def test_sentry_gets_the_two_times_and_the_errors_without_content(monkeypatch, api, sentry_sent):
    post_message(api, SENTRY_PROMPT)

    def backend_down(text):
        raise OSError(f"backend down while sending {text}")

    monkeypatch.setattr(client, "ask_backend", backend_down)
    post_message(api, SENTRY_PROMPT)

    def model_down(text):
        raise ValueError(f"cut answer for {text}")

    monkeypatch.setattr(engine, "ask_model", model_down)
    post_message(api, SENTRY_PROMPT)

    sent = sentry_sent()
    for expected in ["pseudonymization_time", "full_response_time", "OSError", "ValueError"]:
        assert expected in sent
    # Nor the token of the page, the host name, or an address with a query.
    for word in [*SENTRY_FORBIDDEN, api.headers["X-PII-Session"], socket.gethostname(), "?q="]:
        assert word not in sent


def test_sentry_scrubs_filenames_of_namespace_package_frames(monkeypatch, api, sentry_sent):
    def model_down(_):
        json_format.Parse('{"unexpected": true}', Empty())

    monkeypatch.setattr(engine, "ask_model", model_down)
    _, events = post_message(api, SENTRY_PROMPT)
    assert events["error"]["stage"] == "detect"

    lines = [json.loads(line) for line in sentry_sent().splitlines() if line.startswith("{")]
    errors = [error for line in lines for error in line.get("exception", {}).get("values", [])]
    parsed = next(error for error in errors if error["type"] == "ParseError")
    frames = parsed["stacktrace"]["frames"]
    assert any(frame["filename"] == "json_format.py" for frame in frames)
    for frame in frames:
        assert "abs_path" not in frame
        filename = frame.get("filename", "")
        assert filename == Path(filename).name
        assert "\\" not in filename


@pytest.mark.parametrize("configured", [None, ""])
def test_injected_slowdown_is_off_when_unset_or_empty(monkeypatch, configured):
    if configured is None:
        monkeypatch.delenv("PII_TEST_SLOWDOWN_SECONDS", raising=False)
    else:
        monkeypatch.setenv("PII_TEST_SLOWDOWN_SECONDS", configured)
    assert injected_slowdown() == 0


def test_injected_slowdown_counts_in_the_pseudonymization_time(monkeypatch, api):
    import sentry_sdk

    times, channels = {}, set()

    def record(name, value, unit, attributes):
        times[name] = value
        channels.add(attributes["channel"])

    monkeypatch.setattr(sentry_sdk.metrics, "distribution", record)
    monkeypatch.setenv("PII_TEST_SLOWDOWN_SECONDS", "0.3")
    post_message(api, "Marie Dupont")
    assert times["pseudonymization_time"] >= 300
    assert times["full_response_time"] >= times["pseudonymization_time"]
    assert channels == {"desktop"}


def test_the_manual_model_card_names_our_models_and_flags_others(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(engine, "MODEL", "gliner2-pii")
    loaded = lambda name: SimpleNamespace(operating_point=SimpleNamespace(name=name))  # noqa: E731
    assert model_name(loaded("student-distilled-int8")) == "student (distilled, int8)"
    assert model_name(loaded("v2-aug-run2-e1")) == "teacher v2"
    assert model_name(loaded(None)) == "gliner2-pii (unrecognized)"

    model = LocalModel(None)
    model.model_name = "student (distilled, int8)"
    status = model.status()
    assert status["version"] == "student (distilled, int8)"
    assert "with the model student (distilled, int8)." in status["caption"]


def test_the_page_icon_is_served_where_the_browser_asks_for_it(api):
    page = api.get("/").text
    for link in ('href="/static/favicon.svg"', 'href="/static/favicon.ico"'):
        assert link in page
    assert api.get("/static/favicon.svg").headers["content-type"].startswith("image/svg+xml")
    for path in ["/static/favicon.ico", "/favicon.ico"]:
        response = api.get(path)
        assert response.status_code == 200
        assert response.content[:4] == b"\x00\x00\x01\x00"  # an ICO file
