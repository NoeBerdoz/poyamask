"""Talk to our backend and fetch approved model archives."""

import json
import os
import urllib.request
from urllib.parse import urlsplit

BACKEND_URL = os.environ.get("PII_BACKEND_URL", "http://127.0.0.1:8000")
FEEDBACK_TIMEOUT_SECONDS = 5


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


_delivery_opener = urllib.request.build_opener(_NoRedirect())


def _authorization() -> dict[str, str]:
    return {"Authorization": f"Bearer {os.environ.get('PII_BACKEND_TOKEN', '')}"}


def ask_backend(text: str) -> str:
    """Return the backend's response to pseudonymized content.

    Raises OSError if the backend cannot be reached or refuses the request.
    """
    request = urllib.request.Request(
        f"{BACKEND_URL}/answer",
        json.dumps({"text": text}).encode(),
        {"Content-Type": "application/json", **_authorization()},
    )
    with urllib.request.urlopen(request, timeout=300) as response:
        return json.load(response)["response"]


def send_feedback(record: dict) -> None:
    """Send one feedback record of feedback.py to the backend, which stores it for the project
    team. The backend dates the file itself, so the record goes without its time.

    Raises OSError if the backend cannot be reached or refuses the record.
    """
    body = {key: value for key, value in record.items() if key != "time"}
    request = urllib.request.Request(
        f"{BACKEND_URL}/feedback",
        json.dumps(body).encode(),
        {"Content-Type": "application/json", **_authorization()},
    )
    # A short wait: the thumb is already saved on this laptop, and the page waits for this reply.
    with urllib.request.urlopen(request, timeout=FEEDBACK_TIMEOUT_SECONDS):
        pass


def model_offer(channel: str) -> object:
    endpoint = urlsplit(BACKEND_URL)
    local_http = endpoint.scheme == "http" and endpoint.hostname in {
        "127.0.0.1",
        "::1",
        "localhost",
    }
    if (
        not endpoint.hostname
        or endpoint.username is not None
        or endpoint.query
        or endpoint.fragment
        or (endpoint.scheme != "https" and not local_http)
    ):
        raise ValueError("Model delivery requires a local backend or HTTPS")
    request = urllib.request.Request(
        f"{BACKEND_URL.rstrip('/')}/models/{channel}/latest", headers=_authorization()
    )
    with _delivery_opener.open(request, timeout=60) as response:
        body = response.read(8193)
    if len(body) > 8192:
        raise ValueError("Model offer is too large")
    return json.loads(body)


def open_model_archive(url: str):
    # Signed URLs carry their own credentials. Send only the request needed to get raw bytes.
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc != "storage.googleapis.com" or parts.fragment:
        raise ValueError("Expected a signed HTTPS URL from Cloud Storage")
    request = urllib.request.Request(url, headers={"Accept-Encoding": "gzip"})
    return _delivery_opener.open(request, timeout=60)
