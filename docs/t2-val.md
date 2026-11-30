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

Start with the four end-of-epoch screen checkpoints at threshold 0.50. Use
model-only predictions and the 35 training labels. Score the 10,000-row
checkpoints for comparison.

On T2-val, give each realistic row weight 1 and each planted variant weight
1/3. Add the weighted protected and gold entity counts before dividing to
get pooled strict recall. Add weighted correct and predicted character
counts the same way to get character precision. T2-val has 933 weighted
gold entities.

A screen qualifies when it meets all three requirements.

1. Its weighted T2-val character precision reaches the frozen floor of
   36,346 / 43,898 from Teacher v1 on the same set.
2. Its public validation recall reaches the frozen floor of
   0.95 × 6,564 / 6,870 from Teacher v1 on the same sample.
3. Its weighted strict recall on CSV and on plain text is at most three
   percentage points below the corresponding result for `v1-fixed` at 0.50.
   A drop of exactly three points qualifies.

Find the qualifying screen with the highest pooled weighted strict recall.
Treat candidates within 2 / 933 of that recall as tied. Prefer higher
weighted precision, then fewer weighted gold entities lost relative to
published GLiNER2-PII with 42 labels, then the threshold closest to 0.50,
then the order in which the screens were declared.

If no screen qualifies at 0.50, apply the same rule to thresholds 0.40, 0.45,
0.50, 0.55, 0.60 and 0.65. Use the same `v1-fixed` reference throughout the
sweep. If no operating point qualifies, stop before the full run. The
measured WiSE-FT settings also miss the precision floor. The next fallback
is the two-model union for distillation, followed by Teacher v1.

Run from the repository root with the published model cached and the unpacked
Teacher v1 directory in `TEACHER_V1_DIR`. The official run verifies the
default T2-val and public validation files against their frozen SHA-256
values. A Teacher v1 reference mismatch writes a partial report and exits
with an error.

For each screen, unpack its final `model.tar.gz` into a dedicated directory.
Keep the original archive beside that run's `training.json`. The scorer
checks the final training step and verifies the unpacked files against
the final archive recorded for the run.

```sh
HF_HUB_OFFLINE=1 TEACHER_V1_DIR=/path/to/teacher-v1 \
  uv run --offline python -m pii_anonymizer.candidate_report --official \
  --candidate v1-legacy=/path/to/v1-legacy/final,targets \
  --training-record v1-legacy=/path/to/v1-legacy/training.json \
  --candidate v1-fixed=/path/to/v1-fixed/final,targets \
  --training-record v1-fixed=/path/to/v1-fixed/training.json \
  --candidate lora=/path/to/lora/final,targets \
  --training-record lora=/path/to/lora/training.json \
  --candidate low-lr=/path/to/low-lr/final,targets \
  --training-record low-lr=/path/to/low-lr/training.json \
  --report-only lora-10k=/path/to/lora/rows-10000,targets \
  --out-dir /tmp/teacher-screen
```

List the four `--candidate` arguments in the declared screen order. Use
`--report-only` for 10,000-row checkpoints. Runs without `--official` and
incomplete official inputs produce descriptive reports. A partial run can
use detector names from `pii_anonymizer.evaluate` and custom validation
paths. Checkpoints supply their labels through `labels.json`. Append
`,card` or `,targets` to use the 42 published or 35 training labels.
An explicit threshold adds a descriptive score while selection starts at
0.50.

The Markdown shows percentages next to their counts. The JSON preserves
exact fractions. Reports include realistic and planted slices, the six
formats, Swiss labels (`AVS`, `IBAN`, `PHONE`) and the remaining labels.
They also show published-42 precision, the 50/50 mean of realistic and
planted recall, and public character precision. The fixed-minus-legacy
difference requires both verified final checkpoints. The selection rule
uses the pooled recall and Teacher v1 floors above. Combined `regex+model`
scores are listed alongside model-only scores.

False-positive character counts use the predicted label. Count each
non-whitespace character outside a gold span once per predicted label.
Overlaps across labels can contribute to each label. The same row weights
apply on T2-val.

Use the same selection rule for the full-run epochs and declare the
earlier epoch first to resolve an exact tie. Lock the epoch, labels and
threshold before the one T2-dev check. Promotion requires T2-dev strict
recall of at least 980 / 1,080 and character precision of at least 12,064 /
13,072, T1 OpenPII-1M recall of at least 95%, and Swiss-set recall of at
least 94%. If promotion fails, report separately whether the candidate
protects more than 959 T2-dev entities at precision of at least 12,064 /
13,072.
