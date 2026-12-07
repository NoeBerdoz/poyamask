"""Reference outputs of the Python shell, for the parity of the browser page.

Part of NoeBerdoz/tsm-machledata-anonymizer#148.

For each text, this command writes what onnx_shell.py computes with native ONNX Runtime,
for the fp32 and the int8 file: the engine's chunks, the token ids and the gather positions
of each chunk, the word offsets, the labelled spans with their scores, and the result of
engine.mask() (masked text, mapping, spans, model calls). The JavaScript port must give the
same token ids, positions, spans and masked text.

Two sets of texts:

- the invented texts of parity.py (short, multilingual, no entity, unusual characters, a
  long text of four chunks). Their file holds the texts and goes into the repository;
- the 100 T2-dev texts, for parity only (no score is computed). T2-dev stays out of git,
  so its file holds no text, only its SHA-256, and is written outside the repository. Its
  token ids would give the texts back, so it is never committed either. A small manifest
  with the SHA-256 of both files is committed instead.

Offsets are in code points, as Python counts them. ONNX Runtime runs on one thread, so the
scores are the same on every run and the files are rebuilt byte for byte.

Usage:
    python scripts/onnx/browser_fixtures.py <student-fp32.onnx> <student-int8.onnx>
        --t2-dev data/test/t2-dev.jsonl
        --invented-out web/browser/fixtures/reference-invented.json
        --t2-dev-out .pipeline/browser/reference-t2-dev.json
        --manifest web/browser/fixtures/reference-manifest.json
"""

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from onnx_shell import OnnxStudent, engine_chunks  # noqa: E402
from parity import FIXTURES, THRESHOLD, TypedDetector, long_fixture  # noqa: E402

from pii_anonymizer import engine  # noqa: E402
from pii_anonymizer.teacher_labels import POLICY31  # noqa: E402

PER_LANGUAGE = 5


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def t2_dev_rows(path: Path) -> list[dict]:
    """Every T2-dev row, and whether it is one of the 20 texts of parity.py."""
    taken: Counter[str] = Counter()
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        first = taken[row["lang"]] < PER_LANGUAGE
        taken[row["lang"]] += 1
        rows.append({"id": row["id"], "text": row["text"], "parity25": first})
    return rows


def model_record(student: OnnxStudent, text: str) -> dict:
    chunks = []
    for _, chunk in engine_chunks(text):
        inputs = student.prompt.build(chunk)
        if inputs is None:
            chunks.append({"count_argmax": None, "spans": []})
            continue
        count_logits, span_logits = student.run(inputs)
        spans = student.predict(chunk)
        chunks.append(
            {
                "count_argmax": int(count_logits.argmax()),
                "spans": [[s.start, s.end, s.label, s.score] for s in spans],
            }
        )
    spans = student.find(text)
    masked = engine.mask([text], model=TypedDetector(student.predict))
    return {
        "chunks": chunks,
        "spans": [[s.start, s.end, s.label, s.score] for s in spans],
        "mask": {
            "text": masked.texts[0],
            "mapping": masked.mapping,
            "spans": [[s.start, s.end, s.label, s.placeholder, s.by] for s in masked.spans[0]],
            "model_calls": masked.model_calls,
            "reserved": sorted(masked.reserved),
        },
    }


def text_record(name: str, text: str, students: dict[str, OnnxStudent], keep_text: bool) -> dict:
    prompt = next(iter(students.values())).prompt
    chunks = []
    for start, chunk in engine_chunks(text):
        inputs = prompt.build(chunk)
        record = {"start": start, "length": len(chunk)}
        if inputs is not None:
            record.update(
                {
                    "offset": inputs.offset,
                    "input_ids": inputs.input_ids,
                    "word_positions": inputs.word_positions,
                    "schema_positions": inputs.schema_positions,
                    "word_starts": inputs.word_starts,
                    "word_ends": inputs.word_ends,
                }
            )
        chunks.append(record)
    record = {"name": name, "sha256": sha256(text.encode("utf-8"))}
    if keep_text:
        record["text"] = text
    record["chunks"] = chunks
    record["models"] = {key: model_record(student, text) for key, student in students.items()}
    return record


def write(path: Path, payload: dict) -> str:
    data = (json.dumps(payload, ensure_ascii=False, indent=1) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return sha256(data)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("fp32", type=Path)
    parser.add_argument("int8", type=Path)
    parser.add_argument("--t2-dev", type=Path, default=Path("data/test/t2-dev.jsonl"))
    parser.add_argument("--invented-out", type=Path, required=True)
    parser.add_argument("--t2-dev-out", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    args = parser.parse_args()

    tokenizer = args.fp32.parent / "tokenizer.json"
    students = {
        "fp32": OnnxStudent(args.fp32, tokenizer, POLICY31, THRESHOLD, threads=1),
        "int8": OnnxStudent(args.int8, tokenizer, POLICY31, THRESHOLD, threads=1),
    }
    header = {
        "threshold": THRESHOLD,
        "prompts": list(POLICY31),
        "offsets": "code points",
        "models": {
            key: {"file": path.name, "sha256": sha256(path.read_bytes())}
            for key, path in (("fp32", args.fp32), ("int8", args.int8))
        },
        "tokenizer_sha256": sha256(tokenizer.read_bytes()),
        "placeholder_types": engine.PLACEHOLDER_TYPES,
    }

    invented = {**FIXTURES, "long": long_fixture()}
    invented_sha = write(
        args.invented_out,
        {
            **header,
            "texts": [text_record(n, t, students, True) for n, t in invented.items()],
        },
    )
    rows = t2_dev_rows(args.t2_dev)
    t2_records = []
    for row in rows:
        record = text_record(row["id"], row["text"], students, False)
        record["parity25"] = row["parity25"]
        t2_records.append(record)
    t2_sha = write(
        args.t2_dev_out,
        {**header, "t2_dev_sha256": sha256(args.t2_dev.read_bytes()), "texts": t2_records},
    )
    manifest = {
        "invented": {"file": args.invented_out.name, "sha256": invented_sha, "texts": 5},
        "t2_dev": {
            "file": args.t2_dev_out.name,
            "sha256": t2_sha,
            "texts": len(t2_records),
            "in_parity25": sum(r["parity25"] for r in t2_records),
            "source_sha256": sha256(args.t2_dev.read_bytes()),
        },
        "models": header["models"],
        "tokenizer_sha256": header["tokenizer_sha256"],
    }
    args.manifest.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
