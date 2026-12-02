# Teacher search

The search selected `v2-aug-run2-e1` with ordered `POLICY31` at 0.40 for distillation and the 7 December demo. It missed the public recall floor at stage 1 and passed all five development gates under the disclosed Amendment 8 exception. The old development bar would have rejected it. [Current teacher](teacher.md) · [Result archive](../results/teacher-v2/README.md) · NoeBerdoz/tsm-machledata-anonymizer#128

T2-val and the 1,000-row public validation sample were tuning sets. Public validation came from the public training splits, held separate from the training rows. T2-dev informed the T2-val traps and the augmentation. T2-dev, T1 OpenPII-1M, the Swiss set and the supplemental T1 open-pii-masking-500k sample are development evidence, so their scores are optimistic. T2-final was reserved for the final evaluation and was never scored during this search.

Strict recall counts a gold span when the mask covers all its non-whitespace characters, regardless of the predicted label. Character precision counts correctly masked non-whitespace characters divided by all masked non-whitespace characters. After Amendment 2, T2-val counts pool realistic rows at weight 1 and planted variants at weight 1/3. Fractions below sometimes use weighted thirds so both numbers are integers. Public and development counts are unweighted. Selection used model-only scores, with regex plus model reported for comparison.

## Experiments in date order

### 28–30 November 2026 · Teacher v1 and the CPU diagnostics

The 28 November run fine-tuned published GLiNER2-PII for two epochs on the original 50,000 rows, using encoder and task-head learning rates of `1e-5` and `5e-4`. It supervised all 35 labels on every row. On 29 November, error analysis found that v1 lost 165 T2-dev spans that the published model covered and gained 71. CSV contributed 74 of the losses. The original subset also had 121 Swiss IBANs and no dotted Swiss-format dates among 35,424 OpenPII-1M dates. [V1 training and results](teacher.md#teacher-v1-history)

On 30 November, the CPU diagnostics distinguished the effects of prompts, cutoff, weights and source annotations. At 0.50 on T2-dev, published GLiNER2-PII with 42 prompts scored 959/1,080 recall and 12,064/13,072 precision. With the same 35 prompts as v1, it scored 980/1,080 at 12,293/14,063. V1 epoch 1 and epoch 2 scored 806/1,080 and 865/1,080 with 35 prompts at 0.50. V1 with the union of 54 prompt names reached 923/1,080 at 0.35 and 11,712/12,680 precision, still short of published recall. The union of the two models' decoded masks at 0.50 covered 1,030/1,080 at 12,775/14,128 precision. It gained recall while losing precision and required both models.

The source audit found 472 candidate spans with unannotated labels in 147/300 Gretel rows and 259 in 214/300 OpenPII-1M rows. These are detector hits rather than verified gold. The audit motivated source-aware supervision, which leaves unannotated labels out of the loss and keeps injected positives. The next experiment compared it with the old supervision under the same recipe and budget. [CPU diagnostics E0–E5](../results/teacher-v2/diagnosis-v1/report.md) · NoeBerdoz/tsm-machledata-anonymizer#129

### 30 November 2026 · WiSE-FT

Could interpolation between published weights and v1 preserve what the published model already finds? The first diagnostic mixed the matching 227 FP32 tensors at teacher weights λ = 0, 0.3, 0.5, 0.7 and 1 and scored 35 and 54 prompts at 0.50 on T2-dev, T1 and Swiss. Its strongest interior point on T2-dev, λ = 0.7 with 54 prompts, reached 937/1,080 at 11,639/12,969 precision. A separate 70-point T2-dev grid tested five λ values, two prompt sets and seven cutoffs. The best blend at the published precision floor was λ = 0.9 with 35 prompts at 0.40, covering 922/1,080 at 11,882/12,810.

Tuning-set verification tested 12 interpolation points on T2-val and public validation (λ = 0.7, 0.8 or 0.9, 35 or 54 prompts, cutoff 0.40 or 0.50). Its highest precision was 12,415/15,158 at λ = 0.9 with 54 prompts at 0.50, below the 18,173/21,949 floor. The blends were computed in memory from the published revision and the v1 final archive. No blend was eligible as a fallback. [Development grid](../results/teacher-v2/diagnosis-v1/wiseft_grid.json) · [Tuning grid](../results/teacher-v2/diagnosis-v1/wiseft-validation.md)

### 30 November 2026 · Round 1, one-epoch recipe screens

The four screens started from the same published revision and used the original 50,000 rows, seed 1, the same row order, and one epoch. `v1-legacy` and `v1-fixed` both used full fine-tuning at `1e-5` / `5e-4`. The legacy control supervised all 35 labels, while the fixed recipe used source-aware supervision. LoRA adapted the encoder attention query, key and value projections (rank 16, alpha 32, dropout 0.05, adapter rate `1e-4`), with fully trained task heads at `5e-4`. `low-lr` used full fine-tuning at `3e-6` / `3e-5`. Only final checkpoints were eligible.

| Screen, 35 prompts at 0.50 | Weighted T2-val strict recall | Weighted T2-val character precision | Public recall |
|---|---:|---:|---:|
| v1-legacy | 2,366/2,799 | 12,010/14,575 | 6,555/6,870 |
| v1-fixed | 823/933 | 37,391/47,945 | 6,441/6,870 |
| LoRA | 2,399/2,799 | 36,192/46,630 | 6,394/6,870 |
| low-lr | 2,591/2,799 | 38,693/51,644 | 6,465/6,870 |

All four missed the 18,173/21,949 precision floor at 0.50. No point passed all requirements in the sweep. The legacy screen cleared the precision floor at 0.60 and 0.65 but failed the format guard. The full run was held under Amendment 2. The 0.50 fixed screen had 1,583 weighted false-positive characters under `company` and 586 under `time`. These counts helped motivate a separate test of the prompt inventory. [Round 1](../results/teacher-v2/round1/round1-report.md)

### 30 November 2026 · Round 2, ordered POLICY31

The same checkpoints were scored on the same tuning sets with 31 prompts in `TARGETS` order. `POLICY31` omits `company`, `time`, `coordinates` and `swift_bic_code`. All 278 public gold spans of those types stayed in the denominator. This changed inference only.

The only qualifying point was `v1-fixed` at 0.40, with 849/933 weighted T2-val recall, 38,330/42,712 weighted precision and 6,246/6,870 public recall. At 0.40 LoRA reached 822/933 and 37,214/42,085 with 6,178/6,870 public recall, missing both floors. Low-lr reached 883/933 and 39,442/45,465 with 6,242/6,870 public recall, missing precision. Given the available budget and the possibility that LoRA or low-lr would need more updates, the team extended the comparison prospectively to two epochs. [Round 2](../results/teacher-v2/round2/round2-report.md)

### 30 November 2026 · Round 3, two-epoch runs

`v1-fixed`, LoRA and low-lr each trained from the published revision on the same 50,000 rows, with both end-of-epoch checkpoints eligible. Selection used the same tuning sets and ordered `POLICY31`. All six checkpoints failed to qualify at 0.50 or in the sweep. Representative model-only points at 0.40 were:

| Checkpoint | Weighted T2-val strict recall | Weighted T2-val character precision | Public recall |
|---|---:|---:|---:|
| v1-fixed epoch 2 | 2,546/2,799 | 38,386/42,192 | 6,166/6,870 |
| LoRA epoch 2 | 2,513/2,799 | 37,640/42,702 | 6,205/6,870 |
| low-lr epoch 1 | 2,639/2,799 | 39,327/44,992 | 6,231/6,870 |
| low-lr epoch 2 | 2,632/2,799 | 39,327/44,773 | 6,231/6,870 |

The team used the predeclared fallback and sent the original one-epoch `v1-fixed` screen at 0.40 to the development check. [Round 3](../results/teacher-v2/round3/round3-report.md)

### 1 December 2026 · The locked v1-fixed development check

The one-epoch `v1-fixed` screen with `POLICY31` at 0.40 scored 942/1,080 on T2-dev at 11,975/12,637 precision, 7,169/7,275 on T1 OpenPII-1M, and 5,137/5,614 on Swiss. **NO PROMOTION.** T2-dev recall and Swiss recall missed the old bars of 980/1,080 and 94%. The precision and T1 gates passed. The search then compared the two proposed union target forms under a new frozen rule. [Development check](../results/teacher-v2/t2-dev-check-v1-fixed/t2-dev-check.md)

### 1 December 2026 · Union M versus union P

Both forms paired published GLiNER2-PII (42 prompts) with v1 epoch 2 (35 prompts). M takes the union of their decoded masks at 0.50. P projects card labels onto the target labels, averages aligned span probabilities for the 24 covered targets, and uses v1 probabilities for the other 11. The tuning comparison reproduced both reference rows before measuring any form.

M at 0.50 reached 2,713/2,799 weighted T2-val recall and 6,601/6,870 public recall but missed the weighted precision floor with 40,285/49,274 versus 18,173/21,949. P at 0.50 covered 771/933 on T2-val. It missed overall recall, public recall and CSV recall. P at 0.45 missed the CSV floor alone. At 0.40 it covered 2,651/2,799 on T2-val and missed precision with 39,762/48,238. No point met all five floors, so M at 0.50 was the fallback target. Its cached predictions remain a historical comparison. [Reference check](../results/teacher-v2/union-form-reference-check/union-form.md) · [Union results](../results/teacher-v2/union-form/union-form.md)

### 1 December 2026 · Swiss diagnosis and data design

The development diagnosis asked why the locked screen missed Swiss and whether changed prompts or data could fix it. With the same weights and 35 prompts at 0.40, Swiss recall rose by 212 to 5,349/5,614, while T2-dev dropped to 941/1,080 at 11,943/13,536 precision. With `POLICY31` held fixed, the originally planned forms covered only 77 of the 141 net Swiss recoveries needed for the old gate. A retrospective score of the Round 3 checkpoints did not change their tuning-set verdict. Low-lr epoch 2, for example, reached 990/1,080 at 12,412/13,263 on T2-dev and still missed Swiss at 5,136/5,614. [Swiss diagnosis](../results/teacher-v2/diagnosis-swiss/report.md)

The team decided to retain the 50,000-row budget and replace 5,000 rows, 1,250 per language with the original 80/20 source balance. Per language, 750 replacements were new tables, 375 were key-value extracts and 125 were short prose. The generated formats used fresh schemas and contextual negatives, with dotted dates and Swiss identifier variants. The team dropped written-out dates and internal address line breaks from the first generator's planned mix. The source-aware `v1-fixed` recipe and 35 training labels carried over. The development evidence prompted the redesign, while the next epoch and cutoff would still be chosen on the tuning sets. [Augmentation implementation](../src/pii_anonymizer/augment_forms.py)

### 2 December 2026 · V2 run 1, augmented data over two epochs

The two-epoch L4 run used the v2 augmented subset and the source-aware `v1-fixed` recipe. Amendment 6 considered both epochs with `POLICY31`, initially at 0.50, then on the grid. Every point missed public recall. At 0.40, epoch 1 reached 2,477/2,799 weighted recall, 37,203/40,844 precision and 6,141/6,870 public recall. Epoch 2 reached 850/933, 38,417/42,671 and 6,145/6,870, with CSV 389/459. **STOP before development scoring.** The team chose a single further run with the same data and one-epoch learning-rate decay. [V2 run 1 validation](../results/teacher-v2/v2-run1-stage1/candidate-report.md)

### 2 December 2026 · V2 run 2 and the validation diagnosis

The one-epoch L4 screen kept the training rows, seed, source-aware recipe and ordered prompts. At 0.40 it improved on run 1 with 2,566/2,799 weighted recall, 38,527/42,465 precision, 404/459 CSV and 92/102 plain text. Public recall of 6,214/6,870 was 22 short of the 6,236 required. It stopped under Amendment 7.

The tuning-set diagnosis found 57 name and address losses versus 15 gains against the Round 2 screen, and 266 public misses among the four omitted labels. On T2-val CSV, published GLiNER2-PII at 0.50 covered 421/459 weighted thirds. It covered 19 raw spans missed by v2, versus 12 v2-only. Three of the 19 were addresses where v2 covered just the house number. The input-length probe found zero spans outside the retained text. The team used these observations to design one additional data experiment under Amendment 8. [V2 run 2 validation](../results/teacher-v2/v2-run2-stage1/candidate-report.md) · [V2 diagnosis](../results/teacher-v2/diagnosis-v2/report.md)

### 2 December 2026 · V3, revised augmentation

V3 kept the 5,000 replacements, same recipe, one-epoch L4 schedule and inference grid. The data change retained original name, compound-address and written or partial date contexts, used same-source, same-language donors and generated wider 6–10-column tables with contextual negatives. The prelaunch audit found label noise in 1/150 generated rows versus 5/150 retained rows.

At 0.40, v3 reached 2,572/2,799 weighted recall, 38,530/42,450 precision and 399/459 CSV. It cleared both extra replacement bars but covered 6,213/6,870 public spans, still short of 6,236. Against v2 run 2 it gained 78 public protections and lost 79. **STOP before development scoring.** Neither candidate passed stage 1. The team used the predeclared exception for v2 run 2. [V3 validation](../results/teacher-v2/v3-stage1/candidate-report.md) · [Exception record](../results/teacher-v2/amendment-8-exception/amendment-8-exception.json)

### 2 December 2026 · V2 run 2 stage 2 and promotion

Only the v2 run 2 archive at the locked `POLICY31` and 0.40 point advanced. All five model-only development gates passed. The old bar failed on overall Swiss recall.

| Gate | Measured | Amendment 6 floor | Old floor |
|---|---:|---:|---:|
| T2-dev strict recall | 991/1,080 | 959/1,080 | 980/1,080 |
| T2-dev character precision | 12,417/12,990 | 12,064/13,072 | 12,064/13,072 |
| T1 OpenPII-1M recall | 7,172/7,275 | 6,851/7,275 | 95% |
| Swiss-set recall | 5,122/5,614 | 4,625/5,614 | 94% |
| Swiss AVS/IBAN/PHONE recall | 715/781 | 697/781 | — |
| Verdict | | **PROMOTE** | **NO PROMOTION** |

V2 gained 32 T2-dev spans over published GLiNER2-PII and 126 over teacher v1. M covered 39 more spans than v2 on T2-dev, with lower precision (12,775/14,128). V2 also covered 729 more Swiss spans than published GLiNER2-PII. Those trade-offs, the binding stage 2 result and the lack of a v3 gain closed the search. [Stage 2 results](../results/teacher-v2/stage2-v2-run2/v2-promotion.md)

## Selection protocol

The team wrote each rule before the scores it selected on. Later amendments used evidence from earlier experiments and did not revise their verdicts. Amendment 8 is the disclosed exception to stage 1 eligibility.

| Date and amendment | What the team decided and why |
|---|---|
| 30 November · Initial rule | Keep the original 50,000 rows for four matched one-epoch screens. Select final checkpoints on T2-val and the public sample, model only, 35 prompts at 0.50. Require at least published-42 T2-val precision and 95% of v1 public recall. Rank by T2-val recall, then higher precision and fewer published-model losses within two spans of the best. Sweep 0.40–0.60 by 0.05 only if no point passes at 0.50. |
| 30 November, 12:00 UTC · Amendment 1 | Freeze the rebuilt T2-val and weight realistic rows by 1 and planted variants by 1/3. Initially rank by the equal average of realistic and template-weighted planted recall. Compare precision with published-42 under the same weights. Flag a CSV or plain-text decline of more than 3 points against `v1-fixed`. |
| 30 November, about 12:40 UTC · Amendment 2 | Reference-only scores showed that the 35-prompt inventory overmasked on T2-val, and the equal average over-weighted planted Swiss identifiers. Use pooled weighted recall, require v1's weighted precision (18,173/21,949) and public recall of at least 10,393/11,450, and exclude a loss over 3 points on either format slice. Sweep through 0.65. Within 2/933 of the best, prefer higher precision, fewer weighted losses against published-42, threshold nearest 0.50 and declared recipe order. The old development bar was 980/1,080 recall, 12,064/13,072 precision, T1 ≥ 95% and Swiss ≥ 94%. |
| 30 November, about 18:15 UTC · Amendment 3 | After Round 1's false-positive analysis, test ordered `POLICY31` on the same weights and tuning sets. Use the higher of published-42 and v1-31 precision, and 95% of the higher of v1-35 and v1-31 public recall. These yield 18,931/21,100 and 10,393/11,450. Compare CSV and plain text with the 31-prompt fixed screen at 0.50, keeping the same 3-point limit. Keep the ranking and grid. The rule allowed one two-epoch run and one development check with the old bars. |
| 30 November, about 20:00 UTC · Amendment 4 | The team expanded the full-run comparison because one epoch can favor fast learners. Score both epochs of the three source-aware recipes. Reproduce the original reference scores and freeze the slice references at 314/459 CSV and 89/102 plain text. Keep the same thresholds and ranking, preferring earlier epoch before recipe order at the last tie. If no epoch qualifies, the locked Round 2 winner gets the sole development promotion check. |
| 1 December, about 15:50 UTC · Amendment 5 | Verify published-42 and v1-35 first. Compare M and P on both tuning sets, at 0.50 then over the same grid if needed. Require T2-val recall strictly above 2,441/2,799, precision ≥ 18,173/21,949, public recall ≥ 10,393/11,450, CSV ≥ 40,723/45,900 and plain text ≥ 4,247/5,100. After recall, precision, losses and distance to 0.50, prefer M and then the lower threshold. If neither qualifies, keep M at 0.50 and disclose the failure. |
| 1 December, about 23:40 CET · Amendment 6 | Freeze the augmented data strategy and train for two epochs. Stage 1 uses the Amendment 4 references and floors (weighted precision ≥ 18,931/21,100, public recall ≥ 10,393/11,450, CSV ≥ 30,023/45,900 and plain text ≥ 4,297/5,100), `POLICY31`, 0.50 first and the existing sweep and ranking. After the earlier-epoch tie-break, prefer the lower threshold. Lock the eligible epoch, prompts and cutoff before development scoring. Stage 2 requires all five gates in the promotion table and reports the old verdict alongside. The gates require published parity on T2-dev and allow measured T1 and Swiss headroom above published recall. Allow one further run and keep M as fallback if no candidate is promoted. |
| 2 December, about 11:20 CET · Amendment 7 | Before v2 run 2 trained, shorten linear decay to one epoch and make only its final archive eligible. Keep the same data, recipe, stage 1 floors and stage 2 gates. The first run and the 10,000-row milestone are comparison or provenance only. As a capacity measure before scoring, authorize `europe-west3`, `us-east4` and `us-west1` in addition to the existing regions. |
| 2 December, about 14:30 CET · Amendment 8 | After v2's stage 1 miss and before any v3 score or v2 run 2 development score, freeze one v3 run. Keep the four validation floors and also require at least 2,560/2,799 weighted recall and 390/459 CSV at its selected point. If v3 fails or misses the deadline, send v2 run 2 at 0.40 to stage 2 under the exception. Public recall still counts as a stage 1 miss. M also missed its own precision floor, and v2 produced 3,938/3 weighted false-positive characters on T2-val versus 8,989/3 for M. Run stage 2 once with all five gates binding. If it fails, use M for distillation and v1 for the demo. |

The scoring commands, archive checks and lock procedure are documented in [T2-val](t2-val.md#teacher-v2-selection). The recorded stage 1 and stage 2 outputs are linked below.

## Artefacts

### Training and evaluation data

| Data | Pointer or rebuild source | Identity |
|---|---|---|
| Original 50,000 training rows · v1 and Rounds 1–3 | [DVC pointer](../data/train/teacher-v1.jsonl.dvc) | MD5 `6bd031a7829dc8913c41b4a21d889c11` |
| V2 augmented 50,000 training rows · runs 1 and 2 | [DVC pointer](../data/train/teacher-v2-aug.jsonl.dvc) | MD5 `4a131158bdd933649e08f663bb65650b` |
| V2 donor and rendering provenance | [DVC pointer](../data/train/teacher-v2-aug.donors.json.dvc) | MD5 `444cd8c30e8c1d12192fc1c3d9e99034` |
| V3 augmented 50,000 training rows | [DVC pointer](../data/train/teacher-v3-aug.jsonl.dvc) | MD5 `ad1a604ce1e6f36b53419c5182f6f4e4` |
| V3 donor and rendering provenance | [DVC pointer](../data/train/teacher-v3-aug.donors.json.dvc) | MD5 `e22ab58af7d259600db273559c5b5c35` |
| T2-val compiled tuning set | [DVC pointer](../data/val/t2-val.jsonl.dvc) | MD5 `9ffcdf5f4ef574c4963536f7cf75b076`, SHA-256 `b670643cabc208a7d26634fbce15096c8c3daf43dfcfcfd5cb033937e769e8ca` |
| T2-val sources and attachments | [DVC pointer](../data/val/t2-val.dvc) | DVC directory MD5 `c260299ca6826f2aea6e272d90a257af.dir` |
| Public tuning sample | [DVC pointer](../data/test/teacher-public-val.jsonl.dvc) | MD5 `681a0e2a985444a2b7133b6a412291b1`, SHA-256 `6c9cb1393281a8ed8fc54b0bcaeab394f7338de181946288d170507a914a22bd` |
| T2-dev | [DVC pointer](../data/test/t2-dev.jsonl.dvc) | MD5 `baa07967eb52eb423a38297fa5552fc6`, SHA-256 `17449f078944484aa328a3379995d6240363a4e5435d5be738752dee3d02595a` |
| T1 OpenPII-1M | [Public data builder](teacher.md#the-training-subset) | SHA-256 `435e3d8321c53f8a5dc1c506eb9c096bfbd3227df3ff7a873f5012c4dbc6ffca` |
| T1 open-pii-masking-500k | [Public data builder](teacher.md#the-training-subset) | SHA-256 `c6b58c6a5e979c1f3ec7032d40fb0572d8763d16216f1cf2394a981eca313e3b` |
| Swiss set | [Swiss data builder](swiss-identifiers.md) | SHA-256 `1b644b1f5518fd79d852710751e06e7cd9bc6bafd49e32811d9b2767d991cb9e` |
| Historical union M cache | [DVC pointer](../data/train/teacher-v1-union-targets.sqlite.dvc) | MD5 `6dfb7c113658dd5da4c7bdef58cf0eed` |

### Models and checkpoints

Published GLiNER2-PII used `fastino/gliner2-privacy-filter-PII-multi` at revision `1cb4166094dc58fa8d836429f060d6c95f62b495`. WiSE-FT, M and P used that revision and the v1 final archive as inputs. They produced no separate model archive.

Each training record identifies its input data and checkpoint bytes. The v1 and promoted v2 archives have DVC pointers. For other checkpoints the training record is the repository pointer to their exact SHA-256 and training run.

| Run | Archive | SHA-256 | Provenance |
|---|---|---|---|
| Teacher v1 epoch 1 | [`epoch-1.tar.gz`](../models/teacher-v1/epoch-1.tar.gz.dvc) | `bb3ba5d0a110a2f469e19ba3639aa837e04cebf8da64d80d45fb68223382929e` | [Training record](../models/teacher-v1/training.json) |
| Teacher v1 epoch 2 | [`model.tar.gz`](../models/teacher-v1/model.tar.gz.dvc) | `5911bc56afd95c3884401550ceee1deb39cb8f088ddab598518a015b503bc65b` | [Training record](../models/teacher-v1/training.json) |
| Rounds 1–2 · v1-legacy | `rows-10000.tar.gz` | `a81881a6a56ed7581b230d4b45cefdae833da1a2192e7a3f2272f01cfbff833a` | [Training record](../results/teacher-v2/round1/training-v1-legacy.json) |
| Rounds 1–2 · v1-legacy | `model.tar.gz` | `b67277dc666de3828f569721c4d1bd664e8e849db3c98eb2c717afb9244e1057` | [Training record](../results/teacher-v2/round1/training-v1-legacy.json) |
| Rounds 1–2 · v1-fixed | `rows-10000.tar.gz` | `c3e6b9fb474d41474837eb9f1cfc84532b6a5b9612cfdecb61e525e310f5cb47` | [Training record](../results/teacher-v2/round1/training-v1-fixed.json) |
| Rounds 1–2 · v1-fixed | `model.tar.gz` | `6a6a0a9d20570ae04520c89959c5241b157859ae7ce0235b4d08672e8db476f7` | [Training record](../results/teacher-v2/round1/training-v1-fixed.json) |
| Rounds 1–2 · lora | `rows-10000.tar.gz` | `fc2b33a1576c36029dd6145d3f9cbcdc7a080252876ba17a50d03c589c532fd8` | [Training record](../results/teacher-v2/round1/training-lora.json) |
| Rounds 1–2 · lora | `model.tar.gz` | `cd577fd9aa5c506b339eca4b2ce620a0f773a8286b1d15a37d29942ca61f3dfd` | [Training record](../results/teacher-v2/round1/training-lora.json) |
| Rounds 1–2 · low-lr | `rows-10000.tar.gz` | `5a2ea6ac536a5615d6d10220f4c4e7bf3f953a98d672d2077b77ba39c8f8782d` | [Training record](../results/teacher-v2/round1/training-low-lr.json) |
| Rounds 1–2 · low-lr | `model.tar.gz` | `d54615e696548f6af1cc7d74a11bc2a47e2d67c8ffa58d4319f768d1a2c554b1` | [Training record](../results/teacher-v2/round1/training-low-lr.json) |
| Round 3 · v1-fixed | `epoch-1.tar.gz` | `5fd9eae76698921b69dd2d1094fbacd7fa4e32f46a4a5a74f94d239ea498586a` | [Training record](../results/teacher-v2/round3/training-v1-fixed.json) |
| Round 3 · v1-fixed | `model.tar.gz` | `8e94cf14195d0c31299e65bc7aecdb7fd00f7ad2fbd6cbe387697660f8cab2f8` | [Training record](../results/teacher-v2/round3/training-v1-fixed.json) |
| Round 3 · lora | `epoch-1.tar.gz` | `d63769c7c2710ddc92469b84f9872624ade27db94e070ce6a80dfff0a5d8496f` | [Training record](../results/teacher-v2/round3/training-lora.json) |
| Round 3 · lora | `model.tar.gz` | `078dc1ca063975e352670dbf90ffc57c0ec10b4f578513cb95f343103e796ca9` | [Training record](../results/teacher-v2/round3/training-lora.json) |
| Round 3 · low-lr | `epoch-1.tar.gz` | `ba0fddecf8251da9d3fcfb47eccb4c95cb6d0e1223a9d7295b81440e33ba4a45` | [Training record](../results/teacher-v2/round3/training-low-lr.json) |
| Round 3 · low-lr | `model.tar.gz` | `9b2e33667d16ead8266faac19ca25feff841b226fa9d69a7a460b0fbdb80d6ab` | [Training record](../results/teacher-v2/round3/training-low-lr.json) |
| V2 run 1 | `epoch-1.tar.gz` | `3d87a23fde0b1b1b2eb8fd8ec617958bbe55f101cf46baf4e256244570b442bb` | [Training record](../results/teacher-v2/v2-run1-stage1/training.json) |
| V2 run 1 | `model.tar.gz` | `cf97641f9f4c2a8b51279c4eb7a1fd050a07f7ede0d66da7c612e7a840e430f7` | [Training record](../results/teacher-v2/v2-run1-stage1/training.json) |
| V2 run 2 | [`rows-10000.tar.gz`](../models/teacher-v2/rows-10000.tar.gz.dvc) | `3bccd464f805fdd515d0b622de0c0d1aa578fe6b942ad9c3f1d93181d32c5d09` | [Training record](../models/teacher-v2/training.json) |
| V2 run 2 | [`model.tar.gz`](../models/teacher-v2/model.tar.gz.dvc) | `425c8d1aee865a906ff309ea766fa7ce51443ce4bd8d0e2a193694f40476b712` | [Training record](../models/teacher-v2/training.json) |
| V3 | `rows-10000.tar.gz` | `b3d71ee58eb47fe501d6e93fdf71b74cff11f63e5da6eab7cbd10254f88381a2` | [Training record](../results/teacher-v2/v3-stage1/training.json) |
| V3 | `model.tar.gz` | `e738459db84f7b8469e8407e7cbfd31727a8b9a933c9b6d05551ef98f6ae46f9` | [Training record](../results/teacher-v2/v3-stage1/training.json) |

### Reports

| Experiment | Markdown | JSON |
|---|---|---|
| V1 diagnostics and development WiSE-FT | [Report](../results/teacher-v2/diagnosis-v1/report.md) | [Supporting files](../results/teacher-v2/diagnosis-v1/) |
| WiSE-FT tuning verification | [Report](../results/teacher-v2/diagnosis-v1/wiseft-validation.md) | — |
| Round 1 | [Report](../results/teacher-v2/round1/round1-report.md) | [Record](../results/teacher-v2/round1/round1-report.json) |
| Round 1 screen report copy | [Report](../results/teacher-v2/round1/screen-report.md) | [Record](../results/teacher-v2/round1/screen-report.json) |
| Round 2 | [Report](../results/teacher-v2/round2/round2-report.md) | [Record](../results/teacher-v2/round2/round2-report.json) |
| Round 3 | [Report](../results/teacher-v2/round3/round3-report.md) | [Record](../results/teacher-v2/round3/round3-report.json) |
| V1-fixed development check | [Report](../results/teacher-v2/t2-dev-check-v1-fixed/t2-dev-check.md) | [Record](../results/teacher-v2/t2-dev-check-v1-fixed/t2-dev-check.json) |
| Reproduced development check | [Report](../results/teacher-v2/t2-dev-check-v1-fixed/reproduction/t2-dev-check.md) | [Record](../results/teacher-v2/t2-dev-check-v1-fixed/reproduction/t2-dev-check.json) |
| Union reference verification | [Report](../results/teacher-v2/union-form-reference-check/union-form.md) | [Record](../results/teacher-v2/union-form-reference-check/union-form.json) |
| Union form comparison | [Report](../results/teacher-v2/union-form/union-form.md) | [Record](../results/teacher-v2/union-form/union-form.json) |
| Swiss diagnosis | [Report](../results/teacher-v2/diagnosis-swiss/report.md) | [Record](../results/teacher-v2/diagnosis-swiss/breakdown.json) · [Supporting files](../results/teacher-v2/diagnosis-swiss/) |
| V2 run 1 stage 1 | [Report](../results/teacher-v2/v2-run1-stage1/candidate-report.md) | [Record](../results/teacher-v2/v2-run1-stage1/candidate-report.json) |
| V2 run 2 stage 1 | [Report](../results/teacher-v2/v2-run2-stage1/candidate-report.md) | [Record](../results/teacher-v2/v2-run2-stage1/candidate-report.json) |
| V2 validation diagnosis | [Report](../results/teacher-v2/diagnosis-v2/report.md) | [Supporting files](../results/teacher-v2/diagnosis-v2/) |
| V3 stage 1 | [Report](../results/teacher-v2/v3-stage1/candidate-report.md) | [Record](../results/teacher-v2/v3-stage1/candidate-report.json) |
| Amendment 8 exception lock | — | [Record](../results/teacher-v2/amendment-8-exception/amendment-8-exception.json) |
| V2 run 2 stage 2 | [Report](../results/teacher-v2/stage2-v2-run2/v2-promotion.md) | [Record](../results/teacher-v2/stage2-v2-run2/v2-promotion.json) |

The [archive index](../results/teacher-v2/README.md) describes the path rewrites and the original lock digest.
