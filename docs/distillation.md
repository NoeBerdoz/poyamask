# Distillation: the student

The student starts from v2 run 2 and learns from its targets at the promoted operating point, ordered `POLICY31` at 0.40. The architecture and candidate settings of NoeBerdoz/poyamask#69 are in `distillation` in `params.yaml`. NoeBerdoz/poyamask#70 trains the candidates and keeps one. [Teacher selection](teacher.md)

[Student phase results](#results-23-december-2026)

## Layers

The student keeps **6** of the teacher's 12 encoder layers. With half the layers, DistilBERT kept 97 % of BERT's score and ran 1.63 times as fast on CPU (Sanh et al., 2019). O3 needs the student to be at least 1.5 times faster than the teacher, and int8 alone gave 1.38 times on the published model ([smart-goals.md](smart-goals.md#o3-compression)), so fewer layers are what we count on for the speed-up. Everything else stays as in the teacher: the word and relative-position embeddings, the tokenizer and the task heads. So the untrained student already loads and runs, and it learns from the same span scores as the teacher.

## Candidates

We do not know in advance which starting weights and which vocabulary work best, so we build each combination and let NoeBerdoz/poyamask#70 compare them after training.

**Starting weights.** Both copy layers of v2 run 2.

- `every-other` keeps layers 0, 2, 4, 6, 8 and 10, as DistilBERT did. The student sees features from the bottom to the top of the teacher.
- `first` keeps layers 0 to 5. The layers stay in their original order, but the student starts without the teacher's top layers.

**Vocabulary.** The two original candidates pruned the 250,112-token vocabulary with lists built on the v1 subset, as in NoeBerdoz/poyamask#71.

- `data/train/teacher-v1-kept-tokens.json` holds the 82,857 tokens of the v1 training subset.
- `data/train/teacher-v1-kept-tokens-min10.json`: the 43,382 of them counted at least 10 times, plus the special and prompt tokens. A token counts once per occurrence in the training texts and once per distinct word that uses it. A word that loses its token is cut into smaller tokens that remain, so the two lists must be compared on recall, not only on size.

**Sizes.** Measured on the v1 student builds with `o3_curve build`, which prunes the vocabulary and converts to int8 as the teacher's O3 points do. Both starting weights give the same sizes, since only the values differ. O3 allows at most 155,555,553 bytes, one eighth of the teacher.

| Vocabulary | Parameters | Pruned fp32 | int8 | Under the O3 limit | Smaller than the teacher |
|---|---|---|---|---|---|
| Original list, 82,857 tokens | 136,119,573 | 549,692,586 B | 154,173,836 B | 1,381,717 B | 8.07 times |
| min10, 43,382 tokens | 105,802,773 | 425,963,850 B | 121,079,724 B | 34,475,829 B | 10.28 times |

With the full kept-token list, the int8 student is only 1.4 MB under the limit, so growth of more than 1.4 MB in its files, such as new quantization metadata, would break O3. The min10 vocabulary leaves 34 MB.

## Promoted teacher targets

The distilled student and its control train on the same 50,000 examples in
`data/train/teacher-v2-aug.jsonl` (MD5 `4a131158bdd933649e08f663bb65650b`).
The cache at `data/train/teacher-v2-targets.sqlite` uses the promoted v2 run 2
archive, verified against the extracted model files and the versioned operating
point mapping. The cache records the archive and file SHA-256 digests, mapping
version and digest, ordered prompts, cutoff, training file and MD5, row counts,
code revision, runtime versions and device, and start and end times.

Each training ID and text SHA-256 has two targets from one teacher inference pass.

- A float32 probability per Python character offset and per ordered `POLICY31`
  label. It is the maximum sigmoid score over valid spans of that label covering
  the character, across all inference windows, with zero where no span covers it.
  Interior whitespace takes the probability of spans covering it. The cache
  stores these values losslessly as compressed SQLite blobs.
- The teacher's decoded `(start, end, label)` spans at 0.40, with exclusive ends.
  These are the fallback targets. Rows without decoded spans also have entries.

Open the cache with `open_training_cache()` from `pii_pseudonymizer.teacher_targets`
to validate the complete row set and text hashes against the frozen JSONL. The
loader also validates every row's SHA-256 binding its key, spans and probability
payload before opening the cache for training. Use
`load_character_targets(cache, row_id, text)` for the character-by-label array
and `load_spans(cache, row_id, text)` for the decoded fallback.

On spaced sample rows, the builder checks the stored spans against a fresh
`detect()` and replays decoding at 0.40 from the captured span scores. It checks
the loaded probabilities against the fresh projection and compares their
thresholded coverage with the pre-decoding candidates. The maximum over spans
discards their boundaries and overlaps. Thresholded character coverage can
therefore differ from the coverage of the final spans after suppression.

See [the cache build instructions](cloud-training.md#build-the-promoted-teacher-target-cache).

## Union targets

The union M cache remains a historical comparison. A rule fixed before scoring selected M as the fallback on T2-val and public validation. Published GLiNER2-PII uses its 42 card prompts and teacher v1 uses the 35 ordered `TARGETS`. Each runs its own `detect()` at 0.50. Each non-whitespace character gets 0 if neither member covers it, 0.75 if one covers it, and 1 if both cover it.

`python -m pii_pseudonymizer.union_targets --teacher-dir teacher-v1 --teacher-archive models/teacher-v1/model.tar.gz` builds `data/train/teacher-v1-union-targets.sqlite` from the frozen 50,000 training rows. Set `HF_HUB_OFFLINE=1` to use a local copy of the pinned published snapshot. The cache stores each member's decoded `(start, end, label)` triples, including empty results, by row ID and text SHA-256. Offsets index the original Python string and ends are exclusive. Metadata records the subset MD5, checkpoint identities, prompt order, cutoff and GLiNER2 runtime version. Run the same command to resume, or add `--verify N` to recheck N evenly spaced cached rows. After the full build and verification, use `dvc add data/train/teacher-v1-union-targets.sqlite` and `dvc push data/train/teacher-v1-union-targets.sqlite.dvc` to version and publish the cache to the project's DVC remote.

### Target selection

The pre-scoring rule required floors for weighted T2-val strict recall and character precision, public strict recall, and weighted T2-val strict recall on CSV and plain text. It tested the decoded union (M) and a per-label probability blend (P), first at 0.50 and then over 0.40–0.65. Neither form met every floor, so the rule selected its fallback, M at 0.50. M reached weighted T2-val recall of 2,713/2,799 and public recall of 6,601/6,870. Its weighted T2-val character precision of 40,285/49,274 fell below the 18,173/21,949 floor.

## Loss

NoeBerdoz/poyamask#70 mixes a character BCE against the v2
teacher probabilities with a typed gold span BCE.

```text
L = alpha * BCE(student character probabilities, teacher character probabilities)
  + (1 - alpha) * BCE(student span probabilities, gold span labels)
```

- Project each student's valid span scores to character probabilities using the
  same per-label maximum over ordered `POLICY31`. The decoded spans are available
  as fallback targets and can be projected to binary coverage by label.
- Compute typed gold span BCE over the retained prompts using gold targets of
  zero or one. Supervise each row's source-annotated types plus injected positives.
  Keep every gold entity in evaluation denominators. [Schema-scoped labels](teacher.md#schema-scoped-labels)
- Train the candidates at **alpha = 0.5** and **alpha = 0.7**. Use **alpha = 0**
  for the gold-only control, with the same starting weights, prompts, training
  rows and budget as the selected distilled run.

## Reproduce the historical v1 build

With the teacher v1 unpacked in `teacher-v1/`, reproduce the earlier untrained student build and print its parameter count. [Teacher v1 archive](teacher.md#the-run)

```sh
HF_HUB_OFFLINE=1 uv run python -m pii_pseudonymizer.student teacher-v1 student-every-other --init every-other
```

The count includes the teacher's full vocabulary: 264,571,413 parameters. Then measure its pruned and int8 points with each vocabulary:

```sh
HF_HUB_OFFLINE=1 uv run python -m pii_pseudonymizer.o3_curve build student-every-other points/student-every-other-min10 \
  --tokens data/train/teacher-v1-kept-tokens-min10.json
```

Freeze a vocabulary with a minimum count with `prune_gliner2 freeze --min-count 10`. With the default of 1, the command rebuilds the original list byte for byte.

## Student selection

**Frozen on the night of 2–3 December 2026, revision 2, before any student was trained or scored.**
This rule covers NoeBerdoz/poyamask#70.
[Student phase results](#results-23-december-2026)

### Inputs and failures

- The teacher is the verified v2 run 2 checkpoint with ordered `POLICY31` at 0.40.
  Use the v2 target cache over `teacher-v2-aug.jsonl` with float32 probabilities indexed
  by character and label. Retain the decoded spans as fallback targets.
- Each student starts from v2 run 2 with six layers from `every-other` or `first` and
  the frozen full (82,857 tokens) or min10 (43,382 tokens) vocabulary. Write each pruned
  checkpoint with ordered `POLICY31` before training. The measured int8 sizes are
  154,172,527 B and 121,078,415 B respectively. Both fit the 155,555,553 B O3 limit.
  Token coverage is reported independently of selection.
- Use seed 1, the same row order, optimizer, learning rates, batch of 4, accumulation
  of 2, five-hour cap and L4 machine as v2 run 2. Record the target cache digest and
  code and configuration revisions. Report missing grid cells. A shared defect
  invalidates all affected comparisons and requires a common fix and rerun.
- **Amendment 1, adopted 3 December 2026 at 11:35 UTC.** An infrastructure
  failure before a worker starts is a placement failure. Verify the refusal or
  provisioning-only logs and absence of training outputs. Record the failure
  and rerun with identical inputs. Every submission counts toward the cap of
  12 per run, including earlier submissions. Up to three attempts may start a
  worker. After a worker starts, only confirmed infrastructure failures, such
  as preemption or host loss, are retryable. Non-finite loss or weights, more
  than 1% skipped batches, reaching the training cap, or a worker error stops
  the run as `training_failed`. Keep pending and ambiguous submissions attached
  to their recorded attempt. Only one submission can be live for a run.
- **4 December 2026. App release decision.** After development scoring and
  before T2-final, the project owner decided to amend app release eligibility
  for the locked distilled PTQ int8 student. In W5 it protected 954/1,080
  entities on T2-dev, five fewer than the published GLiNER2-PII floor of
  959/1,080 (0.463 percentage points). Those counts would fail the original
  release gate used by NoeBerdoz/poyamask#149. The W5
  shortfall was a SMART O1 development miss and triggered QAT, which scored
  936/1,080.
- **5 December 2026. Champion rule.** The project owner designated the
  locked distilled PTQ int8 student with ordered `POLICY31` at 0.40 as the
  founding release champion. Its W5 model-only T2-dev scores of 954/1,080
  for strict recall and 12,052/12,724 for character precision first set the
  release floors. The release measurement platform entry below replaces them
  with the champion's CI counts. The previous character-precision floor was
  12,064/13,072.
  Every release candidate, teacher or student, must match or exceed both
  exact ratios on the same frozen T2-dev set and clear the teacher retention,
  Swiss recall, size and paired p95 checks. Release requires a fresh passing
  gate for the approved artifact and configuration. At promotion, record
  the new champion's artifact digest, operating point, dataset hash, exact
  counts, gate run and policy revision. Its scores become the next floors.
  The final SMART evaluation applies the frozen seminar rules. The release
  policy was implemented in commit `8c58fb7f870f5ff5577906103c6ddc461a3291bf`.
- **5 December 2026. Release measurement platform.** The app release gate
  compares every candidate with the current champion on frozen T2-dev in the
  CI job that applies the gate. We adopted this clarification after the
  old-policy evidence run. The locked founding champion protected 954/1,080
  entities with character precision 12,052/12,724 on an Apple silicon laptop with
  QNNPACK in W5. On hosted x86_64 CI it protected 951/1,080 with precision
  12,032/12,683. Against the published recall floor of 959/1,080, the
  shortfalls were five and eight entities respectively. The CI gate recorded
  FAIL. Both measurements and the original verdict stand.
  [Actions run 47450043902, MLflow run `8aee0a76d980459f84ec246e0f0f0986`](https://github.com/NoeBerdoz/poyamask/actions/runs/47450043902)

  The two CI fractions set the founding release floors. Compare exact
  fractions for model-only strict recall and character precision
  independently. Equality passes each check. Every candidate must also meet
  teacher retention of 95/100, pooled Swiss recall of 99/100, size ratio at
  most 1/8 and paired p95 ratio at most 2/3. The demonstration recall floor
  stays at 837/1,080. Only a fresh passing gate on the approved artifact and
  amended configuration qualifies it for release. A promoted challenger sets
  both floors for its successor from its passing CI record. W5 and the final
  SMART O1/O2 evaluation retain their original comparators. Official O3
  timing uses the reference laptop.

  Record the runner image, architecture, PyTorch version and engine actually
  selected by the loader alongside the artifact digest, operating point,
  dataset hash and gate run. For the founding run, the Actions log
  establishes x86_64, Ubuntu image 20261129.15.1 and PyTorch 2.15.0+cpu. Its
  evaluation record does not supply the engine, so the historical engine is
  unknown. The delivered-student release job now logs the selected engine and
  records it in MLflow. Confirm both founding fractions in the fresh champion
  run. If either differs, resolve the discrepancy before promotion. For a
  future change of engine or scoring runtime, measure the locked incumbent on
  the replacement platform and version both reference fractions before
  scoring challengers there.
- **6 December 2026. Paired champion scoring.** With oneDNN forced to reduced
  range (NoeBerdoz/poyamask#153), the locked founding
  champion gave identical counts twice on the same CPU model and different
  counts on another one. On the Xeon 6975P-C it protected 958/1,080 entities
  with character precision 12,083/12,735 in both runs. On the Xeon Platinum
  8573C it protected 957/1,080 with precision 12,082/12,818, which fails the
  static precision floor of 12,032/12,683. Earlier reduced-range runs on
  unlogged CPUs gave 956/1,080 and 12,063/12,754. The planned re-base of the
  floors on those counts required exact reproduction across runners. That
  condition failed, so we dropped the re-base and the floors were never
  changed.
  [Actions run 47679087504](https://github.com/NoeBerdoz/poyamask/actions/runs/47679087504),
  [run 47680488755](https://github.com/NoeBerdoz/poyamask/actions/runs/47680488755),
  [run 47682085708](https://github.com/NoeBerdoz/poyamask/actions/runs/47682085708)

  The release job now scores the locked champion and the candidate in the
  same job, on the same runner, with the same frozen T2-dev, ordered
  `POLICY31` prompts, locked cutoff and forced oneDNN reduced runtime. The
  candidate passes each champion check if its exact model-only strict recall,
  and separately its exact character precision, is at least the champion's
  fraction from that job. Equality passes. The champion is always scored as
  its own row, even when its digest equals the candidate's, so the champion
  ties itself and passes. Its timing is not measured. The job fetches the
  champion through its own DVC pointer, pinned apart from the delivery lock.
  Before loading it, the job verifies the archive SHA-256, the archive's file
  inventory, the export digest and size, the selection report digest, ordered
  `POLICY31` and the 0.40 cutoff. All of these are locked in
  `quality_gate.release`. The gate reads only the dedicated model-only row
  named `champion`. No option can point it at another row, such as the
  candidate's regex union. It fails closed as missing evidence when that row
  is missing, duplicated, from another job, or disagrees with the lock on
  digest, size, dataset, operating point or gold entity count.

  After both verified loads, the release evaluation writes
  `release-runtime.json` next to the results. It holds the evaluation run ID,
  the CPU name, the platform (CPU model, VNNI flags, architecture, PyTorch
  version, runner image) and, for each of the two models, the int8 engine,
  activation range, number of float activation layers and PyTorch version.
  The gate requires the same settings for both models, oneDNN reduced range on
  x86_64, and both result rows to match that record in runtime and CPU. The
  settings carry no digest, so a different export can compete. The evaluation
  run in MLflow records both digests, the champion's counts, the runtime and
  the CPU. The gate report `gate.json` copies the runtime record, the
  evaluation run ID as `benchmark_job`, and the champion's digests, raw counts
  and operating point. Counts that are not numbers keep the FAIL and stay in
  the report as written; only valid numbers go to MLflow. The Actions step
  summary shows both rows' counts, the runtime, the CPU and the evaluation run.
  The static floors `min_champion_recall` (951/1,080) and
  `min_char_precision` (12,032/12,683) are removed and kept here as history.
  Teacher retention of 95/100, pooled Swiss recall of 99/100, size ratio of
  1/8 and paired p95 ratio of 2/3 are unchanged. A promoted challenger
  replaces every champion pin together, after it passes every check against
  the previous champion.

  We keep every verdict. After a valid failure, a passing rerun is never
  selected. The rule's reason does not depend on which model wins. Each
  candidate must match the incumbent under the conditions of its own release
  measurement.

  Paired scoring does not cover everything. A challenger within one or two
  entities or characters of the champion can still change rank on another CPU
  model, and absolute counts still vary between runners. A claim about
  several CPU models needs a passing gate on each of them. SMART O1 and O2 on
  T2-final and the official O3 laptop timing keep their frozen rules. O1's
  development misses stay recorded.
- **7 December 2026. Browser-port amendment.** A browser ONNX file is the
  same delivered student in another runtime, so it needs an equivalence test,
  not the release test "at least as good as the champion". Two browser
  candidates failed that test with 952/1,080 against 954/1,080, and both FAIL
  verdicts stay on record
  ([record 1](../results/browser/onnx-gate-t2dev.json),
  [record 2](../results/browser/onnx-gate-t2dev-2.json)). The browser worker
  runs ORT Web 1.31.1 with WASM at `all` and does not fuse the graph into
  `MatMulNBits`. Native ONNX Runtime 1.32.0 at `basic` is the verified
  proxy for this archive and scores it in the same run as the champion.
  [Runtime parity record](../results/browser/onnx-runtime-parity-2.json)
  It passes if its recall and, separately, its character precision are within
  the champion's own spread across CPUs, measured from an Apple silicon laptop:
  −3/1,080 to +4/1,080 for recall, and about −0.461 to +0.162 points for
  character precision. The band comes only from the champion counts above
  (951 to 958 entities, character precision 12,082/12,818 to 12,083/12,735).
  The size, archive, champion and dataset checks stay, and the rule is
  applied once per archive. The release gate for new app models does not change.
  [The amendment](browser-detection.md#the-browser-port-amendment-7-december-2026)
- T2-val and public validation tune the model. T1, Swiss and T2-dev are development
  sets and never select. T2-final is read once at the end. Exact fractions decide.

On x86_64 the delivered-student release evaluation loads the int8 student with
oneDNN and reduced activation range, and it skips the full-range activation
probe. Without this, the probe result depends on the CPU generation of the
hosted runner, so the same artifact could switch between full and reduced range
and give different counts from one run to the next. The job fails if oneDNN is
unavailable or the resolved runtime differs. It also logs the CPU model and its
VNNI flags. The app, the demonstration gate, the final evaluation and Apple
silicon runs keep the automatic engine and range selection.

### Model-only operating point

Before any verdict, reproduce the published GLiNER2 reference at 0.50 on T2-val
(weighted recall 2,441/2,799 and character precision 18,931/21,100) and v2 run 2
at 0.40 (weighted recall 2,566/2,799, character precision 38,527/42,465 and
public recall 6,214/6,870).

Use the same decoder and ordered `POLICY31` to sweep every student checkpoint
from 0.30 through 0.65 by 0.05. Pool character counts and entity counts, weighting
realistic T2-val rows by 1 and planted rows by 1/3. Recall uses every gold entity
in the denominator. Character precision uses predicted non-whitespace characters
in the denominator and an undefined precision is ineligible.

An eligible point has weighted T2-val character precision of at least 18,931/21,100
and public validation recall of at least 5,904/6,870. This implements the rule's
frozen integer public floor tied to 95% of v2 run 2's public recall. For one
checkpoint choose the eligible point with the highest weighted T2-val recall, then
highest precision, then higher threshold.

### Screens

Train all eight combinations of initialization, vocabulary, and alpha 0.5 or 0.7
for one epoch each. Rank eligible checkpoints by weighted T2-val recall at their
point. Include every eligible checkpoint within 2/933 (6/2,799 weighted thirds)
of the best, inclusive. Within that band choose smaller measured int8 bytes, then
higher weighted precision, higher public recall, `every-other`, alpha 0.7, and a
higher threshold, in that order.

When there is no eligible screen, apply these fallbacks in order and report the
guard shortfall as an exact fraction.

1. Among points that pass the precision guard choose the highest weighted recall,
   then precision, then public recall. Label the public recall guard miss.
2. If no point passes precision, choose the highest exact F1 of weighted recall
   and weighted character precision among valid points. Break ties by recall, then
   precision, then smaller int8 bytes. Label the precision guard miss.
3. If there is no valid point, stop and report selection failure.

Any remaining fallback tie uses the screen order above.

### Fresh full runs and int8

Train the chosen configuration and its alpha = 0 control afresh for two epochs
from the same selected initial weights, vocabulary and seed, with the same budget
and cap. Each run picks its epoch independently. Find the best eligible point for
each epoch. Across epochs choose highest weighted recall, then precision, then
epoch 1. If neither epoch is eligible, apply the same fallback order within that
run. A tie left at the end goes to epoch 1, then the higher threshold. Lock both
choices before reading either run's development scores. Report a control that
beats the distilled student as a distillation result.

Convert the locked distilled student and control to int8 (PTQ) and check each
export's deployable bytes against 155,555,553 B. An oversize export fails O3.
Choose each int8 threshold by the same validation procedure and fallbacks before
reading any development set.

Then score fp32 and int8 on T1, Swiss and T2-dev model-only, and use regex plus
model for Swiss identifiers on both T1-Swiss and T2-dev. Report exact counts
beside teacher v1 and v2 run 2. Run QAT only if the
size-eligible int8 student on T1 or T2-dev falls below 95% of the fine-tuned
teacher v1's recall or below published GLiNER2's recall. Report retention against
v2 run 2 beside it. An fp32 miss alone does not trigger QAT. Select any QAT threshold
on T2-val and public validation before scoring development sets. If QAT still
misses, report the miss. Development results never choose another screen, epoch
or threshold. Lock the delivered artifact, threshold and release floors in
`params.yaml` before T2-final.

The frozen budget estimate is USD 7–12 on L4 on demand across 12 student epochs.
Record training, evaluation and retry costs separately and publish each screen
with its status.

## Results, 2–3 December 2026

### Screens using teacher v1

Each screen trained on the same 50,000 rows for 1 epoch on a T4, in 48 to 52 minutes. It skipped 15 or 16 of about 12,500 batches that did not fit in the T4's memory. `student-first-min10-a07` did not run: `europe-west4` had no T4 on 2 and 3 December, and its job waited 30 minutes each time without starting. We skipped it. It combines the two weaker choices of the other screens, and its alpha 0.5 sibling scored last.

Model only, 35 labels, threshold 0.50, scored with `candidate_report --report-only`:

| Screen | Weighted T2-val recall | Weighted character precision | Public recall |
|---|---|---|---|
| every-other-a07 | 93.60 % [(2620/3) / 933] | 82.91 % [13412 / 16177] | 92.17 % [6332 / 6870] |
| every-other-a05 | 93.07 % [(2605/3) / 933] | 83.11 % [(40118/3) / 16091] | 91.83 % [6309 / 6870] |
| every-other-min10-a07 | 92.85 % [(2599/3) / 933] | 82.67 % [13362 / (48490/3)] | 91.19 % [6265 / 6870] |
| every-other-min10-a05 | 92.57 % [(2591/3) / 933] | 82.30 % [13371 / (48739/3)] | 91.59 % [6292 / 6870] |
| first-a05 | 91.39 % [(2558/3) / 933] | 83.75 % [(39676/3) / (47375/3)] | 92.10 % [6327 / 6870] |
| first-a07 | 89.46 % [(2504/3) / 933] | 83.56 % [(39668/3) / (47470/3)] | 91.97 % [6318 / 6870] |
| first-min10-a05 | 88.92 % [(2489/3) / 933] | 83.59 % [13143 / (47170/3)] | 90.06 % [6187 / 6870] |
| Teacher v1 | 84.89 % [792 / 933] | 82.80 % [(36346/3) / (43898/3)] | 95.55 % [6564 / 6870] |

`every-other-a07` leads by 5 weighted entities, more than the 2-entity tie margin, so it is chosen: every-other layers, the #71 vocabulary and alpha 0.7.

### Screens using teacher v2

All eight cells completed. The table lists their numbered placement records in
order. × marks a failed placement and ✓ marks the completed training run.
The metrics show each cell's best eligible point under revision 2.
Cells that missed a guard show their fallback point.

| Cell | Placements in order | Cutoff | Weighted T2-val recall | Weighted T2-val character precision | Public validation recall | Decision |
| --- | --- | --- | --- | --- | --- | --- |
| `student-first-full-a5` | 1. europe-west3 (Flex) ×<br>2. europe-west4 (Flex) ✓ | 0.45 | 2464/2799 (88.0%) | 1430/1591 (89.9%) | 6,127/6,870 (89.2%) | Locked |
| `student-first-full-a7` | 1. us-central1 (Flex) ×<br>2. europe-west4 (Flex) ✓ | 0.55 | 2330/2799 (83.2%) | 35859/39944 (89.8%) | 6,009/6,870 (87.5%) | Eligible |
| `student-first-min10-a5` | 1. europe-west1 (Flex) ×<br>2. europe-west4 (Flex) ✓ | 0.60 | 2285/2799 (81.6%) | 11792/13141 (89.7%) | 5,973/6,870 (86.9%) | Eligible |
| `student-first-min10-a7` | 1. europe-west3 (Flex) ×<br>2. us-central1 (Flex) ×<br>3. europe-west4 (Flex) ✓ | 0.65 | 2213/2799 (79.1%) | 4941/5495 (89.9%) | 5,854/6,870 (85.2%) | public recall guard missed |
| `student-every-other-full-a5` | 1. us-east4 (Flex) ×<br>2. europe-west4 (Flex) ✓ | 0.30 | 2584/2799 (92.3%) | 38398/45239 (84.9%) | 6,174/6,870 (89.9%) | precision guard missed |
| `student-every-other-full-a7` | 1. europe-west4 (Flex) ×<br>2. us-central1 (Flex) ×<br>3. europe-west4 (Flex) ✓ | 0.35 | 856/933 (91.7%) | 37/43 (86.0%) | 6,158/6,870 (89.6%) | precision guard missed |
| `student-every-other-min10-a5` | 1. us-west1 (Flex) ×<br>2. europe-west4 (Flex) ✓ | 0.40 | 2539/2799 (90.7%) | 38017/44668 (85.1%) | 6,119/6,870 (89.1%) | precision guard missed |
| `student-every-other-min10-a7` | 1. europe-west3 (Flex) ×<br>2. us-central1 (Flex) ×<br>3. europe-west4 (Flex) ×<br>4. us-central1 (on demand) ×<br>5. europe-west4 (on demand) ×<br>6. us-central1 (Spot) ✓ | 0.30 | 856/933 (91.7%) | 38373/45761 (83.9%) | 6,164/6,870 (89.7%) | precision guard missed |

The precision guard was 18931/21100 (89.7%) and the public recall
guard was 5,904/6,870 (85.9%). Every `every-other` cell missed the
precision guard. `student-first-min10-a7` missed the public recall guard.
The best eligible recall was 2464/2799 (88.0%) at 0.45, so
`student-first-full-a5` was locked. Both other eligible cells were
outside the 6/2,799 (0.2%) tie band used for the size comparison.

### Full runs and PTQ

The distilled run and the control each completed on their first placement,
an L4 Spot worker in `us-central1`. The independent recomputation specified
in the adopted W5 plan checked both epochs at every cutoff from the exact
T2-val and public validation counts. It confirmed the distilled eligible
choice and the control's exact-F1 fallback. Both choices were bound to
their checkpoint digests before development scoring.

| Full run | Epoch | Cutoff | Skipped batches | Training time (s) | Selection |
| --- | --- | --- | --- | --- | --- |
| Distilled | 2 | 0.40 | 36/25,000 (0.1%) | 3,694.1 | eligible |
| Control | 2 | 0.30 | 34/25,000 (0.1%) | 3,540.9 | fallback, precision guard missed |

The PTQ exports were calibrated separately on validation data. Both selected
eligible cutoffs and fit the 155,555,553 B size limit.

| PTQ export | Cutoff | Deployable bytes (B) | Below limit (B) |
| --- | --- | --- | --- |
| Distilled | 0.40 | 154,172,538 | 1,383,015 |
| Control | 0.65 | 154,172,536 | 1,383,017 |

### Development recall and precision

T1 refers to OpenPII-1M. Recall counts strictly protected entities. The
T1-Swiss columns here count all entity types. The next table pools only AVS,
IBAN and PHONE. Both T2-dev columns below use the model alone.

| Model | Cutoff | T1 recall | T1-Swiss model recall | T1-Swiss regex + model recall | T2-dev recall | T2-dev character precision |
| --- | --- | --- | --- | --- | --- | --- |
| Published GLiNER2-PII | 0.50 | 5,867/7,275 (80.6%) | 4,393/5,614 (78.3%) | 4,511/5,614 (80.4%) | 959/1,080 (88.8%) | 12,064/13,072 (92.3%) |
| Teacher v1 | 0.50 | 7,211/7,275 (99.1%) | 5,403/5,614 (96.2%) | 5,481/5,614 (97.6%) | 865/1,080 (80.1%) | 11,304/11,964 (94.5%) |
| Teacher v2 run 2 | 0.40 | 7,172/7,275 (98.6%) | 5,122/5,614 (91.2%) | 5,187/5,614 (92.4%) | 991/1,080 (91.8%) | 12,417/12,990 (95.6%) |
| Distilled fp32 | 0.40 | 7,167/7,275 (98.5%) | 5,083/5,614 (90.5%) | 5,143/5,614 (91.6%) | 954/1,080 (88.3%) | 12,040/12,719 (94.7%) |
| Distilled PTQ int8 | 0.40 | 7,158/7,275 (98.4%) | 5,075/5,614 (90.4%) | 5,134/5,614 (91.4%) | 954/1,080 (88.3%) | 12,052/12,724 (94.7%) |
| Control fp32 | 0.30 | 7,190/7,275 (98.8%) | 5,226/5,614 (93.1%) | 5,280/5,614 (94.1%) | 992/1,080 (91.9%) | 12,355/13,438 (91.9%) |
| Control PTQ int8 | 0.65 | 7,069/7,275 (97.2%) | 5,057/5,614 (90.1%) | 5,113/5,614 (91.1%) | 895/1,080 (82.9%) | 11,518/11,990 (96.1%) |
| Distilled QAT int8 | 0.50 | 7,108/7,275 (97.7%) | 5,047/5,614 (89.9%) | 5,107/5,614 (91.0%) | 936/1,080 (86.7%) | 11,923/12,522 (95.2%) |

For the O1 development check, distilled PTQ int8 passed both T1 recall floors.
It retained 7,158/7,211 (99.3%) of teacher v1 recall on T1
and 954/865 (110.3%) on T2-dev, clearing the 95.0% floor on each.
Retention against teacher v2 run 2 was 7,158/7,172 (99.8%)
on T1 and 954/991 (96.3%) on T2-dev. The published GLiNER2-PII
floor on T2-dev was 959/1,080 (88.8%). Distilled PTQ int8 protected
954/1,080 (88.3%), five entities short, which triggered QAT.
The fp32 control recalled more entities than the fp32 distilled student
on both T1 and T2-dev. After PTQ, the distilled student recalled more
than the control on both sets.

For O2, the frozen T2-dev character-precision floor was
12,064/13,072 (92.3%). Both distilled points and the int8 control
passed. The fp32 control missed the floor on the exact counts.

| Model | T1-Swiss model only | T1-Swiss regex + model | T2-dev model only | T2-dev regex + model |
| --- | --- | --- | --- | --- |
| Published GLiNER2-PII | 662/781 (84.8%) | 780/781 (99.9%) | 213/260 (81.9%) | 260/260 (100.0%) |
| Teacher v1 | 704/781 (90.1%) | 780/781 (99.9%) | 229/260 (88.1%) | 260/260 (100.0%) |
| Teacher v2 run 2 | 715/781 (91.5%) | 780/781 (99.9%) | 248/260 (95.4%) | 260/260 (100.0%) |
| Distilled fp32 | 721/781 (92.3%) | 780/781 (99.9%) | 242/260 (93.1%) | 260/260 (100.0%) |
| Distilled PTQ int8 | 722/781 (92.4%) | 780/781 (99.9%) | 242/260 (93.1%) | 260/260 (100.0%) |
| Control fp32 | 726/781 (93.0%) | 780/781 (99.9%) | 250/260 (96.2%) | 260/260 (100.0%) |
| Control PTQ int8 | 725/781 (92.8%) | 780/781 (99.9%) | 249/260 (95.8%) | 260/260 (100.0%) |
| Distilled QAT int8 | 721/781 (92.3%) | 780/781 (99.9%) | 243/260 (93.5%) | 260/260 (100.0%) |

With regex plus model, all points cleared 99.0% pooled Swiss recall on
both development sets. Distilled PTQ int8 protected
168/168 (100.0%) AVS numbers, 213/214 (99.5%) IBANs and
399/399 (100.0%) phone numbers on T1-Swiss. On T2-dev the counts were
84/84 (100.0%), 72/72 (100.0%) and 104/104 (100.0%), respectively.

### Quantization-aware training

NoeBerdoz/poyamask#74 continued the locked distilled epoch 2
for one epoch. It kept the first six layers, full vocabulary, target cache,
50,000 training rows and alpha 0.5. The fresh optimizer used encoder and task
learning rates of 1e-6 and 5e-5, weight decay 0.01 and 10.0% linear warmup
followed by linear decay. Training used seed 1, batch size 4, accumulation 2
and fp16. Float32 fake quantization simulated per-tensor int8 linear weights,
dynamic uint8 activations and per-row uint8 word embeddings. The encoder
output projections kept float32 activations.

The run completed on its first L4 Spot placement in `us-central1`. It
skipped 17/12,500 batches (0.1%) and trained for 2,460.1 s.
The 154,172,532 B export picked an eligible validation cutoff of 0.50.
It protected 7,108/7,275 (97.7%) entities on T1 and 936/1,080 (86.7%)
on T2-dev. It passed the T2-dev character-precision and pooled Swiss guards
and still missed the published T2-dev recall floor. The recorded delivery
decision kept distilled PTQ int8 at 0.40 as the experimental deliverable
and recorded its O1 miss. The [4 and 5 December amendments](#inputs-and-failures)
cover its later app release eligibility.

### O3 development timings

Apple silicon laptop timings are labelled “local CPU, not the reference laptop.”
The int8 backend was QNNPACK. Distilled PTQ int8 was slower than the fp32
teacher at p50 and p95 on this CPU. The Intel Core i7-1355U used oneDNN for
int8. Each run timed 300 calls per point on the same 30 T2-dev texts.

| Curve point | Bytes | T1 recall | T2-dev recall | Apple p50 (ms) | Apple p95 (ms) | Intel p50 (ms) | Intel p95 (ms) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Teacher v2 fp32 | 1,244,445,146 | 7,172/7,275 (98.6%) | 991/1,080 (91.8%) | 82.00 | 109.54 | 758.27 | 1,082.65 |
| Teacher v2 pruned fp32 | 719,813,224 | 7,166/7,275 (98.5%) | 990/1,080 (91.7%) | 81.86 | 108.81 | 783.15 | 1,124.26 |
| Teacher v2 pruned int8 | 196,946,892 | 7,154/7,275 (98.3%) | 964/1,080 (89.3%) | 182.11 | 246.64 | 589.27 | 864.64 |
| Distilled PTQ int8 | 154,172,538 | 7,158/7,275 (98.4%) | 954/1,080 (88.3%) | 106.89 | 148.78 | 331.76 | 483.97 |

On the Intel Core i7-1355U, the student-to-fp32-teacher p95 ratio was
0.447, below the two-thirds limit. This is a non-reference CPU. The
official verdict is on the i5-1130G7.

### Operations and costs

Amendment 1 was adopted before screen scoring after repeated capacity
failures. It describes a limit of 12 placement failures and excludes
verified failures before a worker starts from the three worker attempts.
For screens and full runs, `student_attempts.py` enforces 12 total
submissions, including up to three worker attempts. A placement failure
uses one submission. Only QAT counts up to 12 placement failures and up
to three worker attempts separately. Retries can change the region or
scheduling mode while preserving the original worker inputs and revision.

- Attempt 2 of `student-first-min10-a7`, `student-every-other-full-a7`
  and `student-every-other-min10-a7` was still `submitted` when the
  operator cancelled the jobs during provisioning. Before scoring, the
  operator checked the logs and verified the absence of training outputs,
  then changed each record by hand from `submitted` to `job_failed`
  with an `operator_note`. The original classifier would have recorded a
  training failure on reattachment.
- The pinned launcher recovery reconciled attempt 3 of
  `student-every-other-min10-a7` as a Flex Start cancellation during
  provisioning. It preserved the earlier `training_failed` classification
  in `prior_log_failure`, the Vertex cancellation evidence and the empty
  training output list.
- The pinned launcher recovery reconciled attempt 4 of the same cell as
  an on-demand capacity refusal. It preserved the earlier `training_failed`
  classification in `prior_log_failure`, the Vertex capacity error and the
  empty training output list. Both recoveries recorded that no worker
  started. The continuation receipts retained the frozen worker revision
  and input digests across launcher revisions. Dependencies resolved at
  startup, so transitive wheel hashes were unavailable for comparison.

From 23 November to 13:30 UTC on 3 December, the Vertex GPU wait log
recorded 35.9 h of waiting, 22.2 h of computing and 27.6 h of waiting
with no GPU job computing. These are elapsed totals with overlapping
intervals counted once and probe jobs excluded.

The Cloud Billing export queried on 3 December at 23:31 UTC covers usage
from 2 December at 20:00 UTC through 3 December at 17:00 UTC. It reports
USD 7.36 gross and USD 0 net after education credits. The displayed service
amounts were USD 5.13 for Compute Engine, USD 2.15 for Vertex AI and
USD 0.07 for networking and storage. Billing for the evening QAT run is
pending. The project owner raised the shared QAT ceiling from USD 15 to
USD 20 before launch.

## Build, launch and score

Fetch the promoted archive, the frozen vocabulary lists, and the training and
validation datasets. The completed cache comes from the v2 target build.
[Cloud training and target cache](cloud-training.md)

```sh
uv run dvc pull models/teacher-v2/model.tar.gz.dvc \
  data/train/teacher-v1-kept-tokens.json.dvc data/train/teacher-v1-kept-tokens-min10.json.dvc \
  data/train/teacher-v2-aug.jsonl.dvc data/val/t2-val.jsonl.dvc \
  data/test/teacher-public-val.jsonl.dvc
for init in every-other first; do
  for vocab in full min10; do
    HF_HUB_OFFLINE=1 uv run python -m pii_pseudonymizer.student \
      models/teacher-v2/model.tar.gz ".pipeline/student-init/$init-$vocab" \
      --init "$init" --vocabulary "$vocab"
  done
done
HF_HUB_OFFLINE=1 uv run python -m pii_pseudonymizer.student_selection references \
  --teacher-archive models/teacher-v2/model.tar.gz --output .pipeline/student-references.json
```

Use the approved full-cache SHA-256 for `CACHE_SHA256`. The launcher verifies the
initial checkpoint, validates the complete SQLite file through the cache loader,
and stages the files. The worker checks their digests again. The control takes no
cache. The mixed loss uses per-row means over original character-label pairs and
source-supervised valid spans. The gold term uses the teacher's span alignment
and negative masking. Sum the per-row losses as in the teacher recipe.

```sh
for init in every-other first; do
  for vocab in full min10; do
    for alpha in a5 a7; do
      profile="student-$init-$vocab-$alpha"
      uv run python -m pii_pseudonymizer.cloud_training --screen --run "$profile" \
        --id "$profile" --machine l4 --flex-start --cache-sha256 "$CACHE_SHA256" \
        --student-init ".pipeline/student-init/$init-$vocab"
    done
  done
done
```

The launcher prints the attempt directory under
`.pipeline/student/<experiment>/<profile>/`. Each experiment binds the training
commit and configuration, and each profile has a common attempt budget across
all `--id` values. Repeat the same command to resume staging or reattach to its
job. After reviewing a terminal infrastructure failure, repeat it with
`--attempt 2`, and use `--attempt 3` only after a second infrastructure failure.
A definitive create rejection, a capacity refusal, or a cancellation before
training counts as a terminal infrastructure failure. A worker failure stops
the cell. A new attempt may change region or scheduling mode while retaining the
same training inputs.
Reattach to the same attempt after an ambiguous create response so the launcher
can look up the original submission. Retries check the prior record and input
fingerprint.

To run the whole grid, use `--screens` with the parent directory of the four
initial checkpoints. For confirmed infrastructure failures, the driver advances
through the supplied placements in order and wraps at the end. Two modes in the
same region are distinct placements. It defaults to Flex Start in
`europe-west4` and `us-central1`, with one active job per region. Set
`--per-region` to change concurrency or repeat `--placement REGION:MODE` to
choose placements. Modes are `flex`, `on-demand`, and `spot`. Spot uses the
same L4 machine and training timeout with no Flex Start queue limit. It is
available in `us-central1` and `europe-west4`, with a project quota of four
Spot L4s in each region. A retry first reattaches to any outstanding attempt
in its recorded placement. Use `--restart-placement-after SUBMISSION_ID` to
start at the first placement after that submission has a retryable failure.
Later retries advance through the supplied order. `--plan` reads existing
records and verifies local inputs without submitting jobs.

```sh
uv run python -m pii_pseudonymizer.cloud_training --screens --plan \
  --student-init .pipeline/student-init --cache-sha256 "$CACHE_SHA256"
```

For the initial placements that failed at `6d0724a`, use the verified receipt
in the round 3 report with `--carry-attempts`. The driver checks the staged
training files against the receipt before it carries submission 1 to the new
revision, with the original submission ID and fingerprint in the history.

Since the rename on 7 December 2026, no new continuation can start from a later revision; existing receipts still validate. To continue the frozen `4d8a525` experiment from a pre-rename launcher-only revision, use `pii_anonymizer.cloud_training` and
pass `--continue-experiment "$EXPERIMENT"` and
`--continuation-receipt .review/round3-placement-recovery.json` to the grid and
both full runs. Point to the original experiment directory and run one launcher
per profile. The launcher pins the earlier history by submission ID and input
fingerprint and requires a complete continuation receipt for new submissions.
Before claiming creation it checks the exact remote input inventory and hashes
the uploaded object generations. It records both revisions, the inventory and
the effective job. The frozen jobs resolve dependencies at startup, so transitive
wheel hashes are unavailable for comparison. Use the original
`MLFLOW_TRACKING_URI` so the recorded retry fingerprint also matches.
`--plan-after-cancel "$JOB_RESOURCE_NAME"` with `--screens --plan` previews
the next placement if that outstanding job ends before a worker starts.
The eighth cell persists and enforces `2026-12-03T15:00:00Z` on every launch and
reattachment. The launcher checks the cutoff immediately before creating the
Vertex job. It records whether the create claim was absent or was acquired
and the request withheld. An ambiguous claim and a submitted job stay attached
for reconciliation. The driver requests cancellation only while logs show
provisioning without training outputs.
The eighth cell is disclosed as missing if no worker starts by the cutoff or
it exhausts either limit first. Probe jobs counted toward the USD 15 ceiling
in force at that cutoff.

An incomplete terminal log lookup leaves the attempt attached. When a
cancelled job has no outputs and the launcher has not observed a worker, it
polls for the `Job cancelled.` entry for up to three minutes. If the entry is
still unavailable, rerun the original launcher command to reconcile the job.

The launcher reads all Vertex log streams for the job. A running event,
training-container logs, or training outputs establish that a worker started.
Vertex service messages about setup, provisioning, or teardown do not. A
confirmed capacity refusal with service-only logs and no outputs is a
placement failure.

To repair frozen grid attempts 3 or 4 for `student-every-other-min10-a7`,
rerun the continued grid command with
`--reconcile-log-failure student-every-other-min10-a7`. The launcher requires
the exact original `training_failed` record as the latest attempt. It verifies
that Vertex reports job `679441629836214272` cancelled with a cancellation
entry, or job `6011775340366528512` failed with a capacity refusal. Both checks
require complete service-only logs and empty local and remote training output.
The correction preserves the earlier classification and evidence in
`prior_log_failure`.
After a placement correction, rerun the original command without the recovery
flag to continue within the existing placement deadline and attempt limits.

```sh
HF_HUB_OFFLINE=1 uv run python -m pii_pseudonymizer.student_selection screen \
  --teacher-archive models/teacher-v2/model.tar.gz --output .pipeline/student-screen.json \
  --run "student-every-other-full-a5=$SCREEN_RUN_DIRECTORY"
```

Pass an experiment's cell directory to score its recorded grid. The scorer finds
the other cells in that experiment and includes their complete attempt histories.
The JSON includes every measured threshold and its exact counts, plus the status
of each cell. Only attempts with a terminal success record are eligible for scoring.
The verdict stays incomplete while a recorded attempt is outstanding.
A locked winner records its trainer revision and configuration digest. Both full
launches require that identity along with the selected initial weights.

```sh
SELECTION=.pipeline/student-screen.json
INITIAL=".pipeline/student-init/$(jq -er '.choice | .init + "-" + .vocabulary' "$SELECTION")"
CACHE_SHA256=$(jq -er '.choice.cache_sha256' "$SELECTION")
uv run python -m pii_pseudonymizer.cloud_training --full --run student-distilled \
  --id student-distilled --student-init "$INITIAL" \
  --placement us-central1:on-demand --placement europe-west4:on-demand \
  --student-selection "$SELECTION" --cache-sha256 "$CACHE_SHA256"
uv run python -m pii_pseudonymizer.cloud_training --full --run student-control \
  --id student-control --student-init "$INITIAL" \
  --placement us-central1:on-demand --placement europe-west4:on-demand \
  --student-selection "$SELECTION"
HF_HUB_OFFLINE=1 uv run python -m pii_pseudonymizer.student_selection full \
  --teacher-archive models/teacher-v2/model.tar.gz --output .pipeline/student-full.json \
  --screen-selection "$SELECTION" --run "student-distilled=$DISTILLED_RUN_DIRECTORY" \
  --run "student-control=$CONTROL_RUN_DIRECTORY"
```

### W5 PTQ and development evaluation

Use the locked full-selection report and the cell directories for the two full
runs. The worker writes `epoch-1.tar.gz` after the first epoch and `model.tar.gz`
after the last epoch. The validation command verifies the selected archive's
SHA-256 and writes the deployable int8 folder and a separate report for each run.

The export commands use the locked checkpoints, the promoted teacher, the
pinned published model, T2-val, and public validation.

```sh
FULL_SELECTION=.pipeline/student-full.json
TEACHER_V2=models/teacher-v2/model.tar.gz

locked_archive() {
  jq -er --arg profile "$1" --arg cell "$2" '
    select(.verdict == "both epochs locked") | .runs[$profile]
    | $cell + "/attempt-\(.attempts[-1].number)/"
      + (if .choice.epoch == 1 then "epoch-1.tar.gz" else "model.tar.gz" end)
  ' "$FULL_SELECTION"
}

DISTILLED_ARCHIVE=$(locked_archive student-distilled "$DISTILLED_RUN_DIRECTORY")
CONTROL_ARCHIVE=$(locked_archive student-control "$CONTROL_RUN_DIRECTORY")

HF_HUB_OFFLINE=1 uv run --offline python -m pii_pseudonymizer.student_selection int8 \
  --profile student-distilled --teacher-archive "$TEACHER_V2" \
  --full-selection "$FULL_SELECTION" --checkpoint "$DISTILLED_ARCHIVE" \
  --int8-output .pipeline/student-distilled-int8 --output .pipeline/student-distilled-int8.json
HF_HUB_OFFLINE=1 uv run --offline python -m pii_pseudonymizer.student_selection int8 \
  --profile student-control --teacher-archive "$TEACHER_V2" \
  --full-selection "$FULL_SELECTION" --checkpoint "$CONTROL_ARCHIVE" \
  --int8-output .pipeline/student-control-int8 --output .pipeline/student-control-int8.json

HF_HUB_OFFLINE=1 uv run --offline python -m pii_pseudonymizer.student_evaluation verify-locks \
  --full-selection "$FULL_SELECTION" \
  --distilled-int8 .pipeline/student-distilled-int8 \
  --distilled-int8-selection .pipeline/student-distilled-int8.json \
  --control-int8 .pipeline/student-control-int8 \
  --control-int8-selection .pipeline/student-control-int8.json
```

After `verify-locks` succeeds, materialize `models/teacher-v1/model.tar.gz`,
`data/train/teacher-v1-kept-tokens.json` and `data/test/t2-dev.jsonl` from their
DVC pointers.

```sh
uv run --offline dvc pull models/teacher-v1/model.tar.gz.dvc \
  data/train/teacher-v1-kept-tokens.json.dvc data/test/t2-dev.jsonl.dvc
```

Prepare the frozen `data/test/t1-openpii-1m.jsonl` and
`data/test/t1-swiss.jsonl` with the documented commands. [T1 baselines](baselines.md) · [Swiss identifiers](swiss-identifiers.md)

Before scoring teachers and students, the development command checks that
published GLiNER2 reproduces W5's frozen T2-dev baseline of 959/1,080 strict
recall and 12,064/13,072 character precision. [T2-dev baselines](baselines.md#t2-dev)

```sh
HF_HUB_OFFLINE=1 uv run --offline python -m pii_pseudonymizer.student_evaluation development \
  --full-selection "$FULL_SELECTION" --teacher-v2 "$TEACHER_V2" \
  --teacher-v1 models/teacher-v1/model.tar.gz \
  --distilled-checkpoint "$DISTILLED_ARCHIVE" --control-checkpoint "$CONTROL_ARCHIVE" \
  --distilled-int8 .pipeline/student-distilled-int8 \
  --distilled-int8-selection .pipeline/student-distilled-int8.json \
  --control-int8 .pipeline/student-control-int8 \
  --control-int8-selection .pipeline/student-control-int8.json \
  --output .pipeline/student-development.json
```

The int8 command exits nonzero on an O3 size failure and still records the
validation result. Development scoring requires both locked int8 cutoffs and
verifies each artifact against its report. The development report includes
overall counts and recall per type. On T1-Swiss and T2-dev, it gives exact AVS,
IBAN and PHONE counts and compares pooled regex-plus-model recall against 99%.
The `o2` section compares each fp32 and int8 student's T2-dev model-only
character precision against the frozen development floor of 12,064/13,072 and
records both character counts. The report also records
the exact O1 comparisons to teacher v1 and published GLiNER2, retention against
v2 run 2, and the QAT trigger for the size-eligible int8 distilled student.

The same report gives all four O3 points with ordered `POLICY31`, the three
teacher points at 0.40, and the student at its locked int8 cutoff. It includes
T1 and T2-dev recall, deployable size, and p50 and p95 over the same 30 T2-dev
snippets and 300 timed calls per model. The timing is labelled
“local CPU, not the reference laptop.” The O3 speed verdict uses the separate
i5-1130G7 run. Evaluate O2 and O4 on the delivered artifact after it is locked.

#### Reference-laptop O3 protocol

From the repository root on the build machine, use the promoted teacher
archive, the full selection report and the delivered export and selection
report under `models/student/`. Materialize `models/student/student-distilled-int8.dvc`,
`data/train/teacher-v1-kept-tokens.json` and
`data/test/t2-dev.jsonl` from their DVC pointers before preparing.

```sh
uv run --offline --locked python -m pii_pseudonymizer.o3_reference prepare \
  --teacher-v2 models/teacher-v2/model.tar.gz \
  --full-selection .pipeline/student-full.json \
  --distilled-int8 models/student/student-distilled-int8 \
  --distilled-int8-selection models/student/student-distilled-int8.json \
  --bundle .pipeline/o3-reference-bundle
```

Preparation uses the development curve builder for the pruned fp32 and pruned
int8 teacher. It bundles those two models with the original fp32 teacher and
the locked distilled int8 student. The teacher points use 0.40 from the
operating-point mapping and the student uses its locked int8 threshold. All
four use ordered `POLICY31`. The bundle includes the delivered selection report,
30 frozen T2-dev snippets from `src/pii_pseudonymizer/latency_ids.txt` in file order,
and a manifest with the operating points and a SHA-256 for each payload file.
The command prints the total bundle size in bytes.

Copy the whole bundle to the target and put the repository's `src` directory
on `PYTHONPATH`. Keep `params.yaml` next to `src` so timing can check the delivered
student. The target needs Python 3.13 or newer, PyYAML, CPU PyTorch 2.15 and
GLiNER2 2.1 with its `local` dependencies. The timing code and its detector
loaders import `torch`, `gliner2`, `transformers` and `huggingface_hub`.
GLiNER2's local loading stack uses NumPy, Tokenizers and Safetensors and
declares PEFT as a local dependency. The recipe uses the target's existing
venv and runs offline.

```sh
python -c 'import torch, gliner2, transformers, huggingface_hub, numpy, tokenizers, safetensors, peft; print(torch.__version__, torch.backends.quantized.supported_engines)'
PYTHONPATH=/path/to/repository/src python -m pii_pseudonymizer.o3_reference time \
  --bundle /path/to/o3-reference-bundle --output ./o3-reference-timing.json
```

Timing checks the bundle inventory, every payload SHA-256 and the pinned student
selection report before loading any models. The int8 exporter saves quantized
state dictionaries. The loader reconstructs the modules and repacks the weights
using the target runtime's
engine policy, which prefers oneDNN on x86 and then tries the supported
fallbacks. The wheel and CPU need a usable backend for the quantized embedding
and dynamic linear kernels. QNNPACK must also pass the loader's full-range
activation probe. The JSON records both the initial PyTorch engine and the
actual `torch.backends.quantized.engine` during each int8 measurement. The
int8 runtime strings identify the activation range and float activation layers.

Run the reference measurement on the Intel Core i5-1130G7. The command uses
four intra-op and one inter-op PyTorch thread. For each model and snippet it
makes five warm-up calls followed by ten timed calls at batch size one. The
JSON records p50 and p95 in milliseconds without display rounding over all
300 timed calls per model, the runtime versions, the CPU model, the OS, and
the bundle manifest SHA-256. The verdict line reports whether
“student p95 ≤ 2/3 of the fp32 teacher p95” using the exact reported p95 values
and identifies the CPU and its reference status. Only the i5-1130G7 run
supplies the reference result. [Benchmark protocol](benchmark-protocol.md) ·
[O3 Compression](smart-goals.md#o3-compression)

#### Dry run

For a plumbing check with the initial `every-other-min10` checkpoint, run the
validation sweep, followed by fixed-point scoring and timing on T2-val.

```sh
HF_HUB_OFFLINE=1 uv run --offline python -m pii_pseudonymizer.student_evaluation dry-run \
  --initial .pipeline/student-init/every-other-min10 \
  --int8-output .pipeline/student-dry-int8 --output .pipeline/student-dry.json
```

If the initial checkpoint yields no valid operating point, the dry run records
the selection failure and exercises fixed-point scoring at the lowest grid
threshold. That probe leaves the checkpoint without a locked threshold.

### Quantization-aware continuation

NoeBerdoz/poyamask#74 continues the locked distilled epoch-2
archive with SHA-256
`a551e7b500eb9b05346356d81f684947b70d45db2b7a7a4ab1a7b107f05bfd3a`.
It keeps the first six layers, 82,857-token vocabulary, ordered `POLICY31`,
50,000 augmented rows, and alpha 0.5 loss. The frozen target cache SHA-256 is
`d23d2d2f78badd253259c6aa50e084dae14f695e18dd05b55f250a6ead9ddc5f`.
The fresh AdamW optimizer uses encoder LR 1e-6, task LR 5e-5 and weight decay
0.01. Train for one epoch with 10% linear warmup and linear decay, seed 1, batch
4, accumulation 2 and fp16. The worker uses the same finite-loss, finite-weight
and at-most-1%-skipped-batch gates as the distilled run.

Fake quantization uses float32 arithmetic and straight-through gradients.
The converted linear weights use symmetric per-tensor signed int8, and their
input activations use dynamic full-range per-tensor affine unsigned int8. The
six encoder output projections keep float32 activations. The word embedding
uses unsigned int8 with independent affine scales and floating zero points
along row axis 0. Biases, norms and relative-position weights stay in floating
point. The span scorer uses the same projections as the int8 CPU loader, with
fake-quantized weights also visible on direct reads. Export the final master
weights in the original fp32 checkpoint format and convert them with
`write_int8_model()`. A zero-update forward must reproduce the dequantized CPU
weights. CPU kernel rounding and integer accumulation can change raw logits.

Run the zero-update and gradient fixtures before scheduling. `student-qat` has
its own experiment and uses the same placement driver and amendment 1
evidence rules. The initial placement is an L4 in `us-central1:spot` with a
five-hour worker cap. Subsequent placements can use Spot, on-demand or Flex
Start. The QAT driver tracks up to 12 evidenced pre-worker placement failures
and up to three started workers as separate limits. Supply shared spend before
QAT, including prior runs, probes and ancillary costs, and a conservative
upper bound for a capped worker across the selected placements. The first
reservation freezes the pre-QAT spend. On restart the driver keeps that
baseline, each started worker's recorded reservation and the next worker's
bound within the shared USD 20 ceiling. The project owner raised the ceiling
from USD 15 to USD 20 on 3 December 2026, before the QAT launch.
A live spend refusal writes `cost-refusal.json`
in the QAT experiment directory with the applicable attempt history and cost
calculation. Reconcile final billed cost alongside the attempt records.

```sh
uv run --offline pytest -q tests/test_student_qat.py

uv run --offline python -m pii_pseudonymizer.cloud_training --full \
  --run student-qat --id student-qat --qat-source "$DISTILLED_ARCHIVE" \
  --target-cache "$TARGET_CACHE" \
  --cache-sha256 d23d2d2f78badd253259c6aa50e084dae14f695e18dd05b55f250a6ead9ddc5f \
  --qat-accrued-usd "$ACCRUED_USD" --qat-attempt-usd "$MAX_WORKER_USD" --plan
```

For the approved launch, run the same command without `--plan` from the
published worker revision, which predates the rename, so the module there is `pii_anonymizer.cloud_training`. The launcher downloads and verifies the final
archive in the successful attempt directory. Use that directory for
`QAT_ATTEMPT`.

```sh
HF_HUB_OFFLINE=1 uv run --offline python -m pii_pseudonymizer.student_selection int8 \
  --profile student-qat --full-selection "$FULL_SELECTION" \
  --teacher-archive "$TEACHER_V2" --checkpoint "$QAT_ATTEMPT/model.tar.gz" \
  --int8-output .pipeline/student-qat-int8 --output .pipeline/student-qat-int8.json
```

The selector checks all deployable bytes against 155,555,553 B and uses the
revision-2 single-checkpoint selection and fallbacks on T2-val and public
validation. Add the following flags to both `student_evaluation verify-locks`
and `student_evaluation development` above. Use a new output path such as
`.pipeline/student-qat-development.json` for development. Run lock verification
before opening any development data.

```text
--qat-int8 .pipeline/student-qat-int8
--qat-int8-selection .pipeline/student-qat-int8.json
--qat-training "$QAT_ATTEMPT/training.json"
```

If training ends as `training_failed` or exhausts a QAT attempt limit, pass
`--qat-failed-attempt "$QAT_ATTEMPT/attempt.json"` in place of those three flags
using the latest attempt directory. For a live spend refusal, pass
`--qat-failed-attempt "$QAT_CELL/cost-refusal.json"`, where `QAT_CELL` is the
parent of the attempt directories. Lock verification checks the refusal against
the current history and the persisted cost records. The report records the
termination reason and PTQ delivery. A retryable failure with budget remaining
and no verified spend refusal leaves QAT open.
An oversized export or an incomplete
operating-point selection ends QAT eligibility before QAT development scoring.

The development report records `delivery` with the artifact digest and
threshold. It nominates QAT only if the export fits, has a locked cutoff, and
passes every frozen floor on exact counts. On each of T1 and T2-dev,
model-only recall must reach at least 95% of teacher v1 recall and at least
100% of published GLiNER2 recall. On T2-dev, character
precision must reach 12,064/13,072 and pooled Swiss regex-plus-model recall
must reach 99/100. Otherwise, the locked distilled PTQ int8 at 0.40 remains
the experimental deliverable, with its O1 miss recorded. The report records
regressions beside the gate results. The [app release amendments](#inputs-and-failures)
require a fresh T2-dev release gate. Official O3 timing uses the reference laptop.
