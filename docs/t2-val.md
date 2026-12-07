# T2-val validation set

Use [T2-val](../data/val/t2-val.jsonl) to select Teacher v2. Reserve T2-dev
for the one-time check and T2-final for the final measurement. Keep T2-val
scores out of reported test results.

For the augmented runs, the [Amendments 6–8 workflow](#augmented-teacher-v2)
uses T2-dev, T1 and the Swiss set as development sets.

The [teacher search record](teacher-search.md) traces the amendments and links
to the archived reports for every round.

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
uv run python -m pii_pseudonymizer.t2_val
uv run python -m pii_pseudonymizer.t2_files verify data/val/t2-val.jsonl --include-csv
uv run python -m pii_pseudonymizer.t2_val_overlap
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
measured WiSE-FT settings also miss the precision floor. The fallback
under this earlier rule was the two-model union, followed by teacher v1.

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
  uv run --offline python -m pii_pseudonymizer.candidate_report --official \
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
use detector names from `pii_pseudonymizer.evaluate` and custom validation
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

Lock the checkpoint, labels and threshold before the one T2-dev check.
Promotion requires T2-dev strict
recall of at least 980 / 1,080 and character precision of at least 12,064 /
13,072, T1 OpenPII-1M recall of at least 95%, and Swiss-set recall of at
least 94%. If promotion fails, report separately whether the candidate
protects more than 959 T2-dev entities at precision of at least 12,064 /
13,072.

### Round 2 prompt comparison

Round 2 opened after inspecting false-positive characters by predicted
label in Round 1. The Round 1 verdict stands. Round 2 uses T2-val for
tuning and reserves T2-final for unbiased evaluation.

Use the same four final checkpoints and training records with
`--official-round2` in place of `--official`. Replace each `,targets`
suffix on a `--candidate` or `--report-only` entry with `,policy31`.
Round 2 refuses `targets`. Round 2 uses `policy31`
for the four screens. It keeps the 35 training prompts in order and
removes `company`, `time`, `coordinates` and `swift_bic_code`. This is
the prompt configuration under test. The published 42 prompts contain none
of these four, so the published model receives the same `policy31` list as
the screens and Teacher v1. All gold entities stay in the denominators.

```sh
HF_HUB_OFFLINE=1 TEACHER_V1_DIR=/path/to/teacher-v1 \
  uv run --offline python -m pii_pseudonymizer.candidate_report --official-round2 \
  --candidate v1-legacy=/path/to/v1-legacy/final,policy31 \
  --training-record v1-legacy=/path/to/v1-legacy/training.json \
  --candidate v1-fixed=/path/to/v1-fixed/final,policy31 \
  --training-record v1-fixed=/path/to/v1-fixed/training.json \
  --candidate lora=/path/to/lora/final,policy31 \
  --training-record lora=/path/to/lora/training.json \
  --candidate low-lr=/path/to/low-lr/final,policy31 \
  --training-record low-lr=/path/to/low-lr/training.json \
  --report-only lora-10k=/path/to/lora/rows-10000,policy31 \
  --out-dir /tmp/teacher-screen
```

The report includes each model's original prompt configuration and paired
changes at 0.50. It also includes the published model with 35 prompts for a
35-to-31 comparison. All evaluated operating points are included, even when
selection ends at 0.50.

The exact precision floor is the higher of published-42 precision
(37,862 / 42,200) and Teacher v1's weighted T2-val precision with 31 prompts.
The public recall floor is 95% of the higher of Teacher v1's frozen
35-prompt recall (6,564 / 6,870) and its measured recall with 31 prompts.
The scorer verifies the frozen Teacher v1 35-prompt measurements and
published-42 precision before issuing the official verdict.

The format check uses `v1-fixed` at 0.50 with the same 31 prompts. Ranking,
tie-breakers and the conditional sweep follow the rules above. The same
promotion checks apply, including the 94% Swiss recall requirement. The
Round 2 plan allowed one two-epoch run of a qualifying screen.

### Round 3 full-run selection

After Round 2, the plan extended the comparison to two epochs for
`v1-fixed`, `lora` and `low-lr`. A one-epoch screen can favor recipes
that learn faster. The expanded T2-val comparison measures tuning
performance, and T2-final is the unbiased evaluation.

Use `--official-round3` and declare both epochs of each recipe as
`--candidate` with names ending in `-e1` and `-e2`, such as
`v1-fixed-e1` and `v1-fixed-e2`. Both candidates must use `policy31`
and come from the same run. Supply a `--training-record` for each.
Keep the run's `training.json`, `epoch-1.tar.gz` and `model.tar.gz`
together. Unpack the two archives into separate directories. The scorer
verifies the archive and unpacked files for each declared epoch.
It checks the effective training settings against the frozen profile
resolved from `params.yaml`. This includes the base weights and revision,
batch size, gradient accumulation, training data digest and L4 machine.
The scorer accepts `STANDARD` and `FLEX_START` scheduling. Recorded
regions must be `europe-west4`, `us-central1` or `europe-west1`.
Queue waits are launch metadata.

The frozen floors are 18,931 / 21,100 for weighted T2-val character
precision and 10,393 / 11,450 for public recall. The scorer verifies
published-42 precision and Teacher v1's precision and recall with 35
and 31 prompts. The format check uses the Round 2 `v1-fixed` screen at
0.50 with 31 prompts. Its weighted recall was 314 / 459 on CSV and
89 / 102 on plain text.

The same recall, precision, loss and threshold tie-breaks apply. The final
tie-breaks prefer the earlier epoch, then recipe order `v1-fixed`,
`lora`, `low-lr`. Selection uses the 0.40–0.65 sweep when every
checkpoint misses at 0.50. All six thresholds appear in the report,
with paired epoch comparisons for each recipe.

Lock the selected checkpoint, 31 prompts and threshold before the single
T2-dev check. If no full-run checkpoint qualifies, send the Round 2
`v1-fixed` screen at 0.40 with 31 prompts to that check. Apply the same
promotion gates above. If the selected candidate misses a gate, the next
fallback under that round's rule was the union, followed by teacher v1. The
augmented selection below is the subsequent decision.

### Augmented teacher v2

Run these commands from the repository root after the `v2-aug` training
profile and its DVC pointer are available. Each run directory holds
`training.json`, `epoch-1.tar.gz`, `model.tar.gz` and their unpacked
checkpoints in `epoch-1/` and `final/`. Use the unaugmented Round 3
`v1-fixed` run for paired comparisons at the same epoch and threshold.
The scorer verifies its scores against the frozen `round3-report.json`.
The JSON contains aggregate counts, so counting paired gains and losses
also requires the original checkpoints.

```sh
HF_HUB_OFFLINE=1 TEACHER_V1_DIR=/path/to/teacher-v1 \
  uv run --offline python -m pii_pseudonymizer.candidate_report --augmented-v2 \
  --run-dir /path/to/v2-aug --data-md5 AUGMENTED_DVC_MD5 \
  --round3-report /path/to/round3-report.json --round3-run-dir /path/to/round3/v1-fixed \
  --out-dir /tmp/v2-aug-selection
```

Use a fresh selection output directory. The scorer reproduces the
Round 3 references, then checks both augmented epochs at 0.50 with
ordered `POLICY31`. The four floors are weighted T2-val precision
18,931 / 21,100, public recall 10,393 / 11,450, CSV recall
30,023 / 45,900 and plain-text recall 4,297 / 5,100. It sweeps
0.40–0.65 in 0.05 steps only if both epochs miss at 0.50. Within
2 / 933 of the best qualifying weighted recall, ties favor higher
precision, fewer weighted losses against published-42, proximity to 0.50,
earlier epoch and lower threshold, in that order.

Run promotion only if the JSON reports `locked`. Set `--checkpoint` to
the unpacked directory in the lock.

```sh
HF_HUB_OFFLINE=1 uv run --offline python -m pii_pseudonymizer.v2_promotion \
  --stage1 /tmp/v2-aug-selection/candidate-report.json \
  --checkpoint /path/to/v2-aug/epoch-1 --out-dir /tmp/v2-aug-promotion
```

Promotion verifies the selected checkpoint before reading development
data. All five model-only gates must pass. T2-dev requires recall of
959 / 1,080 and character precision of 12,064 / 13,072. T1 OpenPII-1M
requires 6,851 / 7,275. The Swiss set requires 4,625 / 5,614 overall
and 697 / 781 across AVS, IBAN and PHONE. The report includes the old
bar, `t1-open-pii-500k` and `regex+model` scores for comparison.
The promotion command can reopen an existing byte-identical report for
the same lock. T2-val
scores measure tuning performance. T2-dev, T1 and Swiss scores are
optimistic development results. T2-final is the only unbiased test.

Amendment 7 applies the same floors, sweep, ranking and promotion gates to
the final checkpoint of the one-epoch L4 screen. Stage 1 verifies
`training.json`, `model.tar.gz` and `final/` and scores a private copy of
`final/`. The `rows-10000` milestone is ineligible. The report includes
paired comparisons against the frozen Round 2 `v1-fixed` screen at each
examined threshold and the first augmented run's aggregate points. The
ordinary Amendment 7 promotion command requires a `locked` Stage 1
report. The frozen v2 run 2 report stopped, so its promotion used the
Amendment 8 exception below. Set `RUN_DIR` to the one-epoch run and
`ROUND2_RUN_DIR` to the frozen Round 2 `v1-fixed` screen directory.

```sh
HF_HUB_OFFLINE=1 TEACHER_V1_DIR=/path/to/teacher-v1 \
  uv run --offline python -m pii_pseudonymizer.candidate_report --augmented-v2-run2 \
  --run-dir "$RUN_DIR" --data-md5 4a131158bdd933649e08f663bb65650b \
  --round2-run-dir "$ROUND2_RUN_DIR" \
  --run1-report .review/v2-aug-selection/candidate-report.json \
  --out-dir .review/v2-aug-run2-selection
```

```sh
HF_HUB_OFFLINE=1 uv run --offline python -m pii_pseudonymizer.v2_promotion \
  --stage1 .review/v2-aug-run2-selection/candidate-report.json \
  --checkpoint "$RUN_DIR/final" --out-dir .review/v2-aug-run2-promotion
```

### Amendment 8

Set `V3_DATA_MD5` to the frozen value
`ad1a604ce1e6f36b53419c5182f6f4e4` in `augmented_v2.py`. Set
`V3_RUN_DIR` and `RUN2_DIR` to the v3 and v2 run 2 training directories.
The four validation floors and selection rules are the same as in
Amendment 7. The selected v3 point must also reach weighted recalls of
2,560 / 2,799 overall and 390 / 459 on CSV. The paired comparison uses
v2 run 2 at 0.40.

```sh
HF_HUB_OFFLINE=1 TEACHER_V1_DIR=/path/to/teacher-v1 \
  uv run --offline python -m pii_pseudonymizer.candidate_report --augmented-v3 \
  --run-dir "$V3_RUN_DIR" --data-md5 "$V3_DATA_MD5" \
  --v2-run2-checkpoint "$RUN2_DIR/final" --out-dir .review/v3-aug-selection
```

Use the v3 lock if it exists. After a v3 stop or the deadline, use the
disclosed v2 run 2 exception. Set `RUN2_STAGE1` to the frozen Amendment 7
report. Pass `--v3-stage1` whenever the v3 report exists. Omit the option
and its value only if no v3 report exists at the deadline.

```sh
uv run --offline python -m pii_pseudonymizer.v2_promotion \
  --create-exception-lock "$RUN2_STAGE1" --checkpoint "$RUN2_DIR/final" \
  --v3-stage1 .review/v3-aug-selection/candidate-report.json \
  --out-dir .review/amendment-8-exception
```

For v3, set `STAGE2_LOCK` to `.review/v3-aug-selection/candidate-report.json`
and `STAGE2_CHECKPOINT` to `$V3_RUN_DIR/final`. For the exception, set them
to `.review/amendment-8-exception/amendment-8-exception.json` and
`$RUN2_DIR/final`. Stage 2 uses the same five gates and old-bar comparison.
Both choices share a permanent claim under
`~/.cache/pii-anonymizer/augmented-promotion/`. Use the same machine and
user account for either choice. An interrupted scoring attempt consumes
the claim. A completed attempt can be reopened from byte-identical reports.

```sh
HF_HUB_OFFLINE=1 uv run --offline python -m pii_pseudonymizer.v2_promotion \
  --stage1 "$STAGE2_LOCK" --checkpoint "$STAGE2_CHECKPOINT" \
  --out-dir .review/amendment-8-promotion
```
