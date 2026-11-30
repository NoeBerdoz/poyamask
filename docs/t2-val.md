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

Some non-personal look-alike categories were added after a reviewer compared
T2-val with T2-dev. The new examples use freshly written content. They cover
shared mailboxes, institutions and office addresses, document dates,
deadlines, amounts, times and technical codes.
The four adjusted trap categories follow the per-category row-frequency
ranges specified in the T2-dev review.

The [marked sources and attachment recipes](../data/val/t2-val/) use realistic
base IDs `t2val-0001` through `t2val-0080` and template base IDs
`t2val-0081` through `t2val-0120`. Planting appends `-s0-ch`, `-s1-ch` or
`-s2-ch` to the template ID. Each file row points to its PDF, DOCX or CSV
relative to `data/val/`. PDFs were built with Typst 0.15.1 and embedded
Libertinus Serif.

Fetch the compiled dataset and its sources and attachments from the repository
root.

```sh
uv run dvc pull data/val/t2-val.jsonl.dvc data/val/t2-val.dvc
```

With the project dependencies and Typst installed, rebuild and verify locally.

```sh
uv run python -m pii_anonymizer.t2_val
uv run python -m pii_anonymizer.t2_files verify data/val/t2-val.jsonl --include-csv
uv run python -m pii_anonymizer.t2_val_overlap
shasum -a 256 data/val/t2-val.jsonl
```

The builder checks each attachment against the text returned by the app's
extractor before publishing the JSONL. The SHA-256 of that JSONL is
`b670643cabc208a7d26634fbce15096c8c3daf43dfcfcfd5cb033937e769e8ca`.

The overlap check compares source IDs and exact UTF-8 text hashes. For T2-dev
it also compares normalized gold names, AVS numbers, IBANs, phones, emails,
usernames and other personal IDs. The T2-final manifest contains source IDs
and text hashes only. The checker prints counts and skips any absent
Teacher v1 training, T1, Swiss or Gretel-IBAN file with a message.

## Teacher v2 selection

For each candidate, report strict entity recall and character precision for
both model-only and combined `regex+model` predictions.

- Show realistic and planted results separately. Give each realistic row
  weight 1 and each planted variant weight 1/3. Apply the weights to the
  protected and gold entity counts and to the correct and predicted character
  counts before computing each metric. The three variants together count as
  one template.
- Show the same metrics for prompt, email, PDF, DOCX, CSV and plain text
  (including code and logs), using the same row weights.
- Show recall for the Swiss labels `AVS`, `IBAN` and `PHONE` and for the
  remaining labels.

Compare candidates using the mean of realistic recall and template-weighted
planted recall. Check the precision of each candidate and review CSV and plain
text results for regressions before making the selection.

Score the screen checkpoints with the published GLiNER2-PII and Teacher v1
references. Point `TEACHER_V1_DIR` to the unpacked Teacher v1 checkpoint and
make `data/test/teacher-public-val.jsonl` available locally.

```sh
HF_HUB_OFFLINE=1 TEACHER_V1_DIR=/path/to/teacher-v1 \
  uv run --offline python -m pii_anonymizer.candidate_report \
  --candidate v1-legacy=/path/to/legacy-epoch \
  --candidate v1-fixed=/path/to/fixed-epoch \
  --candidate screen=/path/to/screen-epoch \
  --report-only screen-10k=/path/to/screen-10k \
  --out-dir /tmp/teacher-screen
```

Repeat `--candidate` for each end-of-epoch checkpoint. A candidate source can
also be a detector name from `pii_anonymizer.evaluate`. GLiNER2 uses the
checkpoint's `labels.json` and threshold 0.50 by default. Append
`,card` or `,targets` to choose 42 or 35 labels, or append
`,default,0.45` to change only the starting threshold. Screen selection
considers candidates scored with the 35 target labels.

The JSON records exact fractions, and the Markdown shows percentages alongside
their counts. The model-only precision floor is published GLiNER2-PII's
weighted character precision with 42 labels. The public recall floor is 95%
of Teacher v1's recall. Public character precision is descriptive because
some Gretel types have no gold annotation. For the two-entity tie window,
multiply the gap in selection recall by the total weighted gold count. Break
ties by higher weighted character precision, then by fewer losses against
published GLiNER2-PII. If the starting thresholds miss the floors, compare 0.40 through
0.60 in steps of 0.05 using cached chunk predictions on both validation sets.
The report flags drops of more than three recall points on CSV or plain text
against `v1-fixed` at 0.50. Supply both control checkpoints to see the effect
of the supervision fix.
