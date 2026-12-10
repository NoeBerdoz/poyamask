import json
from hashlib import sha256
from unittest.mock import Mock

import pytest

from pii_pseudonymizer import baselines, engine
from pii_pseudonymizer.baselines import GLINER2_LABELS
from pii_pseudonymizer.engine import CHUNK_WORDS, detect, pseudonymize, restore
from pii_pseudonymizer.model_identity import ModelArchiveError
from pii_pseudonymizer.spans import Span
from pii_pseudonymizer.teacher_labels import POLICY31, TARGETS


@pytest.fixture
def model(monkeypatch):
    """Replace the local model: the fake model finds the given pairs when they are in the text."""

    def install(*pairs):
        calls = []

        def ask_model(text):
            calls.append(text)
            return [
                Span(text.index(value), text.index(value) + len(value), label)
                for label, value in pairs
                if value in text
            ]

        monkeypatch.setattr(engine, "ask_model", ask_model)
        return calls

    install()
    return install


@pytest.mark.parametrize(
    ("value", "placeholder"),
    [
        ("756.1234.5678.97", "<AVS_1>"),
        ("7561234567897", "<AVS_1>"),
        ("CH93 0076 2011 6238 5295 7", "<IBAN_1>"),
        ("CH9300762011623852957", "<IBAN_1>"),
        ("marie.dupont@example.ch", "<EMAIL_1>"),
        ("+41 79 123 45 67", "<PHONE_1>"),
        ("0041 79 123 45 67", "<PHONE_1>"),
        ("+41 (0)79 123 45 67", "<PHONE_1>"),
        ("079 123 45 67", "<PHONE_1>"),
        ("079/123 45 67", "<PHONE_1>"),
        ("0041791234567", "<PHONE_1>"),
        ("756-1234-5678-97", "<AVS_1>"),
        ("ch93 0076 2011 6238 5295 7", "<IBAN_1>"),
    ],
)
def test_regex_rules_mask_the_whole_value(model, value, placeholder):
    results, mapping = pseudonymize([f"Mon identifiant: {value}, merci."])
    assert results == [f"Mon identifiant: {placeholder}, merci."]
    assert mapping == {placeholder: value}


@pytest.mark.parametrize(
    "text",
    [
        "Trie la liste de 1200 éléments, version 3.13, le 12 mars.",
        "build 0012345678 failed",
        "order 00123456789 shipped",
        "request 4f1c2d3e-0000-1111-2222-333344445555 timed out",
        "request 9b2e0041-7912-3456-7890-abcdef012345 timed out",
        "product code AB12CDEF34GH",
    ],
)
def test_text_without_personal_data_is_unchanged(model, text):
    assert pseudonymize([text]) == ([text], {})


def test_same_value_gets_the_same_placeholder_in_every_text(model):
    model(("PERSON", "Marie Dupont"), ("PERSON", "Hans Müller"))
    results, mapping = pseudonymize(["Marie Dupont et Hans Müller", "Marie Dupont, encore"])
    assert results == ["<PERSON_1> et <PERSON_2>", "<PERSON_1>, encore"]
    assert mapping == {"<PERSON_1>": "Marie Dupont", "<PERSON_2>": "Hans Müller"}


def test_value_found_in_one_text_is_hidden_in_the_others(model):
    model(("PERSON", "Dupont"))
    results, _ = pseudonymize(["Madame Dupont", "DUPONT a appelé"])
    assert results == ["Madame <PERSON_1>", "<PERSON_2> a appelé"]


def test_value_broken_over_two_lines_is_one_value(model):
    """Found across the line break (issue #31), and one person for the LLM: both forms get one
    placeholder, restored on one line."""
    model(("PERSON", "Marie Dupont"))
    results, mapping = pseudonymize(["Marie\nDupont et Marie Dupont"])
    assert results == ["<PERSON_1> et <PERSON_1>"]
    assert mapping == {"<PERSON_1>": "Marie Dupont"}


@pytest.mark.parametrize(
    "split",
    ["Marie\nDupont", "Marie \n Dupont", "Marie\tDupont", "Marie\u00a0Dupont", "Marie  Dupont"],
)
def test_any_white_space_inside_a_value_gives_one_placeholder(model, split):
    model(("PERSON", "Marie Dupont"))
    results, mapping = pseudonymize([f"{split} écrit. Marie Dupont répond.", f"Signé {split}"])
    assert results == ["<PERSON_1> écrit. <PERSON_1> répond.", "Signé <PERSON_1>"]
    assert mapping == {"<PERSON_1>": "Marie Dupont"}


def test_the_first_form_seen_is_restored_with_one_space(model):
    model(("PERSON", "Zoé Morand"))
    results, mapping = pseudonymize(["Patiente Zoé\r\nMorand, puis Zoé Morand."])
    assert results == ["Patiente <PERSON_1>, puis <PERSON_1>."]
    assert restore("Bonjour <PERSON_1>.", mapping, results) == ("Bonjour Zoé Morand.", [])


def test_different_names_and_cases_keep_their_own_placeholders(model):
    model(("PERSON", "Marie Dupont"), ("PERSON", "Marie Dupond"))
    results, mapping = pseudonymize(["Marie\nDupont, Marie Dupond, MARIE  DUPONT et Marie Dupont."])
    assert results == ["<PERSON_1>, <PERSON_2>, <PERSON_3> et <PERSON_1>."]
    assert mapping == {
        "<PERSON_1>": "Marie Dupont",
        "<PERSON_2>": "Marie Dupond",
        "<PERSON_3>": "MARIE DUPONT",
    }


@pytest.mark.parametrize("label", ["SECRET", "USERNAME"])
def test_a_password_keeps_its_exact_spaces(model, label):
    model((label, "maple  fern"), (label, "maple fern"))
    texts, mapping = pseudonymize(["Ancien: maple  fern. Nouveau: maple fern."])
    assert texts == [f"Ancien: <{label}_1>. Nouveau: <{label}_2>."]
    assert mapping == {f"<{label}_1>": "maple  fern", f"<{label}_2>": "maple fern"}
    assert restore(f"<{label}_1> puis <{label}_2>", mapping, texts) == (
        "maple  fern puis maple fern",
        [],
    )


def test_pseudonymize_then_restore_gives_back_the_text_with_one_space(model):
    model(("PERSON", "Marie Dupont"))
    text = "Marie\nDupont, MARIE  DUPONT et Marie Dupont, Marie Dupont."
    texts, mapping = pseudonymize([text])
    assert texts == ["<PERSON_1>, <PERSON_2> et <PERSON_1>, <PERSON_1>."]
    assert restore(texts[0], mapping, texts) == (
        "Marie Dupont, MARIE DUPONT et Marie Dupont, Marie Dupont.",
        [],
    )


def test_same_text_under_two_labels_gets_two_placeholders(monkeypatch):
    spans = [Span(0, 4, "PERSON"), Span(8, 12, "HEALTH")]
    monkeypatch.setattr(engine, "_detect", lambda texts: [spans])
    texts, mapping = pseudonymize(["Rose et Rose"])
    assert texts == ["<PERSON_1> et <HEALTH_1>"]
    assert mapping == {"<PERSON_1>": "Rose", "<HEALTH_1>": "Rose"}


def test_overlapping_values_leave_nothing_visible(model):
    model(("ADDRESS", "Rue de Lausanne 12"), ("PERSON", "Lausanne 12, Fribourg"))
    results, _ = pseudonymize(["Rue de Lausanne 12, Fribourg."])
    assert results == ["<ADDRESS_1>."]


def test_regex_wins_over_the_model_on_the_same_value(model):
    model(("PERSON", "marie@example.ch"))
    assert pseudonymize(["marie@example.ch"])[0] == ["<EMAIL_1>"]


def test_one_character_value_is_hidden_only_where_the_model_found_it(monkeypatch):
    """A PIN of one digit, found by the real model, stayed readable (issue #66)."""
    text = "PIN: 4, 4 pages"
    monkeypatch.setattr(engine, "ask_model", lambda _: [Span(5, 6, "SECRET")])
    assert pseudonymize([text]) == (["PIN: <SECRET_1>, 4 pages"], {"<SECRET_1>": "4"})


def test_value_inside_a_word_is_hidden_where_the_model_found_it(monkeypatch):
    monkeypatch.setattr(engine, "ask_model", lambda _: [Span(0, 4, "PERSON")])
    assert pseudonymize(["JeanCH57"])[0] == ["<PERSON_1>CH57"]


def test_hyphen_and_space_are_interchangeable_in_a_name(monkeypatch):
    monkeypatch.setattr(engine, "ask_model", lambda _: [Span(0, 15, "PERSON")])
    assert pseudonymize(["Jean Luc Rochat, Jean-Luc Rochat"])[0] == ["<PERSON_1>, <PERSON_2>"]


def test_a_value_truncated_by_a_chunk_edge_is_hidden_whole(monkeypatch):
    """The first chunk gives the start of the value, the next one gives it whole."""
    value = "Rue de la Gare 12"
    text = "x " * (CHUNK_WORDS - 3) + value

    def ask_model(chunk):
        start = chunk.find("Rue")
        return [Span(start, len(chunk), "ADDRESS")]

    monkeypatch.setattr(engine, "ask_model", ask_model)
    assert pseudonymize([text]) == (
        ["x " * (CHUNK_WORDS - 3) + "<ADDRESS_1>"],
        {"<ADDRESS_1>": value},
    )


def test_value_is_not_matched_inside_a_word(model):
    model(("PERSON", "Ana"))
    assert pseudonymize(["Ana lit Banana"])[0] == ["<PERSON_1> lit Banana"]


def test_long_text_reaches_the_model_whole_and_in_chunks(model):
    calls = model(("PERSON", "Marie Dupont"))
    text = "x, " * CHUNK_WORDS + "Marie Dupont"
    assert pseudonymize([text])[0] == ["x, " * CHUNK_WORDS + "<PERSON_1>"]
    assert len(calls) > 1
    assert max(len(engine._WORD.findall(call)) for call in calls) <= CHUNK_WORDS


@pytest.mark.parametrize("before", range(CHUNK_WORDS - 6, CHUNK_WORDS + 3))
def test_value_on_a_chunk_edge_is_whole_in_one_chunk(model, before):
    value = "12 Rue de la Gare"
    calls = model()
    pseudonymize(["x " * before + value + " y" * CHUNK_WORDS])
    assert any(value in call for call in calls)


@pytest.mark.parametrize(("words", "chunks"), [(0, 0), (1, 1), (384, 1), (385, 2), (705, 3)])
def test_every_word_reaches_the_model_without_a_useless_call(model, words, chunks):
    calls = model()
    pseudonymize([" ".join(f"w{i}" for i in range(words))])
    assert len(calls) == chunks
    assert {word for call in calls for word in call.split()} == {f"w{i}" for i in range(words)}


def test_no_word_is_cut_by_a_chunk_edge(model):
    calls = model()
    pseudonymize(["Marie Dupont " * CHUNK_WORDS])
    assert {word for call in calls for word in call.split()} == {"Marie", "Dupont"}


def test_model_failure_is_not_hidden(monkeypatch):
    def ask_model(_):
        raise OSError("connection refused")

    monkeypatch.setattr(engine, "ask_model", ask_model)
    with pytest.raises(OSError):
        pseudonymize(["marie@example.ch"])


def test_placeholder_already_in_the_input_is_never_given_to_a_value(model):
    model(("PERSON", "Marie Dupont"))
    text = "Marie Dupont a lu la note sur <PERSON_1>, person_2 et <PERSON-3>."
    results, mapping = pseudonymize([text])
    assert results == ["<PERSON_4> a lu la note sur <PERSON_1>, person_2 et <PERSON-3>."]
    assert mapping == {"<PERSON_4>": "Marie Dupont"}


def test_detect_returns_the_spans_of_the_model_and_the_rules(model):
    model(("PERSON", "Marie Dupont"))
    text = "Marie Dupont, marie@example.ch, 079 123 45 67"
    spans = detect(text)
    assert spans == [Span(0, 12, "PERSON"), Span(14, 30, "EMAIL"), Span(32, 45, "PHONE")]
    assert [text[s.start : s.end] for s in spans] == [
        "Marie Dupont",
        "marie@example.ch",
        "079 123 45 67",
    ]


def test_detect_merges_overlapping_values_into_one_span(model):
    model(("PERSON", "Marie Dupont"), ("ADDRESS", "Dupont marie"))
    assert detect("Marie Dupont marie@example.ch") == [Span(0, 29, "PERSON")]


# Outputs of pseudonymize() recorded before detect() was split from it: they must not change.
LONG = "x " * CHUNK_WORDS + "Marie Dupont prend de l'insuline. " + "y " * CHUNK_WORDS
FIXED_CASES = [
    (
        [("PERSON", "Marie Dupont"), ("PERSON", "Hans Müller")],
        [
            "Marie Dupont a écrit à Hans Müller, puis Marie Dupont a rappelé.",
            "MARIE DUPONT et Hans Müller, encore Hans Müller.",
        ],
        (
            [
                "<PERSON_1> a écrit à <PERSON_2>, puis <PERSON_1> a rappelé.",
                "<PERSON_3> et <PERSON_2>, encore <PERSON_2>.",
            ],
            {
                "<PERSON_1>": "Marie Dupont",
                "<PERSON_2>": "Hans Müller",
                "<PERSON_3>": "MARIE DUPONT",
            },
        ),
    ),
    (
        [("PERSON", "Marie Dupont"), ("ADDRESS", "Dupont marie")],
        ["Contact: Marie Dupont marie@example.ch, 079 123 45 67 Marie Dupont."],
        (
            ["Contact: <PERSON_1>, <PHONE_1> <PERSON_2>."],
            {
                "<PERSON_1>": "Marie Dupont marie@example.ch",
                "<PHONE_1>": "079 123 45 67",
                "<PERSON_2>": "Marie Dupont",
            },
        ),
    ),
    (
        [("PERSON", "Marie Dupont"), ("HEALTH", "insuline")],
        [LONG + "Marie Dupont, +41 79 123 45 67."],
        (
            [
                "x " * CHUNK_WORDS
                + "<PERSON_1> prend de l'<HEALTH_1>. "
                + "y " * CHUNK_WORDS
                + "<PERSON_1>, <PHONE_1>."
            ],
            {
                "<PERSON_1>": "Marie Dupont",
                "<HEALTH_1>": "insuline",
                "<PHONE_1>": "+41 79 123 45 67",
            },
        ),
    ),
]


@pytest.mark.parametrize(("pairs", "texts", "expected"), FIXED_CASES)
def test_pseudonymize_output_is_unchanged_on_fixed_examples(model, pairs, texts, expected):
    model(*pairs)
    assert pseudonymize(texts) == expected


MAPPING = {"<PERSON_1>": "Marie Dupont", "<PERSON_2>": "Hans Müller", "<EMAIL_1>": "m@example.ch"}


def test_every_placeholder_comes_back_to_exactly_its_value():
    response, unknown = restore("<PERSON_1>, <PERSON_2>: <EMAIL_1>. <PERSON_1>!", MAPPING, [])
    assert response == "Marie Dupont, Hans Müller: m@example.ch. Marie Dupont!"
    assert unknown == []


@pytest.mark.parametrize(
    "token",
    [
        "<PERSON_3>",
        "PERSON_1",
        "<person_1>",
        "<PERSON_1",
        "[PERSON_2]",
        "<PERSON-1>",
        "<PERSON 1>",
        "< PERSON_1 >",
        "<email-1>",
    ],
)
def test_unknown_or_changed_placeholder_is_shown_as_it_is_and_reported(token):
    response, unknown = restore(f"Bonjour {token}.", MAPPING, [])
    assert response == f"Bonjour {token}."
    assert unknown == [token.strip("[]")]


def test_placeholder_written_by_the_user_is_kept_without_warning():
    """The input already had <PERSON_1>, so pseudonymize gave the real name <PERSON_2>."""
    sent = ["<PERSON_2> a lu la note sur <PERSON_1>."]
    response, unknown = restore("<PERSON_2> parle de <PERSON_1>.", {"<PERSON_2>": "Marie"}, sent)
    assert response == "Marie parle de <PERSON_1>."
    assert unknown == []


@pytest.mark.parametrize("text", ["phone 1", "Person 2 of 3", "EMAIL-1"])
def test_ordinary_text_is_not_taken_for_a_damaged_placeholder(text):
    assert restore(text, MAPPING, []) == (text, [])


def test_damaged_placeholder_written_by_the_user_is_kept_without_warning():
    sent = ["<PERSON_2> a lu la note sur <PERSON-1>."]
    response, unknown = restore("<PERSON_2> parle de <PERSON-1>.", {"<PERSON_2>": "Marie"}, sent)
    assert response == "Marie parle de <PERSON-1>."
    assert unknown == []


def test_value_that_looks_like_a_placeholder_is_not_replaced_in_turn():
    response, _ = restore("<PERSON_1>", {"<PERSON_1>": "<PERSON_2>", "<PERSON_2>": "Hans"}, [])
    assert response == "<PERSON_2>"


def test_pseudonymize_then_restore_gives_back_the_real_values(model):
    model(("PERSON", "Marie Dupont"))
    texts, mapping = pseudonymize(["Marie Dupont, marie@example.ch, 079 123 45 67"])
    assert restore(texts[0], mapping, texts) == (
        "Marie Dupont, marie@example.ch, 079 123 45 67",
        [],
    )


@pytest.mark.parametrize("label", sorted({*GLINER2_LABELS, *TARGETS}))
def test_every_model_label_gets_a_placeholder_that_restore_finds(label):
    token = f"<{engine.PLACEHOLDER_TYPES[label]}_1>"
    assert restore(f"Bonjour {token}.", {token: "Marie"}, []) == ("Bonjour Marie.", [])


@pytest.mark.parametrize("label", engine.RULE_LABELS)
def test_every_rule_label_gets_a_placeholder_that_restore_finds(label):
    token = f"<{label}_1>"
    assert restore(token, {token: "x"}, []) == ("x", [])


class FakeDetector:
    def detect(self, text):
        return [Span(0, 5, "first_name"), Span(6, 12, "last_name"), Span(16, 20, "city")]


def test_model_labels_become_placeholder_types(monkeypatch):
    monkeypatch.setattr(engine, "_model", FakeDetector)
    assert pseudonymize(["Marie Dupont de Sion."])[0] == ["<PERSON_1> <PERSON_2> de <ADDRESS_1>."]


@pytest.fixture
def no_loaded_model(monkeypatch):
    engine._model.cache_clear()
    yield
    engine._model.cache_clear()


def test_nothing_is_pseudonymized_without_a_model_folder(monkeypatch, no_loaded_model):
    monkeypatch.setattr(engine, "MODEL_DIR", "")
    with pytest.raises(FileNotFoundError, match="PII_MODEL_DIR"):
        pseudonymize(["marie@example.ch"])


def test_a_missing_model_folder_raises(monkeypatch, tmp_path, no_loaded_model):
    monkeypatch.setattr(engine, "MODEL_DIR", str(tmp_path / "missing"))
    with pytest.raises(FileNotFoundError):
        pseudonymize(["marie@example.ch"])


def test_a_model_with_an_unknown_label_does_not_load(tmp_path):
    (tmp_path / "labels.json").write_text(json.dumps(["first_name", "shoe_size"]))
    with pytest.raises(ValueError, match="shoe_size"):
        engine.load_model(tmp_path)


@pytest.fixture
def detector_loader(monkeypatch):
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    loader = Mock()
    monkeypatch.setattr(baselines, "Gliner2Detector", loader)
    return loader


def test_published_model_uses_published_labels(tmp_path, monkeypatch, detector_loader):
    weights = b"published weights"
    (tmp_path / "model.safetensors").write_bytes(weights)
    monkeypatch.setattr(baselines, "GLINER2_WEIGHTS_SIZE", len(weights))
    monkeypatch.setattr(baselines, "GLINER2_WEIGHTS_SHA256", sha256(weights).hexdigest())

    engine.load_model(tmp_path)

    assert detector_loader.call_args.kwargs["_operating_point"].prompts == tuple(GLINER2_LABELS)


def test_checkpoint_uses_packaged_labels(tmp_path, detector_loader):
    labels = ["title", "first_name"]
    (tmp_path / "labels.json").write_text(json.dumps(labels))

    engine.load_model(tmp_path)

    assert detector_loader.call_args.kwargs["_operating_point"].prompts == tuple(labels)


def test_checkpoint_without_packaged_labels_uses_training_labels(
    tmp_path, monkeypatch, detector_loader
):
    model_dir = tmp_path / "gliner2-pii"
    model_dir.mkdir()
    weights = b"fine-tuned weights"
    (model_dir / "model.safetensors").write_bytes(weights)
    monkeypatch.setattr(baselines, "GLINER2_WEIGHTS_SIZE", len(weights))

    engine.load_model(model_dir)

    assert detector_loader.call_args.kwargs["_operating_point"].prompts == tuple(TARGETS)


def test_mask_gives_the_spans_of_the_same_pass_as_detect(model):
    calls = model(("PERSON", "Marie Dupont"))
    texts = ["Marie Dupont, marie@example.ch", "Lettre de Marie Dupont"]
    masked = engine.mask(texts)
    assert masked.model_calls == len(calls) == 2
    assert masked.texts == pseudonymize(texts)[0]
    for text, out, spans in zip(texts, masked.texts, masked.spans, strict=True):
        assert [(s.start, s.end, s.label) for s in spans] == [
            (s.start, s.end, s.label) for s in detect(text)
        ]
        # Each placeholder stands where its value stood.
        position = shift = 0
        for span in spans:
            position = span.start + shift
            assert out[position : position + len(span.placeholder)] == span.placeholder
            shift += len(span.placeholder) - (span.end - span.start)
    assert [(s.placeholder, s.by) for s in masked.spans[0]] == [
        ("<PERSON_1>", "model"),
        ("<EMAIL_1>", "rule"),
    ]


def test_a_value_found_by_a_rule_and_the_model_counts_as_a_rule(model):
    model(("EMAIL", "marie@example.ch"))
    [span] = engine.mask(["marie@example.ch"]).spans[0]
    assert (span.label, span.by) == ("EMAIL", "rule")


def test_mask_counts_one_model_call_per_chunk(model):
    calls = model()
    masked = engine.mask([" ".join(["mot"] * (CHUNK_WORDS + 10))])
    assert masked.model_calls == len(calls) == 2


def test_a_conversation_keeps_its_placeholders_and_numbers(model):
    model(("PERSON", "Marie Dupont"), ("PERSON", "Hans Müller"))
    first = engine.mask(["Marie Dupont"])
    second = engine.mask(["Hans Müller écrit à marie dupont"], first.mapping, first.reserved)
    assert second.texts == ["<PERSON_2> écrit à <PERSON_3>"]
    assert second.mapping == {
        "<PERSON_1>": "Marie Dupont",
        "<PERSON_2>": "Hans Müller",
        "<PERSON_3>": "marie dupont",
    }
    # A value of an earlier message is searched without the model.
    again = engine.mask(["Bonjour Marie Dupont"], second.mapping, use_model=False)
    assert again.texts == ["Bonjour <PERSON_1>"]
    assert again.model_calls == 0


def test_a_split_value_keeps_the_placeholder_of_an_earlier_message(model):
    model(("PERSON", "Zoé Morand"))
    first = engine.mask(["Écris à Zoé Morand."])
    model()  # the model misses the name now: the search of the earlier value finds it
    second = engine.mask(
        ["Lettre de Zoé\nMorand", "Zoé \u00a0Morand"], first.mapping, first.reserved
    )
    assert second.texts == ["Lettre de <PERSON_1>", "<PERSON_1>"]
    assert second.mapping == {"<PERSON_1>": "Zoé Morand"}


def test_an_earlier_split_value_is_one_value_with_the_one_line_form(model):
    model(("PERSON", "Zoé\nMorand"), ("PERSON", "Zoé Morand"))
    first = engine.mask(["Lettre de Zoé\nMorand"])
    second = engine.mask(["Et Zoé Morand ?"], first.mapping, first.reserved)
    assert first.mapping == second.mapping == {"<PERSON_1>": "Zoé Morand"}
    assert second.texts == ["Et <PERSON_1> ?"]


def test_a_mapping_of_an_earlier_version_keeps_each_spelling_and_picks_the_first(model):
    """An earlier version gave "Zoé\\nMorand" and "Zoé Morand" two placeholders. Each keeps
    its own, and a new spelling gets the one given first."""
    known = {"<PERSON_1>": "Zoé\nMorand", "<PERSON_2>": "Zoé Morand"}
    masked = engine.mask(
        ["Zoé\nMorand", "Zoé Morand", "Zoé\tMorand"], known, {"PERSON_2"}, use_model=False
    )
    assert masked.texts == ["<PERSON_1>", "<PERSON_2>", "<PERSON_1>"]
    assert masked.mapping == known


def test_a_placeholder_typed_after_it_was_given_is_replaced_too(model):
    model(("PERSON", "Marie Dupont"))
    first = engine.mask(["Marie Dupont"])
    second = engine.mask(["Que veut dire <PERSON_1> ?"], first.mapping, first.reserved)
    assert second.texts == ["Que veut dire <PERSON_2> ?"]
    restored, unknown = restore("<PERSON_2> et <PERSON_1>", second.mapping, second.texts)
    assert (restored, unknown) == ("<PERSON_1> et Marie Dupont", [])


def test_a_placeholder_typed_first_reserves_its_number(model):
    model(("PERSON", "Marie Dupont"))
    first = engine.mask(["Que veut dire <PERSON_1> ?"])
    assert first.texts == ["Que veut dire <PERSON_1> ?"] and first.mapping == {}
    second = engine.mask(["Marie Dupont"], first.mapping, first.reserved)
    assert second.texts == ["<PERSON_2>"]
    assert restore("<PERSON_1>, <PERSON_2>", second.mapping, ["<PERSON_1>"]) == (
        "<PERSON_1>, Marie Dupont",
        [],
    )


def test_keep_issued_leaves_the_placeholders_of_masked_text(model):
    model(("PERSON", "Léa"), ("PERSON", "PERSON"))
    first = engine.mask(["Léa"])
    answer = engine.mask(["Bonjour <PERSON_1>, et Léa."], first.mapping, keep_issued=True)
    assert answer.texts == ["Bonjour <PERSON_1>, et <PERSON_1>."]


# Issue #197: a known value written in another Unicode form or broken inside a word. The
# history pass searches the values of earlier messages without the model, so this search
# alone keeps them from the LLM. The escapes spell out the decomposed letters.
@pytest.mark.parametrize(
    "form",
    [
        "Zoe\u0301 Morand",  # é as e and a combining acute accent
        "Zoé Mo-\nrand",  # a word broken by a hyphen at a line end
        "Zoé Mo-\r\nrand",
        "Zoé Mor\u00adand",  # a soft hyphen
        "Zoe\u0301 Mo-\nrand",
    ],
)
def test_a_known_value_is_found_in_another_form(form):
    text = f"🙂 Lettre de {form}, merci."
    known = {"<PERSON_1>": "Zoé Morand"}
    masked = engine.mask([text], known, use_model=False)
    assert masked.texts == ["🙂 Lettre de <PERSON_1>, merci."]
    assert masked.mapping == known
    # The offsets point into the original text, which the page highlights.
    [span] = masked.spans[0]
    assert text[span.start : span.end] == form


@pytest.mark.parametrize(
    ("value", "text"),
    [
        ("Nguy\u1ec5n", "Nguy\u00ea\u0303n"),  # one letter, and two code points
        ("Nguy\u00ea\u0303n", "Nguy\u1ec5n"),
        ("Nguy\u1ec5n", "Nguye\u0302\u0303n"),
    ],
)
def test_a_known_value_is_found_in_a_canonically_equivalent_form(value, text):
    masked = engine.mask([f"Chez {text}."], {"<PERSON_1>": value}, use_model=False)
    assert masked.texts == ["Chez <PERSON_1>."]
    assert masked.mapping == {"<PERSON_1>": value}


def test_marks_in_another_order_are_another_letter():
    """A tilde then a circumflex on e is not the ễ of Nguyễn: Unicode keeps their order."""
    text = "Chez Nguye\u0303\u0302n."
    assert engine.mask([text], {"<PERSON_1>": "Nguy\u1ec5n"}, use_model=False).texts == [text]


def test_a_value_first_found_broken_over_two_lines_is_found_joined(model):
    """The model found "Zoé Mo-\\nrand", stored as "Zoé Mo- rand": a later "Zoé Morand" on
    one line is the same value, and the same placeholder."""
    model(("PERSON", "Zoé Mo-\nrand"))
    first = engine.mask(["Lettre de Zoé Mo-\nrand"])
    assert first.texts == ["Lettre de <PERSON_1>"]
    assert first.mapping == {"<PERSON_1>": "Zoé Mo- rand"}
    second = engine.mask(
        ["Et Zoé Morand ?", "Zoé Mo-\nrand", "Zoé Mo-rand"],
        first.mapping,
        first.reserved,
        use_model=False,
    )
    # A hyphen inside a line may belong to the name: hidden, with a placeholder of its own.
    assert second.texts == ["Et <PERSON_1> ?", "<PERSON_1>", "<PERSON_2>"]
    assert second.mapping == {"<PERSON_1>": "Zoé Mo- rand", "<PERSON_2>": "Zoé Mo-rand"}


def test_a_value_found_in_one_text_is_found_decomposed_in_another(model):
    model(("PERSON", "Zoé Morand"))
    texts, mapping = pseudonymize(["Zoé Morand écrit.", "Signé Zoe\u0301 Mo-\nrand"])
    assert texts == ["<PERSON_1> écrit.", "Signé <PERSON_1>"]
    assert mapping == {"<PERSON_1>": "Zoé Morand"}


@pytest.mark.parametrize(
    "text",
    [
        "c\u00f4t\u00e9",  # côté, composed
        "co\u0302te\u0301",  # côté, decomposed
        "co\u0331te\u0301",  # a mark that composes with nothing stays with its letter
        "C\u00d4T\u00c9 et co\u0302te\u0301s",
        "te\u0301\u0331",  # a mark after the value belongs to its last letter
    ],
)
def test_the_end_of_an_ordinary_word_is_never_masked(text):
    """With "Té" known, a first attempt at issue #197 masked côté written decomposed as
    "cô<PERSON_2>": the mark before the t passed the whole-word check."""
    masked = engine.mask([text], {"<PERSON_1>": "Té"}, use_model=False)
    assert masked.texts == [text]


def test_a_two_letter_value_is_still_found_alone():
    text = "Té, Te\u0301 et c\u00f4t\u00e9."
    masked = engine.mask([text], {"<PERSON_1>": "Té"}, use_model=False)
    assert masked.texts == ["<PERSON_1>, <PERSON_1> et c\u00f4t\u00e9."]


@pytest.mark.parametrize(
    "text",
    [
        "Mariette",
        "mari\u00e9",  # marié, composed
        "marie\u0301",  # marié, decomposed
        "Marie\u0331",
        "AnnaMarie",
        "Mari\u00adette",  # Mariette with a soft hyphen
        "Marie\u00adtte",
        "Mari-\nette",
        "Ma-\nriette",
    ],
)
def test_an_ordinary_word_that_holds_a_known_value_stays_whole(text):
    masked = engine.mask([f"Voir {text} demain."], {"<PERSON_1>": "Marie"}, use_model=False)
    assert masked.texts == [f"Voir {text} demain."]


@pytest.mark.parametrize(
    ("text", "masked_text"),
    [
        ("(Marie), «Marie» et Marie.", "(<PERSON_1>), «<PERSON_1>» et <PERSON_1>."),
        ("Ma-\nrie: oui", "<PERSON_1>: oui"),
        ("Ma\u00adrie!", "<PERSON_1>!"),
        ("Marie-Claire", "<PERSON_1>-Claire"),
        ("marie et MARIE", "<PERSON_2> et <PERSON_3>"),
    ],
)
def test_a_known_value_next_to_punctuation_or_in_another_case(text, masked_text):
    """Punctuation ends a word as before, and another case still gets its own placeholder."""
    masked = engine.mask([text], {"<PERSON_1>": "Marie"}, use_model=False)
    assert masked.texts == [masked_text]


@pytest.mark.parametrize(
    ("known", "text", "masked_text", "found"),
    [
        # The variation selector of the heart is a mark, but it follows no letter: it is not
        # part of the name after it.
        ("Émile", "\u2764\ufe0fÉmile", "\u2764\ufe0f<PERSON_1>", "Émile"),
        ("Émile", "Émile\u2764\ufe0f", "<PERSON_1>\u2764\ufe0f", "Émile"),
        # A soft hyphen joins two parts of a word, but alone it does not go on with the word.
        ("Marie", "Marie\u00ad.", "<PERSON_1>\u00ad.", "Marie"),
        ("Marie", "\u00adMarie", "\u00ad<PERSON_1>", "Marie"),
        # A value first found broken at a line end, then broken by a soft hyphen.
        ("Zoé Mo- rand", "Zoé Mo\u00adrand", "<PERSON_1>", "Zoé Mo\u00adrand"),
        # A Hangul vowel after an emoji, in a text that is not in NFC: the emoji stays outside.
        ("\u1161라", "\U0001f642\u1161라 e\u0301", "\U0001f642<PERSON_1> e\u0301", "\u1161라"),
    ],
)
def test_the_signs_next_to_a_known_value_stay_outside_it(known, text, masked_text, found):
    masked = engine.mask([text], {"<PERSON_1>": known}, use_model=False)
    assert masked.texts == [masked_text]
    [span] = masked.spans[0]
    assert text[span.start : span.end] == found


def test_a_known_value_is_found_in_its_case_that_nfc_would_change():
    """NFC writes "I" and a combining dot as "İ", which no longer matches the "i" and dot of
    the value: the text as it is written still matches, ignoring the case."""
    text = "Chez I\u0307pek."
    masked = engine.mask([text], {"<PERSON_1>": "i\u0307pek"}, use_model=False)
    assert masked.texts == ["Chez <PERSON_2>."]
    assert masked.mapping == {"<PERSON_1>": "i\u0307pek", "<PERSON_2>": "I\u0307pek"}


@pytest.mark.parametrize("known", ["Th\u01a1", "Tho\u031b"])  # Thơ, composed and decomposed
@pytest.mark.parametrize(
    "text",
    [
        "th\u1edf",  # thở, composed
        "tho\u031b\u0309",  # thở, decomposed: the hook above follows the horn of Thơ
        "th\u00ado\u031b\u0309",  # with a soft hyphen inside
        "th\u00ad\u1edf",
    ],
)
def test_a_value_never_ends_inside_the_marks_of_a_letter(known, text):
    """A value that ends with a mark is not found when another mark of the same letter
    follows: the letter is another one."""
    masked = engine.mask([f"Voir {text}."], {"<PERSON_1>": known}, use_model=False)
    assert masked.texts == [f"Voir {text}."]


def test_a_value_that_ends_with_a_mark_is_found_alone():
    text = "Tho\u031b et Th\u01a1, merci."
    masked = engine.mask([text], {"<PERSON_1>": "Tho\u031b"}, use_model=False)
    assert masked.texts == ["<PERSON_1> et <PERSON_1>, merci."]
    assert [text[s.start : s.end] for s in masked.spans[0]] == ["Tho\u031b", "Th\u01a1"]


@pytest.mark.parametrize("value", ["", " - ", "\u00ad", "-\u00ad\n"])
def test_a_value_without_letters_is_found_nowhere(value):
    """The search alone (mask() does not search such a value): an empty pattern would match
    everywhere, and never move on."""
    assert engine._search_value(value, "a - b\u00ad c") == []


def test_detect_finds_a_name_again_after_an_emoji(model):
    model(("PERSON", "Émile"))
    assert engine.detect("Émile \u2764\ufe0fÉmile") == [
        Span(0, 5, "PERSON"),
        Span(8, 13, "PERSON"),
    ]


@pytest.mark.parametrize("value", ["e\u0301", "a\u0300", "\u00adà"])
def test_a_value_of_one_letter_in_another_form_is_not_searched(value):
    """é written as two code points is still one letter: searched, it would match everywhere."""
    masked = engine.mask(["Il a été à Paris, é à"], {"<PERSON_1>": value}, use_model=False)
    assert masked.texts == ["Il a été à Paris, é à"]


@pytest.mark.parametrize(
    "response",
    ["Bonjour <PERSON_1>", "<PERSON_1><PERSON_1> <PERSON_3> PERSON_1", "", "rien"],
)
def test_restore_parts_join_to_restore(response):
    mapping = {"<PERSON_1>": "Marie <PERSON_2>"}
    parts, unknown = engine.restore_parts(response, mapping, ["<PERSON_1>"])
    assert ("".join(text for text, _ in parts), unknown) == restore(
        response, mapping, ["<PERSON_1>"]
    )
    assert all(token in (None, "<PERSON_1>") for _, token in parts)


def test_app_model_uses_verified_archive_identity(
    tmp_path, monkeypatch, detector_loader, map_model_folder
):
    v1, v2 = tmp_path / "v1", tmp_path / "v2"
    for folder in (v1, v2):
        folder.mkdir()
        (folder / "model.safetensors").write_text(folder.name)
    v1_sha, v2_sha = "1" * 64, "2" * 64
    map_model_folder(v1, v1_sha, name="fixture-v1", threshold=0.50)
    map_model_folder(v2, v2_sha)
    monkeypatch.setattr(engine, "MODEL_DIR", str(v2))
    monkeypatch.delenv("PII_MODEL_ARCHIVE_SHA256", raising=False)
    monkeypatch.delenv("PII_MODEL_THRESHOLD", raising=False)
    engine._model.cache_clear()
    try:
        engine._model()
        point = detector_loader.call_args.kwargs["_operating_point"]
        assert point.prompts == tuple(POLICY31)
        assert point.threshold == 0.40
        assert point.archive_sha256 == v2_sha
        engine._model.cache_clear()
        monkeypatch.setenv("PII_MODEL_ARCHIVE_SHA256", v1_sha)
        with pytest.raises(ModelArchiveError, match="does not match"):
            engine._model()
        detector_loader.assert_called_once()

        monkeypatch.setenv("TEACHER_V1_DIR", str(v2))
        monkeypatch.delenv("TEACHER_V1_ARCHIVE_SHA256", raising=False)
        baselines.load_teacher_v1()
        assert detector_loader.call_args.kwargs["_operating_point"].archive_sha256 == v2_sha
        monkeypatch.setenv("TEACHER_V1_ARCHIVE_SHA256", v1_sha)
        with pytest.raises(ModelArchiveError, match="does not match"):
            baselines.load_teacher_v1()
        with pytest.raises(ModelArchiveError, match="does not match"):
            baselines.load_gliner2_checkpoint(v2, archive_sha256=v1_sha)
    finally:
        engine._model.cache_clear()
