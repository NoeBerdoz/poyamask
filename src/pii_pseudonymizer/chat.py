"""One message of a conversation, from the files to the restored answer, as stage events.

The path is the same as before the chat: files.read_text(), the engine masks, only the masked
text goes to our backend (client.ask_backend), and the answer is restored on this device. The
conversations stay in this process's memory: nothing with a real value is written to disk.
"""

import logging
import threading
import warnings
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter, sleep
from uuid import uuid4

import sentry_sdk

from pii_pseudonymizer import client, engine
from pii_pseudonymizer.files import read_text
from pii_pseudonymizer.live_metrics import Session
from pii_pseudonymizer.local_model import DetectionModel
from pii_pseudonymizer.monitoring import injected_slowdown

# backend.MAX_ANSWER_CHARS: the longest text that the backend accepts. Not imported, so the app
# does not load the backend module. tests/test_chat.py checks that both agree.
MAX_SENT_CHARS = 14000
# The browser version's times reach Sentry through the public backend, with channel=web.
SENTRY_ATTRIBUTES = {"channel": "desktop"}

log = logging.getLogger("pii_pseudonymizer.app")


def report_error(stage: str, error: BaseException) -> None:
    """The one error hook: Sentry (#65) gets the error without its message, the local log a
    fixed stage and the error type. Neither gets content."""
    sentry_sdk.capture_exception(error)
    log.warning("stage=%s error=%s", stage, type(error).__name__)


@dataclass
class Source:
    kind: str  # "prompt" or "file"
    name: str
    text: str
    size: int = 0


@dataclass
class Turn:
    response_id: str
    sources: list[Source]
    spans: list[list[engine.MaskedSpan]]
    masked_texts: list[str]
    answer_raw: str  # as the LLM wrote it, with placeholders
    parts: list[tuple[str, str | None]]
    unknown: list[str]
    sent_text: str
    sent_tokens: frozenset[str]
    chars_sent: int
    history_turns: int
    history_dropped: int
    history_omitted_unknown: int
    model: DetectionModel
    masking_seconds: float
    response_seconds: float
    # The answer masked on this device before it goes back to the LLM. None: not safe, omitted.
    answer_masked: str | None = None
    rated: bool = False

    @property
    def masked_user(self) -> str:
        return "\n\n".join(self.masked_texts)


@dataclass
class Conversation:
    id: str
    title: str = "New conversation"
    updated: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    mapping: dict[str, str] = field(default_factory=dict)
    reserved: set[str] = field(default_factory=set)
    turns: list[Turn] = field(default_factory=list)


class Conversations:
    """The conversations since the app started, in memory only."""

    def __init__(self):
        self._lock = threading.Lock()
        self._items: dict[str, Conversation] = {}

    def get_or_create(self, conversation_id: str | None) -> Conversation | None:
        with self._lock:
            if not conversation_id:
                conversation = Conversation(str(uuid4()))
                self._items[conversation.id] = conversation
                return conversation
            return self._items.get(conversation_id)

    def get(self, conversation_id: str) -> Conversation | None:
        return self._items.get(conversation_id)

    def all(self) -> list[Conversation]:
        with self._lock:
            return sorted(
                (item for item in self._items.values() if item.turns),
                key=lambda item: item.updated,
                reverse=True,
            )

    def find_turn(self, response_id: str) -> tuple[Conversation, Turn] | None:
        for conversation in list(self._items.values()):
            for turn in conversation.turns:
                if turn.response_id == response_id:
                    return conversation, turn
        return None


def warning_for(unknown: list[str]) -> str:
    if not unknown:
        return ""
    return (
        "The response contains placeholders that were never sent or that the model changed. "
        "They are shown as they are: " + ", ".join(f"`{token}`" for token in unknown)
    )


def segments(text: str, spans: list[engine.MaskedSpan]) -> list[dict]:
    """The text cut at its values, so the page never counts characters itself (Python counts
    code points, JavaScript UTF-16 units: an emoji would shift every highlight after it)."""
    parts, position = [], 0
    for span in spans:
        if span.start > position:
            parts.append({"text": text[position : span.start]})
        parts.append(
            {
                "value": text[span.start : span.end],
                "placeholder": span.placeholder,
                "type": span.label,
                "by": span.by,
            }
        )
        position = span.end
    if position < len(text):
        parts.append({"text": text[position:]})
    return parts


def compose(history: list[tuple[str, str]], current: str) -> tuple[str, int]:
    """The one text sent to the backend: the newest earlier turns that fit, then the message.
    Returns the text and the number of earlier turns in it."""
    for skip in range(len(history) + 1):
        kept = history[skip:]
        if not kept:
            return current, 0
        lines = ["Earlier in this conversation:"]
        for user, answer in kept:
            lines += [f"User: {user}", f"Assistant: {answer}", ""]
        text = "\n".join(lines) + "\nNew message:\n" + current
        if len(text) <= MAX_SENT_CHARS:
            return text, len(kept)
    raise AssertionError("unreachable: an empty history always fits")


def _read(name: str, data: bytes) -> str:
    # pypdf warns with the first bytes of a broken file: no warning reaches a log.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return read_text(name, data)


def _error(stage: str, message: str) -> dict:
    return {"event": "error", "stage": stage, "message": message}


class Chat:
    def __init__(self, session: Session):
        self.conversations = Conversations()
        self.session = session

    def run(
        self,
        conversation: Conversation,
        prompt: str,
        files: list[tuple[str, bytes]],
        model: DetectionModel,
        manual: bool,
    ) -> Iterator[dict]:
        """Yield the stage events of one message. Nothing is sent if a file cannot be read,
        a file has no text, the text is too long, or the model fails."""
        session = self.session
        sources = [Source("prompt", "Prompt", prompt)] if prompt.strip() else []
        for name, data in files:
            try:
                text = _read(name, data)
            except Exception as error:  # each file library raises its own errors
                report_error("read", error)
                yield _error(
                    "read",
                    f"Could not read {name}, so nothing was sent. Check that it is a PDF, TXT, "
                    "DOCX or CSV file that opens on this laptop.",
                )
                return
            if not text.strip():
                # Sending the request without this file would answer a different question.
                yield _error(
                    "read",
                    f"No text found in {name}, so nothing was sent. Scanned documents are not "
                    "supported: remove the file or attach its text.",
                )
                return
            sources.append(Source("file", name, text, len(data)))
        texts = [source.text for source in sources]
        length = len("\n\n".join(texts))
        if length > MAX_SENT_CHARS:
            yield _error(
                "read",
                f"This message is too long for the LLM ({length} of {MAX_SENT_CHARS} "
                "characters), so nothing was sent. Shorten it or attach a shorter file.",
            )
            return
        yield {
            "event": "read",
            "conversation_id": conversation.id,
            "sources": [
                {"kind": s.kind, "name": s.name, "chars": len(s.text), "size": s.size}
                for s in sources
            ],
        }

        session.phase = "masking"
        start = perf_counter()
        try:
            with engine.use_installed_model(model.detect):
                if slowdown := injected_slowdown():
                    sleep(slowdown)
                masked = engine.mask(texts, conversation.mapping, conversation.reserved)
                # Earlier turns again, with the values known now: a value first found in this
                # message is hidden in them too. Without the model: they were masked with it.
                mapping, reserved, history = masked.mapping, masked.reserved, []
                omitted_unknown = 0
                for turn in conversation.turns:
                    if turn.answer_masked is None:
                        omitted_unknown += bool(turn.unknown)
                        continue
                    again = engine.mask(
                        [turn.masked_user, turn.answer_masked],
                        mapping,
                        reserved,
                        use_model=False,
                        keep_issued=True,
                    )
                    mapping, reserved = again.mapping, again.reserved
                    history.append((again.texts[0], again.texts[1]))
        except Exception as error:  # the model's libraries raise their own errors
            session.phase = "idle"
            report_error("detect", error)
            # Regex results alone would look complete, so nothing is shown and nothing is sent.
            message = "The local model could not finish, so nothing was sent."
            if manual:
                message = (
                    f"The local model could not finish, so nothing was sent: {error}\n\n"
                    "Check that PII_MODEL_DIR is the folder of the detection model (README)."
                )
            yield _error("detect", message)
            return
        pseudonymized = perf_counter()
        masking_ms = (pseudonymized - start) * 1000
        sentry_sdk.metrics.distribution(
            "pseudonymization_time", masking_ms, "millisecond", SENTRY_ATTRIBUTES
        )

        current = "\n\n".join(masked.texts)
        if len(current) > MAX_SENT_CHARS:
            session.phase = "idle"
            yield _error(
                "detect",
                f"With its placeholders, this message is too long for the LLM ({len(current)} "
                f"of {MAX_SENT_CHARS} characters), so nothing was sent. Shorten it.",
            )
            return
        sent_text, kept = compose(history, current)
        chars_sent = len(sent_text)
        dropped = len(history) - kept
        stats = session.add_masking(masking_ms)
        by_type: dict[str, Counter] = {}
        seen = set()
        for spans in masked.spans:
            for span in spans:
                if span.placeholder not in seen:
                    seen.add(span.placeholder)
                    by_type.setdefault(span.label, Counter())[span.by] += 1
        yield {
            "event": "detected",
            "sources": [
                {"segments": segments(source.text, spans)}
                for source, spans in zip(sources, masked.spans, strict=True)
            ],
            "found": len(seen),
            "model_calls": masked.model_calls,
            "masking_ms": round(masking_ms, 1),
        }
        yield {
            "event": "masked",
            "texts": masked.texts,
            "sent_text": sent_text,
            "chars_sent": chars_sent,
            "history_turns": kept,
            "history_dropped": dropped,
            "history_omitted_unknown": omitted_unknown,
            "by_type": {label: dict(counts) for label, counts in by_type.items()},
            "masking": stats,
        }

        session.phase = "waiting"
        yield {"event": "sent", "chars": chars_sent}
        try:
            # Only the masked text: a file name can contain personal data too.
            response = client.ask_backend(sent_text)
        except Exception as error:
            session.phase = "idle"
            report_error("send", error)
            yield _error(
                "send",
                f"The LLM's server did not answer ({error}), so there is no answer. Only the "
                "placeholder text was sent. Try again in a moment. If it keeps failing, ask the "
                "person who set up the app to check that the backend runs "
                "(`uv run python -m pii_pseudonymizer.backend`) and that PII_BACKEND_TOKEN is the "
                "same on both sides.",
            )
            return
        round_trip = perf_counter() - pseudonymized
        session.add_round_trip(round_trip)

        # Only the placeholders of this text can be restored: a placeholder of a turn that was
        # left out, or one the LLM made up, stays as it is and is reported.
        sent_tokens = frozenset(engine.placeholders_in(sent_text))
        table = {token: value for token, value in mapping.items() if token in sent_tokens}
        parts, unknown = engine.restore_parts(response, table, [sent_text])
        sentry_sdk.metrics.distribution(
            "full_response_time", (perf_counter() - start) * 1000, "millisecond", SENTRY_ATTRIBUTES
        )
        turn = Turn(
            response_id=str(uuid4()),
            sources=sources,
            spans=masked.spans,
            masked_texts=masked.texts,
            answer_raw=response,
            parts=parts,
            unknown=unknown,
            sent_text=sent_text,
            sent_tokens=sent_tokens,
            chars_sent=chars_sent,
            history_turns=kept,
            history_dropped=dropped,
            history_omitted_unknown=omitted_unknown,
            model=model,
            masking_seconds=pseudonymized - start,
            response_seconds=perf_counter() - pseudonymized,
        )
        # The turn counts only now that it succeeded, with the placeholders it used.
        conversation.mapping, conversation.reserved = mapping, reserved
        conversation.turns.append(turn)
        if conversation.title == "New conversation":
            # The masked text: a title in the sidebar shows no personal value to a passer-by.
            first = sources[0]
            title = first.name
            if first.kind == "prompt":
                title = masked.texts[0].strip().splitlines()[0]
            conversation.title = title[:40] + ("…" if len(title) > 40 else "")
        conversation.updated = datetime.now(UTC).isoformat()
        session.phase = "idle"
        yield {
            "event": "answer",
            "response_id": turn.response_id,
            "parts": [{"text": text, "placeholder": token} for text, token in parts],
            "unknown": unknown,
            "warning": warning_for(unknown),
            "round_trip_s": round(round_trip, 2),
            "model": model.label,
        }

        # A guessed placeholder could name a different value in a later request.
        if not engine.placeholders_in(turn.answer_raw) <= turn.sent_tokens:
            yield {"event": "done"}
            return

        # Before the answer goes back to the LLM with the next message, a value that the LLM
        # wrote itself (a name it made up) is masked here too.
        try:
            with engine.use_installed_model(model.detect):
                answer = engine.mask(
                    [response], conversation.mapping, conversation.reserved, keep_issued=True
                )
            turn.answer_masked = answer.texts[0]
            conversation.mapping, conversation.reserved = answer.mapping, answer.reserved
        except Exception as error:
            report_error("answer", error)  # the turn stays out of later messages
        yield {"event": "done"}

    def comment(self, response_id: str, comment: str) -> tuple[engine.Masked, Turn] | None:
        """Mask a feedback comment with the model and the placeholders of its conversation.
        Raises what the model raises."""
        found = self.conversations.find_turn(response_id)
        if found is None:
            return None
        conversation, turn = found
        with engine.use_installed_model(turn.model.detect):
            masked = engine.mask([comment], dict(conversation.mapping), set(conversation.reserved))
        return masked, turn


def turn_view(turn: Turn) -> dict:
    """A finished turn, for the page to draw a conversation again."""
    return {
        "response_id": turn.response_id,
        "sources": [
            {
                "kind": source.kind,
                "name": source.name,
                "size": source.size,
                "segments": segments(source.text, spans),
            }
            for source, spans in zip(turn.sources, turn.spans, strict=True)
        ],
        "sent_text": turn.sent_text,
        "chars_sent": turn.chars_sent,
        "history_turns": turn.history_turns,
        "history_dropped": turn.history_dropped,
        "history_omitted_unknown": turn.history_omitted_unknown,
        "parts": [{"text": text, "placeholder": token} for text, token in turn.parts],
        "unknown": turn.unknown,
        "warning": warning_for(turn.unknown),
        "masking_ms": round(turn.masking_seconds * 1000, 1),
        "round_trip_s": round(turn.response_seconds, 2),
        "model": turn.model.label,
    }


def file_kind(name: str) -> str:
    return Path(name).suffix.lower().lstrip(".")
