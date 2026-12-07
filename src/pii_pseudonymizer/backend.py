"""Backend API. It receives pseudonymized content from the app and returns the LLM's response.

Start it with: PII_BACKEND_TOKEN=... uv run python -m pii_pseudonymizer.backend

The LLM is any endpoint that speaks the OpenAI-compatible Chat Completions API. LLM_BASE_URL,
LLM_MODEL and LLM_API_KEY choose it. By default it is the local Ollama, so nothing leaves the
machine and nothing is paid.

It never logs a prompt or a response: only uvicorn's access line (method, path, status).
"""

import json
import os
import random
import secrets
import time
import urllib.error
import urllib.request
from typing import Annotated

import sentry_sdk
from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from pydantic import BaseModel

from pii_pseudonymizer.model_delivery import CHANNEL_MODELS, ApprovedModel
from pii_pseudonymizer.monitoring import init_sentry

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

# urllib follows the proxy of the system, and the content must not go through a proxy.
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

PUBLIC_DEMO = os.environ.get("PII_BACKEND_PUBLIC") == "1"
if not PUBLIC_DEMO:
    init_sentry()
app = FastAPI(title="PII pseudonymizer backend")
public_app = FastAPI(openapi_url=None)

BUSY_MESSAGE = "Busy, please retry in a few seconds"
MAX_PUBLIC_BODY_BYTES = 12 * MAX_ANSWER_CHARS + 1024
PUBLIC_BACKOFF_SECONDS = (0.5, 1.0)
PUBLIC_LLM_TIMEOUT_SECONDS = 6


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
            {"role": "system", "content": ANSWER_PROMPT},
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


async def _public_text(request: Request) -> str:
    # Bound even escaped JSON before parsing it. Error responses never echo input.
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_PUBLIC_BODY_BYTES:
            raise HTTPException(413, "The text is too long.")
        body.extend(chunk)
    try:
        payload = json.loads(body)
    except (ValueError, RecursionError):
        raise HTTPException(400, "Send a JSON object with a text field.") from None
    text = payload.get("text") if isinstance(payload, dict) else None
    if not isinstance(text, str) or not text.strip():
        raise HTTPException(400, "Enter some text to send.")
    if len(text) > MAX_ANSWER_CHARS:
        raise HTTPException(413, f"Use at most {MAX_ANSWER_CHARS:,} characters.")
    return text


@public_app.post("/api/answer")
def public_answer(text: Annotated[str, Depends(_public_text)], response: Response) -> Answer:
    """Send masked text to the LLM with a short retry budget for 429 and 503."""
    waits = (*PUBLIC_BACKOFF_SECONDS, None)
    for wait in waits:
        try:
            answer_text = ask_llm(text, timeout=PUBLIC_LLM_TIMEOUT_SECONDS)
        except urllib.error.HTTPError as error:
            code = error.code
            error.close()
            if code not in (429, 503):
                break
            if wait is None:
                raise HTTPException(
                    429, BUSY_MESSAGE, headers={"Cache-Control": "no-store", "Retry-After": "3"}
                ) from None
            time.sleep(random.uniform(wait / 2, wait))
        except Exception:
            break
        else:
            response.headers["Cache-Control"] = "no-store"
            return Answer(response=answer_text)
    raise HTTPException(502, "The LLM could not answer.") from None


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


if __name__ == "__main__":
    import uvicorn

    # Cloud Run gives the port in PORT, and the container sets PII_BACKEND_HOST=0.0.0.0.
    # Without them the backend stays reachable from this machine only.
    uvicorn.run(
        public_app if PUBLIC_DEMO else app,
        host=os.environ.get("PII_BACKEND_HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT") or os.environ.get("PII_BACKEND_PORT", "8000")),
    )
