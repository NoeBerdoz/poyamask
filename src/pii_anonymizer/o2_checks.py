"""Score the O2 answer checks fixed in the prompt manifest."""

import json
import re
import unicodedata
from decimal import Decimal, InvalidOperation

GROUPING = re.compile(r"(?<=\d)[ '’](?=\d)")
ALNUM = r"[^\W_]"
JSON_NUMBER = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:e[+-]?[0-9]+)?")
# Consume all digit groups and separators together, even in a date or an invalid decimal.
NUMBER_TOKEN = re.compile(r"(?:[+−-] ?)?(?:[0-9]+(?:[.,][0-9]+)*|[.,][0-9]+)(?:e[+−-]?[0-9]+)?")
LIST_MARKER = re.compile(r"^\s*[-*+•]\s+")
EMAIL_LOCAL = r"[\w.!#$%&'*+/=?^`{|}~@-]"
EMAIL = re.compile(rf"{EMAIL_LOCAL}+@[\w-]+(?:\.[\w-]+)+")
WRAPPED_EMAIL = re.compile(
    rf"(?<!{EMAIL_LOCAL})(?P<wrapper>\*{{1,3}}|_{{1,3}}|`+|')"
    rf"(?P<address>{EMAIL.pattern})(?P=wrapper)(?![\w-]|\.[\w-])"
)
JSON = json.JSONDecoder(parse_int=Decimal, parse_float=Decimal)


def normalize(text: str) -> str:
    text = " ".join(unicodedata.normalize("NFC", text).casefold().split())
    return GROUPING.sub("", text)


def contains_text(text: str, expected: str) -> bool:
    value = normalize(expected)
    if EMAIL.fullmatch(value):
        return any(match.group() == value for match in EMAIL.finditer(text)) or any(
            match["address"] == value for match in WRAPPED_EMAIL.finditer(text)
        )
    return bool(value and re.search(rf"(?<!{ALNUM}){re.escape(value)}(?!{ALNUM})", text))


def exact_matches(answer: str, expected: str) -> bool:
    target = expected_number(expected)
    if target is None:
        return contains_text(normalize(answer), expected)
    # Keep list markers as separators, using a bullet that cannot be read as a sign.
    text = normalize("\n".join(LIST_MARKER.sub("• ", line) for line in answer.splitlines()))
    for match in NUMBER_TOKEN.finditer(text):
        start, end = match.span()
        if (start and text[start - 1].isalnum()) or (end < len(text) and text[end].isalnum()):
            continue
        if decimal_value(match.group()) == target:
            return True
    return False


def first_object(answer: str) -> dict:
    for start in re.finditer(r"\{", answer):
        try:
            fields, _ = JSON.raw_decode(answer, start.start())
        except (ValueError, InvalidOperation):
            continue
        return fields
    return {}


def decimal_value(value: str) -> Decimal | None:
    try:
        return Decimal(value.replace(" ", "").replace("−", "-").replace(",", "."))
    except InvalidOperation:
        return None


def expected_number(value: str) -> Decimal | None:
    value = value.strip().casefold()
    return decimal_value(value) if JSON_NUMBER.fullmatch(value) else None


def field_matches(actual: object, expected: str) -> bool:
    target = expected_number(expected)
    if target is not None:
        if isinstance(actual, str):
            actual = normalize(actual)
            actual = decimal_value(actual) if NUMBER_TOKEN.fullmatch(actual) else None
        return isinstance(actual, Decimal) and actual == target
    return isinstance(actual, str) and contains_text(normalize(actual), expected)


def passes(answer: str, check: dict) -> bool:
    match check["type"]:
        case "exact":
            values = check["value"]
            values = [values] if isinstance(values, str) else values
            return bool(values) and all(exact_matches(answer, value) for value in values)
        case "json":
            fields = first_object(answer)
            return bool(check["fields"]) and all(
                field_matches(fields.get(key), expected)
                for key, expected in check["fields"].items()
            )
        case "label":
            label = normalize(check["expected"])
            return (
                bool(label)
                and label in {normalize(option) for option in check["options"]}
                and normalize(answer) in {label, label + "."}
            )
    raise ValueError(f"Unknown O2 check type: {check['type']!r}")
