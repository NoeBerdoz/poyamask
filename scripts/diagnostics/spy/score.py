"""Score the predictions on SPY: strict recall, character precision and span-level F1.

python scripts/diagnostics/spy/score.py <sample folder> <predictions folder> <output.json>
"""

import json
import random
import sys
from pathlib import Path

MAP = {
    # GLiNER2-PII card labels and ours
    "person": "NAME",
    "full_name": "NAME",
    "first_name": "NAME",
    "middle_name": "NAME",
    "last_name": "NAME",
    "address": "ADDRESS",
    "street_address": "ADDRESS",
    "building_number": "ADDRESS",
    "email": "EMAIL",
    "phone_number": "PHONE_NUM",
    "username": "USERNAME",
    **dict.fromkeys(
        [
            "government_id",
            "national_id_number",
            "passport_number",
            "drivers_license_number",
            "license_number",
            "tax_id",
            "tax_number",
            "bank_account",
            "account_number",
            "routing_number",
            "iban",
            "payment_card",
            "card_number",
            "account_id",
            "sensitive_account_id",
            "employee_id",
        ],
        "ID_NUM",
    ),
    # OpenAI Privacy Filter
    "private_person": "NAME",
    "private_address": "ADDRESS",
    "private_email": "EMAIL",
    "private_phone": "PHONE_NUM",
    "private_url": "URL",
    # Presidio
    "PERSON": "NAME",
    "LOCATION": "ADDRESS",
    "EMAIL_ADDRESS": "EMAIL",
    "PHONE_NUMBER": "PHONE_NUM",
    "URL": "URL",
    **dict.fromkeys(
        [
            "US_SSN",
            "CREDIT_CARD",
            "IBAN_CODE",
            "US_BANK_NUMBER",
            "US_PASSPORT",
            "US_DRIVER_LICENSE",
            "US_ITIN",
            "UK_NHS",
            "MEDICAL_LICENSE",
            "CRYPTO",
            "AU_ABN",
            "AU_ACN",
            "AU_TFN",
            "AU_MEDICARE",
            "IN_PAN",
            "IN_AADHAAR",
            "SG_NRIC_FIN",
            "UK_NINO",
            "ES_NIF",
            "IT_FISCAL_CODE",
        ],
        "ID_NUM",
    ),
}
TYPES = ["NAME", "ADDRESS", "EMAIL", "PHONE_NUM", "ID_NUM", "URL", "USERNAME"]
DOMAINS = ["legal", "medical"]


def typed(text, spans):
    """Map labels to the seven types, then join spans of one type separated only by spaces."""
    found = sorted(
        {(s, e, MAP[label]) for s, e, label in spans if label in MAP},
        key=lambda x: (x[2], x[0], x[1]),
    )
    joined = []
    for start, end, kind in found:
        if joined and joined[-1][2] == kind and not text[joined[-1][1] : start].strip():
            joined[-1][1] = max(joined[-1][1], end)
        else:
            joined.append([start, end, kind])
    return {tuple(span) for span in joined}


def measure(row, spans):
    text, gold = row["text"], row["entities"]
    masked, inside = bytearray(len(text)), bytearray(len(text))
    for start, end, _ in spans:
        masked[start:end] = b"\1" * (end - start)
    for e in gold:
        inside[e["start"] : e["end"]] = b"\1" * (e["end"] - e["start"])
    solid = [i for i, c in enumerate(text) if not c.isspace()]
    out = {
        "entities": len(gold),
        "protected": 0,
        "masked": sum(masked[i] for i in solid),
        "correct": sum(masked[i] and inside[i] for i in solid),
    }
    for kind in TYPES:
        out["n_" + kind] = out["p_" + kind] = 0
    for e in gold:
        ok = all(masked[i] or text[i].isspace() for i in range(e["start"], e["end"]))
        out["protected"] += ok
        out["n_" + e["label"]] += 1
        out["p_" + e["label"]] += ok
    predicted = typed(text, spans)
    exact = predicted & {(e["start"], e["end"], e["label"]) for e in gold}
    return {**out, "tp": len(exact), "predicted": len(predicted)}


def total(rows):
    return {key: sum(r[key] for r in rows) for key in rows[0]}


def rates(t):
    p, r = t["tp"] / t["predicted"], t["tp"] / t["entities"]
    return {
        "strict_recall": t["protected"] / t["entities"],
        "char_precision": t["correct"] / t["masked"],
        "span_precision": p,
        "span_recall": r,
        "span_f1": 2 * p * r / (p + r) if p + r else 0.0,
        "recall_per_type": {k: t["p_" + k] / t["n_" + k] for k in TYPES},
    }


def main():
    texts, preds, output = map(Path, sys.argv[1:4])
    gold = {d: [json.loads(line) for line in (texts / f"{d}.jsonl").open()] for d in DOMAINS}
    per_text, result = {}, {}
    for folder in sorted(p for p in preds.iterdir() if p.is_dir()):
        name, result[folder.name] = folder.name, {}
        for d in DOMAINS:
            found = {}
            for part in folder.glob(f"{d}*.jsonl"):
                for line in part.open():
                    row = json.loads(line)
                    found[row["id"]] = row["spans"]
            assert len(found) == len(gold[d]), (name, d, len(found))
            per_text[name, d] = [measure(row, found[row["id"]]) for row in gold[d]]
            counts = total(per_text[name, d])
            result[name][d] = {"texts": len(gold[d]), **counts, **rates(counts)}
        result[name]["average"] = {
            key: sum(result[name][d][key] for d in DOMAINS) / 2
            for key in (
                "strict_recall",
                "char_precision",
                "span_precision",
                "span_recall",
                "span_f1",
            )
        }
    result["bootstrap"] = {}
    for other in ("published", "teacher-v2", "control"):
        if not {"student", other} <= result.keys():
            continue
        rng, draws = random.Random(42), {"strict_recall": [], "span_f1": []}
        for _ in range(2000):
            gap = dict.fromkeys(draws, 0.0)
            for d in DOMAINS:
                index = rng.choices(range(len(gold[d])), k=len(gold[d]))
                for sign, name in ((1, "student"), (-1, other)):
                    data = per_text[name, d]
                    t = {
                        k: sum(data[i][k] for i in index)
                        for k in ("protected", "entities", "tp", "predicted")
                    }
                    gap["strict_recall"] += sign * t["protected"] / t["entities"] / 2
                    gap["span_f1"] += sign * 2 * t["tp"] / (t["predicted"] + t["entities"]) / 2
            for key in draws:
                draws[key].append(gap[key])
        result["bootstrap"][f"student minus {other}"] = {
            key: [sorted(v)[49], sorted(v)[1949]] for key, v in draws.items()
        }
    output.write_text(json.dumps(result, indent=1) + "\n")
    for name, r in result.items():
        if name != "bootstrap":
            print(
                f"{name:15}",
                *(
                    f"{d}: R {r[d]['strict_recall']:.3f} P {r[d]['char_precision']:.3f}"
                    f" F1 {r[d]['span_f1']:.3f} |"
                    for d in (*DOMAINS, "average")
                ),
            )
    print(json.dumps(result["bootstrap"], indent=1))


if __name__ == "__main__":
    main()
