# Final results

## T2-final (7 December 2026)

**Overall SMART verdict: FAIL.** O1 missed the T2-final published recall floor. The distilled student protected 905/1,121 entities, and GLiNER2-PII as published protected 951/1,121 in the same run. Teacher v1 retention passed on T2-final (905/820), and both T1 recall checks passed (7,158/7,211 teacher retention and 7,158/7,275 recall against the 5,867/7,275 published floor). The student with regex protected all 266 pooled AVS, IBAN and phone entities. O2 character precision missed the published floor, with 11,723/12,898 against 12,051/13,120. [Aggregate evaluator report](../results/t2-final/final-evaluation.json)

On T2-dev, the same distilled student protected 954/1,080 entities and GLiNER2-PII as published protected 959/1,080. The labels-only control student protected 844/1,121 entities on T2-final, and the distilled student protected 905/1,121. [Development recall and precision](distillation.md#development-recall-and-precision)

The run used an Apple silicon laptop (`arm64`) and PyTorch 2.15.0. Both int8 students used QNNPACK with full activation range.

### T1 (OpenPII-1M)

| Model | Strict recall | Character precision |
|---|---:|---:|
| Delivered distilled student int8 | 7,158/7,275 (98.4%) | 71,382/71,872 (99.3%) |
| Teacher v1 | 7,211/7,275 (99.1%) | 71,673/71,954 (99.6%) |
| GLiNER2-PII as published | 5,867/7,275 (80.6%) | 62,990/64,128 (98.2%) |

### T2-final

| Model or mode | Strict recall | Character precision | Pooled Swiss recall |
|---|---:|---:|---:|
| Delivered distilled student int8 | 905/1,121 (80.7%) | 11,723/12,898 (90.9%) | 245/266 (92.1%) |
| Teacher v1 | 820/1,121 (73.1%) | 11,062/11,952 (92.6%) | — |
| GLiNER2-PII as published | 951/1,121 (84.8%) | 12,051/13,120 (91.9%) | — |
| Labels-only control student int8 | 844/1,121 (75.3%) | 10,953/11,937 (91.8%) | — |
| Regex and delivered distilled student int8 | 926/1,121 (82.6%) | 12,032/13,207 (91.1%) | 266/266 (100.0%) |

The control and regex comparison were scored on T2-final only. The combined detector protected 85/85 AVS, 74/74 IBAN and 107/107 phone entities.

### SMART verdicts

| Dataset | Rule | Measured fraction | Floor | Verdict |
|---|---|---:|---:|---|
| T1 | O1 teacher v1 retention | 7,158/7,211 | 95/100 | PASS |
| T1 | O1 published recall | 7,158/7,275 | 5,867/7,275 | PASS |
| T2-final | O1 teacher v1 retention | 905/820 | 95/100 | PASS |
| T2-final | O1 published recall | 905/1,121 | 951/1,121 | FAIL |
| T2-final | O1 pooled Swiss recall with regex | 266/266 | 99/100 | PASS |
| T2-final | O2 character precision | 11,723/12,898 | 12,051/13,120 | FAIL |

The comparisons use exact counts. The T2-final published floors come from the published model in the same run. The teacher retention, published recall and character precision comparisons use the models alone.

### Teacher v2 and where the student misses (reference run, 17 December 2026)

The single final run scored the models that the frozen SMART goals name, so teacher v1 and not teacher v2, the teacher the student learned from. We scored teacher v2 on T2-final afterwards, in a reference run that changes no verdict. In the same run, the delivered student and GLiNER2-PII as published gave exactly their 7 December counts again, so the set-up is the same. We repeated the run on 18 December with `scripts/diagnostics/t2_final_reference.py`, with the same counts. [Counts](../results/t2-final/teacher-v2-reference.json)

| Model, alone | Strict recall | Character precision |
|---|---:|---:|
| GLiNER2-PII as published | 951/1,121 (84.8%) | 12,051/13,120 (91.9%) |
| Teacher v2 (`POLICY31`, 0.40) | 943/1,121 (84.1%) | 11,872/12,647 (93.9%) |
| Delivered distilled student int8 | 905/1,121 (80.7%) | 11,723/12,898 (90.9%) |

Against teacher v2, the student keeps 905/943 (96.0%) on T2-final, 7,158/7,172 (99.8%) on T1 and 954/991 (96.3%) on T2-dev. Compression from teacher v2 to the student cost 38 values on T2-final and 37 on T2-dev, 3.4 recall points on both. Teacher v2 itself stays 8 values below the published model on T2-final.

Values missed on T2-final, models alone, and the student with the regex rules ([by type](../results/t2-final/errors-by-type.csv), [by language and source](../results/t2-final/errors-by-language-and-source.csv)):

| Group | Values | Published | Teacher v2 | Student | Student + regex |
|---|---:|---:|---:|---:|---:|
| Names | 304 | 19 | 15 | 17 | 17 |
| Titles, ages and sex | 59 | 49 | 27 | 32 | 32 |
| Dates | 93 | 22 | 31 | 29 | 29 |
| Street, postcode and city | 189 | 7 | 28 | 39 | 39 |
| AVS, IBAN and phone | 266 | 52 | 22 | 21 | 0 |
| Other ID numbers | 97 | 17 | 38 | 56 | 56 |
| E-mail, user names and secrets | 113 | 4 | 17 | 22 | 22 |
| All values | 1,121 | 170 | 178 | 216 | 195 |

Fine-tuning cut the misses on Swiss identifiers (52 to 22) and on titles, ages and sex (49 to 27), and added misses on addresses, other ID numbers, online identifiers and dates. Compression added 38 misses, mostly other ID numbers (member, claim, patient and employee numbers) and postcodes and cities, while names barely moved. All three models miss the 9 ages, such as "78 Jahre" ([per label](../results/t2-final/errors-by-label.csv), from the 17 December run). French is the hardest language for every model: the student misses 86 of 318 French values (27%) against 15 to 17% in German, Italian and English. CSV tables hold the most student misses (66 of 267), against 45 for teacher v2 and 21 for the published model.

## Delivered artifact

The `delivery` section of [params.yaml](../params.yaml) locks the distilled PTQ int8
student, its selection report, ordered `POLICY31` and cutoff of 0.40. The deployable
folder is 154,172,538 bytes. The development run protected 7,158/7,275 entities on
T1 and 954/1,080 on T2-dev, with T2-dev character precision of 12,052/12,724
(94.72 %). O1 misses by 5 entities on T2-dev. Use `delivered-student` for model-only
evaluation and O4, and `regex+delivered-student` for evaluation with regex. The
paired O2 run verifies the delivered student by default. The DVC pointer and
selection report are under `models/student/`. [Evaluation commands](evaluation.md)

The student's W5 recall of 954/1,080 on T2-dev was five entities below the
old published floor of 959/1,080. The old release policy would reject those
counts. The W5 shortfall triggered QAT. In the CI release job (Actions run
47450043902, MLflow gate run `8aee0a76d980459f84ec246e0f0f0986`, hosted
x86_64, PyTorch 2.15.0+cpu), the same locked artifact protected 951/1,080
entities with character precision 12,032/12,683. That run applied the old
policy and failed it by eight entities. The amended O5 app release gate first
used those CI counts as the champion floors. Since 6 December it scores the
champion in the same job instead, so the student ties itself and is expected
to pass.
Only a fresh passing run under the amended policy confirms it.
The pipeline reports its paired timing as CI p95 on the hosted runner.
Official O3 timing uses the reference laptop. [App release amendments](distillation.md#inputs-and-failures)

## O2 utility

**FAIL.** On 4 December 2026, the delivered student with pseudonymization
solved 17 of 20 frozen test prompts. The baseline without pseudonymization
solved 20 of 20. The 17 prompts solved in both conditions give 85 % paired
utility, below the [frozen 90 % threshold](smart-goals.md#o2-utility). Each
prompt had three attempts per condition and counted as solved with at least
two passes. The run used local Ollama with the pinned `qwen3:4b` model and
settings. [Frozen baseline](../results/o2/baseline-5725dc50928a833f160626463c6b5725aecd3576784212944770ec7037bc93a2.json) · [Pseudonymized run](../results/o2/pseudonymized-fb867e9755cc44b6aecf731d0ed08f2a.json)

Three test prompts that were solved in the baseline became unsolved. All
three attempts on each prompt missed its check. The French summary returned
the source date in words instead of the required numeric format
(`o2-fr-03`). The German expense answer matched the sum of the employee’s
October and November expenses (`o2-de-01`). The English invoice lookup
selected an unpaid invoice whose due date was still ahead (`o2-en-05`).

The stress prompts had 5 of 5 solved without pseudonymization and 3 of 5
solved with it, with 3 solved in both conditions (60 %). These prompts are
outside the 90 % threshold. The two unsolved prompts looked up a salary
and a department in tables with first and last names in separate columns
(`o2-stress-fr-01` and `o2-stress-en-01`).

The format-3 JSON records `model_mode: delivered-student`. It does not store
the detector pins. The run was written from `c554078`, whose runner sets
that mode only after the loader verifies the export and selection report
against the delivery lock. The `delivery` block at that revision is
identical to the one on main, including the export digest, selection report
path and digest, ordered `POLICY31`, and cutoff of 0.40.

### With a larger LLM (17 December 2026)

To check whether the misses come from `qwen3:4b`, we ran the same 25 frozen prompts, checks, settings and delivered student with Gemma 4 26B A4B (QAT, Q4_K_XL GGUF on a local llama.cpp server). Only the LLM changed. It solved 19/20 test prompts without pseudonymization and 15 of those 19 with it (78.9%), and 3/5 stress prompts with it. It missed the three prompts that `qwen3:4b` missed, and a fourth, `o2-de-04`, where it wrote the net salary with "CHF" in front, a format the answer check does not accept. In the three shared misses, the answer needs a date that the student masked: the meeting date of `o2-fr-03`, the expense dates of `o2-de-01` and the due dates of `o2-en-05`. Gemma answers the last one by saying that it cannot compare the dates because they are placeholders. Our labelling rules do not count a meeting date or a deadline as personal data, so these are over-masked dates, not a weakness of the LLM. `o2-de-03` failed in both conditions and stays out of the denominator. The official result stays the `qwen3:4b` run above. [Baseline](../results/o2/larger-llm/baseline.json) · [Pseudonymized run](../results/o2/larger-llm/pseudonymized.json)

## O3 compression curve

Each checkpoint gets three points: the checkpoint as is (fp32), the same with the frozen vocabulary of [baselines.md](baselines.md#the-vocabulary-of-our-four-languages) (pruned), and the pruned checkpoint in int8 with the mixed policy of [baselines.md](baselines.md#gliner2-int8) (pruned-int8). One command builds the pruned and int8 points of any GLiNER2 checkpoint folder with the code of NoeBerdoz/poyamask#71 and NoeBerdoz/poyamask#72, and a second one scores each point alone on a test set (NoeBerdoz/poyamask#73).

### Delivered curve

The four delivered points are the fp32 teacher (teacher v2 run 2, cutoff 0.40), the same teacher with the pruned vocabulary, the pruned teacher in int8, and the delivered distilled student in int8 with the pruned vocabulary (cutoff 0.40). All four use ordered `POLICY31`. The ratio divides the frozen O3 reference of 1,244,444,426 bytes (`params.yaml`) by the size of each point. Our own fp32 teacher is 720 bytes larger than that reference. Recall is strict recall, model alone, protected / entities. T1 is OpenPII-1M. Sizes and recall come from the `o3_curve score` rows of `results/results.csv`, scored on an Apple silicon laptop on 8 December 2026, and match the [O3 development timings](distillation.md#o3-development-timings) exactly. The student's size and digest are in [student-distilled-int8.json](../models/student/student-distilled-int8.json).

| Point | Size (bytes) | Smaller than 1,244,444,426 bytes | T1 recall | T2-dev recall |
|---|---:|---:|---:|---:|
| Teacher v2 fp32 | 1,244,445,146 | 1.00 times | 98.58 % (7,172 / 7,275) | 91.76 % (991 / 1,080) |
| Teacher v2 pruned | 719,813,224 | 1.73 times | 98.50 % (7,166 / 7,275) | 91.67 % (990 / 1,080) |
| Teacher v2 pruned int8 | 196,946,892 | 6.32 times | 98.34 % (7,154 / 7,275) | 89.26 % (964 / 1,080) |
| Distilled student, pruned int8 | 154,172,538 | 8.07 times | 98.39 % (7,158 / 7,275) | 88.33 % (954 / 1,080) |
| O3 limit | 155,555,553 | 8 times | | |

The reference laptop timed the same four models on 7 December 2026. It is Michael's Intel Core i5-1130G7, with Arch Linux, Python 3.13.13, torch 2.15.0+cpu, 4 intra-op threads and 1 inter-op thread. The two int8 points used oneDNN. Each model got 5 warm-up calls and 10 timed calls on each of the 30 frozen T2-dev texts, so 300 timed calls. The numbers come from [o3-reference-timing.json](../results/o3/o3-reference-timing.json), rounded here to two decimals.

| Point | p50 (ms) | p95 (ms) | p50 per 100 words (ms) | p95 per 100 words (ms) |
|---|---:|---:|---:|---:|
| Teacher v2 fp32 | 387.88 | 518.62 | 656.18 | 5,320.20 |
| Teacher v2 pruned | 525.08 | 779.42 | 845.79 | 8,076.10 |
| Teacher v2 pruned int8 | 380.82 | 760.51 | 683.06 | 4,887.05 |
| Distilled student, pruned int8 | 209.94 | 303.84 | 354.97 | 2,926.20 |

**O3 verdict.** Size passes. The student is 154,172,538 bytes, 1,383,015 bytes under the limit, so 8.07 times smaller than 1,244,444,426 bytes. Speed passes on the reference laptop. The student's p95 is 303.84 ms, and the limit is two thirds of the teacher's 518.62 ms, so 345.75 ms. The student is 1.71 times faster than the teacher at p95 and 1.85 times faster at p50. The JSON's verdict line reads PASS.

**Limitation.** The laptop timed the fp32 teacher, the pruned teacher, the pruned int8 teacher and the student in that order, each once. The pruned teacher was slower than the fp32 teacher, although it does the same compute with a smaller vocabulary. The effect of run order on the student-to-teacher comparison is unknown.

Recall on T2-dev is the O1 question. The student protects 954 / 1,080, five entities below the published floor of 959 / 1,080 ([Delivered artifact](#delivered-artifact)).

Each point was scored alone with `o3_curve score` on T1 and T2-dev, at cutoff 0.40 from the operating-point mapping. The pruned and pruned int8 teacher points were built from teacher v2 run 2 with `o3_curve build`, and their DVC pointers are under `models/o3/teacher-v2/`. The student was recorded with `o3_curve build --quantized`, which takes its delivered int8 folder as it is. The fp32 teacher's counts equal those of [v2-promotion.json](../results/teacher-v2/stage2-v2-run2/v2-promotion.json), and the student's T1 count equals that of [final-evaluation.json](../results/t2-final/final-evaluation.json). The latency columns of these rows come from the same laptop and do not replace the reference timing above.

![O3 curve](../report/figures/o3-curve.svg)

`report/figures/o3-curve.svg`: size against strict recall on T2-dev for the four delivered points, with the O3 size limit. The teacher's three points form one line and the student is the single point under the limit. It uses the rows measured on an Apple silicon laptop.

### Earlier measurement: GLiNER2-PII as published

This first curve used GLiNER2-PII as published (`1cb4166`), before the teacher and the student existed. We keep it as the earlier measurement.

The size counts every file in the point's folder, in exact bytes: weights, configs, tokenizer and, for int8, its manifest. The digest is the SHA-256 over each file's SHA-256 and relative name, as in the int8 manifest of NoeBerdoz/poyamask#72 (the manifest itself left out). The int8 point is converted on the machine that scores it, so its digest can differ by CPU ([baselines.md](baselines.md#gliner2-int8)). The `runtime` column of `results/results.csv` records each point's digest.

| Point | Checkpoint | Size (bytes) | Smaller than the fp32 teacher | Digest (SHA-256) |
|---|---|---:|---:|---|
| `gliner2-pii-fp32` | GLiNER2-PII `1cb4166` | 1,244,444,426 | 1.00 times | `8ba9ef935b7656def6f25512d23cb9f4b5948cb3db28085f0c24ce453499b991` |
| `gliner2-pii-pruned` | GLiNER2-PII `1cb4166` | 719,812,707 | 1.73 times | `b106ff985396d678e29d318d936659497110f01287438817ecfb6f9a5d33c0f6` |
| `gliner2-pii-pruned-int8` | GLiNER2-PII `1cb4166`, converted on an Apple silicon laptop | 196,946,356 | 6.32 times | `98e2529c163a1cef8b29dbb395742b6f0c3bb5b88a13532d15fc566d940b9700` |
| O3 limit | | 155,555,553 | 8 times | |

The O3 limit is one eighth of 1,244,444,426 bytes (`params.yaml`). GLiNER2-PII with 12 layers, pruned and in int8, is 6.32 times smaller, so the 8 times rest on the student's fewer layers, as [smart-goals.md](smart-goals.md#o3-compression) planned.

### Recall and precision of each point alone

Strict recall with protected / entities, and character precision with correct / masked characters. These rows come from an Apple silicon laptop. The fp32 point gives exactly the counts of the `gliner2` baseline, so the local checkpoint path changes nothing.

| Point | T1 OpenPII-1M | T1 500k | T2-dev recall | T2-dev char. precision |
|---|---:|---:|---:|---:|
| `gliner2-pii-fp32` | 80.65 % (5,867 / 7,275) | 81.80 % (1,901 / 2,324) | 88.80 % (959 / 1,080) | 92.29 % (12,064 / 13,072) |
| `gliner2-pii-pruned` | 80.65 % (5,867 / 7,275) | 81.84 % (1,902 / 2,324) | 88.70 % (958 / 1,080) | 92.41 % (12,048 / 13,038) |
| `gliner2-pii-pruned-int8` | 79.75 % (5,802 / 7,275) | 80.72 % (1,876 / 2,324) | 87.59 % (946 / 1,080) | 92.61 % (11,920 / 12,871) |

Pruning the vocabulary costs 1 entity on T2-dev and none on OpenPII-1M. The int8 step costs 12 more entities on T2-dev and 65 on OpenPII-1M. The int8 recall can change slightly with the CPU's quantization engine.

### Latency

The frozen protocol of [benchmark-protocol.md](benchmark-protocol.md): the 30 T2-dev texts of `src/pii_pseudonymizer/latency_ids.txt`, 4 threads, batch 1, 5 warm-up calls, 10 runs per text, so 300 calls per point.

**Reference laptop (Intel Core i5-1130G7).** The official O3 timing of the four delivered points is in [Delivered curve](#delivered-curve). It was measured with `pii_pseudonymizer.o3_reference time`, following the [reference-laptop O3 protocol](distillation.md#reference-laptop-o3-protocol). The GLiNER2-PII rows below come from other CPUs.

**Reference laptop, in the browser.** Measured on 2026-12-10 in Chromium 159.0.8154.58 on the i5-1130G7, with the model https://poyamask.web.app serves (`model.onnx` `45936eba…`, archive `e3f3bf68…`, `pii-student-web` v3), ONNX Runtime Web 1.31.1 (WebAssembly, 4 threads), the same 30 texts and 10 timed calls per text (300 calls). p50 536.3 ms, p95 682.2 ms ([results/browser/browser-latency-i5-1130G7.json](../results/browser/browser-latency-i5-1130G7.json)). This is over the O3 limit of 345.75 ms: the official O3 verdict (desktop, PyTorch int8) stands and this is a limit of the browser version. Two differences from the O3 reference protocol: 5 warm-up calls in total instead of 5 per text, and Chromium in a normal window.

**The web channel beside the desktop app.** The web app's own results are reported in [browser-detection.md](browser-detection.md#web-channel-results-against-the-smart-goals), under rules committed on 10 December 2026, before the paired teacher timing and the T1 score that they govern. The browser timing of the served model above came earlier. The served web model protects 7,164/7,275 entities on T1, so it passes both O1 checks on T1, as the desktop student does with 7,158/7,275. T2-final stays closed after its single run, so the web model has no T2-final result. Web O3 speed passes on the reference laptop: measured on 10 December 2026 in Chrome on the i5-1130G7, the served web student's p95 is 587.38 ms against 1,535.94 ms for the fp32 teacher, under the limit of 1,023.96 ms (two thirds of the teacher's p95), a ratio of 0.38 ([browser-detection.md](browser-detection.md#the-results-10-december-2026)). This holds for the file that was timed, `pii-student-web` v3 with `model.onnx` `45936eba…`. A later export of the same weights with different bytes would need its own timing. None of this changes a desktop verdict above.

**Apple silicon laptop.** Measured on 2026-11-29 with macOS 27.2.1, Python 3.13.14 and torch 2.15.0. The original rows measure the deployed paths, with the factorized scorer for fp32 and pruned and the non-factorized scorer for pruned-int8. That run had a load average of about 1.3 before it started. The int8 point uses QNNPACK on this CPU.

| Point | Timing mode | Span scorer | p50 (ms) | p95 (ms) | p50 per 100 words (ms) | p95 per 100 words (ms) |
|---|---|---|---:|---:|---:|---:|
| `gliner2-pii-fp32` | Deployed | Factorized | 101.26 | 134.98 | 166.13 | 1,288.23 |
| `gliner2-pii-pruned` | Deployed | Factorized | 96.50 | 126.89 | 156.84 | 1,278.43 |
| `gliner2-pii-pruned-int8` | Deployed | Non-factorized | 210.79 | 279.04 | 335.22 | 2,698.55 |
| `gliner2-pii-fp32` | Shared | Non-factorized | 99.28 | 134.19 | 161.85 | 1,328.07 |
| `gliner2-pii-pruned` | Shared | Non-factorized | 100.01 | 135.07 | 162.39 | 1,386.05 |
| `gliner2-pii-pruned-int8` | Shared | Non-factorized | 230.36 | 296.77 | 356.00 | 2,662.17 |

### Commands

Build the points of a checkpoint, then score them. `published` downloads GLiNER2-PII at its pinned commit. Another checkpoint is a folder path. Put the points folder outside the source checkpoint. Its name prefixes the model names in `results/`.

```sh
uv run dvc pull data/train/teacher-v1-kept-tokens.json.dvc data/test/t2-dev.jsonl.dvc
uv run --group gliner2-tests python -m pii_pseudonymizer.o3_curve build published models/o3/gliner2-pii
uv run --group gliner2-tests python -m pii_pseudonymizer.o3_curve score models/o3/gliner2-pii \
  data/test/t1-openpii-1m.jsonl data/test/t1-open-pii-500k.jsonl data/test/t2-dev.jsonl
uv run python -m pii_pseudonymizer.o3_curve table gliner2-pii --cpu "Apple M5 Max"
uv run --group figures python -m pii_pseudonymizer.o3_curve plot gliner2-pii --cpu "Apple M5 Max" \
  --figure report/figures/o3-curve-gliner2-pii.svg
```

The delivered curve uses the same commands on teacher v2 run 2 and on the delivered student. The teacher archive is extracted to a folder first, and the student's int8 folder is recorded as it is, pinned to the student's archive digest. The points go to a new folder under `.pipeline/o3/`, because `models/o3/teacher-v2` already holds the DVC pointers. The folder names keep the model names of `results/results.csv`.

```sh
uv run dvc pull models/teacher-v2/model.tar.gz.dvc models/student/student-distilled-int8.dvc \
  data/train/teacher-v1-kept-tokens.json.dvc data/test/t2-dev.jsonl.dvc
uv run --group gliner2-tests python -m pii_pseudonymizer.o3_curve build <teacher-v2 folder> .pipeline/o3/teacher-v2 \
  --archive-sha256 425c8d1aee865a906ff309ea766fa7ce51443ce4bd8d0e2a193694f40476b712
uv run --group gliner2-tests python -m pii_pseudonymizer.o3_curve build --quantized \
  models/student/student-distilled-int8 .pipeline/o3/student-distilled \
  --archive-sha256 a450a8ca0c3acfc61f87dde1958cc4d094c0b47549b6498e19aba6f3a602dc11
uv run --group gliner2-tests python -m pii_pseudonymizer.o3_curve score .pipeline/o3/teacher-v2 \
  data/test/t1-openpii-1m.jsonl data/test/t2-dev.jsonl
uv run --group gliner2-tests python -m pii_pseudonymizer.o3_curve score .pipeline/o3/student-distilled \
  data/test/t1-openpii-1m.jsonl data/test/t2-dev.jsonl
uv run --group figures python -m pii_pseudonymizer.o3_curve plot teacher-v2 student-distilled --cpu "Apple M5 Max"
```

`build --quantized` refuses a folder that no mapping or `--archive-sha256` identifies, and a folder without int8 weights and their manifest.

The T1 files are rebuilt with `uv run --group baselines python -m pii_pseudonymizer.public_data data/test/`. The `score` command refuses T2-final.

On the reference laptop, this command builds the points on that CPU and times all three with the non-factorized scorer on T2-dev.

```sh
uv run dvc pull data/train/teacher-v1-kept-tokens.json.dvc data/test/t2-dev.jsonl.dvc && uv run --group gliner2-tests python -m pii_pseudonymizer.o3_curve build published models/o3/gliner2-pii && uv run --group gliner2-tests python -m pii_pseudonymizer.o3_curve score models/o3/gliner2-pii data/test/t2-dev.jsonl --shared-scorer
```

The rows go to `results/results.csv`, `results/recall_per_type.csv` and `results/summary.md`. The CSVs record the CPU and `span_scorer` in the `cpu` and `runtime` columns. The shared-scorer model names end in `-shared-scorer`, so both modes can be saved for the same CPU. Pass `--shared-scorer` to `table` or `plot` to select those rows.

## SPY, legal and medical texts (17 December 2026)

An out-of-distribution check, outside the SMART goals. SPY ([Savkin et al., 2025](https://aclanthology.org/2025.naacl-srw.23/), `mks-logic/SPY` at revision `093be5a`, CC BY 4.0) holds English legal questions and medical consultations with seven types: name, address, e-mail, phone number, ID number, URL and user name. None of our models was trained, tuned or selected on it. We wrote the protocol before computing any score.

- **Data.** The placeholders are filled with Faker 40.83.0, seed 42, as the dataset's own loading script does (`build_spy.py`). The counts equal the dataset card (27,371 legal and 31,423 medical values). We score 1,000 texts per domain drawn with seed 42 (`sample.py`), 13,397 values in all. SHA-256 of the samples: legal `d5fa3802…`, medical `2af11a87…`.
- **Systems.** Each with the labels and cutoff it has elsewhere in this repository, models alone, without our regex rules. Nothing is tuned on SPY.
- **Metrics.** Strict recall and character precision, as in [evaluation.md](evaluation.md), pooled over both domains. Also the span-level F1 of the GLiNER2-PII report (exact boundaries and type after mapping each system's labels to the seven types), to check our set-up against theirs.

| System | Legal | Medical | Both domains | Character precision | Span F1 |
|---|---:|---:|---:|---:|---:|
| OpenAI Privacy Filter | 85.63% | 84.84% | 11,417/13,397 (85.22%) | 42.34% | 0.354 |
| Teacher v2 (float32) | 77.86% | 78.08% | 10,446/13,397 (77.97%) | 39.32% | 0.453 |
| GLiNER2-PII as published | 76.35% | 75.76% | 10,188/13,397 (76.05%) | 40.10% | 0.475 |
| Delivered student int8 | 73.44% | 74.37% | 9,903/13,397 (73.92%) | 39.70% | 0.397 |
| Gold-label control int8 | 69.76% | 69.59% | 9,334/13,397 (69.67%) | 39.79% | 0.384 |
| Presidio | 62.52% | 61.74% | 8,322/13,397 (62.12%) | 35.27% | 0.296 |

- Our set-up gives the published model an average F1 of 0.475, against 0.471 in the GLiNER2-PII report, and OpenAI Privacy Filter 0.354 against 0.373 (we use the transformers pipeline, not OpenAI's decoder).
- The student keeps 94.8% of teacher v2's protected values and 97.2% of the published model's. 95% bootstrap intervals over texts, on the average of the two domains, for the student's strict recall minus: published −2.9 to −1.5 points, teacher v2 −4.7 to −3.5, control +3.6 to +4.8.
- 1,913 values (14%) are URLs. Neither the published model's 42 labels nor our 31 include a URL label, while OpenAI Privacy Filter and Presidio have one. Without URLs, the student protects 86.2% and OpenAI Privacy Filter 87.6%.
- Character precision is about 40% for every model, because SPY marks only the writer's own identifiers, not the other people named in the text.

[Scores](../results/spy/results.json)

```sh
uv run --no-project --with faker==40.83.0 python scripts/diagnostics/spy/build_spy.py <SPY download> spy/texts
python scripts/diagnostics/spy/sample.py spy/texts spy/sample
for system in published teacher-v2 student control presidio privacy-filter; do
  for domain in legal medical; do
    PYTHONPATH=src uv run --group baselines python scripts/diagnostics/spy/predict.py "$system" \
      "spy/sample/$domain.jsonl" "spy/preds/$system/$domain.jsonl" \
      --teacher-v2 <unpacked teacher v2> --student models/student/student-distilled-int8 \
      --control <control int8 folder>
  done
done
python scripts/diagnostics/spy/score.py spy/sample spy/preds spy/results.json
```

The scorer needs both domains for every system folder in `spy/preds`. Compare `spy/results.json` with `results/spy/results.json`.

## O4 leaks and restoration

On 7 December 2026, GLiNER2-PII and the delivered student, each with the app
rules, detected 100/100 planted IDs and had zero app leaks across the backend,
LLM and Sentry captures. GLiNER2-PII restored 112/112 intact placeholders, and
the delivered student restored 111/111. [O4 run results](../results/o4.md)

## O4 response corruptions and failures

| Measure | Count |
|---|---:|
| Corruptions injected | 9 |
| Corruptions flagged and shown unchanged | 9 |
| Failures with a visible error | 6 |
| Backend calls across the six failure cases | 0 |

```sh
uv run pytest -q \
  tests/test_app.py::test_response_corruption_is_shown_with_a_warning \
  tests/test_app.py::test_nothing_is_sent_when_the_engine_fails \
  tests/test_app.py::test_nothing_is_sent_when_a_file_is_skipped_or_unreadable
```
