# CPU diagnostics for teacher v1

All measurements use the local GLiNER2 2.1.0 and PyTorch 2.15.0 on the Mac CPU, with all 18 logical threads available to PyTorch intra-op work and one inter-op thread. The runs use the project detector and `metrics.score` through the same detection dispatch as `evaluate.py`. Counts are protected gold entities over all gold entities and correctly masked non-whitespace characters over all masked non-whitespace characters.

## Rerun commands

Run from the worktree root. `set -e -o pipefail` stops the sequence if an anchor or interpolation check fails. Raw counts, per-type counts, and timings are in `diag-out/E*.json` and `diag-out/E*.log`.

```sh
mkdir -p diag-out
set -e -o pipefail
export HF_HUB_OFFLINE=1 TEACHER_V1_DIR=teacher-v1 TEACHER_V1_EPOCH_1_DIR=teacher-v1-epoch-1
.venv/bin/python results/teacher-v2/diagnosis-v1/teacher_v1_cpu.py E0 2>&1 | tee diag-out/E0.log
.venv/bin/python results/teacher-v2/diagnosis-v1/teacher_v1_cpu.py E1 2>&1 | tee diag-out/E1.log
.venv/bin/python results/teacher-v2/diagnosis-v1/teacher_v1_cpu.py E2 2>&1 | tee diag-out/E2.log
.venv/bin/python results/teacher-v2/diagnosis-v1/teacher_v1_cpu.py E3 2>&1 | tee diag-out/E3.log
.venv/bin/python results/teacher-v2/diagnosis-v1/teacher_v1_cpu.py E4 2>&1 | tee diag-out/E4.log
.venv/bin/python results/teacher-v2/diagnosis-v1/teacher_v1_cpu.py E5 2>&1 | tee diag-out/E5.log
```

## E0 — Anchor on T2-dev

Wall time 48.2s, including model load.

T2-dev SHA-256 `17449f078944484aa328a3379995d6240363a4e5435d5be738752dee3d02595a`. All three recall anchors and both specified precision anchors reproduced.

| Weights | Prompts | Strict recall | Char precision | Inference |
| --- | --- | --- | --- | --- |
| GLiNER2-PII | 42 | 959/1,080 (88.80%) | 12,064/13,072 (92.29%) | 11.7s |
| Teacher v1 | 35 | 865/1,080 (80.09%) | 11,304/11,964 (94.48%) | 10.9s |
| Teacher epoch 1 | 35 | 806/1,080 (74.63%) | 10,301/10,785 (95.51%) | 10.7s |

## E1 — Label prompts on T2-dev

Wall time 77.6s, including model load.

Threshold 0.50. The ordered union uses the card order first, then the missing target prompts in `TARGETS` order. The labels below are gold labels for strict recall.

Measured prompt counts are card 42, targets 35, union 54.

| Metric / gold type | Published 42 | Published 35 | Published 54 | Teacher 42 | Teacher 35 | Teacher 54 |
| --- | --- | --- | --- | --- | --- | --- |
| Overall strict recall | 959/1,080 (88.80%) | 980/1,080 (90.74%) | 978/1,080 (90.56%) | 808/1,080 (74.81%) | 865/1,080 (80.09%) | 884/1,080 (81.85%) |
| Overall char precision | 12,064/13,072 (92.29%) | 12,293/14,063 (87.41%) | 12,215/14,009 (87.19%) | 10,967/11,470 (95.61%) | 11,304/11,964 (94.48%) | 11,293/12,094 (93.38%) |
| Inference time | 11.7s | 10.9s | 12.5s | 11.6s | 10.7s | 12.4s |
| `AVS` recall | — | — | — | — | 83/84 (98.81%) | 82/84 (97.62%) |
| `IBAN` recall | — | — | — | — | 53/72 (73.61%) | 48/72 (66.67%) |
| `PHONE` recall | — | — | — | — | 93/104 (89.42%) | 92/104 (88.46%) |
| `account_id` recall | — | — | — | — | 13/28 (46.43%) | 9/28 (32.14%) |
| `age` recall | — | — | — | — | 1/3 (33.33%) | 1/3 (33.33%) |
| `api_key` recall | — | — | — | — | 1/2 (50.00%) | 1/2 (50.00%) |
| `city` recall | — | — | — | — | 57/76 (75.00%) | 55/76 (72.37%) |
| `date` recall | — | — | — | — | 62/86 (72.09%) | 60/86 (69.77%) |
| `email` recall | — | — | — | — | 78/79 (98.73%) | 79/79 (100.00%) |
| `employee_id` recall | — | — | — | — | 20/39 (51.28%) | 22/39 (56.41%) |
| `first_name` recall | — | — | — | — | 25/44 (56.82%) | 37/44 (84.09%) |
| `full_name` recall | — | — | — | — | 197/210 (93.81%) | 206/210 (98.10%) |
| `gender` recall | — | — | — | — | 3/3 (100.00%) | 2/3 (66.67%) |
| `government_id` recall | — | — | — | — | 0/1 (0.00%) | 1/1 (100.00%) |
| `ip_address` recall | — | — | — | — | 8/10 (80.00%) | 9/10 (90.00%) |
| `last_name` recall | — | — | — | — | 26/45 (57.78%) | 37/45 (82.22%) |
| `passport_number` recall | — | — | — | — | 1/1 (100.00%) | 1/1 (100.00%) |
| `password` recall | — | — | — | — | 6/6 (100.00%) | 6/6 (100.00%) |
| `pin` recall | — | — | — | — | 2/2 (100.00%) | 2/2 (100.00%) |
| `postal_code` recall | — | — | — | — | 51/58 (87.93%) | 50/58 (86.21%) |
| `sex` recall | — | — | — | — | 5/5 (100.00%) | 5/5 (100.00%) |
| `street_address` recall | — | — | — | — | 54/57 (94.74%) | 54/57 (94.74%) |
| `tax_number` recall | — | — | — | — | 1/1 (100.00%) | 1/1 (100.00%) |
| `title` recall | — | — | — | — | 17/43 (39.53%) | 17/43 (39.53%) |
| `username` recall | — | — | — | — | 8/21 (38.10%) | 7/21 (33.33%) |

## E2 — Thresholds on T2-dev

Wall time 183.6s, including model load.

The highest-recall teacher setting that meets the exact E0 precision fraction is **Prompt union (54) at 0.35**, with 923/1,080 (85.46%) recall and 11,712/12,680 (92.37%) precision. The reference precision is 12,064/13,072 (92.29%).

| Weights | Prompts | Threshold | Strict recall | Char precision | Inference |
| --- | --- | --- | --- | --- | --- |
| GLiNER2-PII | Card (42) | 0.30 | 976/1,080 (90.37%) | 12,234/13,338 (91.72%) | 11.7s |
| GLiNER2-PII | Card (42) | 0.35 | 972/1,080 (90.00%) | 12,202/13,283 (91.86%) | 11.6s |
| GLiNER2-PII | Card (42) | 0.40 | 969/1,080 (89.72%) | 12,181/13,251 (91.93%) | 11.6s |
| GLiNER2-PII | Card (42) | 0.45 | 964/1,080 (89.26%) | 12,134/13,167 (92.15%) | 11.7s |
| GLiNER2-PII | Card (42) | 0.50 | 959/1,080 (88.80%) | 12,064/13,072 (92.29%) | 12.0s |
| Teacher v1 | Targets (35) | 0.30 | 916/1,080 (84.81%) | 11,852/12,669 (93.55%) | 11.0s |
| Teacher v1 | Targets (35) | 0.35 | 905/1,080 (83.80%) | 11,725/12,505 (93.76%) | 11.0s |
| Teacher v1 | Targets (35) | 0.40 | 898/1,080 (83.15%) | 11,661/12,398 (94.06%) | 10.8s |
| Teacher v1 | Targets (35) | 0.45 | 885/1,080 (81.94%) | 11,505/12,195 (94.34%) | 10.8s |
| Teacher v1 | Targets (35) | 0.50 | 865/1,080 (80.09%) | 11,304/11,964 (94.48%) | 10.8s |
| Teacher v1 | Prompt union (54) | 0.30 | 933/1,080 (86.39%) | 11,833/12,870 (91.94%) | 12.5s |
| Teacher v1 | Prompt union (54) | 0.35 | 923/1,080 (85.46%) | 11,712/12,680 (92.37%) | 12.5s |
| Teacher v1 | Prompt union (54) | 0.40 | 912/1,080 (84.44%) | 11,576/12,483 (92.73%) | 12.5s |
| Teacher v1 | Prompt union (54) | 0.45 | 900/1,080 (83.33%) | 11,468/12,315 (93.12%) | 12.5s |
| Teacher v1 | Prompt union (54) | 0.50 | 884/1,080 (81.85%) | 11,293/12,094 (93.38%) | 12.5s |

## E3 — Union of masks

Wall time 556.8s, including model load.

The project `UnionDetector` joins the published 42-prompt mask and teacher 35-prompt mask at threshold 0.50. The component rows come from the same pass.

Dataset hashes match the corresponding GLiNER2 rows in `results/results.csv`.

| Dataset | Mask | Texts | Strict recall | Char precision | Inference |
| --- | --- | --- | --- | --- | --- |
| t2-dev | GLiNER2-PII | 100 | 959/1,080 (88.80%) | 12,064/13,072 (92.29%) | 11.7s |
| t2-dev | Teacher v1 | 100 | 865/1,080 (80.09%) | 11,304/11,964 (94.48%) | 10.8s |
| t2-dev | Mask union | 100 | 1,030/1,080 (95.37%) | 12,775/14,128 (90.42%) | 22.5s |
| t1-openpii-1m | GLiNER2-PII | 1,000 | 5,867/7,275 (80.65%) | 62,990/64,128 (98.23%) | 105.2s |
| t1-openpii-1m | Teacher v1 | 1,000 | 7,211/7,275 (99.12%) | 71,673/71,954 (99.61%) | 96.1s |
| t1-openpii-1m | Mask union | 1,000 | 7,224/7,275 (99.30%) | 71,860/73,188 (98.19%) | 201.3s |
| t1-open-pii-500k | GLiNER2-PII | 1,000 | 1,901/2,324 (81.80%) | 19,453/20,108 (96.74%) | 86.1s |
| t1-open-pii-500k | Teacher v1 | 1,000 | 2,216/2,324 (95.35%) | 21,402/21,619 (99.00%) | 75.8s |
| t1-open-pii-500k | Mask union | 1,000 | 2,230/2,324 (95.96%) | 21,525/22,299 (96.53%) | 161.9s |
| t1-swiss | GLiNER2-PII | 634 | 4,393/5,614 (78.25%) | 54,118/60,405 (89.59%) | 84.7s |
| t1-swiss | Teacher v1 | 634 | 5,403/5,614 (96.24%) | 61,822/64,889 (95.27%) | 78.3s |
| t1-swiss | Mask union | 634 | 5,444/5,614 (96.97%) | 62,859/70,888 (88.67%) | 163.0s |

## E4 — Weight interpolation

Wall time 3121.3s, including model load.

The run uses the published loader, tokenizer, and architecture for each λ. The tensors are interpolated in memory. The sanity pass uses each endpoint’s E0 prompts because E1 measured that changing the published endpoint’s prompts changes its anchor count. The grid uses 35 and 54 prompts at threshold 0.50 for every λ.

State dictionaries contain 227 published and 227 teacher tensors, all FP32. They match by key, shape, and dtype. The loaded model has the same 227 keys.

- Sanity λ=0, Card (42) — 959/1,080 (88.80%) recall, 12,064/13,072 (92.29%) precision in 11.5s.
- Sanity λ=1, Targets (35) — 865/1,080 (80.09%) recall, 11,304/11,964 (94.48%) precision in 10.6s.

| λ | Dataset | 35 recall | 35 precision | 35 time | 54 recall | 54 precision | 54 time |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | t2-dev | 980/1,080 (90.74%) | 12,293/14,063 (87.41%) | 11.7s | 978/1,080 (90.56%) | 12,215/14,009 (87.19%) | 13.4s |
| 0 | t1-openpii-1m | 6,407/7,275 (88.07%) | 65,637/70,308 (93.36%) | 103.2s | 6,436/7,275 (88.47%) | 65,971/70,337 (93.79%) | 120.6s |
| 0 | t1-open-pii-500k | 2,085/2,324 (89.72%) | 20,412/22,183 (92.02%) | 83.6s | 2,073/2,324 (89.20%) | 20,381/21,876 (93.17%) | 102.8s |
| 0 | t1-swiss | 4,831/5,614 (86.05%) | 57,823/67,403 (85.79%) | 83.6s | 4,860/5,614 (86.57%) | 57,953/68,305 (84.84%) | 95.4s |
| 0.3 | t2-dev | 847/1,080 (78.43%) | 10,964/12,295 (89.17%) | 11.5s | 848/1,080 (78.52%) | 10,924/12,292 (88.87%) | 13.5s |
| 0.3 | t1-openpii-1m | 6,171/7,275 (84.82%) | 62,565/63,652 (98.29%) | 103.1s | 6,164/7,275 (84.73%) | 62,209/63,194 (98.44%) | 119.5s |
| 0.3 | t1-open-pii-500k | 1,881/2,324 (80.94%) | 18,462/18,879 (97.79%) | 83.1s | 1,945/2,324 (83.69%) | 18,973/19,379 (97.90%) | 101.9s |
| 0.3 | t1-swiss | 4,655/5,614 (82.92%) | 54,439/58,481 (93.09%) | 83.9s | 4,644/5,614 (82.72%) | 54,063/57,886 (93.40%) | 96.8s |
| 0.5 | t2-dev | 891/1,080 (82.50%) | 11,527/12,968 (88.89%) | 11.8s | 891/1,080 (82.50%) | 11,239/12,679 (88.64%) | 13.7s |
| 0.5 | t1-openpii-1m | 6,941/7,275 (95.41%) | 70,134/70,993 (98.79%) | 104.0s | 6,838/7,275 (93.99%) | 69,295/70,113 (98.83%) | 121.0s |
| 0.5 | t1-open-pii-500k | 2,171/2,324 (93.42%) | 21,098/21,533 (97.98%) | 83.7s | 2,163/2,324 (93.07%) | 21,078/21,488 (98.09%) | 103.6s |
| 0.5 | t1-swiss | 5,166/5,614 (92.02%) | 59,896/64,177 (93.33%) | 84.3s | 5,114/5,614 (91.09%) | 59,331/63,333 (93.68%) | 96.5s |
| 0.7 | t2-dev | 898/1,080 (83.15%) | 11,574/12,813 (90.33%) | 11.7s | 937/1,080 (86.76%) | 11,639/12,969 (89.74%) | 13.4s |
| 0.7 | t1-openpii-1m | 7,177/7,275 (98.65%) | 71,567/72,076 (99.29%) | 104.2s | 7,161/7,275 (98.43%) | 71,458/71,956 (99.31%) | 121.9s |
| 0.7 | t1-open-pii-500k | 2,249/2,324 (96.77%) | 21,591/21,833 (98.89%) | 85.9s | 2,262/2,324 (97.33%) | 21,673/21,909 (98.92%) | 104.8s |
| 0.7 | t1-swiss | 5,362/5,614 (95.51%) | 61,566/65,480 (94.02%) | 84.5s | 5,352/5,614 (95.33%) | 61,369/64,849 (94.63%) | 97.8s |
| 1 | t2-dev | 865/1,080 (80.09%) | 11,304/11,964 (94.48%) | 11.8s | 884/1,080 (81.85%) | 11,293/12,094 (93.38%) | 13.5s |
| 1 | t1-openpii-1m | 7,211/7,275 (99.12%) | 71,673/71,954 (99.61%) | 104.7s | 7,209/7,275 (99.09%) | 71,692/72,003 (99.57%) | 121.6s |
| 1 | t1-open-pii-500k | 2,216/2,324 (95.35%) | 21,402/21,619 (99.00%) | 84.9s | 2,220/2,324 (95.52%) | 21,430/21,664 (98.92%) | 105.3s |
| 1 | t1-swiss | 5,403/5,614 (96.24%) | 61,822/64,889 (95.27%) | 85.4s | 5,393/5,614 (96.06%) | 61,676/64,414 (95.75%) | 96.5s |

## E5 — Training supervision audit

Wall time 93.4s, including model load.

Sampled 300 rows per source without replacement using Python random seed 42. Each source’s annotation inventory comes from the mapped gold types observed across its full training subset. The published detector uses the 42 card prompts at 0.50. Output names map through `teacher_labels.LABELS` or stay unchanged when already canonical. The audit counts unique source-absent label and offset triples where `to_example` gives an empty list.

24 card prompts map into `TARGETS`. The remaining 18 have no mapping under those rules. “Unavailable” marks a target the card pass cannot test.

| Source | Source-absent target | Card coverage | Rows with a candidate | Candidate spans |
| --- | --- | --- | --- | --- |
| gretel-train | **Any** (10,000 source rows) | — | **147/300** | **472** |
| gretel-train | `age` | Unavailable | 0/300 | 0 |
| gretel-train | `building_number` | Unavailable | 0/300 | 0 |
| gretel-train | `city` | Mapped | 128/300 | 234 |
| gretel-train | `gender` | Unavailable | 0/300 | 0 |
| gretel-train | `government_id` | Mapped | 11/300 | 16 |
| gretel-train | `postal_code` | Mapped | 108/300 | 207 |
| gretel-train | `sex` | Unavailable | 0/300 | 0 |
| gretel-train | `tax_number` | Mapped | 13/300 | 15 |
| gretel-train | `title` | Unavailable | 0/300 | 0 |
| openpii-1m-train | **Any** (40,000 source rows) | — | **214/300** | **259** |
| openpii-1m-train | `account_id` | Mapped | 3/300 | 3 |
| openpii-1m-train | `api_key` | Mapped | 0/300 | 0 |
| openpii-1m-train | `bank_account` | Mapped | 4/300 | 4 |
| openpii-1m-train | `card_cvv` | Mapped | 2/300 | 3 |
| openpii-1m-train | `company` | Unavailable | 0/300 | 0 |
| openpii-1m-train | `coordinates` | Unavailable | 0/300 | 0 |
| openpii-1m-train | `employee_id` | Unavailable | 0/300 | 0 |
| openpii-1m-train | `full_name` | Mapped | 204/300 | 238 |
| openpii-1m-train | `iban` | Mapped | 1/300 | 1 |
| openpii-1m-train | `ip_address` | Mapped | 5/300 | 6 |
| openpii-1m-train | `password` | Mapped | 1/300 | 1 |
| openpii-1m-train | `pin` | Unavailable | 0/300 | 0 |
| openpii-1m-train | `routing_number` | Mapped | 1/300 | 1 |
| openpii-1m-train | `swift_bic_code` | Unavailable | 0/300 | 0 |
| openpii-1m-train | `time` | Unavailable | 0/300 | 0 |
| openpii-1m-train | `username` | Mapped | 2/300 | 2 |

The same published detector scores 62,990/64,128 (98.23%) char precision on T1 OpenPII-1M, 19,453/20,108 (96.74%) on T1 open-pii-500k, and 54,118/60,405 (89.59%) on the Swiss set (E3). Its false positives can inflate the audit counts. The T1 rates describe masked characters on other datasets and give context for the proxy.

## What this shows

- **Measured** With the same 35 prompts, published weights reach 980/1,080 (90.74%) against the teacher’s 865/1,080 (80.09%). The teacher’s 54 prompts raise its result to 884/1,080 (81.85%) at 11,293/12,094 (93.38%) precision.
- **Measured** The best teacher threshold at the published precision floor reaches 923/1,080 (85.46%) with 11,712/12,680 (92.37%) precision.
- **Measured** The two-model mask reaches 1,030/1,080 (95.37%) on T2-dev with 12,775/14,128 (90.42%) precision.
- **Measured** The strongest mixed checkpoint on T2-dev is λ=0.7 with Prompt union (54), 937/1,080 (86.76%) and 11,639/12,969 (89.74%) precision. The highest-recall grid cell at or above the published precision is λ=1, Prompt union (54), 884/1,080 (81.85%) and 11,293/12,094 (93.38%) precision.
- **Measured** The audit finds 472 candidate spans in 147/300 Gretel rows and 259 in 214/300 OpenPII-1M rows.
- **Inferred** The matched-prompt gap points to changes from fine-tuning. Incomplete annotation is one plausible contributor. The detector audit estimates exposure to contradictory negatives, and the causal contribution would require a training ablation.

## Reproduction status

All requested runs completed. The E0 and E4 sanity checks reproduced.

READY
