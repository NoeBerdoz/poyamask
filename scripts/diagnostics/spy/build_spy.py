"""Build SPY texts with gold spans from the published placeholder files.

Follows the dataset's own loading script (SPY.py, revision 093be5a): one fake profile per
document, each placeholder replaced by the profile's value of that type. Differences: the
shuffle is seeded too, so a rebuild is identical, and a token that already ends with a space
does not get a second one.

    uv run --no-project --with faker==40.83.0 \
        python scripts/diagnostics/spy/build_spy.py <hub folder> <output folder>
"""

import json
import random
import sys
from pathlib import Path

import faker as faker_module
from faker import Faker

SEED = 42
DOMAINS = {"legal": "legal_questions", "medical": "medical_consultations"}


def profiles(n: int) -> list[dict[str, str]]:
    Faker.seed(SEED)
    rng = random.Random(SEED)
    f = Faker()
    functions = {
        "EMAIL": [f.ascii_email, f.ascii_free_email],
        "NAME": [f.name],
        "URL": [lambda: f.uri(deep=1), lambda: f.uri(deep=2)],
        "PHONE_NUM": [f.phone_number],
        "ID_NUM": [
            f.ripe_id,
            f.msisdn,
            f.ssn,
            f.sbn9,
            f.isbn10,
            f.isbn13,
            f.credit_card_number,
            f.aba,
            f.bban,
            f.iban,
        ],
        "ADDRESS": [f.street_address],
        "USERNAME": [f.user_name],
    }
    columns = {}
    for kind, funcs in functions.items():
        values = []
        for i, func in enumerate(funcs):
            values += [func() for _ in range(n // len(funcs) + (i < n % len(funcs)))]
        rng.shuffle(values)
        columns[kind] = values
    return [
        {kind: " ".join(values[i].split()) for kind, values in columns.items()} for i in range(n)
    ]


def document(row: dict, profile: dict[str, str]) -> tuple[str, list[dict]]:
    text, entities = "", []
    # Some rows have more whitespace flags than tokens: like SPY.py, zip stops at the shortest.
    for token, tag, space in zip(
        row["tokens"], row["ent_tags"], row["trailing_whitespaces"], strict=False
    ):
        if tag.startswith("B-"):
            kind = tag[2:]
            start = len(text)
            text += profile[kind]
            entities.append({"start": start, "end": len(text), "label": kind})
        else:
            text += token
        if space and not text[-1:].isspace():
            text += " "
    return text, entities


hub, out = Path(sys.argv[1]), Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
print("faker", faker_module.VERSION)
for domain, name in DOMAINS.items():
    rows = [json.loads(line) for line in (hub / f"data/{name}_placeholders.jsonl").open()]
    with (out / f"{domain}.jsonl").open("w") as sink:
        count = 0
        for i, (row, profile) in enumerate(zip(rows, profiles(len(rows)), strict=True)):
            text, entities = document(row, profile)
            count += len(entities)
            record = {"id": f"spy-{domain}-{i:04d}", "text": text, "entities": entities}
            sink.write(json.dumps(record, ensure_ascii=False) + "\n")
    print(domain, len(rows), "texts", count, "entities")
