"""Local user interface: a chat that masks personal data on this device before the LLM sees it.

Start it with: uv run python -m pii_pseudonymizer

The server listens on 127.0.0.1 only and serves one page (web/). Only that page can call the
API: the Host header must be this server's, and each call carries a token made at each start.
"""

import json
import logging
import secrets
import threading
from collections.abc import Iterator
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from python_multipart.multipart import MultipartParser, parse_options_header
from starlette.datastructures import Headers

from pii_pseudonymizer import client
from pii_pseudonymizer.chat import Chat, report_error, segments, turn_view
from pii_pseudonymizer.feedback import MAX_COMMENT, REASONS, save_feedback
from pii_pseudonymizer.files import FILE_TYPES
from pii_pseudonymizer.live_metrics import Process, Session
from pii_pseudonymizer.local_model import LocalModel, NotReady

WEB = Path(__file__).with_name("web")
TOKEN_HEADER = "x-pii-session"
MAX_FILES = 10
MAX_FILE_BYTES = 20 * 1024**2
MAX_UPLOAD_BYTES = 50 * 1024**2
MAX_FIELD_BYTES = 256 * 1024
SECURITY_HEADERS = [
    (
        b"content-security-policy",
        b"default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; "
        b"img-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; "
        b"frame-ancestors 'none'",
    ),
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"no-referrer"),
    (b"cache-control", b"no-store"),
]


class Guard:
    """Refuse a request unless it comes from this app's own page (ASGI middleware).

    - Host must be this server (DNS rebinding: another site's name resolved to 127.0.0.1).
    - Origin, when the browser sends it, must be this server.
    - /api/ needs the token of this start in a custom header. Another page cannot send that
      header without a CORS preflight, which this app never grants.

    It runs before the body is read, so a refused upload is never parsed.
    """

    def __init__(self, app, port: int, token: str):
        self.app = app
        self.token = token.encode()
        self.hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        self.origins = {f"http://{host}" for host in self.hosts}

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope)
        if headers.get("host") not in self.hosts:
            return await self._refuse(send, 400, "Unknown host.")
        origin = headers.get("origin")
        if origin is not None and origin not in self.origins:
            return await self._refuse(send, 403, "Requests from other sites are refused.")
        if scope["path"].startswith("/api/") and not secrets.compare_digest(
            headers.get(TOKEN_HEADER, "").encode(), self.token
        ):
            return await self._refuse(send, 403, "Reload the page of the app.")

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                names = {name for name, _ in SECURITY_HEADERS}
                message["headers"] = [
                    (name, value) for name, value in message.get("headers", []) if name not in names
                ] + SECURITY_HEADERS
            await send(message)

        await self.app(scope, receive, send_with_headers)

    @staticmethod
    async def _refuse(send, status: int, detail: str):
        body = json.dumps({"detail": detail}).encode()
        await send(
            {
                "type": "http.response.start",
                "status": status,
                "headers": [(b"content-type", b"application/json"), *SECURITY_HEADERS],
            }
        )
        await send({"type": "http.response.body", "body": body})


class FormError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


async def read_message_form(request: Request) -> tuple[dict[str, str], list[tuple[str, bytes]]]:
    """Read the prompt and the files of a message in memory, with limits checked as the bytes
    arrive. Starlette's own parser writes a file above 1 MiB to a temporary file: a document
    full of personal data must never reach the disk."""
    content_type, options = parse_options_header(request.headers.get("content-type", ""))
    if content_type != b"multipart/form-data" or b"boundary" not in options:
        raise FormError(400, "Send the message as a form.")
    fields: dict[str, str] = {}
    files: list[tuple[str, bytes]] = []
    part: dict = {}
    total = 0
    file_bytes = 0

    def on_part_begin():
        part.clear()
        part.update(headers={}, field=b"", value=b"", data=bytearray())

    def on_header_field(data, start, end):
        part["field"] += data[start:end]

    def on_header_value(data, start, end):
        part["value"] += data[start:end]

    def on_header_end():
        part["headers"][part["field"].lower()] = part["value"]
        part["field"], part["value"] = b"", b""

    def on_headers_finished():
        _, disposition = parse_options_header(part["headers"].get(b"content-disposition", b""))
        part["name"] = disposition.get(b"name", b"").decode("utf-8", "replace")
        filename = disposition.get(b"filename")
        part["filename"] = None if filename is None else filename.decode("utf-8", "replace")
        if part["filename"] is not None:
            if len(files) >= MAX_FILES:
                raise FormError(413, f"Attach at most {MAX_FILES} files to one message.")
            if Path(part["filename"]).suffix.lower().lstrip(".") not in FILE_TYPES:
                raise FormError(415, "Only PDF, TXT, DOCX and CSV files can be attached.")

    def on_part_data(data, start, end):
        nonlocal file_bytes
        size = end - start
        if part["filename"] is not None:
            if len(part["data"]) + size > MAX_FILE_BYTES:
                raise FormError(413, "This file is too large: attach files of at most 20 MB.")
            file_bytes += size
            if file_bytes > MAX_UPLOAD_BYTES:
                raise FormError(413, "These files are too large together: at most 50 MB.")
        elif len(part["data"]) + size > MAX_FIELD_BYTES:
            raise FormError(413, "The message field is too large.")
        part["data"] += data[start:end]

    def on_part_end():
        if part["filename"] is not None:
            if part["filename"]:
                files.append((Path(part["filename"]).name, bytes(part["data"])))
        else:
            fields[part["name"]] = part["data"].decode("utf-8", "replace")

    parser = MultipartParser(
        options[b"boundary"],
        {
            "on_part_begin": on_part_begin,
            "on_header_field": on_header_field,
            "on_header_value": on_header_value,
            "on_header_end": on_header_end,
            "on_headers_finished": on_headers_finished,
            "on_part_data": on_part_data,
            "on_part_end": on_part_end,
        },
    )
    try:
        async for chunk in request.stream():
            total += len(chunk)
            if total > MAX_UPLOAD_BYTES + MAX_FIELD_BYTES:
                raise FormError(413, "These files are too large together: at most 50 MB.")
            parser.write(chunk)
        parser.finalize()
    except FormError:
        raise
    except Exception:  # the parser's own errors
        raise FormError(400, "The message could not be read. Send it again.") from None
    return fields, files


class Feedback(BaseModel):
    response_id: str = Field(max_length=64)
    rating: str | None
    reasons: list[str] = []
    comment: str = Field("", max_length=MAX_COMMENT)


class CommentPreview(BaseModel):
    response_id: str = Field(max_length=64)
    comment: str = Field("", max_length=MAX_COMMENT)


def _silence_parsers() -> None:
    # File libraries log parts of what they read (pypdf: the first bytes of a broken file).
    for name in ("pypdf", "docx"):
        logger = logging.getLogger(name)
        logger.setLevel(logging.CRITICAL + 1)
        logger.propagate = False


def create_app(
    port: int = 8501,
    model: LocalModel | None = None,
    *,
    load_model: bool = True,
    token: str | None = None,
) -> FastAPI:
    """Build the app. Tests pass their own model and load_model=False."""
    _silence_parsers()
    model = model or LocalModel.from_environment()
    session = Session()
    chat = Chat(session)
    process = Process()
    token = token or secrets.token_urlsafe(32)
    busy = threading.Lock()
    page = (WEB / "index.html").read_text(encoding="utf-8")

    app = FastAPI(
        title="Poyamask PII pseudonymizer", docs_url=None, redoc_url=None, openapi_url=None
    )
    app.state.token, app.state.model, app.state.chat, app.state.busy = token, model, chat, busy
    app.add_middleware(Guard, port=port, token=token)
    app.mount("/static", StaticFiles(directory=WEB), name="static")

    @app.get("/", response_class=HTMLResponse)
    def index():
        return page.replace("__SESSION_TOKEN__", token)

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon():
        # Browsers ask the root for it, whatever the page links.
        return FileResponse(WEB / "favicon.ico", media_type="image/x-icon")

    @app.get("/api/status")
    def status():
        return {**model.status(), "phase": session.phase, "busy": busy.locked()}

    @app.get("/api/model/install/progress")
    async def install_progress():
        return model.install_progress()

    @app.post("/api/model/install")
    def install():
        try:
            return model.install()
        except NotReady as error:
            raise HTTPException(409, str(error)) from None

    @app.get("/api/metrics")
    def metrics():
        phase = "loading" if model.loading else session.phase
        return {**process.sample(), "phase": phase, "masking": session.masking()}

    @app.get("/api/conversations")
    def conversations():
        return [
            {"id": item.id, "title": item.title, "updated": item.updated}
            for item in chat.conversations.all()
        ]

    @app.get("/api/conversations/{conversation_id}")
    def conversation(conversation_id: str):
        item = chat.conversations.get(conversation_id)
        if item is None:
            raise HTTPException(404, "This conversation is gone: the app was restarted.")
        return {
            "id": item.id,
            "title": item.title,
            "turns": [turn_view(turn) for turn in item.turns],
        }

    @app.post("/api/messages")
    async def messages(request: Request):
        try:
            fields, files = await read_message_form(request)
        except FormError as error:
            return JSONResponse({"detail": str(error)}, error.status)
        prompt = fields.get("prompt", "")
        if not prompt.strip() and not files:
            return JSONResponse({"detail": "Write a message or attach a file first."}, 400)
        if not busy.acquire(blocking=False):
            return JSONResponse({"detail": "Wait for the answer to the last message."}, 409)
        try:
            active_model = model.detector()
            conversation = chat.conversations.get_or_create(fields.get("conversation_id"))
            if conversation is None:
                raise NotReady("This conversation is gone: the app was restarted.")
        except NotReady as error:
            busy.release()
            return JSONResponse({"detail": str(error)}, 409)
        except BaseException:
            busy.release()
            raise

        def lines() -> Iterator[bytes]:
            try:
                for event in chat.run(
                    conversation, prompt, files, active_model, model.mode == "manual"
                ):
                    yield json.dumps(event, ensure_ascii=False).encode() + b"\n"
            except Exception as error:
                report_error("message", error)
                yield (
                    json.dumps(
                        {
                            "event": "error",
                            "stage": "app",
                            "message": "The app failed, so nothing more was sent.",
                        }
                    ).encode()
                    + b"\n"
                )
            finally:
                busy.release()

        return StreamingResponse(lines(), media_type="application/x-ndjson")

    @app.post("/api/feedback/preview")
    def preview(request: CommentPreview):
        if not request.comment.strip():
            return {"segments": [], "text": ""}
        try:
            found = chat.comment(request.response_id, request.comment)
        except Exception as error:
            report_error("feedback", error)
            raise HTTPException(503, "The local model could not check your comment.") from None
        if found is None:
            raise HTTPException(404, "This answer is gone: the app was restarted.")
        masked, _ = found
        return {
            "segments": segments(request.comment, masked.spans[0]),
            "text": masked.texts[0],
        }

    @app.post("/api/feedback")
    def feedback(request: Feedback):
        if request.rating not in ("up", "down", None) or any(
            reason not in REASONS for reason in request.reasons
        ):
            raise HTTPException(422, "Unknown rating or reason.")
        found = chat.conversations.find_turn(request.response_id)
        if found is None:
            raise HTTPException(404, "This answer is gone: the app was restarted.")
        _, turn = found
        if request.rating is None and not turn.rated:
            return {"saved": False, "comment_saved": False, "note": ""}
        comment, note = None, ""
        if request.rating == "down" and request.comment.strip():
            try:
                comment = chat.comment(request.response_id, request.comment)[0].texts[0]
            except Exception as error:
                report_error("feedback", error)
                note = (
                    "Your thumb was saved, but not your comment: the local model could not "
                    "check it for personal data."
                )
        record = save_feedback(
            turn.response_id,
            request.rating,
            model=turn.model.label,
            model_record=turn.model.record,
            masking_seconds=turn.masking_seconds,
            response_seconds=turn.response_seconds,
            reasons=request.reasons if request.rating == "down" else [],
            comment=comment,
        )
        turn.rated = request.rating is not None
        # The backend takes MAX_COMMENT characters, and the placeholders can make the masked
        # comment longer than what was typed. The team then gets the thumb and the reasons, and
        # the whole comment stays in feedback.jsonl.
        unchecked = bool(note)  # the comment could not be masked, so it was left out
        too_long = comment is not None and len(comment) > MAX_COMMENT
        if too_long:
            note = (
                "Your thumb reached the team, but not your comment: with its placeholders it is "
                f"longer than {MAX_COMMENT} characters. It stays on this laptop only."
            )
        try:
            client.send_feedback({**record, "comment": None} if too_long else record)
        except Exception as error:
            # The line in feedback.jsonl is written: the thumb is saved, on this laptop only.
            report_error("feedback", error)
            note = "Saved on this laptop only: the project's server could not be reached."
            if unchecked:
                note += (
                    " Your comment was not kept: the local model could not check it for "
                    "personal data."
                )
        return {"saved": True, "comment_saved": comment is not None, "note": note}

    if load_model:
        model.start()
    return app
