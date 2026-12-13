# ruff: noqa: E501 (the checks are JavaScript snippets, kept on one line each)
"""Check the interface in a real browser, with a fake model and a fake backend.

    uv run python scripts/check_ui.py serve [--channel demo]   # look at it by hand
    uv run python scripts/check_ui.py check [--shots DIR]      # run the page checks

The checks drive the installed Chrome through agent-browser (https://agent-browser.dev), a
command-line tool outside this project; without it, `check` stops and says so. They assert what a
user sees: the rendered text, the masking list, warnings and errors, disabled buttons, and that
no image request leaves the page. All values are invented.
"""

import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import uvicorn

from pii_pseudonymizer import client, engine, model_delivery
from pii_pseudonymizer.app import create_app
from pii_pseudonymizer.local_model import LocalModel
from pii_pseudonymizer.model_delivery import ModelStore
from pii_pseudonymizer.spans import Span

# What the fake model finds, with the placeholder types that engine.ask_model() returns.
NAMES = {
    "Léa Fontannaz": "PERSON",
    "Boulangerie Rochat SA": "COMPANY",
    "Rue du Lac 12": "ADDRESS",
    "1400 Yverdon-les-Bains": "ADDRESS",
    "Marie Dupont": "PERSON",
}
# The fake backend: what it answers, chosen by the check that runs.
MEDIA = ["light"]  # the colour scheme of the screenshots, set by --media
SCENARIO = {"answer": None, "fail": None, "delay": 1.2, "received": []}


def fake_detect(text):
    time.sleep(0.12)
    return [
        Span(match.start(), match.end(), label)
        for value, label in NAMES.items()
        for match in re.finditer(re.escape(value), text)
    ]


def fake_backend(text):
    SCENARIO["received"].append(text)
    time.sleep(SCENARIO["delay"])
    if SCENARIO["fail"]:
        raise OSError(SCENARIO["fail"])
    if SCENARIO["answer"] is not None:
        return SCENARIO["answer"]
    current = text.rsplit("New message:\n", 1)[-1]
    tokens = list(dict.fromkeys(re.findall(r"<[A-Z_]+_\d+>", current)))
    person = next((t for t in tokens if t.startswith("<PERSON")), "")
    others = ", ".join(t for t in tokens if t != person)
    return (
        f"Bonjour {person}, oui, la retenue est juste : 5,3 % de 68 400 CHF font 3 625,20 CHF.\n\n"
        f"Brouillon pour votre caisse :\n« Je vous écris au sujet de mes cotisations. "
        f"Références : {others or 'aucune'}.\n{person} »"
    )


def channel_store(root: Path):
    """Approved archives served by a fake backend, for the install and fallback checks."""
    offers = {}

    def publish(version, broken=False):
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode="w:gz") as archive:
            config = json.dumps({"version": version}).encode()
            member = tarfile.TarInfo("config.json")
            member.size = len(config)
            archive.addfile(member, io.BytesIO(config))
        blob = data.getvalue()
        offers["latest"] = {
            "channel": "demo",
            "model": "pii-student-demo",
            "version": version,
            "sha256": hashlib.sha256(blob).hexdigest(),
            "size_bytes": len(blob),
            "gate_run_id": f"{version:032x}",
            "download_url": f"https://storage.googleapis.com/v{version}",
            "blob": None if broken else blob,
        }

    def offer(channel):
        if "latest" not in offers:
            from urllib.error import HTTPError

            raise HTTPError("", 404, "none", {}, None)
        return {k: v for k, v in offers["latest"].items() if k != "blob"}

    def open_archive(url):
        if offers["latest"]["blob"] is None:
            raise TimeoutError("download failed")
        return io.BytesIO(offers["latest"]["blob"])

    client.model_offer = offer
    client.open_model_archive = open_archive
    engine.load_model = lambda path: SimpleNamespace(detect=fake_detect)
    os.environ["PII_MODEL_STORE"] = str(root)
    return publish


def start(port: int, channel: str | None, root: Path):
    engine.ask_model = fake_detect
    client.ask_backend = fake_backend
    # The feedback stays in feedback.jsonl: no record goes to a real backend.
    client.send_feedback = lambda record: None
    client.BACKEND_URL = "http://127.0.0.1:8000"
    engine.MODEL = "gliner2-pii"
    publish = channel_store(root) if channel else None
    app = create_app(port=port, model=LocalModel(channel), load_model=False)
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", access_log=False)
    )
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    return server, publish


# ---------- the browser ----------


class Browser:
    def __init__(self, session: str):
        self.session = session

    def run(self, *args, check=True) -> str:
        result = subprocess.run(
            ["agent-browser", "--session", self.session, *args],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if check and result.returncode:
            raise RuntimeError(f"agent-browser {args[0]}: {result.stderr or result.stdout}")
        return result.stdout.strip()

    def js(self, script: str):
        out = self.run("eval", f"JSON.stringify((() => {{ {script} }})())")
        value = json.loads(out)
        return json.loads(value) if isinstance(value, str) else value

    def wait_for(self, condition: str, timeout=20.0):
        end = time.time() + timeout
        while time.time() < end:
            if self.js(f"return !!({condition})"):
                return
            time.sleep(0.25)
        raise AssertionError(f"timed out waiting for: {condition}")

    def send(self, text: str, files=()):
        # Wait for the previous stream to finish before changing the draft.
        self.wait_for("!document.querySelector('#ta').readOnly")
        self.run("fill", "#ta", text)
        for path in files:
            self.run("upload", "#fileInput", str(path))
        self.wait_for("!document.querySelector('#send').disabled")
        before = self.js("return document.querySelectorAll('.turn').length")
        self.run("click", "#send")
        return before


# The text a reader sees: a restored value without its hidden chip and type tag.
VISIBLE = (
    "const visible = (n) => { const c = n.cloneNode(true); "
    "c.querySelectorAll('.pii-c, .pii-tag').forEach((x) => x.remove()); return c.textContent };"
)


def last_turn(field: str) -> str:
    return (
        f"(() => {{ {VISIBLE} const t = [...document.querySelectorAll('.turn')].at(-1); "
        f"return {field} }})()"
    )


def check_draft_switching(b: Browser, attachment: Path, expect):
    def completed(stage, before=0):
        b.wait_for(
            f"document.querySelectorAll('.turn').length > {before} && "
            + last_turn(f"t.dataset.s === '{stage}'")
            + " && !document.querySelector('#ta').readOnly"
        )

    def open_saved(title):
        b.wait_for(
            "Array.from(document.querySelectorAll('#hist button span:first-child')).some("
            f"n => n.textContent === {json.dumps(title)})"
        )
        b.js(
            "Array.from(document.querySelectorAll('#hist button span:first-child')).find("
            f"n => n.textContent === {json.dumps(title)}).parentElement.click(); return true"
        )
        b.wait_for(f"document.querySelector('#title').textContent === {json.dumps(title)}")

    def draft():
        return b.js(
            "return [document.querySelector('#ta').value, "
            "Array.from(document.querySelectorAll('#att button'), b => b.getAttribute('aria-label'))]"
        )

    b.run("click", "#newChat")
    b.send("Meeting notes")
    completed("restored")
    private_prompt = "Summarize the attachment."
    marker = "the meeting is on Tuesday"
    for destination in ("New chat", "Trail notes"):
        SCENARIO.update(fail="Temporary backend failure")
        completed("error", b.send(private_prompt, [attachment]))
        first_payload = SCENARIO["received"][-1]
        SCENARIO.update(fail=None)

        if destination == "New chat":
            b.run("click", "#newChat")
            public_prompt = "Trail notes"
        else:
            open_saved(destination)
            public_prompt = "Which trail is shortest?"
        expect(
            f"draft switch via {destination}: the destination composer is empty",
            draft() == ["", []],
        )
        completed("restored", b.send(public_prompt))
        capture = SCENARIO["received"][-1]
        expect(
            f"draft switch via {destination}: no old prompt or attachment in the backend capture",
            capture.rsplit("New message:\n", 1)[-1] == public_prompt
            and private_prompt not in capture
            and marker not in capture,
        )

        open_saved("Meeting notes")
        restored = draft() == [private_prompt, [f"Remove {attachment.name}"]]
        expect(f"draft switch via {destination}: returning restores both parts", restored)
        if restored:
            before = b.js("return document.querySelectorAll('.turn').length")
            b.run("click", "#send")
            completed("restored", before)
        expect(
            f"draft switch via {destination}: retry sends the identical backend payload",
            restored and first_payload == SCENARIO["received"][-1] and marker in first_payload,
        )

    # A local rejection before the first read event has no server conversation to open.
    b.run("click", "#newChat")
    sent = len(SCENARIO["received"])
    oversized = "x" * 14001
    completed("error", b.send(oversized, [attachment]))
    b.run("click", "#newChat")
    draft_entry = "Array.from(document.querySelectorAll('#hist button')).find(b => b.lastElementChild.textContent === 'Draft')"
    try:
        b.wait_for(draft_entry, timeout=3)
    except AssertionError:
        expect("first failed send: its draft can be reopened from the list", False)
    else:
        b.js(f"{draft_entry}.click(); return true")
        expect(
            "first failed send: its draft can be reopened from the list",
            draft() == [oversized, [f"Remove {attachment.name}"]]
            and len(SCENARIO["received"]) == sent,
        )


def check_manual(browser: Browser, base: str, shots: Path | None):
    failures = []

    def expect(name, condition):
        print(("ok   " if condition else "FAIL ") + name)
        if not condition:
            failures.append(name)

    b = browser
    b.run("open", base)
    b.run("set", "viewport", "1366", "768")
    b.run("set", "media", *MEDIA)
    b.wait_for("document.querySelector('#app').dataset.s === 'ready'")
    page = b.js(
        "return { label: document.querySelector('label[for=ta]').textContent,"
        " attach: document.querySelector('#attach').textContent.trim(),"
        " send: document.querySelector('#send').textContent.trim(),"
        " sendDisabled: document.querySelector('#send').disabled,"
        " install: document.querySelector('#install').hidden,"
        " version: document.querySelector('#version').disabled,"
        " caption: document.querySelector('#modelCap').textContent }"
    )
    expect(
        "manual: labelled message, attach and send controls",
        page["label"] == "Message"
        and page["attach"] == "Attach a file"
        and page["send"] == "Send"
        and page["sendDisabled"],
    )
    expect(
        "manual: privacy line names the model and the backend",
        "on this device" in page["caption"] and "127.0.0.1:8000" in page["caption"],
    )
    expect("manual: no install or history controls", page["install"] and page["version"])
    if shots:
        b.run("screenshot", str(shots / f"ready-{MEDIA[0]}.png"))

    # Whitespace only: the page says what to do, and nothing is sent.
    SCENARIO["received"].clear()
    b.run("fill", "#ta", "   ")
    expect(
        "empty: whitespace keeps Send disabled",
        b.js("return document.querySelector('#send').disabled"),
    )
    b.run("press", "Enter")
    b.wait_for("document.querySelector('#hint').textContent.includes('first')")
    expect(
        "empty: asks for a message or a file",
        b.js("return document.querySelector('#hint').textContent")
        == "Write a message or attach a file first.",
    )
    expect("empty: nothing sent", SCENARIO["received"] == [])

    # A message with a file: values, ledger, masked text, restored answer, timing.
    tmp = Path(tempfile.mkdtemp())
    certificate = tmp / "certificat-salaire-2025.txt"
    certificate.write_text(
        "Employée : Léa Fontannaz\nN° AVS : 756.4821.9375.09\nEmployeur : Boulangerie Rochat SA, "
        "Rue du Lac 12, 1400 Yverdon-les-Bains\nSalaire brut : 68 400.00 CHF\n"
        "Versement : CH93 0076 2011 6238 5295 7",
        encoding="utf-8",
    )
    b.run("fill", "#ta", "")
    b.run("upload", "#fileInput", str(certificate))
    expect(
        "attachment: a file alone enables Send",
        b.js("return !document.querySelector('#send').disabled"),
    )
    b.run("click", "#att button")
    expect(
        "attachment: removing the last file disables Send",
        b.js("return document.querySelector('#send').disabled"),
    )
    SCENARIO.update(answer=None, fail=None, delay=2.5)
    b.send(
        "Bonjour, je suis Léa Fontannaz 🙂. La retenue AVS est-elle juste ? Mon numéro : "
        "+41 79 412 58 03.",
        [certificate],
    )
    if shots:
        b.wait_for(last_turn("t && ['masked', 'waiting', 'restored'].includes(t.dataset.s)"))
        b.run("screenshot", str(shots / f"masked-{MEDIA[0]}.png"))
        b.wait_for(last_turn("t && ['waiting', 'restored'].includes(t.dataset.s)"))
        b.run("screenshot", str(shots / f"waiting-{MEDIA[0]}.png"))
    b.wait_for(last_turn("t && t.dataset.s === 'restored'"))
    time.sleep(3)
    view = b.js(
        VISIBLE + "const t = [...document.querySelectorAll('.turn')].at(-1);"
        "return { ledger: [...document.querySelectorAll('#ledger li')].map(li => [li.querySelector('.v').textContent, li.querySelector('.chip').textContent]),"
        " answer: visible(t.querySelector('.text')), warn: t.querySelector('.warn').hidden,"
        " trip: document.querySelector('#tripFig').textContent, ms: document.querySelector('#msFig').textContent,"
        " sent: document.querySelector('#wireTx').textContent, emojiValue: [...t.querySelectorAll('.bubble .pii-v')].map(v => v.textContent),"
        " note: document.querySelector('#msNote').textContent, thumbs: !!t.querySelector('.up') && getComputedStyle(t.querySelector('.actions')).visibility }"
    )
    expect(
        "message: ledger lists values and placeholders",
        ["Léa Fontannaz", "<PERSON_1>"] in view["ledger"]
        and any(v[1].startswith("<IBAN_") for v in view["ledger"])
        and len(view["ledger"]) == 7,
    )
    expect(
        "message: restored answer shows the real values",
        "Bonjour Léa Fontannaz" in view["answer"] and "<PERSON_1>" not in view["answer"],
    )
    expect("message: no warning", view["warn"])
    expect("message: timing shown", view["trip"].endswith(" s") and view["ms"] not in ("-", ""))
    expect(
        "message: median and p95 with the count",
        "Median" in view["note"] and "p95" in view["note"] and "1 message" in view["note"],
    )
    expect(
        "message: the sheet holds only placeholders",
        "Léa" not in view["sent"]
        and "<PERSON_1>" in view["sent"]
        and "certificat" not in view["sent"],
    )
    expect(
        "message: highlight after an emoji is on the name",
        view["emojiValue"][:1] == ["Léa Fontannaz"],
    )
    expect("message: the backend got only placeholders", "Léa" not in SCENARIO["received"][-1])
    if shots:
        b.run("screenshot", str(shots / f"restored-{MEDIA[0]}.png"))
        b.js("document.querySelector('#openSheet').click(); return true")
        time.sleep(0.6)
        b.run("screenshot", str(shots / f"sheet-{MEDIA[0]}.png"))
        b.run("press", "Escape")

    # A thumb keeps the result on screen.
    b.js("[...document.querySelectorAll('.turn')].at(-1).querySelector('.up').click(); return true")
    b.wait_for(last_turn("t.querySelector('.fb-note').textContent.includes('Saved')"))
    shown = b.js("return " + last_turn("visible(t.querySelector('.text'))"))
    expect("thumbs up: result still visible", "Léa Fontannaz" in shown)
    b.js(
        "[...document.querySelectorAll('.turn')].at(-1).querySelector('.down').click(); return true"
    )
    time.sleep(0.5)
    b.js(
        "const t = [...document.querySelectorAll('.turn')].at(-1); t.querySelectorAll('.reason')[2].click();"
        "const c = t.querySelector('.fb-text'); c.value = 'Le brouillon oublie mon adresse, Rue du Lac 12.';"
        "c.dispatchEvent(new Event('input')); return true"
    )
    b.wait_for(last_turn("t.querySelector('.prev').textContent.includes('<ADDRESS')"))
    if shots:
        b.run("screenshot", str(shots / f"feedback-{MEDIA[0]}.png"))
    b.js(
        "[...document.querySelectorAll('.turn')].at(-1).querySelector('.fb-send').click(); return true"
    )
    b.wait_for(
        last_turn("t.querySelector('.fb-note').textContent.includes('without personal data')")
    )
    saved = Path("feedback.jsonl").read_text(encoding="utf-8").splitlines()[-1]
    expect(
        "thumbs down: the comment is saved pseudonymized",
        "<ADDRESS_" in saved and "Rue du Lac" not in saved and '"rating": "down"' in saved,
    )

    # An image in the answer stays text, and no image request leaves the page.
    b.run("network", "requests", "--clear")
    SCENARIO.update(answer="Voici : ![](https://example.com/x.png?q=<PERSON_1>)", delay=0.3)
    b.send("Encore Léa Fontannaz.")
    b.wait_for(
        last_turn(
            "t && ['restored','error'].includes(t.dataset.s) && t.querySelector('.text').textContent.includes('example')"
        )
    )
    time.sleep(1)
    image = b.js(
        VISIBLE + "const t = [...document.querySelectorAll('.turn')].at(-1);"
        "return { text: visible(t.querySelector('.text')), imgs: t.querySelectorAll('img').length }"
    )
    requests = b.run("network", "requests", "--filter", "example.com", check=False)
    expect(
        "image: shown verbatim as text",
        image["text"] == "Voici : ![](https://example.com/x.png?q=Léa Fontannaz)",
    )
    expect("image: no image element", image["imgs"] == 0)
    expect("image: no request to the image host", "example.com" not in requests)

    # The nine damaged placeholders: each shows its warning.
    for token in [
        "<PERSON_3>",
        "PERSON_1",
        "<person_1>",
        "<PERSON_1",
        "[PERSON_2]",
        "<PERSON-1>",
        "<PERSON 1>",
        "< PERSON_1 >",
        "<email-1>",
    ]:
        SCENARIO.update(answer=f"<PERSON_1> et {token}.", delay=0.05)
        count = b.send("Marie Dupont, Léa Fontannaz, marie@example.ch")
        b.wait_for(
            f"document.querySelectorAll('.turn').length > {count} && "
            + last_turn("t.dataset.s === 'restored'")
        )
        warn = b.js(
            "return "
            + last_turn(
                "[t.querySelector('.warn').hidden, t.querySelector('.warn').textContent, t.querySelector('.text').textContent]"
            )
        )
        expect(
            f"corruption {token}: warning shows the token",
            not warn[0]
            and token.strip("[]") in warn[1]
            and warn[1].startswith("The response contains placeholders"),
        )

    # Success then a backend failure in the same chat.
    SCENARIO.update(answer=None, fail="HTTP Error 401: Unauthorized", delay=0.1)
    count = b.send("Et Marie Dupont ?")
    b.wait_for(
        f"document.querySelectorAll('.turn').length > {count} && "
        + last_turn("t.dataset.s === 'error'")
    )
    failed = b.js(
        "return "
        + last_turn(
            "({ err: t.querySelector('.err').textContent, text: t.querySelector('.text').textContent,"
            " thumbs: getComputedStyle(t.querySelector('.actions')).display, earlier: document.querySelectorAll('.turn[data-s=restored]').length })"
        )
    )
    expect("backend failure: the failed turn shows its error", "401" in failed["err"])
    expect(
        "backend failure: no answer and no thumbs",
        failed["text"] == "" and failed["thumbs"] == "none",
    )
    expect("backend failure: earlier answers stay apart", failed["earlier"] >= 2)
    if shots:
        b.run("screenshot", str(shots / f"backend-error-{MEDIA[0]}.png"))
    SCENARIO.update(fail=None)
    count = b.send("Et maintenant ?")
    b.wait_for(
        f"document.querySelectorAll('.turn').length > {count} && "
        + last_turn("t.dataset.s === 'restored'")
    )
    expect(
        "backend failure: the failed turn is not sent again",
        "Et <PERSON_" not in SCENARIO["received"][-1]
        and "Et maintenant" in SCENARIO["received"][-1],
    )

    # Retry the same submission without typing the prompt or choosing the file again.
    attachment = tmp / "retry.txt"
    attachment.write_text("The attachment says the meeting is on Tuesday.", encoding="utf-8")
    SCENARIO.update(fail="Temporary backend failure")
    sent = len(SCENARIO["received"])
    count = b.send("Summarize the attachment.", [attachment])
    b.wait_for(
        f"document.querySelectorAll('.turn').length > {count} && "
        + last_turn("t.dataset.s === 'error'")
    )
    b.wait_for("!document.querySelector('#send').disabled")
    expect(
        "attachment retry: the prompt and attachment remain visible",
        b.js(
            "return document.querySelector('#ta').value === 'Summarize the attachment.' && "
            "document.querySelector('#att').textContent.includes('retry.txt')"
        ),
    )
    SCENARIO.update(fail=None)
    b.run("click", "#send")
    b.wait_for(
        f"document.querySelectorAll('.turn').length > {count + 1} && "
        + last_turn("t.dataset.s === 'restored'")
    )
    first_payload, retry_payload = SCENARIO["received"][sent:]
    expect(
        "attachment retry: both backend payloads contain the same prompt and file",
        first_payload == retry_payload and "the meeting is on Tuesday" in first_payload,
    )
    b.wait_for("!document.querySelector('#ta').readOnly")
    expect(
        "attachment retry: success clears the prompt and attachment",
        b.js(
            "return !document.querySelector('#ta').value && !document.querySelector('#att').children.length && document.querySelector('#send').disabled"
        ),
    )

    # File and engine failures: the error names the file, nothing is sent.
    broken = tmp / "scan.pdf"
    broken.write_bytes(b"%PDF-broken")
    empty = tmp / "empty.txt"
    empty.write_text("   ")
    for path in (broken, empty):
        sent = len(SCENARIO["received"])
        count = b.send("Marie Dupont", [path])
        b.wait_for(
            f"document.querySelectorAll('.turn').length > {count} && "
            + last_turn("t.dataset.s === 'error'")
        )
        error = b.js("return " + last_turn("t.querySelector('.err').textContent"))
        expect(f"file {path.name}: error names the file", path.name in error)
        expect(f"file {path.name}: nothing sent", len(SCENARIO["received"]) == sent)
        b.wait_for("!document.querySelector('#send').disabled")
        b.js("document.querySelector('#att button')?.click(); return true")
    engine.ask_model = lambda text: (_ for _ in ()).throw(RuntimeError("torch failed"))
    sent = len(SCENARIO["received"])
    count = b.send("Marie Dupont")
    b.wait_for(
        f"document.querySelectorAll('.turn').length > {count} && "
        + last_turn("t.dataset.s === 'error'")
    )
    error = b.js("return " + last_turn("t.querySelector('.err').textContent"))
    expect(
        "engine failure: the error is shown",
        "could not finish, so nothing was sent" in error and "torch failed" in error,
    )
    expect("engine failure: nothing sent", len(SCENARIO["received"]) == sent)
    engine.ask_model = fake_detect

    # The restored chat uses the server's Unicode count and original trim warning.
    b.wait_for("!document.querySelector('#ta').readOnly")
    b.run("click", "#newChat")
    b.send("x" * 13956)
    b.wait_for(last_turn("t && t.dataset.s === 'restored'"))
    SCENARIO.update(answer="Reference PERSON_1.")
    count = b.send("Give me a reference.")
    b.wait_for(
        f"document.querySelectorAll('.turn').length > {count} && "
        + last_turn("t.dataset.s === 'restored'")
    )
    SCENARIO.update(answer=None)
    count = b.send("🙂 Continue.")
    b.wait_for(
        f"document.querySelectorAll('.turn').length > {count} && "
        + last_turn("t.dataset.s === 'restored'")
    )
    b.wait_for(
        "!document.querySelector('#ta').readOnly && document.querySelector('#hist [aria-current=page] button')"
    )
    counts = "return " + last_turn(
        "[t.querySelector('.n-chars').textContent, t.querySelector('.warn').textContent, "
        "document.querySelector('#sheetHistoryNote')?.textContent, "
        "document.querySelector('#sheetHistoryNote')?.hidden]"
    )
    b.run("click", "#openSheet")
    original = b.js(counts)
    expect(
        "history sheet: reports an unknown placeholder separately from trimming",
        "oldest 1" in original[1]
        and original[2]
        == "1 earlier message was left out because its reply contained an unknown placeholder."
        and original[3] is False,
    )
    b.run("press", "Escape")
    b.run("click", "#hist [aria-current=page] button")
    b.wait_for(last_turn("t && t.classList.contains('instant') && t.dataset.s === 'restored'"))
    expect(
        "reopened conversation: emoji character count and history warning are unchanged",
        original[0] == "11" and "oldest 1" in original[1] and b.js(counts) == original,
    )

    check_draft_switching(b, attachment, expect)

    console = b.run("errors", check=False)
    expect("no page errors", not console.strip() or "no errors" in console.lower())
    return failures


def check_channel(browser: Browser, base: str, publish, shots: Path | None):
    failures = []

    def expect(name, condition):
        print(("ok   " if condition else "FAIL ") + name)
        if not condition:
            failures.append(name)

    b = browser
    b.run("open", base)
    b.run("set", "viewport", "1366", "768")
    b.run("set", "media", *MEDIA)
    b.wait_for("document.querySelector('#app').dataset.s === 'failed'")
    first = b.js(
        "return { send: document.querySelector('#send').disabled, install: document.querySelector('#install').textContent,"
        " hidden: document.querySelector('#install').hidden }"
    )
    expect("channel: Send disabled without a model", first["send"])
    expect(
        "channel: install button offered",
        not first["hidden"] and first["install"] == "Install latest approved detection model",
    )
    b.run("click", "#install")
    b.wait_for("document.querySelector('#modelMsg').textContent.includes('retry')")
    expect(
        "channel: failed install says how to retry",
        b.js("return document.querySelector('#send').disabled"),
    )
    if shots:
        b.run("screenshot", str(shots / f"channel-needs-install-{MEDIA[0]}.png"))
    publish(1)
    finish_verification = threading.Event()

    def paused_digest():
        digest = hashlib.sha256()

        def hexdigest():
            if not finish_verification.wait(30):
                raise TimeoutError("Browser did not finish checking the verification view")
            return digest.hexdigest()

        return SimpleNamespace(update=digest.update, hexdigest=hexdigest)

    with patch.object(model_delivery, "hashlib", SimpleNamespace(sha256=paused_digest)):
        try:
            b.run("click", "#install")
            b.wait_for(
                "document.querySelector('.install-steps [aria-current]')?.dataset.phase === 'verify'"
            )
            step = b.js(
                "return { line: document.querySelector('#downloadDone').textContent,"
                " label: document.querySelector('.install-steps [aria-current]').lastElementChild.textContent };"
            )
            expect(
                "channel: verification shows the check step",
                step["line"] == "Download complete. Checking the file…"
                and step["label"] == "Verify download",
            )
            b.run("fill", "#ta", "A draft while the model installs")
            waiting = b.js(
                "return document.querySelector('#hint').textContent === "
                "'You can write now. Send unlocks when the model is installed.'"
                " && !document.querySelector('#ta').readOnly"
                " && !document.querySelector('#send').disabled"
                " && document.querySelector('#send').getAttribute('aria-disabled') === 'true'"
            )
            # Send stays pressable (#192): pressing it points at the model card and sends nothing.
            turns = b.js("return document.querySelectorAll('.turn').length")
            received = len(SCENARIO["received"])
            b.run("click", "#send")
            time.sleep(0.6)
            expect(
                "channel: drafting is available while Send waits for installation",
                waiting
                and b.js(
                    f"return document.querySelectorAll('.turn').length === {turns}"
                    " && document.querySelector('#ta').value === 'A draft while the model installs'"
                )
                and len(SCENARIO["received"]) == received,
            )
        finally:
            finish_verification.set()
    b.wait_for("document.querySelector('#version').textContent.includes('v1')")
    version = b.js(
        "return [document.querySelector('#version').textContent, document.querySelector('#send').disabled, document.querySelector('#install').textContent]"
    )
    expect(
        "channel: version and hash shown",
        re.search(r"pii-student-demo v1 / [0-9a-f]{7}", version[0]) is not None,
    )
    expect("channel: installation enables Send for the waiting draft", not version[1])
    b.run("fill", "#ta", "")
    expect(
        "channel: Send stays disabled with no draft",
        b.js("return document.querySelector('#send').disabled"),
    )
    expect("channel: update button", version[2] == "Install any available model update")
    publish(2, broken=True)
    b.run("click", "#install")
    b.wait_for("document.querySelector('#modelMsg').textContent.includes('still using')")
    SCENARIO.update(answer=None, fail=None, delay=0.2)
    count = b.send("Léa Fontannaz")
    b.wait_for(
        f"document.querySelectorAll('.turn').length > {count} && "
        + last_turn("t.dataset.s === 'restored'")
    )
    b.run("eval", "void 0")
    time.sleep(5.5)  # one status poll later
    warning = b.js(
        "return [document.querySelector('#modelMsg').textContent, document.querySelectorAll('#modelCard [data-tone]').length]"
    )
    expect(
        "channel: one warning, still there after a send",
        warning[0]
        == "The download for v2 could not start, so the app is still using pii-student-demo v1.",
    )
    if shots:
        b.run("screenshot", str(shots / f"channel-fallback-{MEDIA[0]}.png"))
    b.js("document.querySelector('#version').click(); return true")
    time.sleep(0.5)
    rows = b.js("return document.querySelectorAll('#modelsRows tr').length")
    expect("channel: installed models sheet lists the history", rows == 1)
    if shots:
        b.run("screenshot", str(shots / f"channel-models-{MEDIA[0]}.png"))
    b.run("press", "Escape")
    publish(2)
    b.run("click", "#install")
    b.wait_for("document.querySelector('#version').textContent.includes('v2')")
    store = ModelStore("demo")
    latest, earlier = store.installed()
    store.path(latest).rename(store.path(latest).with_name("unavailable-v2"))
    b.wait_for("document.querySelector('#version').textContent.includes('v1')")
    expect(
        "channel: fallback version and hash identify the same record",
        b.js("return document.querySelector('#version').textContent")
        == f"pii-student-demo v1 / {earlier.sha256[:7]}",
    )
    return failures


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=["serve", "check"])
    parser.add_argument("--channel", choices=["demo"])
    parser.add_argument("--port", type=int, default=8611)
    parser.add_argument("--shots", type=Path)
    parser.add_argument(
        "--media", nargs="+", default=["light"], help="light or dark, and reduced-motion"
    )
    args = parser.parse_args()
    MEDIA[:] = args.media
    if args.shots:
        args.shots = args.shots.resolve()
    root = Path(tempfile.mkdtemp())
    os.chdir(root)  # feedback.jsonl of the checks goes there
    if args.command == "serve":
        server, publish = start(args.port, args.channel, root / "store")
        if publish:
            publish(1)
        print(f"http://127.0.0.1:{args.port}/  (fake model and backend; Ctrl+C to stop)")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            return
    if shutil.which("agent-browser") is None:
        sys.exit("The page checks need agent-browser and Chrome: https://agent-browser.dev")
    if args.shots:
        args.shots.mkdir(parents=True, exist_ok=True)
    try:
        start(args.port, None, root / "store")
        failures = check_manual(Browser("pii-manual"), f"http://127.0.0.1:{args.port}/", args.shots)
        _, publish = start(args.port + 1, "demo", root / "store")
        failures += check_channel(
            Browser("pii-channel"), f"http://127.0.0.1:{args.port + 1}/", publish, args.shots
        )
    finally:
        for session in ("pii-manual", "pii-channel"):
            Browser(session).run("close", check=False)
    print(f"\n{len(failures)} failed" if failures else "\nAll page checks passed")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
