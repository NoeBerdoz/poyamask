"""Backend API. It receives pseudonymized content from the app and returns the LLM's response.

Start it with: PII_BACKEND_TOKEN=... uv run python -m pii_pseudonymizer.backend

The LLM is any endpoint that speaks the OpenAI-compatible Chat Completions API. LLM_BASE_URL,
LLM_MODEL and LLM_API_KEY choose it. Public mode also accepts LLM_MODELS, a comma-separated
list in retry order. The default endpoint is local Ollama.

Logs contain access lines and public upstream diagnostics without prompts or responses.

Both modes also store the users' feedback, one JSON file per thumb in Cloud Storage
(store_feedback): the web version sends it to POST /api/feedback, the laptop app to POST /feedback.
"""

import asyncio
import functools
import json
import logging
import os
import random
import re
import secrets
import time
import urllib.error
import urllib.request
import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

import sentry_sdk
from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.requests import ClientDisconnect

from pii_pseudonymizer.feedback import MAX_COMMENT, REASONS
from pii_pseudonymizer.model_delivery import CHANNEL_MODELS, ApprovedModel
from pii_pseudonymizer.monitoring import init_sentry, without_trace_headers

LLM_BASE_URL = os.environ.get("LLM_BASE_URL", "http://127.0.0.1:11434/v1")
LLM_MODEL = os.environ.get("LLM_MODEL", "qwen3:4b")
# A secret saved with a trailing newline would make an invalid header.
LLM_API_KEY = os.environ.get("LLM_API_KEY", "").strip()

# Ollama's OpenAI-compatible endpoint ignores num_ctx and cuts what exceeds the server's
# context without any error, so Ollama must run with OLLAMA_CONTEXT_LENGTH=16384 (README).
# Measured: 1.4 characters per token on text full of placeholders, 3.2 on French. This limit
# leaves about 6000 of those tokens for the reasoning of the model and its response.
MAX_ANSWER_CHARS = 14000

ANSWER_PROMPT = """Answer the request of the user. Placeholders such as <PERSON_1> hide personal \
data: keep them exactly as they are in your answer, and never invent a value for them. Answer in \
the language of the user."""
FALLBACK_ANSWER_PROMPT = (
    ANSWER_PROMPT
    + " Do not introduce placeholders that are absent from the request. Use each placeholder"
    " at most as many times as it appears in the request. Use ordinary words elsewhere."
)

# urllib follows the proxy of the system, and the content must not go through a proxy.
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

PUBLIC_DEMO = os.environ.get("PII_BACKEND_PUBLIC") == "1"
# Both modes, with the same scrubbing. Without SENTRY_DSN nothing is sent.
init_sentry()
app = FastAPI(title="PII pseudonymizer backend")
public_app = FastAPI(openapi_url=None)

BUSY_MESSAGE = "Busy, please retry in a few seconds"
MAX_PUBLIC_BODY_BYTES = 12 * MAX_ANSWER_CHARS + 1024
MAX_TIMINGS_BODY_BYTES = 1024
MAX_TIMING_MS = 600_000
TIMINGS_READ_SECONDS = 5
# The first 12 characters of the SHA-256 of the model archives that the web version may serve,
# comma-separated. The default is the archive in web/browser/src/model.js. Any other prefix is
# recorded as model=unknown, so that visitors cannot add model names to Sentry.
DEFAULT_WEB_MODEL_PREFIXES = "154bdcf565b7"
# The bucket of the users' feedback. The backend's account may only create files in it.
FEEDBACK_BUCKET = "tsmmachledata-projet-feedback"
MAX_MODEL_LABEL = 200
# Bound even a comment whose every character is escaped as a JSON surrogate pair (12 bytes), as
# MAX_PUBLIC_BODY_BYTES does for a prompt: about 26 KB, still read in one go.
MAX_FEEDBACK_BODY_BYTES = 12 * (MAX_COMMENT + MAX_MODEL_LABEL) + 1024
FEEDBACK_UPLOAD_SECONDS = 10
FEEDBACK_UNAVAILABLE = "The feedback could not be saved."
UUID_PATTERN = r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
PUBLIC_BACKOFF_SECONDS = (0.5, 1.0)
PUBLIC_LLM_TIMEOUT_SECONDS = 6
PUBLIC_REQUEST_BUDGET_SECONDS = 20
PUBLIC_BUSY_STATUSES = (429, 503)
_public_log = logging.getLogger("uvicorn.error")


class ContentTooLong(Exception):
    """The content does not fit in the LLM's context. Its message holds counts, never content."""


class Prompt(BaseModel):
    text: str


class Answer(BaseModel):
    response: str


def _check_token(authorization: str | None) -> None:
    """Refuse the request unless it carries the shared token. Without a configured token,
    every request is refused."""
    token = os.environ.get("PII_BACKEND_TOKEN", "")
    given, expected = (authorization or "").encode(), f"Bearer {token}".encode()
    if not token or not secrets.compare_digest(given, expected):
        raise HTTPException(401, "Missing or wrong token.")


def ask_llm(
    text: str,
    *,
    base_url: str | None = None,
    model: str | None = None,
    settings: dict | None = None,
    timeout: float = 300,
    system_prompt: str = ANSWER_PROMPT,
) -> str:
    """Return the LLM's response to pseudonymized content.

    Raises ContentTooLong if the text is too long, OSError if the LLM cannot answer.
    """
    if len(text) > MAX_ANSWER_CHARS:
        raise ContentTooLong(
            f"The content is too long ({len(text)} of {MAX_ANSWER_CHARS} characters)."
        )
    body = {
        **(settings or {}),
        "model": LLM_MODEL if model is None else model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": text},
        ],
    }
    headers = {"Content-Type": "application/json"}
    if LLM_API_KEY:
        headers["Authorization"] = f"Bearer {LLM_API_KEY}"
    endpoint = LLM_BASE_URL if base_url is None else base_url
    request = urllib.request.Request(
        f"{endpoint.rstrip('/')}/chat/completions", json.dumps(body).encode(), headers
    )
    with _opener.open(request, timeout=timeout) as response:
        data = response.read()
    # A reasoning model such as qwen3 puts its reasoning in a separate field, not in content.
    try:
        content = json.loads(data)["choices"][0]["message"]["content"]
    except (ValueError, LookupError, TypeError):
        content = None
    if not isinstance(content, str):
        raise OSError("The LLM sent no response text.")
    return content


async def _bounded_json(request: Request, limit: int, too_long: str, invalid: str):
    # Bound even escaped JSON before parsing it. Error responses never echo input.
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > limit:
            raise HTTPException(413, too_long)
        body.extend(chunk)
    try:
        return json.loads(body)
    except (ValueError, RecursionError):
        raise HTTPException(400, invalid) from None


async def _public_text(request: Request) -> str:
    payload = await _bounded_json(
        request,
        MAX_PUBLIC_BODY_BYTES,
        "The text is too long.",
        "Send a JSON object with a text field.",
    )
    text = payload.get("text") if isinstance(payload, dict) else None
    if not isinstance(text, str) or not text.strip():
        raise HTTPException(400, "Enter some text to send.")
    if len(text) > MAX_ANSWER_CHARS:
        raise HTTPException(413, f"Use at most {MAX_ANSWER_CHARS:,} characters.")
    return text


def _try_public_model(text: str, model: str, system_prompt: str, deadline: float) -> str | None:
    """Return an answer, or None when this model is still busy after retries."""
    waits = (*PUBLIC_BACKOFF_SECONDS, None)
    for attempt, wait in enumerate(waits, start=1):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        try:
            return ask_llm(
                text,
                model=model,
                system_prompt=system_prompt,
                timeout=min(PUBLIC_LLM_TIMEOUT_SECONDS, remaining),
            )
        except urllib.error.HTTPError as error:
            failure = error.code
            error.close()
        except urllib.error.URLError as error:
            failure = "timeout" if isinstance(error.reason, TimeoutError) else "transport error"
        except TimeoutError:
            failure = "timeout"
        except Exception as error:
            failure = type(error).__name__
        if failure not in PUBLIC_BUSY_STATUSES:
            _public_log.warning(
                "Public Gemini attempt failed: model=%s attempt=%d reason=%s",
                model,
                attempt,
                failure,
            )
        if wait is None and failure in PUBLIC_BUSY_STATUSES:
            return None
        if wait is None or failure not in (*PUBLIC_BUSY_STATUSES, "timeout"):
            break
        remaining = max(0, deadline - time.monotonic())
        time.sleep(min(random.uniform(wait / 2, wait), remaining))
    raise HTTPException(502, "The LLM could not answer.")


@public_app.post("/api/answer")
def public_answer(text: Annotated[str, Depends(_public_text)], response: Response) -> Answer:
    """Try configured models in order, with one time budget for the entire request."""
    configured = (value.strip() for value in os.environ.get("LLM_MODELS", "").split(","))
    models = list(dict.fromkeys(value for value in configured if value)) or [LLM_MODEL]
    deadline = time.monotonic() + PUBLIC_REQUEST_BUDGET_SECONDS
    for index, model in enumerate(models):
        system_prompt = FALLBACK_ANSWER_PROMPT if index else ANSWER_PROMPT
        answer_text = _try_public_model(text, model, system_prompt, deadline)
        if answer_text is not None:
            if index:
                _public_log.info("Public Gemini fallback answered: model=%s", model)
            response.headers["Cache-Control"] = "no-store"
            return Answer(response=answer_text)
    raise HTTPException(
        429, BUSY_MESSAGE, headers={"Cache-Control": "no-store", "Retry-After": "3"}
    )


Milliseconds = Annotated[float, Field(ge=0, le=MAX_TIMING_MS, allow_inf_nan=False)]


class WebTimings(BaseModel):
    """The times of one message in the browser version, as the desktop app records them in
    chat.py. Numbers and the model's SHA-256 prefix only: no text, no name, no value. A null
    full_response_time_ms means the same as leaving it out."""

    model_config = ConfigDict(extra="forbid", strict=True)

    pseudonymization_time_ms: Milliseconds
    # Only when the LLM answered and the answer was restored.
    full_response_time_ms: Milliseconds | None = None
    model: Annotated[str, Field(pattern=r"^[0-9a-f]{12}$")]


def web_model_label(prefix: str) -> str:
    """The prefix if the server lists it in PII_WEB_MODEL_PREFIXES, otherwise "unknown"."""
    configured = os.environ.get("PII_WEB_MODEL_PREFIXES") or DEFAULT_WEB_MODEL_PREFIXES
    approved = {value.strip() for value in configured.split(",")}
    return prefix if prefix in approved and re.fullmatch(r"[0-9a-f]{12}", prefix) else "unknown"


@public_app.post("/api/timings", status_code=204)
async def public_timings(request: Request) -> Response:
    """Pass the browser's times on to Sentry with channel=web. Browsers report them themselves,
    so a visitor can send made-up numbers; each request is checked on its own and kept cheap."""
    # A body that never ends, or a visitor who leaves, ends the request without any metric.
    read = _bounded_json(
        request, MAX_TIMINGS_BODY_BYTES, "Too large.", "Send a JSON object of timings."
    )
    try:
        payload = await asyncio.wait_for(read, TIMINGS_READ_SECONDS)
    except TimeoutError:
        raise HTTPException(408, "Too slow.") from None
    except ClientDisconnect:
        return Response(status_code=400)
    try:
        timings = WebTimings.model_validate(payload)
    except ValidationError:
        raise HTTPException(422, "Invalid timings.") from None
    if (
        timings.full_response_time_ms is not None
        and timings.full_response_time_ms < timings.pseudonymization_time_ms
    ):
        raise HTTPException(422, "Invalid timings.")
    attributes = {"channel": "web", "model": web_model_label(timings.model)}
    sentry_sdk.metrics.distribution(
        "pseudonymization_time", timings.pseudonymization_time_ms, "millisecond", attributes
    )
    if timings.full_response_time_ms is not None:
        sentry_sdk.metrics.distribution(
            "full_response_time", timings.full_response_time_ms, "millisecond", attributes
        )
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


class _Feedback(BaseModel):
    """One thumb on one response. Reasons and a comment count only with a thumbs down, and the
    comment was pseudonymized on the device before it was sent. A rating of None takes the
    choice back: the last file of a response_id counts, as in feedback.py."""

    model_config = ConfigDict(extra="forbid", strict=True)

    response_id: Annotated[str, Field(pattern=UUID_PATTERN)]
    rating: Literal["up", "down"] | None
    reasons: list[str] = []
    comment: Annotated[str, Field(max_length=MAX_COMMENT)] | None = None


class WebFeedback(_Feedback):
    """The web version's thumb, with the model's SHA-256 prefix and the times of /api/timings."""

    model: Annotated[str, Field(pattern=r"^[0-9a-f]{12}$")]
    pseudonymization_time_ms: Milliseconds | None = None
    full_response_time_ms: Milliseconds | None = None


Seconds = Annotated[float, Field(ge=0, le=MAX_TIMING_MS / 1000, allow_inf_nan=False)]


class DesktopFeedback(_Feedback):
    """The record that the laptop app wrote to its feedback.jsonl, without its time: the backend
    dates each file itself."""

    model: Annotated[str, Field(min_length=1, max_length=MAX_MODEL_LABEL)]
    masking_seconds: Seconds
    response_seconds: Seconds
    model_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")] | None = None
    model_gate_run_id: Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")] | None = None


@functools.cache
def _feedback_bucket():
    # bucket() makes no request: getting the bucket's metadata would need a role that the
    # backend's account does not have. The client is made once, at the first feedback.
    from google.cloud import storage

    return storage.Client().bucket(os.environ.get("PII_FEEDBACK_BUCKET") or FEEDBACK_BUCKET)


def store_feedback(channel: str, fields: dict) -> None:
    """Write one feedback record as a new JSON file, <channel>/<date>/<UTC time>-<random>.json.
    Nothing is ever overwritten, so the account needs no other right than to create files.

    Raises HTTPException 503 with a fixed message if Cloud Storage refuses or cannot be reached.
    """
    from google.api_core.exceptions import PreconditionFailed

    now = datetime.now(UTC)
    record = {"time": now.isoformat(timespec="seconds"), "channel": channel, **fields}
    name = (
        f"{channel}/{now:%Y-%m-%d}/{now:%H%M%S}.{now.microsecond // 1000:03d}Z-"
        f"{uuid.uuid4().hex}.json"
    )
    try:
        _feedback_bucket().blob(name).upload_from_string(
            # One line per file, so that the files of a folder read together as JSON Lines.
            json.dumps(record, ensure_ascii=False) + "\n",
            content_type="application/json",
            if_generation_match=0,
            timeout=FEEDBACK_UPLOAD_SECONDS,
        )
    except PreconditionFailed:
        # 412: the name is new for each record, so an earlier attempt of this upload, retried by
        # the client after a lost reply, already created the file. The record is stored.
        return
    except Exception:
        # As for /answer: Sentry gets the error without its message, the sender a fixed text.
        sentry_sdk.capture_exception()
        raise HTTPException(503, FEEDBACK_UNAVAILABLE) from None


async def _read_feedback(request: Request, model: type[_Feedback]) -> _Feedback:
    """Read and check one feedback body. A visitor can send made-up feedback, so each request
    is checked on its own and kept cheap, as /api/timings does. Errors never echo the body."""
    read = _bounded_json(
        request, MAX_FEEDBACK_BODY_BYTES, "Too large.", "Send a JSON object of feedback."
    )
    try:
        payload = await asyncio.wait_for(read, TIMINGS_READ_SECONDS)
    except TimeoutError:
        raise HTTPException(408, "Too slow.") from None
    except ClientDisconnect:
        raise HTTPException(400, "The request ended early.") from None
    try:
        feedback = model.model_validate(payload)
    except ValidationError:
        raise HTTPException(422, "Invalid feedback.") from None
    if any(reason not in REASONS for reason in feedback.reasons):
        raise HTTPException(422, "Invalid feedback.")
    return feedback


def _choice(feedback: _Feedback) -> dict:
    """The fields of feedback.py's record, reasons and comment kept with a thumbs down only."""
    down = feedback.rating == "down"
    comment = feedback.comment if down and feedback.comment and feedback.comment.strip() else None
    return {
        "response_id": feedback.response_id,
        "rating": feedback.rating,
        "reasons": sorted(set(feedback.reasons), key=list(REASONS).index) if down else [],
        "comment": comment,
    }


@public_app.post("/api/feedback", status_code=204)
async def public_feedback(request: Request) -> Response:
    """Store the web version's thumb with channel=web. The comment arrives pseudonymized by the
    browser. No header, address or other detail of the request is stored."""
    feedback = await _read_feedback(request, WebFeedback)
    if (
        feedback.full_response_time_ms is not None
        and feedback.pseudonymization_time_ms is not None
        and feedback.full_response_time_ms < feedback.pseudonymization_time_ms
    ):
        raise HTTPException(422, "Invalid feedback.")
    fields = {
        **_choice(feedback),
        "model": web_model_label(feedback.model),
        "pseudonymization_time_ms": feedback.pseudonymization_time_ms,
        "full_response_time_ms": feedback.full_response_time_ms,
    }
    await asyncio.to_thread(store_feedback, "web", fields)
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@app.post("/feedback", status_code=204)
async def desktop_feedback(request: Request, authorization: str | None = Header(None)) -> Response:
    """Store the laptop app's thumb with channel=desktop, after its feedback.jsonl line."""
    _check_token(authorization)
    feedback = await _read_feedback(request, DesktopFeedback)
    fields = {
        **_choice(feedback),
        **feedback.model_dump(
            include={
                "model",
                "masking_seconds",
                "response_seconds",
                "model_sha256",
                "model_gate_run_id",
            },
            exclude_none=True,
        ),
    }
    await asyncio.to_thread(store_feedback, "desktop", fields)
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@app.post("/answer")
def answer(prompt: Prompt, authorization: str | None = Header(None)) -> Answer:
    """Return the response to pseudonymized content, with its placeholders unchanged."""
    _check_token(authorization)
    try:
        return Answer(response=ask_llm(prompt.text))
    except ContentTooLong as error:  # the message holds counts, never content
        raise HTTPException(413, str(error)) from None
    except Exception:
        # Any other message may hold the API key (an invalid header) or content, so the app and
        # the logs only ever get this fixed text. Sentry gets the error without its message.
        sentry_sdk.capture_exception()
        raise HTTPException(502, "The LLM could not answer.") from None


@app.get("/models/{channel}/latest")
def approved_model(
    channel: str, response: Response, authorization: str | None = Header(None)
) -> ApprovedModel:
    """Offer a signed download only for the backend's configured channel."""
    _check_token(authorization)
    if channel not in CHANNEL_MODELS or channel != os.environ.get("PII_MODEL_CHANNEL", "release"):
        raise HTTPException(404, "Model channel unavailable.")
    from pii_pseudonymizer.delivery_service import NoApprovedModel, latest_model

    headers = {"Cache-Control": "no-store"}
    try:
        offer = latest_model(channel)
    except NoApprovedModel:
        raise HTTPException(404, "No approved model is available.", headers=headers) from None
    except Exception:
        # Cloud client exceptions can carry credentials or signed URLs.
        raise HTTPException(503, "Model delivery is unavailable.", headers=headers) from None
    response.headers.update(headers)
    return offer


# What uvicorn serves: Sentry's instrumentation never sees the trace headers of a request.
served_app = without_trace_headers(app)
served_public_app = without_trace_headers(public_app)


if __name__ == "__main__":
    import uvicorn

    # Cloud Run gives the port in PORT, and the container sets PII_BACKEND_HOST=0.0.0.0.
    # Without them the backend stays reachable from this machine only.
    uvicorn.run(
        served_public_app if PUBLIC_DEMO else served_app,
        host=os.environ.get("PII_BACKEND_HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT") or os.environ.get("PII_BACKEND_PORT", "8000")),
    )
