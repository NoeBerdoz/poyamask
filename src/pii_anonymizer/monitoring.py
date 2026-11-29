"""Sentry for the app and the backend, without any prompt, file text, response or mapping value.

Sentry starts only when SENTRY_DSN is set. Without it, nothing is sent.
"""

import os

import sentry_sdk


def _drop_text(event: dict, _hint: dict) -> dict:
    """Keep the type and the stack trace of an error, never a text that may quote content:
    exception and log messages, and breadcrumbs."""
    for exception in (event.get("exception") or {}).get("values", []):
        exception["value"] = ""
    for key in ("logentry", "message", "breadcrumbs"):
        event.pop(key, None)
    return event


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
    )


def injected_slowdown() -> float:
    """Seconds to wait before detection, to fire the O5 alert in test runs only. Off (0) unless
    PII_TEST_SLOWDOWN_SECONDS is set."""
    return float(os.environ.get("PII_TEST_SLOWDOWN_SECONDS", "0"))
