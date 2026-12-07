"""Rebuild T2-val and its attachments from the marked sources."""

import argparse
from collections import Counter, defaultdict
from collections.abc import Sequence
from pathlib import Path

from pii_pseudonymizer.swiss import render_templates
from pii_pseudonymizer.t2_files import check_extraction, render_docx, render_pdf
from pii_pseudonymizer.t2_holdout import source_id
from pii_pseudonymizer.t2_marking import compile_row, read_marked, write_dataset

DEFAULT_DATASET = Path("data/val/t2-val.jsonl")
NAMESPACE = "t2val"
_REALISTIC_MIX = {"prompt": 6, "email": 4, "pdf": 2, "docx": 2, "csv": 2, "txt": 4}
_PLANTED_MIX = dict.fromkeys(("prompt", "email", "pdf", "docx", "csv"), 6)


def _check_mix(rows: list[dict]) -> None:
    expected = Counter(
        {
            (kind, lang, source): count
            for kind, mix in (("realistic", _REALISTIC_MIX), ("planted", _PLANTED_MIX))
            for lang in ("fr", "de", "it", "en")
            for source, count in mix.items()
        }
    )
    if Counter((row["kind"], row["lang"], row["source"]) for row in rows) != expected:
        raise ValueError("expected the T2-val mix of 80 realistic and 120 planted rows")
    if len({row["id"] for row in rows}) != len(rows):
        raise ValueError("duplicate T2-val ID")
    groups = defaultdict(set)
    for row in rows:
        groups[row["group"]].add(source_id(row["id"]))
    if any(len(ids) != 1 for ids in groups.values()):
        raise ValueError("each realistic row and each template needs its own group")


def rebuild(output: Path) -> None:
    output = output.resolve()
    root = output.parent
    sources = root / output.stem
    planted_assets = sources / "planted-assets"
    realistic_inputs = [sources / name for name in ("realistic.marked.jsonl", "files.marked.jsonl")]
    planted, documents = render_templates(
        [sources / "templates.jsonl"], output, planted_assets, namespace=NAMESPACE
    )
    realistic = []
    for location, marked in read_marked(realistic_inputs, "realistic", output, namespace=NAMESPACE):
        row = compile_row(marked, location)
        if filename := row.get("filename"):
            path = root / filename
            if path != sources / "file-assets" / f"{row['id']}.{row['source']}":
                raise ValueError(f"{location}: unexpected attachment path")
            if row["source"] == "pdf":
                data = render_pdf(path.with_suffix(".typ"), {})
            else:
                data = render_docx(path.with_suffix(".json"))
            check_extraction(filename, data, row["text"])
            documents[path] = data
        realistic.append(row)

    rows = sorted(realistic + planted, key=lambda row: row["id"])
    _check_mix(rows)
    for row in rows:
        if row["source"] != "csv":
            continue
        assets = planted_assets if row["kind"] == "planted" else sources / "file-assets"
        path = assets / f"{row['id']}.csv"
        row["filename"] = path.relative_to(root).as_posix()
        data = row["text"].encode("utf-8")
        check_extraction(row["filename"], data, row["text"])
        documents[path] = data

    write_dataset(output, rows, documents)
    print(f"{output}: built {len(rows)} rows and verified {len(documents)} attachments")


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", type=Path, default=DEFAULT_DATASET)
    args = parser.parse_args(argv)
    try:
        rebuild(args.output)
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
