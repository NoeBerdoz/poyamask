"""Record the thumbs that the user gives to a response, without any prompt or response text.

A thumbs down can carry reasons and a comment. The comment is pseudonymized on the device before
it reaches this module, so it may hold placeholders such as <ADDRESS_1> but no real value.

Each record is a line of feedback.jsonl on this laptop. The app also sends the same record to
its backend (client.send_feedback), which stores it in the project's Cloud Storage bucket for the
team (backend.store_feedback). The web version sends its records there too.
"""

import json
from datetime import UTC, datetime
from pathlib import Path

from pii_pseudonymizer.model_delivery import InstalledModel

# The laptop's own copy, in the folder where the app runs. It keeps every record even when the
# backend cannot be reached, and scripts/check_ui.py reads it.
FEEDBACK_FILE = Path("feedback.jsonl")

REASONS = {
    "not_masked": "A value was not masked",
    "masked_by_mistake": "Something was masked by mistake",
    "wrong_answer": "The answer is wrong",
    "restored_wrong": "A value was put back wrong",
    "too_slow": "Too slow",
}
RATINGS = ("up", "down", None)
MAX_COMMENT = 2000


def save_feedback(
    response_id: str,
    rating: str | None,
    *,
    model: str,
    model_record: InstalledModel | None = None,
    masking_seconds: float,
    response_seconds: float,
    reasons: list[str] = (),
    comment: str | None = None,
) -> dict:
    """Add one line and return its record. If the user changes a choice, the last line of a
    response_id counts, and a rating of None takes the choice back.

    Raises ValueError for an unknown rating or reason.
    """
    if rating not in RATINGS or any(reason not in REASONS for reason in reasons):
        raise ValueError("Unknown rating or reason")
    record = {
        "time": datetime.now(UTC).isoformat(timespec="seconds"),
        "response_id": response_id,
        "rating": rating,
        "reasons": sorted(set(reasons), key=list(REASONS).index),
        "comment": comment or None,
        "model": model,
        "masking_seconds": round(masking_seconds, 2),
        "response_seconds": round(response_seconds, 2),
    }
    if model_record is not None:
        record.update(model_sha256=model_record.sha256, model_gate_run_id=model_record.gate_run_id)
    with FEEDBACK_FILE.open("a", encoding="utf-8") as file:
        file.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record
