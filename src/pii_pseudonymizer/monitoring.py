"""Sentry for the app and the backend, without any prompt, file text, response or mapping value.

Sentry starts only when SENTRY_DSN is set. Without it, nothing is sent.
"""

import os

import sentry_sdk
from sentry_sdk.utils import iter_event_stacktraces


def _drop_text(event: dict, _hint: dict) -> dict:
    """Keep the type and the stack trace of an error, never a text that may quote content:
    exception and log messages, and breadcrumbs. Nor what says whose laptop it is or what the
    request carried: the request (its address and headers, with the app's page token), the
    command line, and the absolute paths of the stack frames (they hold the user name)."""
    for exception in (event.get("exception") or {}).get("values", []):
        exception["value"] = ""
    for stacktrace in iter_event_stacktraces(event):
        for frame in (stacktrace or {}).get("frames") or ():
            frame.pop("abs_path", None)
            if filename := frame.get("filename"):
                frame["filename"] = filename.replace("\\", "/").rsplit("/", 1)[-1]
    for key in ("logentry", "message", "breadcrumbs", "request", "extra", "user"):
        event.pop(key, None)
    # The trace context, with its sampling context that the SDK moves into the envelope header:
    # both can come from a visitor's baggage or trace headers.
    (event.get("contexts") or {}).pop("trace", None)
    return event


# Attributes that a metric would otherwise carry: the host name and the client of the request.
_METRIC_DETAILS = ("server.address", "user_agent.original", "client.address")


def _drop_metric_details(metric: dict, _hint: dict) -> dict:
    attributes = metric.get("attributes") or {}
    for key in list(attributes):
        if key in _METRIC_DETAILS or key.startswith(("url.", "http.", "user.")):
            del attributes[key]
    # A trace ID can be continued from the headers of the request.
    metric["trace_id"] = metric["span_id"] = None
    return metric


# The headers that let a request continue a trace, with the values that the sender chooses.
_TRACE_HEADERS = frozenset({b"sentry-trace", b"baggage", b"traceparent", b"tracestate"})


def without_trace_headers(asgi_app):
    """Serve asgi_app without the trace headers of the request, so that Sentry's instrumentation,
    which wraps the app itself, never continues a trace that a visitor chose."""

    async def served(scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            headers = [(k, v) for k, v in scope["headers"] if k.lower() not in _TRACE_HEADERS]
            scope = {**scope, "headers": headers}
        await asgi_app(scope, receive, send)

    return served


def init_sentry(transport=None) -> None:
    """Start Sentry from SENTRY_DSN. The tests pass their own transport."""
    sentry_sdk.init(
        dsn=os.environ.get("SENTRY_DSN"),
        transport=transport,
        # No request bodies, no user details, and of each stack frame only its file, line and
        # function: no local variables, no source lines.
        data_collection={
            "user_info": False,
            "http_bodies": [],
            "stack_frame_variables": False,
            "frame_context_lines": 0,
        },
        before_send=_drop_text,
        before_send_metric=_drop_metric_details,
        # A fixed name in place of the host name of the laptop.
        server_name="pii-pseudonymizer",
    )


def injected_slowdown() -> float:
    """Seconds to wait before detection in the O5 test. An unset or empty value means zero."""
    return float(os.environ.get("PII_TEST_SLOWDOWN_SECONDS") or "0")
