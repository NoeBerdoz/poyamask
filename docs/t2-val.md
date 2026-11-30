# T2-val validation set

Use [T2-val](../data/val/t2-val.jsonl) to select Teacher v2. Reserve T2-dev
for the one-time check and T2-final for the final measurement. Keep T2-val
scores out of reported test results.

T2-val has 80 realistic snippets and 120 variants of 40 planted templates.
French, German, Italian and English each have 50 rows. The text and document
layouts were written from scratch with fictitious details, following the
[T2 authoring guide](test-set-decision.md#authoring-and-file-checks) and its
annotation policy. Each realistic snippet is its own group. The three variants
of a template share a group. Template seeds 0, 1 and 2 are combined with the
`t2val` base IDs to seed Swiss identifier generation separately from T2.

The [marked sources and attachment recipes](../data/val/t2-val/) use realistic
base IDs `t2val-0001` through `t2val-0080` and template base IDs
`t2val-0081` through `t2val-0120`. Planting appends `-s0-ch`, `-s1-ch` or
`-s2-ch` to the template ID. Each file row points to its PDF, DOCX or CSV
relative to `data/val/`. PDFs were built with Typst 0.15.1 and embedded
Libertinus Serif.

From the repository root, with the project dependencies and Typst installed:

```sh
uv run python -m pii_anonymizer.t2_val
uv run python -m pii_anonymizer.t2_files verify data/val/t2-val.jsonl --include-csv
uv run python -m pii_anonymizer.t2_val_overlap
shasum -a 256 data/val/t2-val.jsonl
```

The builder checks each attachment against the text returned by the app's
extractor before publishing the JSONL. The SHA-256 of that JSONL is
`4324a6372ef806afc988a6462812a2b360a69dcf96cf7554e9dd25479e7d9f19`.

The overlap check compares source IDs and exact UTF-8 text hashes. For T2-dev
it also compares normalized gold names, AVS numbers, IBANs, phones, emails,
usernames and other personal IDs. The T2-final manifest contains source IDs
and text hashes only. The checker prints counts and skips any absent
Teacher v1 training, T1, Swiss or Gretel-IBAN file with a message.
