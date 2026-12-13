import json

import pytest

from pii_pseudonymizer import feedback
from pii_pseudonymizer.feedback import FEEDBACK_FILE, REASONS, save_feedback


@pytest.fixture(autouse=True)
def here(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)


def test_a_record_holds_the_choice_and_the_times_only():
    returned = save_feedback(
        "id-1",
        "down",
        model="pii-student v3",
        masking_seconds=0.1567,
        response_seconds=3.81,
        reasons=["too_slow", "not_masked", "too_slow"],
        comment="Il manque <ADDRESS_1>.",
    )
    record = json.loads(FEEDBACK_FILE.read_text(encoding="utf-8"))
    assert record == {
        "time": record["time"],
        "response_id": "id-1",
        "rating": "down",
        "reasons": ["not_masked", "too_slow"],
        "comment": "Il manque <ADDRESS_1>.",
        "model": "pii-student v3",
        "masking_seconds": 0.16,
        "response_seconds": 3.81,
    }
    assert returned == record  # the record that the app sends to its backend


def test_an_empty_comment_is_none_and_the_last_line_counts():
    for rating in ("up", None):
        save_feedback("id-1", rating, model="m", masking_seconds=0, response_seconds=0, comment="")
    lines = [json.loads(line) for line in FEEDBACK_FILE.read_text().splitlines()]
    assert [(line["rating"], line["comment"]) for line in lines] == [("up", None), (None, None)]


@pytest.mark.parametrize(("rating", "reasons"), [("5", []), ("down", ["other"])])
def test_unknown_values_are_refused(rating, reasons):
    with pytest.raises(ValueError):
        save_feedback(
            "x", rating, model="m", masking_seconds=0, response_seconds=0, reasons=reasons
        )
    assert not FEEDBACK_FILE.exists()


def test_the_five_reasons_of_the_form():
    assert list(REASONS) == [
        "not_masked",
        "masked_by_mistake",
        "wrong_answer",
        "restored_wrong",
        "too_slow",
    ]
    assert feedback.MAX_COMMENT == 2000
