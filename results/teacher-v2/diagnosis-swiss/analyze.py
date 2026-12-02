"""Aggregate paired masks and classify misses by observed form without exporting text."""

import argparse
import json
import re
from collections import Counter, defaultdict

from score_models import DATASETS, EPOCHS, HASHES, OUT, dataset_path

from pii_anonymizer.baselines import load_regex
from pii_anonymizer.candidate_report import add_false_positives
from pii_anonymizer.evaluate import detect_example
from pii_anonymizer.metrics import coverage, score
from pii_anonymizer.spans import Span, load_dataset
from pii_anonymizer.teacher_labels import LABELS, POLICY31, TARGETS

LOCKED = "screen31-0.40"
WIDE = "screen35-0.40"
MATCHED = "screen35-0.50"
TEACHER = "teacher-0.50"
PUBLISHED = "published-0.50"
CORE = (LOCKED, TEACHER, PUBLISHED, WIDE, MATCHED)
SWISS = {"AVS", "PHONE", "IBAN"}
SUPPRESSED = set(TARGETS) - set(POLICY31)
ID_LABELS = {
    "account_id",
    "employee_id",
    "government_id",
    "national_id_number",
    "passport_number",
    "drivers_license_number",
    "tax_number",
    "username",
    "routing_number",
    "card_number",
    "card_cvv",
    "pin",
    "swift_bic_code",
    "bank_account",
}
ADDRESS_LABELS = {"street_address", "building_number", "postal_code", "city"}
MONTHS = """
january february march april may june july august september october november december
januar februar märz maerz april mai juni juli august september oktober november dezember
janvier février fevrier mars avril mai juin juillet août aout septembre octobre novembre
décembre decembre
gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre
jan feb mar apr jun jul aug sep sept oct nov dec janv févr fevr avr juin juil août aout
sept oct nov déc dez gen feb mar apr mag giu lug ago set ott nov dic
""".split()
MONTH = r"(?:" + "|".join(sorted(set(MONTHS), key=lambda word: (-len(word), word))) + r")\.?"
DAY = r"(?:0?[1-9]|[12][0-9]|3[01])"
WRITTEN = re.compile(
    rf"(?:{DAY}(?:\.|st|nd|rd|th|er|º)?\s+{MONTH}\s+(?:de\s+)?\d{{4}}"
    rf"|{MONTH}\s+{DAY}(?:st|nd|rd|th)?(?:,\s*|\s+)\d{{4}})",
    re.IGNORECASE,
)
DOTTED = re.compile(rf"{DAY}\.(?:0?[1-9]|1[0-2])\.(?:\d{{2}}|\d{{4}})")
FIELD = re.compile(r"\s*[-*•]?\s*[\w][\w \t.'’()/&-]{0,62}[:=]\s*", re.UNICODE)
ADDRESS_BLOCK = re.compile(r"\n|\b\d{4,6}\b.*[^\W\d_]", re.DOTALL)


def canonical(label):
    return LABELS.get(label, label)


def date_style(value):
    if DOTTED.fullmatch(value):
        return "dotted"
    if WRITTEN.fullmatch(value):
        return "written full"
    if re.match(r"\d{4}-\d{2}-\d{2}[T ]\d", value):
        return "ISO timestamp"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return "ISO date"
    if re.fullmatch(r"\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}", value):
        return "other numeric full"
    return "partial or other"


def variant(label, value):
    if label in {"AVS", "PHONE", "IBAN", "iban"}:
        if label in {"IBAN", "iban"}:
            country = value[:2].upper()
            scope = "CH/LI" if country in {"CH", "LI"} else "other"
            case = "lower/mixed" if any(char.islower() for char in value) else "uppercase"
            spacing = "grouped" if any(char.isspace() for char in value) else "compact"
            return f"IBAN {scope} {case} {spacing}"
        if label == "AVS":
            style = next(
                (
                    style
                    for separator, style in ((".", "dots"), ("-", "dashes"), (" ", "spaces"))
                    if separator in value
                ),
                "compact",
            )
            return f"AVS {style}"
        if "/" in value:
            style = "slash"
        elif "(0)" in value:
            style = "international trunk"
        elif value.startswith("0041"):
            style = "international 00"
        elif value.startswith("+41"):
            style = "international spaced" if " " in value else "international compact"
        else:
            style = "national"
        return f"PHONE {style}"
    if canonical(label) == "date":
        return f"date {date_style(value)}"
    return None


def table_lines(text):
    """Find explicit, repeated separators. CSV fixture rows are flagged separately."""
    lines = text.splitlines(keepends=True)
    start = 0
    structural = defaultdict(list)
    for line in lines:
        for delimiter in (";", "\t", "|"):
            if line.count(delimiter) >= 2:
                structural[delimiter, line.count(delimiter)].append((start, start + len(line)))
        start += len(line)
    return {
        bounds
        for (delimiter, _), group in structural.items()
        if len(group) >= 2
        for bounds in group
    }


def shapes(row, entity, source, table):
    label = entity.label
    key = canonical(label)
    value = row.text[entity.start : entity.end].strip()
    style = variant(label, value)
    line_start = row.text.rfind("\n", 0, entity.start) + 1
    line_stop = row.text.find("\n", entity.end)
    line_stop = len(row.text) if line_stop < 0 else line_stop
    prefix = row.text[line_start : entity.start]
    layout = key in ADDRESS_LABELS and (
        ADDRESS_BLOCK.search(value)
        or any(
            other != entity
            and canonical(other.label) in ADDRESS_LABELS
            and line_start <= other.start < line_stop
            and min(abs(entity.start - other.end), abs(other.start - entity.end)) <= 5
            for other in row.entities
        )
    )
    flags = {
        "table cell": source == "csv"
        or any(start <= entity.start and entity.end <= end for start, end in table),
        "Swiss date": style in {"date dotted", "date written full"},
        "IBAN variant": key == "iban",
        "ID shape": key in ID_LABELS,
        "address layout": bool(layout),
        "key-value": bool(FIELD.fullmatch(prefix))
        and any(char.isalpha() for char in prefix)
        and "\n" in row.text
        and all(other.end <= line_start or other.start >= entity.start for other in row.entities),
    }
    if flags["table cell"]:
        flags["key-value"] = False
    primary = next((name for name, applies in flags.items() if applies), "other")
    planned = (
        flags["table cell"]
        or flags["Swiss date"]
        or flags["key-value"]
        or bool(style and style.startswith("IBAN CH/LI"))
    )
    tags = [name for name, applies in flags.items() if applies]
    if key in ADDRESS_LABELS and "\n" in value:
        tags.append("line break inside address")
    return primary, tags, planned, style


def intervention(entity):
    canonical_label = entity["canonical"]
    if entity["policy"] == "suppressed":
        return "suppressed labels"
    if "table cell" in entity["tags"]:
        return "tables"
    if canonical_label in ADDRESS_LABELS:
        return "address boundaries"
    if canonical_label == "date":
        return "Swiss dates" if "Swiss date" in entity["tags"] else "other dates"
    if canonical_label == "iban":
        return "IBANs"
    if canonical_label in {"phone_number", "national_id_number"}:
        return "phone and AVS/related IDs"
    if "key-value" in entity["tags"]:
        return "remaining key-value fields"
    if canonical_label in {"title", "full_name", "first_name", "last_name"}:
        return "remaining names and titles"
    return "remaining identifiers and other"


def state(row, entity, mask):
    characters = [
        mask[index] for index in range(entity.start, entity.end) if not row.text[index].isspace()
    ]
    if all(characters):
        return "full"
    if not any(characters):
        return "none"
    uncovered = [index for index, covered in enumerate(characters) if not covered]
    if uncovered == list(range(uncovered[0], len(characters))):
        return "suffix exposed"
    if uncovered == list(range(uncovered[-1] + 1)):
        return "prefix exposed"
    return "internal/multiple exposed"


def load_result(dataset, name):
    file = OUT / f"{name}-{dataset}.json"
    result = json.loads(file.read_text())
    if result["dataset_sha256"] != HASHES[dataset]:
        raise ValueError(f"Incorrect dataset hash in {file.name}")
    return result


def counts(entities, models):
    output = {"gold": len(entities)}
    baseline = [e["coverage"][LOCKED] == "full" for e in entities]
    for model in models:
        values = [e["coverage"][model] == "full" for e in entities]
        output[model] = {
            "protected": sum(values),
            "baseline_only": sum(a and not b for a, b in zip(baseline, values, strict=True)),
            "model_only": sum(b and not a for a, b in zip(baseline, values, strict=True)),
        }
    return output


def group(entities, by, models):
    groups = defaultdict(list)
    for item in entities:
        for key in by(item):
            groups[key].append(item)
    return {key: counts(items, models) for key, items in sorted(groups.items())}


def summarize(dataset, core_only):
    path = dataset_path(dataset)
    examples = load_dataset(path)
    raw = [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()]
    models = [name for name in CORE if (OUT / f"{name}-{dataset}.json").exists()]
    if not core_only:
        models += [
            f"{name}-0.40" for name in EPOCHS if (OUT / f"{name}-0.40-{dataset}.json").exists()
        ]
    results = {name: load_result(dataset, name) for name in models}
    totals = {
        name: {key: value for key, value in result.items() if key != "predictions"}
        for name, result in results.items()
    }
    predictions = {name: result["predictions"] for name, result in results.items()}
    if any(len(rows) != len(examples) for rows in predictions.values()):
        raise ValueError(f"Wrong prediction count for {dataset}")
    false_positives = {name: {} for name in CORE if name in models}
    regex = load_regex()
    regex_recovered = {"label": Counter(), "style": Counter()}
    hybrid = {label: [] for label in ("all", *sorted(SUPPRESSED))}
    entities = []
    for index, (record, example) in enumerate(zip(raw, examples, strict=True)):
        assert str(record["id"]) == example.id
        source = record.get("source", "")
        spans = {name: [Span(**span) for span in rows[index]] for name, rows in predictions.items()}
        masks = {name: coverage(example.text, predicted) for name, predicted in spans.items()}
        for name in false_positives:
            add_false_positives(false_positives[name], example, spans[name])
        if WIDE in spans:
            for label, predictions_for_label in hybrid.items():
                extra = [
                    span
                    for span in spans[WIDE]
                    if span.label in SUPPRESSED and (label == "all" or span.label == label)
                ]
                predictions_for_label.append(spans[LOCKED] + extra)
        regex_mask = coverage(
            example.text, spans[LOCKED] + detect_example(regex, example.text, example.lang)
        )
        table = table_lines(example.text)
        for entity in example.entities:
            label = entity.label
            form, tags, planned, style = shapes(example, entity, source, table)
            if state(example, entity, masks[LOCKED]) != "full":
                if state(example, entity, regex_mask) == "full":
                    regex_recovered["label"][label] += 1
                    if style:
                        regex_recovered["style"][style] += 1
            entities.append(
                {
                    "row": index,
                    "label": label,
                    "canonical": canonical(label),
                    "source": source,
                    "lang": example.lang,
                    "kind": label if label in SWISS else "other",
                    "primary_form": form,
                    "tags": tags,
                    "planned": "planned" if planned else "outside core planned forms",
                    "style": style,
                    "policy": "suppressed" if canonical(label) in SUPPRESSED else "retained",
                    "coverage": {
                        name: state(example, entity, mask) for name, mask in masks.items()
                    },
                }
            )
    for name, total in totals.items():
        assert counts(entities, [name])[name]["protected"] == total["n_protected"]
    by = (
        "label",
        "canonical",
        "source",
        "lang",
        "kind",
        "primary_form",
        "style",
        "planned",
        "policy",
    )
    groups = {
        key: group(entities, lambda e, key=key: [e[key]] if e[key] is not None else [], models)
        for key in by
    }
    groups["tags"] = group(entities, lambda e: e["tags"], models)
    groups["label/form"] = group(
        entities, lambda e: [f"{e['label']} / {e['primary_form']}"], models
    )
    groups["planned/policy"] = group(
        entities, lambda e: [f"{e['planned']} / {e['policy']}"], models
    )
    groups["planned plus address"] = group(
        entities,
        lambda e: (
            ["planned plus address"]
            if e["planned"] == "planned" or "address layout" in e["tags"]
            else []
        ),
        models,
    )
    groups["planned/label"] = group(
        entities, lambda e: [f"{e['planned']} / {e['canonical']}"], models
    )
    misses = [e for e in entities if e["coverage"][LOCKED] != "full"]
    actions = defaultdict(list)
    for entity in misses:
        actions[intervention(entity)].append(entity)
    action_counts = {
        action: {
            "misses": len(items),
            "either_reference_protects": sum(
                any(e["coverage"][model] == "full" for model in (TEACHER, PUBLISHED)) for e in items
            )
            if TEACHER in models and PUBLISHED in models
            else None,
            "half_recovery_target": len(items) // 2,
        }
        for action, items in sorted(actions.items())
    }
    miss_states = defaultdict(Counter)
    for e in misses:
        miss_states[e["style"] or e["label"]][e["coverage"][LOCKED]] += 1
    prompt_probe = {}
    if hybrid["all"]:
        for label, predicted in hybrid.items():
            probe_score = score(examples, predicted)
            prompt_probe[label] = {
                "protected": probe_score.n_protected,
                "gold": probe_score.n_entities,
                "correct_chars": probe_score.correct_chars,
                "predicted_chars": probe_score.predicted_chars,
                "per_type": probe_score.per_type,
            }
    if MATCHED in models and TEACHER in models:
        prompt_probe["matched_teacher_only"] = sum(
            e["coverage"][TEACHER] == "full" and e["coverage"][MATCHED] != "full" for e in entities
        )
        prompt_probe["matched_screen_only"] = sum(
            e["coverage"][MATCHED] == "full" and e["coverage"][TEACHER] != "full" for e in entities
        )
    return {
        "totals": totals,
        "false_positive_chars_by_predicted_label": {
            name: {label: int(value) for label, value in counts.items()}
            for name, counts in false_positives.items()
        },
        "locked_plus_suppressed_spans": prompt_probe,
        "locked_plus_regex_recovered": regex_recovered,
        "groups": groups,
        "intervention_counts": action_counts,
        "miss_states": miss_states,
        "misses": misses,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core-only", action="store_true")
    parser.add_argument("--datasets", nargs="+", choices=DATASETS, default=DATASETS)
    args = parser.parse_args()
    report = {name: summarize(name, args.core_only) for name in args.datasets}
    output = OUT / "breakdown.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(output)


if __name__ == "__main__":
    main()
