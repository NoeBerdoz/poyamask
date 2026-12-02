"""Summarize paired masks and corpus changes without serializing any entity values."""

import argparse
import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from pii_anonymizer.augment_forms import FIELDS, LANG_INDEX, TABLE_DELIMITERS
from pii_anonymizer.candidate_report import (
    DEFAULT_DATASET,
    KINDS,
    POLICY31,
    PUBLIC_DATASET,
    TARGETS,
    load_slices,
    protected_indices,
    score_t2,
)
from pii_anonymizer.metrics import coverage
from pii_anonymizer.spans import Span, load_dataset
from pii_anonymizer.teacher_labels import LABELS

OUT = Path(__file__).parent
OMITTED = set(TARGETS) - set(POLICY31)


def read_jsonl(path):
    with open(path, encoding="utf-8") as stream:
        return [json.loads(line) for line in stream]


def read_predictions(keys):
    result = {}
    for key in keys:
        cached = json.loads((OUT / f"{key}.json").read_text())
        result[key] = {
            name: [[Span(*s) for s in row] for row in cached[name]] for name in ("t2", "public")
        }
    return result


def label(value):
    return LABELS.get(value, value)


def date_shape(value):
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return "ISO calendar date"
    if re.match(r"\d{4}-\d{2}-\d{2}[T ]\d", value):
        return "ISO timestamp"
    if re.fullmatch(r"[\d./ –-]+", value):
        return "other numeric"
    if any(c.isalpha() for c in value):
        return "has letters"
    return "other"


def table(text, *, minimum_columns=2):
    if "\n" not in text:
        return None
    lines = text.splitlines(keepends=True)
    candidates = []
    for delim in TABLE_DELIMITERS:
        if lines[0].count(delim) < minimum_columns - 1:
            continue
        try:
            rows = list(csv.reader(lines, delimiter=delim, strict=True))
        except csv.Error:
            continue
        if len(rows) >= 2 and len(rows[0]) >= minimum_columns and len(set(map(len, rows))) == 1:
            candidates.append((delim, rows))
    return max(candidates, key=lambda candidate: len(candidate[1][0]), default=None)


def field_bounds(text, delim):
    """Locate the serialized cells, including optional quote wrappers."""
    rows = [[]]
    quoted = False
    start = 0
    index = 0
    while index < len(text):
        char = text[index]
        if quoted and char == '"':
            if text[index : index + 2] == '""':
                index += 2
                continue
            quoted = False
        elif index == start and char == '"':
            quoted = True
        elif not quoted and char in (delim, "\n"):
            rows[-1].append((start, index))
            start = index + 1
            if char == "\n":
                rows.append([])
        index += 1
    if start < len(text) or rows[-1]:
        rows[-1].append((start, len(text)))
    else:
        rows.pop()
    return rows


def quote_shape(text, bounds):
    q = [
        text[a:b].startswith('"') and text[a:b].endswith('"')
        for row in bounds
        for a, b in row
        if a < b
    ]
    return "all nonempty" if q and all(q) else "some" if any(q) else "none"


def table_profile(records, layout):
    totals = Counter()
    labels = Counter()
    for row in records:
        parsed = table(row["text"])
        if not parsed:
            totals["unparsed or single cell/row"] += 1
            continue
        delim, rows = parsed
        totals["parsed"] += 1
        totals[f"delim {delim!r}"] += 1
        totals[f"columns {len(rows[0])}"] += 1
        totals[f"lines {len(rows)}"] += 1
        bounds = field_bounds(row["text"], delim)
        assert list(map(len, bounds)) == list(map(len, rows))
        totals[f"quoting {quote_shape(row['text'], bounds)}"] += 1
        known = {h[LANG_INDEX[row["lang"]]] for h in FIELDS.values()}
        has_header = layout == "t2" or all(cell in known for cell in rows[0])
        totals["header"] += has_header
        if has_header:
            totals["cells in headers"] += len(rows[0])
            totals["cells matching generated headers"] += sum(cell in known for cell in rows[0])
            totals["header cells with underscore/hyphen"] += sum(
                "_" in cell or "-" in cell for cell in rows[0]
            )
            rows = rows[1:]
            bounds = bounds[1:]
        totals["data rows"] += len(rows)
        totals["data cells"] += sum(len(cells) for cells in rows)
        totals["blank data cells"] += sum(not cell for cells in rows for cell in cells)
        totals["gold spans"] += len(row["entities"])
        for values, offsets in zip(rows, bounds, strict=True):
            for value, (start, end) in zip(values, offsets, strict=True):
                count = sum(start <= e["start"] and e["end"] <= end for e in row["entities"])
                totals["nonempty cells without gold"] += bool(value) and not count
                totals["cells with multiple gold spans"] += count > 1
        labels.update(label(e["label"]) for e in row["entities"])
    return dict(totals), dict(labels)


def training():
    original = read_jsonl("data/train/teacher-v1.jsonl")
    augmented = read_jsonl("data/train/teacher-v2-aug.jsonl")
    by_id = {row["id"]: row for row in original}
    groups = defaultdict(list)
    joined = []
    for row in augmented:
        if row["id"] in by_id:
            assert row == by_id[row["id"]]
            groups["untouched"].append(row)
            continue
        _, _, layout, donor_id = row["id"].split("-", 3)
        before = by_id[donor_id]
        groups[layout].append(row)
        groups["removed"].append(before)
        joined.append((before, row))
    assert len({r["id"] for r in groups["removed"] + groups["untouched"]}) == len(original)
    cohorts = {"v1": original, "v2": augmented, **groups}
    label_counts = {}
    for name, rows in cohorts.items():
        raw = Counter()
        canonical = Counter()
        row_counts = Counter()
        date_shapes = Counter()
        trunk_phones = 0
        for row in rows:
            raw.update(e["label"] for e in row["entities"])
            keys = [label(e["label"]) for e in row["entities"]]
            canonical.update(keys)
            row_counts.update(set(keys))
            for e, key in zip(row["entities"], keys, strict=True):
                if key == "date":
                    date_shapes[date_shape(row["text"][e["start"] : e["end"]].strip())] += 1
                if key == "phone_number":
                    value = row["text"][e["start"] : e["end"]].strip()
                    trunk_phones += bool(re.match(r"^\+\d{2}\s*\(0\)", value))
        label_counts[name] = {
            "rows": len(rows),
            "raw": raw,
            "labels": canonical,
            "with_label": row_counts,
            "date_shapes": date_shapes,
            "trunk_phones": trunk_phones,
        }
    same_value_switch = Counter()
    count_by_source = defaultdict(Counter)
    for before, after in joined:
        count_by_source[before["source"]]["rows"] += 1
        for row, sign in ((before, -1), (after, 1)):
            for e in row["entities"]:
                count_by_source[row["source"]][label(e["label"])] += sign
        fields = defaultdict(set)
        for row, index in ((before, 0), (after, 1)):
            for e in row["entities"]:
                value = row["text"][e["start"] : e["end"]].strip()
                fields[value, index].add(e["label"])
        for (value, index), keys in list(fields.items()):
            if index == 0 and len(keys) == 1 and len(later := fields.get((value, 1), ())) == 1:
                first, second = next(iter(keys)), next(iter(later))
                if first != second:
                    same_value_switch[f"{first} → {second}"] += 1
    originals_with_tables = [r for r in original if table(r["text"], minimum_columns=3)]
    changed_with_tables = [r for r in groups["removed"] if table(r["text"], minimum_columns=3)]
    profiles = {
        "t2": table_profile([r for r in read_jsonl(DEFAULT_DATASET) if r["source"] == "csv"], "t2"),
        "generated": table_profile(groups["table"], "generated"),
    }
    return {
        "counts": label_counts,
        "same_value_switch": same_value_switch,
        "tables": profiles,
        "heuristic_v1_table_rows": len(originals_with_tables),
        "heuristic_removed_table_rows": len(changed_with_tables),
        "net_by_source": count_by_source,
    }


def pair(a, b):
    if a and not b:
        return "first only"
    if b and not a:
        return "v2 only"
    return "both" if a else "neither"


def public(predictions):
    examples = load_dataset(PUBLIC_DATASET)
    metadata = read_jsonl(PUBLIC_DATASET)
    labels = defaultdict(Counter)
    raw = defaultdict(Counter)
    langs = defaultdict(Counter)
    cross = defaultdict(lambda: defaultdict(Counter))
    sources = defaultdict(Counter)
    shapes = defaultdict(Counter)
    details = []
    for i, (row, meta) in enumerate(zip(examples, metadata, strict=True)):
        a, b = (protected_indices(row, predictions[key]["public"][i]) for key in ("screen", "v2"))
        for j, e in enumerate(row.entities):
            category = pair(j in a, j in b)
            canonical = label(e.label)
            raw[e.label][category] += 1
            labels[canonical][category] += 1
            langs[row.lang][category] += 1
            cross[canonical][row.lang][category] += 1
            sources[meta["source"]][category] += 1
            if category == "first only":
                spans = predictions["v2"]["public"][i]
                shape = miss_kind(row, e, spans)
                shapes[canonical][shape] += 1
                value = row.text[e.start : e.end].strip()
                if canonical == "date":
                    shapes[canonical][date_shape(value)] += 1
                details.append(
                    (i, j, e.label, row.lang, shape, mask_shape(row.text[e.start : e.end]))
                )
    return {
        "labels": labels,
        "raw": raw,
        "lang": langs,
        "cross": cross,
        "sources": sources,
        "miss_shapes": shapes,
        "screen_only_offsets": details,
        "omitted_labels": sorted(OMITTED),
    }


def mask_shape(value):
    return "".join(
        "A" if c.isalpha() else "#" if c.isdigit() else c if c in " +()/.,:-_" else "?"
        for c in value
    )


def miss_kind(row, e, spans):
    mask = coverage(row.text, spans)
    return (
        "partial mask"
        if any(mask[i] and not row.text[i].isspace() for i in range(e.start, e.end))
        else "no mask"
    )


def csv_analysis(predictions):
    examples = load_dataset(DEFAULT_DATASET)
    token_info = json.loads((OUT / "csv-tokens.json").read_text())
    slices = load_slices(DEFAULT_DATASET, examples)
    breakdown = defaultdict(lambda: defaultdict(Counter))
    cases = []
    token_ranges = defaultdict(list)
    baseline = [
        protected_indices(row, spans)
        for row, spans in zip(examples, predictions["card"]["t2"], strict=True)
    ]
    t2_counts = {}
    for key in predictions:
        result = score_t2(examples, slices, predictions[key]["t2"], baseline)
        t2_counts[key] = {
            "precision": [str(result.weighted.correct_chars), str(result.weighted.predicted_chars)],
            "plain": [str(result.by_format["txt"].protected), str(result.by_format["txt"].gold)],
        }
    for i, (row, row_slice) in enumerate(zip(examples, slices, strict=True)):
        if row_slice.format != "csv":
            continue
        raws = [token_info[k]["rows"][str(i)] for k in ("v2", "card", "screen")]
        assert raws[0]["chunks"] == raws[1]["chunks"] == raws[2]["chunks"]
        assert len(raws[0]["chunks"]) == 1
        chunk = raws[0]["chunks"][0]
        assert chunk[0] == chunk[2] == 0
        encoder_words = raws[0]["encoder"][0]["words"]
        for key, raw in zip(("v2", "card", "screen"), raws, strict=True):
            assert len(raw["encoder"]) == 1
            assert raw["encoder"][0]["words"] == encoder_words
            token_ranges[key].append(raw["encoder"][0]["input_ids"])
        words = [(start, end) for start, end in encoder_words if end <= chunk[1]]
        n_words = len(words)
        assert n_words == chunk[3]
        token_ranges["words"].append(n_words)
        delim, parsed = table(row.text)
        lines = row.text.splitlines(keepends=True)
        bounds = field_bounds(row.text, delim)
        assert len(lines) == len(parsed) == len(bounds)
        starts = [0]
        for line in lines:
            starts.append(starts[-1] + len(line))
        spans = [predictions[key]["t2"][i] for key in ("card", "v2", "screen")]
        card, v2, screen = [protected_indices(row, p) for p in spans]
        for j, e in enumerate(row.entities):
            category = pair(j in card, j in v2)
            line_index = next(k for k, start in enumerate(starts[1:]) if e.start < start)
            line_start, line_end = starts[line_index : line_index + 2]
            col = next(
                k for k, (start, end) in enumerate(bounds[line_index]) if start <= e.start < end
            )
            assert e.end <= line_end
            span_words = sum(start < e.end and end > e.start for start, end in words)
            row_words = sum(start < line_end and end > line_start for start, end in words)
            text = row.text[e.start : e.end]
            metrics = {
                "label": e.label,
                "kind": row_slice.kind,
                "line": "header" if line_index == 0 else f"data row {line_index}",
                "column": "first" if col == 0 else "interior",
                "document words": "60–74"
                if n_words < 75
                else "75–89"
                if n_words < 90
                else "90–107",
                "span words": str(span_words) if span_words < 5 else "5+",
                "span chars": "1–5" if len(text) <= 5 else "6–12" if len(text) <= 12 else "13+",
                "position tests": "all",
                "delimiter": repr(delim),
            }
            for dimension, group in metrics.items():
                breakdown[dimension][group][category] += 1
                breakdown[dimension][group]["screen"] += j in screen
            for description, flag in {
                "header": line_index == 0,
                "first col body": line_index > 0 and col == 0,
                "inside long row (30+ words)": col > 0 and row_words >= 30,
                "last two data rows of 5-line file": len(lines) == 5 and line_index >= 3,
                "beyond the only chunk": e.start < words[0][0] or e.end > words[-1][1],
            }.items():
                if flag:
                    breakdown["position tests"][description][category] += 1
            breakdown["weighted"]["thirds"][category] += int(3 * KINDS[row_slice.kind])
            exact = [p.label for p in spans[1] if p.start == e.start and p.end == e.end]
            if j in v2 and exact and label(e.label) not in exact:
                breakdown["different exact v2 label"][e.label][category] += 1
            if category != "both":
                v2_overlaps = [
                    (p.label, p.start - e.start, p.end - e.end)
                    for p in spans[1]
                    if p.start < e.end and p.end > e.start
                ]
                card_overlaps = [
                    (p.label, p.start - e.start, p.end - e.end)
                    for p in spans[0]
                    if p.start < e.end and p.end > e.start
                ]
                if j not in v2:
                    status = miss_kind(row, e, spans[1])
                    breakdown["v2 miss kind"][status][category] += 1
                    if status == "partial mask":
                        same = any(p_label == label(e.label) for p_label, _, _ in v2_overlaps)
                        subtype = "canonical label present" if same else "other labels only"
                        breakdown["partial v2 miss"][subtype][category] += 1
                elif not any(
                    p.label == label(e.label) and p.start == e.start and p.end == e.end
                    for p in spans[1]
                ):
                    breakdown["v2 protects without exact canonical"][e.label][category] += 1
                cases.append(
                    (
                        i,
                        j,
                        row.lang,
                        e.label,
                        category,
                        line_index,
                        col,
                        row_words,
                        n_words,
                        mask_shape(text),
                        v2_overlaps,
                        card_overlaps,
                    )
                )
    return {
        "breakdown": breakdown,
        "cases": cases,
        "token_ranges": token_ranges,
        "t2_counts": t2_counts,
        "encoder_limits": {key: fact["encoder_position_limit"] for key, fact in token_info.items()},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("section", choices=["training", "public", "csv"])
    section = parser.parse_args().section
    if section == "training":
        data = training()
    elif section == "public":
        data = public(read_predictions(("v2", "screen")))
    else:
        data = csv_analysis(read_predictions(("v2", "card", "screen")))
    (OUT / f"{section}-stats.json").write_text(json.dumps(data, indent=2, ensure_ascii=False))
