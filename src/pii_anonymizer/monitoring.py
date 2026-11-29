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
    return event


# Attributes that a metric would otherwise carry: the host name and the client of the request.
_METRIC_DETAILS = ("server.address", "user_agent.original", "client.address")


def _drop_metric_details(metric: dict, _hint: dict) -> dict:
    attributes = metric.get("attributes") or {}
    for key in list(attributes):
        if key in _METRIC_DETAILS or key.startswith(("url.", "http.", "user.")):
            del attributes[key]
    return metric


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
        server_name="pii-anonymizer",
    )


def injected_slowdown() -> float:
    """Seconds to wait before detection, to fire the O5 alert in test runs only. Off (0) unless
    PII_TEST_SLOWDOWN_SECONDS is set."""
    return float(os.environ.get("PII_TEST_SLOWDOWN_SECONDS", "0"))
