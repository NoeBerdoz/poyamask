"""Record what engine.py and rules.py compute, for the parity of the browser page.

Part of NoeBerdoz/poyamask#148.

Two parts, written to one JSON file:

- engine cases: the command runs tests/test_engine.py with pytest and records every call
  of mask(), detect() and restore_parts() that the tests make, with what the tests' fake
  model returned for each chunk. The page replays the same calls with the same model
  answers and must give the same masked texts, mappings, spans and restorations. A call
  whose detection a test replaced (it patches engine._detect) or that raised is skipped,
  with its reason.
- a corpus of invented strings with unusual characters: digits of other scripts, Turkish
  dotted and dotless i, the long s, emoji, joiners, combining marks, the whitespace that
  Python and JavaScript see differently. For each one it records the spans of
  rules.find_all, the words of the engine's and GLiNER2's word patterns, the placeholders
  that restore() recognizes, and where engine._search_value finds a few values (the search
  of a known value: in an NFC copy of the text, with offsets mapped back to the text).

Offsets are in code points, as Python counts them.

Usage:
    python scripts/onnx/engine_cases.py web/browser/fixtures/engine-cases.json
"""

import argparse
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from onnx_shell import GLINER_WORD  # noqa: E402

from pii_pseudonymizer import engine, rules  # noqa: E402

CORPUS = [
    "Mon AVS: 756.1234.5678.97, merci.",
    "AVS en chiffres arabes: ٧٥٦.١٢٣٤.٥٦٧٨.٩٧ fin",
    "Téléphone ০৭৯ ১২৩ ৪৫ ৬৭ ou 079 123 45 67.",
    "IBAN ch93 0076 2011 6238 5295 7 et MartineCH9300762011623852957.",
    "IBAN LI21 0881 0000 2324 013A A et lİ21 0881 0000 2324 013A A",
    "Écris à noémie.dupraz@exemple.ch ou à İlker.Yıldız@example.com.",
    "user @ſara_k and @KELVIN_k wrote to admin@ſub.example.org",
    "Zoë 👩‍💻 Nguyễn: 😀😀 079 123 45 67 😀 marie@example.ch",
    "Ánnä Kèller, résumé café-bar_x",
    "tab\tnbsp nl\nfs\u001cgs\u001dus\u001frs\u001enel\u0085bom﻿end",
    "zero​width‌join‍word and line para x",
    "Contact <PERSON_1>, person_2, <PERSON-3>, < IBAN 4 >, <İBAN_5>, <ıd_number_6>.",
    "ΣΑΣ σας ς ϐ µ ﬃ ß straße STRASSE İstanbul ıi",
    "https://example.org/x?id=42, www.example.ch/a_b et http://a.b",
    "+41 (0)79 123 45 67, 0041 79 123 45 67, 0041791234567, 079/123 45 67",
    "build 0012345678 failed; order 00123456789; 7561234567897x; x7561234567897",
    "𝟕𝟓𝟔.𝟏𝟐𝟑𝟒.𝟓𝟔𝟕𝟖.𝟗𝟕 et 𝟎𝟕𝟗 𝟏𝟐𝟑 𝟒𝟓 𝟔𝟕",
    "",
    "   ",
    "…!?«»—–-_",
]

PATTERN_VALUES = [
    ("Marie Dupont", "Marie\nDupont, MARIE  DUPONT, Marie-Dupont, AnnaMarie Dupont"),
    ("Jean-Luc", "Jean Luc, jean-luc, JEAN - LUC"),
    ("İlker", "ilker, ILKER, İLKER, ılker"),
    ("Straße", "STRASSE, straße, STRAẞE"),
    ("σας", "ΣΑΣ, σας, σαΣ"),
    ("Zoë", "zoë ZOË Zoë"),
    ("a.b+c", "a.b+c axb+c"),
    # Issue #197: other Unicode forms, words broken at a line end, marks at the edges.
    (
        "Zoé Morand",
        "Zoe\u0301 Morand, Zoé Mo-\nrand, Zoé Mo-\r\nrand, Zoé Mor\u00adand, 🙂Zoe\u0301",
    ),
    ("Zoé Mo- rand", "Zoé Morand, ZOE\u0301 MO-\nRAND, Zoé Mo rand, Zoé Mo-rand"),
    ("Nguy\u1ec5n", "Nguy\u00ea\u0303n Nguye\u0302\u0303n Nguye\u0303\u0302n NGUY\u1ec4N"),
    ("Té", "Té c\u00f4t\u00e9 co\u0302te\u0301 co\u0331te\u0301 te\u0301\u0331 Te\u0301 T\u00adé"),
    (
        "Marie",
        "Mariette marie\u0301 Marie\u0331 Mari\u00adette Marie\u00adtte Mari-\nette Ma-\nrie.",
    ),
    ("\u1112\u1161\u11ab", "\ud55c \u1112\u1161\u11ab \u1112\u1161\u11ab\u1100\u1173\u11af"),
    ("\u212bngstr\u00f6m", "\u00c5ngstro\u0308m A\u030angstr\u00f6m"),
    # A mark after a sign, a soft hyphen at an edge, the case of a dotted I, a Hangul vowel
    # after an emoji (the review of #197).
    ("Émile", "\u2764\ufe0fÉmile Émile\u2764\ufe0f Émile \u2764\ufe0fÉmile e\u0301"),
    ("Marie", "Marie\u00ad. \u00adMarie Marie\u00ad\u0301 Marie\u00adtte"),
    ("Zoé Mo- rand", "Zoé Mo\u00adrand Zoe\u0301 Mo\u00adrand Zoé Mo\u00ad rand"),
    ("i\u0307pek", "I\u0307pek \u0130pek i\u0307pek"),
    ("I\u0307pek", "i\u0307pek I\u0307pek \u0130pek"),
    ("\u1161라", "\U0001f642\u1161라 e\u0301 \U0001f642\u1161라"),
    # A value that ends with a mark, before another mark of the same letter.
    (
        "Tho\u031b",
        "Tho\u031b th\u1edf tho\u031b\u0309 th\u00ado\u031b\u0309 Th\u01a1 th\u00ad\u1edf",
    ),
    ("Th\u01a1", "tho\u031b\u0309 Tho\u031b th\u00ado\u031b\u0309"),
    ("\u2764\ufe0f Zo\u00e9", "\u2764\ufe0f Zo\u00e9 \u2764\ufe0f\ufe0f Zo\u00e9"),
    # A value without letters: nothing is found, and the search ends.
    (" -\u00ad ", "a - b\u00ad c"),
]


def spans(found) -> list[list]:
    return [[s.start, s.end, s.label] for s in found]


def rule_spans(text: str):
    """The rules' spans, or the error that Python raises (the page must raise too)."""
    try:
        return spans(rules.find_all(text))
    except ValueError as error:
        return {"error": f"ValueError: {error}"}


def corpus() -> list[dict]:
    rows = []
    for text in CORPUS:
        rows.append(
            {
                "text": text,
                "rules": rule_spans(text),
                "engine_words": [[m.start(), m.end()] for m in engine._WORD.finditer(text)],
                "gliner_words": [[m.start(), m.end()] for m in GLINER_WORD.finditer(text)],
                "placeholders": [
                    [m.start(), m.end()] for m in engine._PLACEHOLDER_LIKE.finditer(text)
                ],
                "token_ids": [
                    engine._token_id(m.group()) for m in engine._PLACEHOLDER_LIKE.finditer(text)
                ],
            }
        )
    patterns = [
        {
            "value": value,
            "text": text,
            "matches": [list(match) for match in engine._search_value(value, text)],
        }
        for value, text in PATTERN_VALUES
    ]
    return rows, patterns


class Recorder:
    """A pytest plugin that wraps engine's functions before the tests import them."""

    def __init__(self):
        self.cases: list[dict] = []
        self.test = ""
        self._current: dict | None = None

    def pytest_configure(self, config):
        original_mask = engine.mask
        original_detect_all = engine._detect
        original_find = engine._find
        original_restore_parts = engine.restore_parts
        original_detect = engine.detect
        recorder = self

        def find(text, predict):
            current = recorder._current

            def recorded(chunk):
                found = predict(chunk)
                if current is not None:
                    current["chunks"].append(
                        {"chunk": chunk, "spans": [[s.start, s.end, s.label] for s in found]}
                    )
                return found

            return original_find(text, recorded)

        def detect_all(*args, **kwargs):
            if recorder._current is not None:
                recorder._current["real_detect"] = True
            return original_detect_all(*args, **kwargs)

        def run(kind, call, arguments, result_of):
            outer = recorder._current
            current = {"test": recorder.test, "kind": kind, **arguments, "chunks": []}
            current["real_detect"] = False
            recorder._current = current
            try:
                result = call()
            except Exception as error:  # noqa: BLE001 - recorded, then raised again
                current["skipped"] = f"raised {type(error).__name__}"
                if outer is None:
                    recorder.cases.append(current)
                raise
            finally:
                recorder._current = outer
            if not current["real_detect"]:
                current["skipped"] = "the test replaced engine._detect"
            current.update(result_of(result))
            if outer is None:
                recorder.cases.append(current)
            return result

        def mask(texts, known=None, reserved=frozenset(), **options):
            arguments = {
                "texts": list(texts),
                "known": dict(known or {}),
                "reserved": sorted(reserved),
                "use_model": options.get("use_model", True),
                "keep_issued": options.get("keep_issued", False),
            }

            def result_of(masked):
                return {
                    "result": {
                        "texts": masked.texts,
                        "mapping": masked.mapping,
                        "spans": [
                            [[s.start, s.end, s.label, s.placeholder, s.by] for s in here]
                            for here in masked.spans
                        ],
                        "model_calls": masked.model_calls,
                        "reserved": sorted(masked.reserved),
                    }
                }

            return run(
                "mask",
                lambda: original_mask(texts, known, reserved, **options),
                arguments,
                result_of,
            )

        def detect(text):
            return run(
                "detect",
                lambda: original_detect(text),
                {"texts": [text]},
                lambda found: {"result": spans(found)},
            )

        def restore_parts(response, mapping, sent):
            parts, unknown = original_restore_parts(response, mapping, sent)
            self.cases.append(
                {
                    "test": recorder.test,
                    "kind": "restore",
                    "response": response,
                    "mapping": dict(mapping),
                    "sent": list(sent),
                    "result": {"parts": [list(p) for p in parts], "unknown": unknown},
                }
            )
            return parts, unknown

        engine.mask = mask
        engine._detect = detect_all
        engine._find = find
        engine.restore_parts = restore_parts
        engine.detect = detect

    def pytest_runtest_setup(self, item):
        self.test = item.nodeid.split("::", 1)[1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("out", type=Path)
    args = parser.parse_args()

    recorder = Recorder()
    code = pytest.main(
        ["tests/test_engine.py", "-q", "-p", "no:cacheprovider", "-p", "no:randomly"],
        plugins=[recorder],
    )
    if code != 0:
        raise SystemExit(f"tests/test_engine.py failed ({code}), nothing written")
    rows, patterns = corpus()
    payload = {
        "offsets": "code points",
        "placeholder_types": engine.PLACEHOLDER_TYPES,
        "rule_labels": engine.RULE_LABELS,
        "model_labels": engine.MODEL_LABELS,
        "chunk_words": engine.CHUNK_WORDS,
        "chunk_overlap": engine.CHUNK_OVERLAP,
        "cases": recorder.cases,
        "corpus": rows,
        "patterns": patterns,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    kinds: dict[str, int] = {}
    for case in recorder.cases:
        key = case["kind"] + (" skipped" if "skipped" in case else "")
        kinds[key] = kinds.get(key, 0) + 1
    print(f"{args.out}: {kinds}, corpus {len(rows)}, patterns {len(patterns)}")


if __name__ == "__main__":
    main()
