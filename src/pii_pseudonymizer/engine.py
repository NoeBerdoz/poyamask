"""Local pseudonymization engine.

The regex rules of rules.py and a local model find the personal data, then each value is
replaced by a placeholder such as <PERSON_1>. The mapping table stays on the device.
"""

import functools
import os
import re
import unicodedata
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

from pii_pseudonymizer import rules
from pii_pseudonymizer.spans import Span

# The manually configured model folder for local development and command-line callers.
MODEL_DIR = os.environ.get("PII_MODEL_DIR", "")
MODEL = Path(MODEL_DIR).name or "no model"
_installed_detect: ContextVar[Callable[[str], list[Span]] | None] = ContextVar(
    "installed_model_detect", default=None
)
# Counts the calls to the model during one mask(), for the interface.
_model_calls: ContextVar[list[int] | None] = ContextVar("model_calls", default=None)

# The model reads 384 words at a time. GLiNER2 can cut longer texts itself, but of two versions
# of a value on a cut it keeps the surer one, which may be the truncated one. Here both are kept
# and merged, and the overlap gives a value on a cut whole to the next chunk.
CHUNK_WORDS = 384
CHUNK_OVERLAP = 64
# At least as many words as GLiNER2's splitter counts, so GLiNER2 never cuts a chunk again.
_WORD = re.compile(r"\w+|[^\w\s]")

# Each label that our models can return -> the type of its placeholder: the 42 labels of
# GLiNER2-PII's model card and the labels of our teacher (teacher_labels.py). A model with a
# label missing here does not load, so every value it finds gets a placeholder that
# restore() knows.
PLACEHOLDER_TYPES = {
    **dict.fromkeys(["person", "full_name", "first_name", "middle_name", "last_name"], "PERSON"),
    "date_of_birth": "DATE_OF_BIRTH",
    **dict.fromkeys(
        [
            "address",
            "street_address",
            "building_number",
            "city",
            "state_or_region",
            "postal_code",
            "country",
            "coordinates",
        ],
        "ADDRESS",
    ),
    "email": "EMAIL",
    "phone_number": "PHONE",
    "iban": "IBAN",
    **dict.fromkeys(
        [
            "government_id",
            "national_id_number",
            "passport_number",
            "drivers_license_number",
            "license_number",
            "tax_id",
            "tax_number",
            "employee_id",
        ],
        "ID_NUMBER",
    ),
    **dict.fromkeys(
        ["bank_account", "account_number", "routing_number", "swift_bic_code"], "BANK_ACCOUNT"
    ),
    **dict.fromkeys(["payment_card", "card_number", "card_expiry", "card_cvv"], "CARD"),
    **dict.fromkeys(["username", "account_id", "sensitive_account_id"], "USERNAME"),
    "ip_address": "IP_ADDRESS",
    **dict.fromkeys(
        ["password", "secret", "api_key", "access_token", "recovery_code", "pin"], "SECRET"
    ),
    **dict.fromkeys(
        [
            "date",
            "time",
            "sensitive_date",
            "document_date",
            "expiration_date",
            "transaction_date",
        ],
        "DATE",
    ),
    "company": "COMPANY",
    "title": "TITLE",
    "age": "AGE",
    **dict.fromkeys(["sex", "gender"], "GENDER"),
}
# The labels of rules.py.
RULE_LABELS = ["AVS", "IBAN", "PHONE", "EMAIL"]
MODEL_LABELS = sorted(set(PLACEHOLDER_TYPES.values()) - set(RULE_LABELS))

# Also matches the forms that a model writes instead of <PERSON_1>: PERSON_1, <person_1>, and
# inside brackets <PERSON-1>, <PERSON 1>. A space or a hyphen needs the brackets, so plain text
# such as "phone 1" is left alone.
_LABELS = "|".join([*RULE_LABELS, *MODEL_LABELS])
_PLACEHOLDER_LIKE = re.compile(
    rf"<?\b(?:{_LABELS})_\d+\b>?|<\s*(?:{_LABELS})[\s_-]*\d+\s*>", re.IGNORECASE
)


def _token_id(token: str) -> str:
    """PERSON_1 for <PERSON_1>, <person-1> or < PERSON 1 >: the number a token reserves."""
    return re.sub(r"[\s<>_-]+", "_", token).strip("_").upper()


def load_model(
    model_dir: Path,
    *,
    archive_sha256: str | None = None,
    labels: list[str] | None = None,
    threshold: float | None = None,
):
    """Load the detection model of a local folder. Nothing else loads it, so the runtime of
    issue #72 only has to change this function.

    The folder holds GLiNER2-PII as published or a checkpoint of ours.
    Raises OSError if the folder is missing, ValueError if a label of the model has no
    placeholder type.
    """
    if not model_dir.is_dir():
        raise FileNotFoundError(f"No model folder at {model_dir}")
    from pii_pseudonymizer.baselines import checkpoint_detector, checkpoint_operating_point
    from pii_pseudonymizer.teacher_labels import TARGETS

    point = checkpoint_operating_point(
        model_dir,
        fallback_labels=TARGETS,
        archive_sha256=archive_sha256,
        labels=labels,
        threshold=threshold,
    )
    if unknown := [label for label in point.prompts if label not in PLACEHOLDER_TYPES]:
        raise ValueError(f"The model's labels {unknown} have no type in PLACEHOLDER_TYPES")

    # The model runs on this device: never ask the Hugging Face Hub for its files.
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    return checkpoint_detector(model_dir, point)


@functools.cache
def _model():
    """The model of MODEL_DIR, loaded on the first call. A failed load is tried again."""
    if not MODEL_DIR:
        raise FileNotFoundError("Set PII_MODEL_DIR to the folder of the detection model")
    threshold = os.getenv("PII_MODEL_THRESHOLD")
    return load_model(
        Path(MODEL_DIR),
        archive_sha256=os.getenv("PII_MODEL_ARCHIVE_SHA256"),
        threshold=float(threshold) if threshold is not None else None,
    )


@functools.lru_cache(maxsize=1)
def _installed_model(directory: Path, _checkpoint_state: tuple):
    return load_model(directory)


def load_installed_model(directory: Path):
    if not (directory / "config.json").is_file():
        raise FileNotFoundError("The installed model configuration is missing")
    # A removed or edited checkpoint must be tried again even if its path was cached.
    checkpoint_state = []
    for path in sorted(directory.rglob("*")):
        info = path.stat()
        checkpoint_state.append(
            (path, info.st_ino, info.st_size, info.st_ctime_ns, info.st_mtime_ns)
        )
    return _installed_model(directory, tuple(checkpoint_state))


@contextmanager
def use_installed_model(detect: Callable[[str], list[Span]] | None):
    """Pin the selected detector for this request. None uses the manual model."""
    selection = _installed_detect.set(detect)
    try:
        yield
    finally:
        _installed_detect.reset(selection)


def ask_model(text: str, *, model=None) -> list[Span]:
    """Return what the local model finds in a text, labelled with the placeholder types.

    Raises if the model is missing or fails.
    """
    detect = _installed_detect.get() if model is None else model.detect
    found = _model().detect(text) if detect is None else detect(text)
    return [Span(span.start, span.end, PLACEHOLDER_TYPES[span.label]) for span in found]


def _find(text: str, predict) -> list[Span]:
    """Return what the model finds in a text of any length. Spans may repeat or overlap."""
    words = list(_WORD.finditer(text))
    spans = []
    for first in range(0, len(words), CHUNK_WORDS - CHUNK_OVERLAP):
        if first and len(words) - first <= CHUNK_OVERLAP:
            break  # the previous chunk already holds these words
        chunk = words[first : first + CHUNK_WORDS]
        start = chunk[0].start()
        if (calls := _model_calls.get()) is not None:
            calls[0] += 1
        spans += [
            Span(start + span.start, start + span.end, span.label)
            for span in predict(text[start : chunk[-1].end()])
        ]
    return spans


def _pattern(value: str) -> re.Pattern:
    """Find a value of the model in the text, whole words only, ignoring the case.

    Spaces and hyphens are interchangeable: Jean-Luc and Jean Luc, or a name that a PDF breaks
    over two lines.
    """
    words = [re.escape(word) for word in re.split(r"[\s-]+", value) if word]
    return re.compile(r"(?<!\w)" + r"[\s-]+".join(words) + r"(?!\w)", re.IGNORECASE)


# Inside a word of a value of an earlier message: a hyphen at the end of a line, or a soft
# hyphen, as a PDF or a word processor breaks a long word.
_IN_WORD_BREAK = "(?:-\r?\n|\u00ad(?:\r?\n)?)?"


def _char(char: str) -> str:
    """One character of a value, composed (é) or decomposed (e + U+0301)."""
    decomposed = unicodedata.normalize("NFD", char)
    if decomposed == char:
        return re.escape(char)
    return f"(?:{re.escape(char)}|{re.escape(decomposed)})"


def _known_pattern(value: str) -> re.Pattern:
    """Find a value of an earlier message as _pattern() does, and also with its accents
    decomposed or with a word broken by a hyphen at the end of a line. The model does not
    read the earlier messages again, so this search alone hides the value there.
    """
    value = unicodedata.normalize("NFC", value)
    words = [
        _IN_WORD_BREAK.join(_char(char) for char in word)
        for word in re.split(r"[\s-]+", value)
        if word
    ]
    return re.compile(r"(?<!\w)" + r"[\s-]+".join(words) + r"(?!\w)", re.IGNORECASE)


def _spans(text: str, patterns: dict[str, tuple[re.Pattern, str]]) -> list[tuple[int, int, str]]:
    """Return the (start, end, label) of each value to hide. Regex matches come first."""
    spans = [(span.start, span.end, span.label) for span in rules.find_all(text)]
    for pattern, label in patterns.values():
        spans += [(m.start(), m.end(), label) for m in pattern.finditer(text)]
    return spans


def _merge(spans: list[tuple[int, int, str]]) -> list[Span]:
    """Sort the spans and join the ones that overlap: a partly masked value is a leak."""
    merged: list[list] = []
    for start, end, label in sorted(spans, key=lambda s: (s[0], -s[1])):
        if merged and start < merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end, label])
    return [Span(*span) for span in merged]


def _detect(
    texts: list[str], known: list[tuple[str, str]] = (), *, use_model: bool = True, predict=None
) -> list[list[Span]]:
    """Return the spans to hide in each text.

    A value that the model finds in one text is also searched in the others, and so is each
    (value, label) of `known`, the values of earlier messages of a conversation. Without
    `use_model`, only the rules and these searches run.
    """
    predict = ask_model if predict is None else predict
    found = [_find(text, predict) if use_model else [] for text in texts]
    values = {
        text[span.start : span.end]: span.label
        for text, spans in reversed(list(zip(texts, found, strict=True)))
        for span in reversed(spans)
    }
    # A value of an earlier message keeps its label.
    values.update(known)
    earlier = {value for value, _ in known}
    # Searched elsewhere, a one-character value would match everywhere.
    patterns = {
        value: ((_known_pattern if value in earlier else _pattern)(value), label)
        for value, label in values.items()
        if len(value.strip()) > 1 and re.search(r"\w", value)
    }

    return [
        _merge(_spans(text, patterns) + [(s.start, s.end, s.label) for s in model_spans])
        for text, model_spans in zip(texts, found, strict=True)
    ]


def detect(text: str) -> list[Span]:
    """Return the spans of personal data in one text, sorted and without overlaps, found by the
    model and the rules exactly as pseudonymize() finds them.
    """
    return _detect([text])[0]


@dataclass(frozen=True)
class MaskedSpan:
    """A value hidden in an original text: its offsets there, its type, the placeholder that
    replaced it, and whether a rule or the model found it."""

    start: int
    end: int
    label: str
    placeholder: str
    by: str  # "rule" or "model"


@dataclass
class Masked:
    texts: list[str]
    # {placeholder: real value} of the whole conversation, earlier messages included.
    mapping: dict[str, str]
    # Per input text, offsets in the original text, from the same pass as `texts`.
    spans: list[list[MaskedSpan]]
    model_calls: int
    # The numbers that placeholder-like text of the user reserves (PERSON_1), never given.
    reserved: set[str]


def _label_of(token: str) -> str:
    return _token_id(token).rsplit("_", 1)[0]


# The types whose spaces belong to the value: "maple  fern" and "maple fern" are two passwords,
# and a user name or account ID must come back character for character. Every other type
# keeps its value apart from its layout. The rule types (AVS, IBAN, PHONE, EMAIL) included:
# their spaces only group the digits, and an e-mail address has none.
EXACT_TYPES = frozenset({"SECRET", "USERNAME"})


def same_value(value: str) -> str:
    """The key of a value in the mapping table: its accents composed (NFC: e + U+0301 is é),
    each run of white space (spaces, tabs, line breaks, non-breaking spaces) as one space,
    without white space at the ends. A name that a PDF breaks over two lines is then the same
    value as on one line. The case stays.
    """
    return " ".join(unicodedata.normalize("NFC", value).split())


def _key(label: str, value: str) -> tuple[str, str]:
    return label, value if label in EXACT_TYPES else same_value(value)


def placeholders_in(text: str) -> set[str]:
    """Return the exact spellings recognized by restoration."""
    return {match.group() for match in _PLACEHOLDER_LIKE.finditer(text)}


def _outside_issued(text: str, spans: list[Span], issued: list[tuple[int, int]]) -> Iterator[Span]:
    """Keep issued tokens intact and mask the pieces of a detection around them."""
    for span in spans:
        position = span.start
        for start, end in issued:
            if end <= position:
                continue
            if start >= span.end:
                break
            if start > position:
                # Keep whitespace that separates a value from the issued token.
                right = position + len(text[position:start].rstrip())
                if position < right:
                    yield Span(position, right, span.label)
            position = end
            tail = text[position : span.end]
            position += len(tail) - len(tail.lstrip())
        if position < span.end:
            yield Span(position, span.end, span.label)


def mask(
    texts: list[str],
    known: dict[str, str] | None = None,
    reserved: set[str] | frozenset[str] = frozenset(),
    *,
    use_model: bool = True,
    keep_issued: bool = False,
    model=None,
) -> Masked:
    """Replace the personal data of the texts, and say where each value was.

    `known` and `reserved` carry a conversation: a value of an earlier message keeps its
    placeholder and is searched in these texts too, and new numbers never reuse a number
    already given or reserved. Text that the user typed and that equals a placeholder already
    given (<PERSON_1>) is replaced as well, so an echo of it cannot be restored to the wrong
    value. With `keep_issued`, the texts were already masked (earlier messages, or an answer
    of the LLM): the placeholders already given stay as they are, and any detected text
    around them is masked.
    """
    known = dict(known or {})
    pairs = [(value, _label_of(token)) for token, value in known.items()]
    calls = [0]
    counter = _model_calls.set(calls)
    try:
        # The plain call is the contract that the tests and the O4 harness patch.
        if model is not None:
            predict = functools.partial(ask_model, model=model)
            detected = _detect(texts, pairs, use_model=use_model, predict=predict)
        elif pairs or not use_model:
            detected = _detect(texts, pairs, use_model=use_model)
        else:
            detected = _detect(texts)
    finally:
        _model_calls.reset(counter)

    # A text about this project can already contain <PERSON_1> or <PERSON-1>: that number is
    # skipped, so the restoration never swaps the literal text for a real value.
    reserved = set(reserved) | {
        _token_id(m.group())
        for text in texts
        for m in _PLACEHOLDER_LIKE.finditer(text)
        if not (keep_issued and m.group() in known)
    }
    taken = reserved | {_token_id(token) for token in known}

    # A spelling already in the mapping keeps its placeholder (`exact`). Another spelling of
    # the same value (`placeholders`, by _key) gets the first placeholder given to that value,
    # also when a mapping of an earlier version holds several. The mapping keeps the form
    # first seen, with its white space as one space, so the restored answer shows it on one
    # line, except for the types of EXACT_TYPES.
    exact: dict[tuple[str, str], str] = {}
    placeholders: dict[tuple[str, str], str] = {}
    for token, value in known.items():
        exact.setdefault((_label_of(token), value), token)
        placeholders.setdefault(_key(_label_of(token), value), token)
    mapping = dict(known)
    counts: Counter[str] = Counter()
    results, located = [], []
    for text, spans in zip(texts, detected, strict=True):
        issued = [
            (m.start(), m.end()) for m in _PLACEHOLDER_LIKE.finditer(text) if m.group() in known
        ]
        if keep_issued:
            spans = list(_outside_issued(text, spans, issued))
        elif issued:
            spans = _merge(
                [(s.start, s.end, s.label) for s in spans]
                + [(b, e, _label_of(text[b:e])) for b, e in issued]
            )
        rule_spans = [(r.start, r.end) for r in rules.find_all(text)]
        parts, position, here = [], 0, []
        for span in spans:
            start, end, label = span.start, span.end, span.label
            value = text[start:end]
            key = _key(label, value)
            token = exact.get((label, value)) or placeholders.get(key)
            if token is None:
                counts[label] += 1
                while f"{label}_{counts[label]}" in taken:
                    counts[label] += 1
                token = placeholders[key] = exact[label, value] = f"<{label}_{counts[label]}>"
                mapping[token] = key[1]
            by = "rule" if any(start < e and b < end for b, e in rule_spans) else "model"
            here.append(MaskedSpan(start, end, label, token, by))
            parts += [text[position:start], token]
            position = end
        results.append("".join(parts) + text[position:])
        located.append(here)

    return Masked(
        results,
        mapping,
        located,
        calls[0],
        reserved,
    )


def pseudonymize(texts: list[str], *, model=None) -> tuple[list[str], dict[str, str]]:
    """Return the texts with their personal data replaced, and {placeholder: real value}.

    The texts share one mapping, so a value gets the same placeholder in all of them, and a
    value that the model finds in one text is also hidden in the others. The key of a value is
    its label and its text with each run of white space as one space (same_value): "Marie
    Dupont" and a name broken over two lines get one placeholder, and restore() writes back
    "Marie Dupont". The case counts: "MARIE DUPONT" gets a placeholder of its own. The types
    of EXACT_TYPES (passwords, user names) keep their exact text.
    """
    masked = mask(texts, model=model)
    return masked.texts, masked.mapping


def restore_parts(
    response: str, mapping: dict[str, str], sent: list[str]
) -> tuple[list[tuple[str, str | None]], list[str]]:
    """Return the response as (text, placeholder) parts, the placeholder set where a real value
    was put back, and the placeholders left as they are. See restore()."""
    literal = set().union(*(placeholders_in(text) for text in sent))
    unknown: list[str] = []
    parts: list[tuple[str, str | None]] = []
    position = 0
    for match in _PLACEHOLDER_LIKE.finditer(response):
        token = match.group()
        if token in mapping:
            parts += [(response[position : match.start()], None), (mapping[token], token)]
            position = match.end()
        elif token not in literal and token not in unknown:
            unknown.append(token)
    parts.append((response[position:], None))
    return [(text, token) for text, token in parts if text or token], unknown


def restore(response: str, mapping: dict[str, str], sent: list[str]) -> tuple[str, list[str]]:
    """Return the response with the real values put back, and the placeholders left as they are.

    A placeholder that was never sent (<PERSON_3>) or that the model changed (PERSON_1,
    <person_1>, <PERSON-1>, <PERSON 1>) stays as it is and is reported, unless it was already
    in the sent texts. One
    pass, so a real value that looks like a placeholder is never replaced in turn.
    """
    parts, unknown = restore_parts(response, mapping, sent)
    return "".join(text for text, _ in parts), unknown
