"""Write the page's src/approved.js for a folder of model files, to time them in the browser.

Part of the web channel results (docs/browser-detection.md, "Web channel results against the
SMART goals"). The page's ?bench=approved mode loads models/<folder name>/ and checks each file
against src/approved.js. NoeBerdoz/poyamask#198 timed the served student with a copy of the page
whose approved.js came from the site. This script writes that file for any folder that holds
model.onnx, tokenizer.json, tokenizer_config.json and labels.json, for example the fp32 teacher
graph of export_student.py, so the teacher runs through the same page code as the student.

The folder's name stands where the page expects the archive's SHA-256. Use the SHA-256 of
model.onnx; the script refuses a folder whose name is not that SHA-256.

Usage:
    python scripts/onnx/bench_approved.py <models/<sha256>> <page copy>/src/approved.js
"""

import argparse
import hashlib
from pathlib import Path

FILES = {
    "model": "model.onnx",
    "tokenizer": "tokenizer.json",
    "tokenizerConfig": "tokenizer_config.json",
    "labels": "labels.json",
}


def file_sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def approved_js(folder: Path) -> str:
    pins = {key: (folder / name) for key, name in FILES.items()}
    missing = [name for name in FILES.values() if not (folder / name).is_file()]
    if missing:
        raise FileNotFoundError(f"{folder} lacks {', '.join(missing)}")
    if file_sha256(pins["model"]) != folder.name:
        raise ValueError(f"{folder.name} is not the SHA-256 of {pins['model']}")
    lines = [
        "// Written by scripts/onnx/bench_approved.py for a local timing run, not for the site.",
        "",
        "export const APPROVED = {",
        f"  archiveSha256: '{folder.name}',",
        "  files: {",
    ]
    for key, path in pins.items():
        lines.append(
            f"    {key}: {{ bytes: {path.stat().st_size}, sha256: '{file_sha256(path)}' }},"
        )
    lines += ["  },", "};", ""]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("folder", type=Path, help="models/<SHA-256 of model.onnx>")
    parser.add_argument("out", type=Path, help="src/approved.js of a copy of the page")
    args = parser.parse_args()
    text = approved_js(args.folder)
    args.out.write_text(text, encoding="utf-8")
    print(text, end="")


if __name__ == "__main__":
    main()
