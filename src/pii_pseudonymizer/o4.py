"""Run the scripted O4 requests through the app without calling the backend or LLM over HTTP."""

import argparse
import json
import os
import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

import sentry_sdk
from fastapi.testclient import TestClient
from sentry_sdk.transport import Transport

from pii_pseudonymizer import backend, client, engine
from pii_pseudonymizer.app import create_app
from pii_pseudonymizer.baselines import load_gliner2, load_gliner2_int8
from pii_pseudonymizer.delivery import load_delivered_student
from pii_pseudonymizer.local_model import LocalModel
from pii_pseudonymizer.metrics import coverage, is_protected
from pii_pseudonymizer.monitoring import init_sentry
from pii_pseudonymizer.spans import Detector, Span, check_span

APP_URL = "http://127.0.0.1:8501"
PLACEHOLDER = re.compile(r"<[A-Z_]+_\d+>")
SEPARATOR = "\n--- O4 ---\n"
BOUNDARIES = ("backend", "sentry", "llm")
RESTORABLE_LABELS = {*engine.RULE_LABELS, *engine.MODEL_LABELS}


class KeepEnvelopes(Transport):
    """Keeps what would reach Sentry instead of sending it."""

    def __init__(self):
        super().__init__()
        self.envelopes: list[bytes] = []

    def capture_envelope(self, envelope):
        self.envelopes.append(envelope.serialize())

    def take(self) -> list[dict]:
        """Flush and return each JSON line of the kept envelopes, decoded."""
        sentry_sdk.flush()
        decoded = []
        for envelope in self.envelopes:
            for line in envelope.splitlines():
                try:
                    decoded.append(json.loads(line))
                except ValueError:
                    decoded.append({"raw": line.decode("utf-8", errors="replace")})
        self.envelopes.clear()
        return decoded


@contextmanager
def monitoring() -> Iterator[KeepEnvelopes]:
    """Sentry as the app starts it with SENTRY_DSN set, with a transport that keeps envelopes."""
    keep = KeepEnvelopes()
    with patch.dict(os.environ, {"SENTRY_DSN": "https://public@sentry.example/1"}):
        init_sentry(transport=keep)
    try:
        yield keep
    finally:
        sentry_sdk.get_client().close()
        sentry_sdk.init(dsn=None)


@dataclass
class RequestRun:
    request: dict
    sources: dict[str, str]
    detected: dict[str, list[Span]]
    captures: dict[str, list[dict]]
    restoration: dict


def placeholder_label(label: str) -> str:
    adapted = engine.PLACEHOLDER_TYPES.get(label.lower(), label.upper())
    # The app has no generic token. Use a restorable label for the remaining categories.
    return adapted if adapted in RESTORABLE_LABELS else "PERSON"


def strings(value: object) -> Iterator[str]:
    """Read decoded JSON strings separately, so a hit cannot span two fields."""
    if isinstance(value, str):
        yield " ".join(value.split())
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from strings(key)
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)


def trace(
    request: dict, sources: dict[str, str], detected: dict[str, list[Span]], captures: dict
) -> dict:
    masked = {name: coverage(text, detected[name]) for name, text in sources.items()}
    captured_strings = {name: list(strings(payloads)) for name, payloads in captures.items()}

    def found_in(text, label):
        value = " ".join(text.split())
        compact = label == "IBAN"
        if compact:
            value = value.replace(" ", "")
        return [
            name
            for name, fields in captured_strings.items()
            if value
            and any(value in (field.replace(" ", "") if compact else field) for field in fields)
        ]

    values = []
    for planted in request["values"]:
        occurrences = []
        for occurrence in planted["occurrences"]:
            name = occurrence["source"]
            span = Span(occurrence["start"], occurrence["end"], planted["label"])
            text = sources[name]
            check_span(span, text)
            if text[span.start : span.end] != planted["value"]:
                raise ValueError(f"{planted['id']}: value does not match its occurrence in {name}")
            occurrences.append({**occurrence, "detected": is_protected(text, span, masked[name])})
        values.append(
            {
                "id": planted["id"],
                "detected": all(item["detected"] for item in occurrences),
                "occurrences": occurrences,
                "found_in": found_in(planted["value"], planted["label"]),
            }
        )
    return {
        "values": values,
        "spans": {
            name: [
                {
                    **asdict(span),
                    "found_in": found_in(sources[name][span.start : span.end], span.label),
                }
                for span in spans
            ]
            for name, spans in detected.items()
        },
    }


def expected_restorations(source: str, spans: list[Span], masked: str) -> Iterator[tuple[str, str]]:
    """Read generated tokens at the replacement positions in the masked text."""
    source_end = masked_end = 0
    for span in spans:
        unchanged = source[source_end : span.start]
        token = PLACEHOLDER.match(masked, masked_end + len(unchanged))
        if token is None or not masked.startswith(unchanged, masked_end):
            raise ValueError("Masked text does not match the recorded mask spans")
        yield token.group(), source[span.start : span.end]
        source_end, masked_end = span.end, token.end()
    if masked[masked_end:] != source[source_end:]:
        raise ValueError("Masked text has changes after the last recorded mask span")


def check_restoration(tokens: list[str], displayed: str, expected: dict[str, str]) -> dict:
    # Separators keep each occurrence testable even if a stored value contains line breaks.
    parts = displayed.split(SEPARATOR)
    failures = [
        token
        for index, token in enumerate(tokens)
        if index >= len(parts)
        or " ".join(parts[index].split()) != " ".join(expected.get(token, token).split())
    ]
    if len(parts) > max(1, len(tokens)):
        raise ValueError("The displayed response contains extra restoration segments")
    intact = sum(token in expected for token in tokens)
    return {
        "intact": intact,
        "restored": intact - sum(token in expected for token in failures),
        "failures": failures,
    }


def run_request(
    request: dict, directory: Path, detector: Detector, sentry: KeepEnvelopes | None = None
) -> RequestRun:
    paths = [directory / file for file in request["files"]]
    uploads = [(path.name, path.read_bytes()) for path in paths]
    sources: dict[str, str] = {}
    detected: dict[str, list[Span]] = {}
    # With monitoring on, captures["sentry"] gets the decoded envelopes of this request.
    captures: dict[str, list[dict]] = {name: [] for name in BOUNDARIES}
    tokens: list[str] = []
    original_spans, original_detect = engine._spans, engine._detect

    def model_and_rules(text, patterns):
        spans = detector.detect(text, lang=request["lang"])
        for span in spans:
            check_span(span, text)
        # Supply offsets directly. The app still adds its own rules and merges overlaps.
        return original_spans(text, patterns) + [
            (span.start, span.end, placeholder_label(span.label)) for span in spans
        ]

    def record_detection(texts, *args, **kwargs):
        spans = original_detect(texts, *args, **kwargs)
        if not sources:  # the message; later calls mask the LLM's answer for the next one
            names = (["prompt"] if request["prompt"].strip() else []) + [n for n, _ in uploads]
            sources.update(zip(names, texts, strict=True))
            detected.update(zip(names, spans, strict=True))
        return spans

    def send_to_backend(outgoing, timeout):
        captures["backend"].append(
            {
                "url": outgoing.full_url,
                "method": outgoing.get_method(),
                "headers": dict(outgoing.header_items()),
                "body": json.loads(outgoing.data),
            }
        )
        reply = api.request(
            outgoing.get_method(),
            urlsplit(outgoing.full_url).path,
            headers=outgoing.header_items(),
            content=outgoing.data,
        )
        reply.raise_for_status()
        return BytesIO(reply.content)

    def send_to_llm(outgoing, timeout):
        payload = json.loads(outgoing.data)
        captures["llm"].append(payload)
        for message in payload["messages"]:
            if message["role"] == "user":
                tokens.extend(PLACEHOLDER.findall(message["content"]))
        reply = {"choices": [{"message": {"content": SEPARATOR.join(tokens)}}]}
        return BytesIO(json.dumps(reply).encode())

    with (
        TestClient(backend.app) as api,
        patch.dict("os.environ", {"PII_BACKEND_TOKEN": "o4-test"}),
        patch.dict("os.environ", {}) as environment,
        patch.object(engine, "ask_model", return_value=[]),
        patch.object(engine, "_spans", model_and_rules),
        patch.object(engine, "_detect", record_detection),
        patch.object(client.urllib.request, "urlopen", send_to_backend),
        patch.object(backend._opener, "open", send_to_llm),
    ):
        environment.pop("PII_MODEL_CHANNEL", None)
        app = create_app(model=LocalModel(None), load_model=False)
        page = TestClient(app, base_url=APP_URL)
        page.headers["X-PII-Session"] = app.state.token
        form = [("prompt", (None, request["prompt"])), ("conversation_id", (None, ""))]
        form += [("files", (name, data)) for name, data in uploads]
        reply = page.post("/api/messages", files=form)
        events = {}
        for line in reply.text.splitlines() if reply.status_code == 200 else []:
            event = json.loads(line)
            events[event["event"]] = event
        if sentry is not None:
            captures["sentry"] = sentry.take()

    if "answer" not in events or len(captures["backend"]) != 1 or len(captures["llm"]) != 1:
        errors = [events.get("error", {}).get("message", reply.text[:200])]
        raise RuntimeError(
            f"{request['id']}: request did not complete through both boundaries: {errors}"
        )
    # The page highlights exactly what was masked.
    shown = [
        [part["value"] for part in source["segments"] if "value" in part]
        for source in events["detected"]["sources"]
    ]
    recorded = [
        [sources[name][span.start : span.end] for span in spans] for name, spans in detected.items()
    ]
    if shown != recorded:
        raise RuntimeError(f"{request['id']}: the page shows other values than were masked")

    masked_texts = events["masked"]["texts"]
    expected = dict(
        pair
        for (name, source), masked in zip(sources.items(), masked_texts, strict=True)
        for pair in expected_restorations(source, detected[name], masked)
    )
    displayed = "".join(part["text"] for part in events["answer"]["parts"])
    restoration = check_restoration(tokens, displayed, expected)
    return RequestRun(request, sources, detected, captures, restoration)


def run(manifest: Path, detector: Detector, *, with_monitoring: bool = False) -> dict:
    """With monitoring, Sentry runs as with SENTRY_DSN set, and what it would send is scanned
    like the two other boundaries."""
    lines = manifest.read_text(encoding="utf-8").splitlines()
    requests = [json.loads(line) for line in lines if line.strip()]
    if with_monitoring:
        with monitoring() as sentry:
            runs = [run_request(item, manifest.parent, detector, sentry) for item in requests]
    else:
        runs = [run_request(item, manifest.parent, detector) for item in requests]
    captures = {
        name: [payload for item in runs for payload in item.captures[name]] for name in BOUNDARIES
    }
    requests = [
        {
            "id": item.request["id"],
            "capture_counts": {name: len(payloads) for name, payloads in item.captures.items()},
            **trace(item.request, item.sources, item.detected, captures),
            "restoration": item.restoration,
        }
        for item in runs
    ]
    values = [value for request in requests for value in request["values"]]
    if not values or len({value["id"] for value in values}) != len(values):
        raise ValueError("Expected unique planted IDs in a non-empty O4 manifest")
    misses = {value["id"] for value in values if not value["detected"]}
    app_leaks = {value["id"] for value in values if value["detected"] and value["found_in"]}
    intact = sum(request["restoration"]["intact"] for request in requests)
    restored = sum(request["restoration"]["restored"] for request in requests)
    return {
        "runtime": detector.runtime,
        "monitoring": with_monitoring,
        "planted": len(values),
        "detected": len(values) - len(misses),
        "app_leaks": sorted(app_leaks),
        "detector_misses": sorted(misses),
        "all_leaks": sorted(misses | app_leaks),
        "restored": restored,
        "intact": intact,
        "requests": requests,
    }


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    loaders = {
        "gliner2": load_gliner2,
        "gliner2-int8": load_gliner2_int8,
        "delivered-student": load_delivered_student,
    }
    parser.add_argument("detector", choices=loaders)
    parser.add_argument("manifest", type=Path)
    parser.add_argument(
        "--monitoring", action="store_true", help="scan what Sentry would receive too"
    )
    args = parser.parse_args(argv)
    report = {
        "detector": args.detector,
        **run(args.manifest, loaders[args.detector](), with_monitoring=args.monitoring),
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
