"""A conversation of several messages: what the LLM receives, and what comes back."""

import pytest
from fastapi.testclient import TestClient
from test_app import answer_text, post_message

from pii_pseudonymizer import backend, chat, client, engine
from pii_pseudonymizer.app import create_app
from pii_pseudonymizer.local_model import LocalModel
from pii_pseudonymizer.spans import Span

NAMES = ("Marie Dupont", "Hans Müller", "Léa Fontannaz")


def find_all(*names):
    def detect(text):
        return [
            Span(start, start + len(name), "PERSON")
            for name in names
            for start in [i for i in range(len(text)) if text.startswith(name, i)]
        ]

    return detect


@pytest.fixture
def llm(monkeypatch, tmp_path):
    """The backend fake: records each text and answers with the next scripted reply."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(engine, "ask_model", find_all(*NAMES))
    received, replies = [], []

    def answer(text):
        received.append(text)
        return replies.pop(0) if replies else "Oui."

    monkeypatch.setattr(client, "ask_backend", answer)
    monkeypatch.setattr(client, "send_feedback", lambda record: None)
    return received, replies


@pytest.fixture
def api(monkeypatch):
    monkeypatch.delenv("PII_MODEL_CHANNEL", raising=False)
    app = create_app(model=LocalModel(None), load_model=False)
    page = TestClient(app, base_url="http://127.0.0.1:8501")
    page.headers["X-PII-Session"] = app.state.token
    return page


def test_the_limit_is_the_backends():
    assert chat.MAX_SENT_CHARS == backend.MAX_ANSWER_CHARS


def test_the_second_message_sends_the_masked_history_shown_in_the_sheet(api, llm):
    received, replies = llm
    replies += ["Bonjour <PERSON_1>. Hans Müller vous écrira."]
    _, first = post_message(api, "Je suis Marie Dupont.")
    conversation = first["read"]["conversation_id"]
    _, second = post_message(api, "Merci, et Marie Dupont ?", conversation_id=conversation)

    # The name that the LLM wrote itself is masked on this laptop before it goes back.
    expected = (
        "Earlier in this conversation:\n"
        "User: Je suis <PERSON_1>.\n"
        "Assistant: Bonjour <PERSON_1>. <PERSON_2> vous écrira.\n"
        "\n"
        "New message:\n"
        "Merci, et <PERSON_1> ?"
    )
    assert received[1] == second["masked"]["sent_text"] == expected
    assert second["masked"]["chars_sent"] == len(expected)
    assert second["masked"]["texts"] == ["Merci, et <PERSON_1> ?"]
    assert second["masked"]["history_turns"] == 1
    for name in NAMES:
        assert name not in received[1]


def test_a_detected_span_around_an_issued_token_is_masked_on_both_later_turns(
    monkeypatch, api, llm
):
    received, replies = llm
    monkeypatch.setattr(engine, "ask_model", find_all("Ada Sample", "Dr. <PERSON_1> Morgan"))
    replies.append("Send the letter to Dr. <PERSON_1> Morgan.")
    _, first = post_message(api, "I am Ada Sample.")
    conversation = first["read"]["conversation_id"]
    assert received[0] == "I am <PERSON_1>."
    for index, text in enumerate(("Please continue.", "And then?"), start=1):
        _, events = post_message(api, text, conversation_id=conversation)
        assert received[index] == events["masked"]["sent_text"]
        assert "Assistant: Send the letter to <PERSON_2> <PERSON_1> <PERSON_3>." in received[index]
        assert all(word not in received[index] for word in ("Ada", "Dr.", "Morgan"))
        assert events["masked"]["history_turns"] == index


@pytest.mark.parametrize(
    ("message", "hidden"),
    [
        ("Écris à Hans Müller.", "User: Écris à <PERSON_1>."),
        # The variation selector of the emoji is a mark, but not part of the name after it.
        ("\u2764\ufe0fHans Müller", "User: \u2764\ufe0f<PERSON_1>\n"),
    ],
)
def test_a_value_found_later_is_hidden_in_the_earlier_turns(monkeypatch, api, llm, message, hidden):
    received, _ = llm
    # The model misses the name in the first message, and finds it in the second.
    monkeypatch.setattr(engine, "ask_model", lambda text: [])
    _, first = post_message(api, message)
    assert received[0] == message
    monkeypatch.setattr(engine, "ask_model", find_all(*NAMES))
    post_message(api, "Hans Müller habite où ?", conversation_id=first["read"]["conversation_id"])
    assert "Hans Müller" not in received[1]
    assert hidden in received[1]


def test_a_name_in_another_form_is_hidden_in_the_earlier_turns(monkeypatch, api, llm):
    """Issue #197: the earlier turns are masked again without the model. A name found later
    is hidden there in any Unicode form, and broken by a hyphen at a line end."""
    received, replies = llm
    monkeypatch.setattr(engine, "ask_model", lambda text: [])
    replies.append("Bonjour Zoe\u0301 Mor\u00adand.")
    _, first = post_message(api, "Écris à Zoe\u0301 Mo-\nrand.")
    assert received[0] == "Écris à Zoe\u0301 Mo-\nrand."
    monkeypatch.setattr(engine, "ask_model", find_all("Zoé Morand"))
    post_message(api, "Zoé Morand habite où ?", conversation_id=first["read"]["conversation_id"])
    assert "User: Écris à <PERSON_1>.\nAssistant: Bonjour <PERSON_1>." in received[1]
    assert all(word not in received[1] for word in ("Zo", "rand"))


def test_a_name_first_found_broken_at_a_line_end_is_hidden_joined_later(monkeypatch, api, llm):
    received, _ = llm
    monkeypatch.setattr(engine, "ask_model", find_all("Zoé Mo-\nrand"))
    _, first = post_message(
        api, "Voici la lettre.", files=[("a.txt", "Signé Zoé Mo-\nrand".encode())]
    )
    assert received[0] == "Voici la lettre.\n\nSigné <PERSON_1>"
    monkeypatch.setattr(engine, "ask_model", lambda text: [])
    _, second = post_message(
        api, "Écris à Zoé Morand.", conversation_id=first["read"]["conversation_id"]
    )
    assert second["masked"]["texts"] == ["Écris à <PERSON_1>."]
    assert "Morand" not in received[1]


def test_the_oldest_turns_are_left_out_first(monkeypatch, api, llm):
    received, _ = llm
    monkeypatch.setattr(chat, "MAX_SENT_CHARS", 160)
    _, first = post_message(api, "Premier message, assez long pour compter. " * 2)
    conversation = first["read"]["conversation_id"]
    post_message(api, "Deuxième message.", conversation_id=conversation)
    _, third = post_message(api, "Troisième.", conversation_id=conversation)
    assert third["masked"]["history_turns"] == 1
    assert third["masked"]["history_dropped"] == 1
    assert received[2] == third["masked"]["sent_text"]
    assert "Premier" not in received[2] and "Deuxième message." in received[2]
    assert len(received[2]) <= 160


def test_a_message_longer_than_the_limit_is_refused(api, llm):
    received, _ = llm
    _, events = post_message(api, "a" * (chat.MAX_SENT_CHARS + 1))
    assert events["error"]["stage"] == "read"
    assert "too long" in events["error"]["message"]
    assert received == []


def test_a_placeholder_from_a_left_out_turn_is_not_restored(monkeypatch, api, llm):
    received, replies = llm
    monkeypatch.setattr(chat, "MAX_SENT_CHARS", 120)
    _, first = post_message(api, "Je suis Marie Dupont, et voici une phrase assez longue.")
    conversation = first["read"]["conversation_id"]
    post_message(
        api, "Une autre question, assez longue aussi pour remplir.", conversation_id=conversation
    )
    replies.append("Rappel : <PERSON_1>.")
    _, third = post_message(api, "Qui suis-je ?", conversation_id=conversation)
    assert "<PERSON_1>" not in received[2]
    assert answer_text(third) == "Rappel : <PERSON_1>."
    assert third["answer"]["unknown"] == ["<PERSON_1>"]


def test_a_guessed_token_from_trimmed_history_does_not_become_a_reference(monkeypatch, api, llm):
    received, replies = llm
    monkeypatch.setattr(engine, "ask_model", find_all("Ada Sample"))
    _, first = post_message(api, "Ada Sample " + "x" * 13945)
    conversation = first["read"]["conversation_id"]
    invented = "Reference <PERSON_1>."
    replies.append(invented)
    _, second = post_message(api, "Give me a reference.", conversation_id=conversation)
    assert "<PERSON_1>" not in received[1]
    assert second["masked"]["history_dropped"] == 1
    assert second["masked"]["history_omitted_unknown"] == 0
    assert answer_text(second) == invented
    assert second["answer"]["unknown"] == ["<PERSON_1>"]

    def echo_reference(text):
        received.append(text)
        return invented

    monkeypatch.setattr(client, "ask_backend", echo_reference)
    _, third = post_message(api, "Repeat the reference.", conversation_id=conversation)
    assert received[2] == third["masked"]["sent_text"]
    assert "Reference <PERSON_1>." not in received[2]
    assert "<PERSON_1>" not in received[2]
    assert answer_text(third) == invented
    assert third["answer"]["unknown"] == ["<PERSON_1>"]
    assert third["masked"]["history_turns"] == 0
    assert third["masked"]["history_dropped"] == 1
    assert third["masked"]["history_omitted_unknown"] == 1
    reopened = api.get(f"/api/conversations/{conversation}").json()["turns"][2]
    assert reopened["history_dropped"] == reopened["history_omitted_unknown"] == 1


def test_reopening_a_conversation_preserves_sent_counts(api, llm):
    _, first = post_message(api, "x" * 13956)
    conversation = first["read"]["conversation_id"]
    _, second = post_message(api, "🙂 Continue.", conversation_id=conversation)
    turn = api.get(f"/api/conversations/{conversation}").json()["turns"][1]
    for key in ("chars_sent", "history_turns", "history_dropped"):
        assert turn[key] == second["masked"][key]
    assert (turn["chars_sent"], turn["history_turns"], turn["history_dropped"]) == (11, 0, 1)


def test_a_placeholder_typed_after_it_was_given_comes_back_as_typed(api, llm):
    received, replies = llm
    _, first = post_message(api, "Je suis Marie Dupont.")
    replies.append("<PERSON_2> veut dire <PERSON_1>, ou plutôt Marie.")
    _, second = post_message(
        api, "Que veut dire <PERSON_1> ?", conversation_id=first["read"]["conversation_id"]
    )
    assert second["masked"]["texts"] == ["Que veut dire <PERSON_2> ?"]
    assert answer_text(second) == "<PERSON_1> veut dire Marie Dupont, ou plutôt Marie."
    assert second["answer"]["unknown"] == []


def test_a_placeholder_typed_first_keeps_its_number(api, llm):
    received, replies = llm
    _, first = post_message(api, "Que veut dire <PERSON_1> ?")
    assert received[0] == "Que veut dire <PERSON_1> ?"
    replies.append("<PERSON_1> est un exemple, <PERSON_2> est vous.")
    _, second = post_message(
        api, "Je suis Marie Dupont.", conversation_id=first["read"]["conversation_id"]
    )
    assert second["masked"]["texts"] == ["Je suis <PERSON_2>."]
    assert answer_text(second) == "<PERSON_1> est un exemple, Marie Dupont est vous."
    assert second["answer"]["unknown"] == []


def test_a_new_conversation_does_not_see_another_ones_values(api, llm):
    received, replies = llm
    post_message(api, "Je suis Marie Dupont.")
    replies.append("Bonjour <PERSON_1>.")
    _, other = post_message(api, "Bonjour.")
    assert received[1] == "Bonjour."
    assert answer_text(other) == "Bonjour <PERSON_1>."
    assert other["answer"]["unknown"] == ["<PERSON_1>"]


def test_a_failed_message_leaves_the_placeholders_of_the_conversation(monkeypatch, api, llm):
    received, _ = llm
    _, first = post_message(api, "Je suis Marie Dupont.")
    conversation = first["read"]["conversation_id"]

    def down(text):
        raise OSError("backend down")

    monkeypatch.setattr(client, "ask_backend", down)
    post_message(api, "Et Hans Müller ?", conversation_id=conversation)
    monkeypatch.setattr(client, "ask_backend", lambda text: received.append(text) or "Oui.")
    _, third = post_message(api, "Et Léa Fontannaz ?", conversation_id=conversation)
    # Hans Müller's <PERSON_2> was never committed, so Léa gets it.
    assert third["masked"]["texts"] == ["Et <PERSON_2> ?"]


def test_highlights_stay_on_their_values_after_an_emoji(api, llm):
    _, events = post_message(api, "🙂 Bonjour Marie Dupont 🎉 et Hans Müller")
    segments = events["detected"]["sources"][0]["segments"]
    assert [segment.get("value") for segment in segments] == [
        None,
        "Marie Dupont",
        None,
        "Hans Müller",
    ]
    assert "".join(segment.get("text") or segment["value"] for segment in segments) == (
        "🙂 Bonjour Marie Dupont 🎉 et Hans Müller"
    )


def test_a_value_shared_by_the_prompt_and_a_file_is_one_value(api, llm):
    received, _ = llm
    _, events = post_message(
        api, "Lis le fichier de Marie Dupont.", files=[("note.txt", b"Marie Dupont, 1980")]
    )
    assert events["masked"]["texts"] == ["Lis le fichier de <PERSON_1>.", "<PERSON_1>, 1980"]
    assert events["detected"]["found"] == 1
    assert events["masked"]["by_type"] == {"PERSON": {"model": 1}}
    assert received == ["Lis le fichier de <PERSON_1>.\n\n<PERSON_1>, 1980"]
    assert "note.txt" not in received[0]


def test_a_name_split_over_two_lines_in_a_file_is_the_prompts_value(api, llm):
    received, replies = llm
    replies.append("<PERSON_1> a écrit la lettre.")
    _, events = post_message(
        api,
        "Résume la lettre de Marie Dupont.",
        files=[
            ("a.txt", b"Lettre de Marie\nDupont."),
            ("b.txt", "Signé Marie\u00a0Dupont".encode()),
        ],
    )
    assert received == [
        "Résume la lettre de <PERSON_1>.\n\nLettre de <PERSON_1>.\n\nSigné <PERSON_1>"
    ]
    assert events["detected"]["found"] == 1
    assert answer_text(events) == "Marie Dupont a écrit la lettre."


def test_a_name_split_in_a_file_keeps_its_placeholder_in_later_turns(monkeypatch, api, llm):
    received, replies = llm
    monkeypatch.setattr(engine, "ask_model", find_all("Marie\nDupont", *NAMES))
    replies += ["Merci.", "Bonjour <PERSON_1> et <PERSON_2>."]
    _, first = post_message(
        api, "Voici la lettre.", files=[("a.txt", "Signé Marie\nDupont".encode())]
    )
    assert received[0] == "Voici la lettre.\n\nSigné <PERSON_1>"
    conversation = first["read"]["conversation_id"]
    _, second = post_message(
        api, "Écris à Marie Dupont et à Hans Müller.", conversation_id=conversation
    )
    assert second["masked"]["texts"] == ["Écris à <PERSON_1> et à <PERSON_2>."]
    assert "Marie" not in received[1] and "Hans" not in received[1]
    assert answer_text(second) == "Bonjour Marie Dupont et Hans Müller."


def test_one_message_calls_the_model_once_per_text(monkeypatch, api, llm):
    calls = []
    detect = find_all(*NAMES)
    monkeypatch.setattr(engine, "ask_model", lambda text: calls.append(text) or detect(text))
    _, events = post_message(api, "Marie Dupont", files=[("a.txt", b"Hans Muller")])
    # Two texts before the answer, then one more for the answer itself (masked for later).
    assert events["detected"]["model_calls"] == 2
    assert calls[:2] == ["Marie Dupont", "Hans Muller"]
    assert len(calls) == 3


def test_a_comment_is_masked_with_the_conversation_and_new_values(api, llm):
    _, events = post_message(api, "Je suis Marie Dupont.")
    response_id = events["answer"]["response_id"]
    preview = api.post(
        "/api/feedback/preview",
        json={"response_id": response_id, "comment": "Marie Dupont et Hans Müller, 079 123 45 67"},
    ).json()
    assert preview["text"] == "<PERSON_1> et <PERSON_2>, <PHONE_1>"
    assert [s.get("placeholder") for s in preview["segments"]] == [
        "<PERSON_1>",
        None,
        "<PERSON_2>",
        None,
        "<PHONE_1>",
    ]


def test_a_comment_that_cannot_be_masked_is_not_saved(monkeypatch, api, llm):
    import json

    from pii_pseudonymizer.feedback import FEEDBACK_FILE

    _, events = post_message(api, "Je suis Marie Dupont.")

    def down(text):
        raise RuntimeError("model down")

    monkeypatch.setattr(engine, "ask_model", down)
    reply = api.post(
        "/api/feedback",
        json={
            "response_id": events["answer"]["response_id"],
            "rating": "down",
            "reasons": ["too_slow"],
            "comment": "Signé Hans Müller",
        },
    ).json()
    assert not reply["comment_saved"]
    assert reply["note"].startswith("Your thumb was saved, but not your comment")
    record = json.loads(FEEDBACK_FILE.read_text(encoding="utf-8"))
    assert (record["rating"], record["reasons"], record["comment"]) == ("down", ["too_slow"], None)
    assert "Hans" not in FEEDBACK_FILE.read_text(encoding="utf-8")
