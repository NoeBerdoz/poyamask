# The teacher

`v2-aug-run2-e1` with ordered `POLICY31` at 0.40 is the teacher for distillation and the 7 December demo. It was promoted under Amendment 8 (NoeBerdoz/tsm-machledata-anonymizer#128). [Full teacher search](teacher-search.md) · [Amendments 6–8 scoring commands](t2-val.md#augmented-teacher-v2)

## What changed in v2 run 2

The 50,000-row subset kept 45,000 original rows and replaced 5,000 (4,000 OpenPII-1M and 1,000 Gretel) with 3,000 tables, 1,500 extracts and 500 short prose examples. The augmented subset is tracked by `data/train/teacher-v2-aug.jsonl.dvc` (MD5 `4a131158bdd933649e08f663bb65650b`).

V2 used [source-aware supervision](#schema-scoped-labels) over the 35 training labels. It trained for one epoch with linear learning-rate decay, compared with v1's two epochs. Only the end-of-epoch checkpoint was eligible. [Training record](../models/teacher-v2/training.json)

| Archive | Optimizer step | SHA-256 |
|---|---:|---|
| [`model.tar.gz`](../models/teacher-v2/model.tar.gz.dvc) | 6,233 | `425c8d1aee865a906ff309ea766fa7ce51443ce4bd8d0e2a193694f40476b712` |
| [`rows-10000.tar.gz`](../models/teacher-v2/rows-10000.tar.gz.dvc) | 1,247 | `3bccd464f805fdd515d0b622de0c0d1aa578fe6b942ad9c3f1d93181d32c5d09` |

## Operating point

`POLICY31` keeps the order of `TARGETS` and omits `company`, `time`, `swift_bic_code` and `coordinates`. None of the four has a matching prompt in the published 42 or a label in T2's annotation table after mapping the Swiss aliases. False positives from `company` and `time` motivated testing the shorter prompt list. At 0.50 on T2-val, for example, the 35-prompt `v1-fixed` screen produced 1,583 weighted false-positive characters under `company` and 586 under `time`. T2 excludes large-company names and T2-val includes non-personal clock times as traps. The omissions are a prompt choice, and values of these types can still be personal.

All 6,870 public-validation gold spans stayed in the denominator. Other prompts incidentally covered 12 of the 278 spans with omitted labels. Those labels account for 266 of the 656 misses.

| Omitted label | Public spans covered |
|---|---:|
| `company` | 2/208 |
| `time` | 3/57 |
| `swift_bic_code` | 5/9 |
| `coordinates` | 2/4 |

## Stage 1

V2 run 2 stopped under Amendment 7. Of the tested cutoffs, 0.40 had the highest public recall and missed the floor by 22 spans. It met the other three floors with weighted T2-val character precision of 38,527/42,465, CSV recall of 404/459 and plain-text recall of 92/102.

| Operating point | Missed floor | Measured | Minimum |
|---|---|---:|---:|
| V2 run 2, POLICY31 at 0.40 | Public strict recall | 6,214/6,870 | 6,236/6,870 |
| Union M at 0.50 | Weighted T2-val character precision | 40,285/49,274 | 18,173/21,949 |

V2 masked 3,938/3 weighted false-positive characters on T2-val, compared with M's 8,989/3. The published 42-prompt model's precision was 18,931/21,100. Amendment 8 was written before any development scores for the augmented candidates. It allowed v2 run 2 at 0.40 to proceed under an explicit exception if v3 failed to qualify, with all five promotion gates binding.

## V3 result

V3 preserved more original name, address and written-date contexts and generated wider tables. At 0.40 it gained 78 public spans and lost 79 against v2 run 2, effectively a tie (6,213/6,870 versus 6,214/6,870). It reached weighted T2-val recall of 2,572/2,799 and CSV recall of 399/459, clearing the extra Amendment 8 bars of 2,560/2,799 and 390/459 at that point. No point cleared all four stage 1 floors. V3 was never scored on T2-dev, T1 or Swiss.

## Stage 2

| Amendment 6 gates under the Amendment 8 exception | Old bar |
|---|---|
| **PROMOTE** | **NO PROMOTION** |

| Model-only gate | V2 run 2 | Amendment 6 floor | Old floor |
|---|---:|---:|---:|
| T2-dev strict recall | 991/1,080 | 959/1,080 pass | 980/1,080 pass |
| T2-dev character precision | 12,417/12,990 | 12,064/13,072 pass | 12,064/13,072 pass |
| T1 OpenPII-1M strict recall | 7,172/7,275 | 6,851/7,275 pass | 95% pass |
| Swiss-set strict recall | 5,122/5,614 | 4,625/5,614 pass | 94% fail |
| Swiss AVS, IBAN and phone strict recall | 715/781 | 697/781 pass | — |

V2 covered 32 more T2-dev spans than published GLiNER2-PII and 126 more than teacher v1. Union M covered 1,030/1,080 at a character precision of 12,775/14,128, compared with v2's 12,417/12,990. V1 remains the historical O1 reference, with 7,211/7,275 on T1 and 5,403/5,614 on Swiss.

T2-val and public validation are tuning sets. T2-dev, T1 and Swiss are development sets and their scores are optimistic. T2-final remains untouched and reserved for the final evaluation.

The [union M cache](distillation.md#union-targets) remains a historical comparison. The next pull request for NoeBerdoz/tsm-machledata-anonymizer#68 adds the v2 targets and updated loss contract.

## Teacher v1 history

NoeBerdoz/tsm-machledata-anonymizer#46 fine-tuned GLiNER2-PII (`fastino/gliner2-privacy-filter-PII-multi`) on our training data to get teacher v1. As published, GLiNER2-PII misses 1,408 of the 7,275 entities of T1 (80.65 % recall), mostly of types its model card has no label for (see [baselines.md](baselines.md)).

## The labels

GLiNER2 takes its labels as plain names, so the teacher can learn new ones. `src/pii_anonymizer/teacher_labels.py` gives every type of our training data one GLiNER2 label. Two rules:

- When the model card has a label with the same meaning, we keep it, so that the model starts from what it already knows.
- When it has none, we add a new label, named after the type. The new labels are in **bold** below.

### OpenPII-1M

The 19 types of its card, plus `TIME`, which open-pii-masking-500k also has.

| Type | Label | | Type | Label |
|---|---|---|---|---|
| `GIVENNAME` | `first_name` | | `CITY` | `city` |
| `SURNAME` | `last_name` | | `ZIPCODE` | `postal_code` |
| `TITLE` | **`title`** | | `EMAIL` | `email` |
| `AGE` | **`age`** | | `TELEPHONENUM` | `phone_number` |
| `SEX` | **`sex`** | | `IDCARDNUM` | `government_id` |
| `GENDER` | **`gender`** | | `SOCIALNUM` | `national_id_number` |
| `DATE` | **`date`** | | `PASSPORTNUM` | `passport_number` |
| `TIME` | **`time`** | | `DRIVERLICENSENUM` | `drivers_license_number` |
| `STREET` | `street_address` | | `TAXNUM` | `tax_number` |
| `BUILDINGNUM` | **`building_number`** | | `CREDITCARDNUMBER` | `card_number` |

### Gretel (`gretelai/synthetic_pii_finance_multilingual`)

The 29 types of its card.

| Type | Label | | Type | Label |
|---|---|---|---|---|
| `name` | `full_name` | | `iban` | `iban` |
| `first_name` | `first_name` | | `bban` | `bank_account` |
| `last_name` | `last_name` | | `bank_routing_number` | `routing_number` |
| `company` | **`company`** | | `swift_bic_code` | **`swift_bic_code`** |
| `date`, `date_of_birth`, `date_time` | **`date`** | | `credit_card_number` | `card_number` |
| `time` | **`time`** | | `credit_card_security_code` | `card_cvv` |
| `email` | `email` | | `account_pin` | **`pin`** |
| `phone_number` | `phone_number` | | `customer_id` | `account_id` |
| `street_address` | `street_address` | | `employee_id` | **`employee_id`** |
| `local_latlng` | **`coordinates`** | | `user_name` | `username` |
| `ssn` | `national_id_number` | | `password` | `password` |
| `passport_number` | `passport_number` | | `api_key` | `api_key` |
| `driver_license_number` | `drivers_license_number` | | `ipv4`, `ipv6` | `ip_address` |

### Swiss values

The values of `swiss_training.py` ([swiss-identifiers.md](swiss-identifiers.md)) keep the label of their kind: `AVS` is `national_id_number`, like `SOCIALNUM`, `PHONE` is `phone_number` and `IBAN` is `iban`. A Gretel `bban` that receives a Swiss IBAN becomes `iban`.

### Choices

- **One label for all dates.** OpenPII-1M labels every date `DATE`, birth dates included, while Gretel splits `date`, `date_of_birth` and `date_time`. With two labels, the same kind of birth date would be `date` in one dataset and `date_of_birth` in the other, so the model would learn two answers for one text. Our recall does not depend on the label (an entity counts when all its characters are masked), so one label loses nothing.
- **`building_number` apart from `street_address`.** OpenPII-1M labels the street and the house number as two entities. Giving them the same label would teach the model two touching spans of one type.
- **`IDCARDNUM` is `government_id` and `SOCIALNUM` is `national_id_number`**, as in the first cloud run ([cloud-training.md](cloud-training.md)).
- **`company` is kept in training.** It is the third type of Gretel by count, and GLiNER2-PII finds only 28 % of the company names of the Swiss set. A company name can identify a person, for example a one-person business.
- **The card labels without training data are dropped**, such as `address`, `person`, `country`, `card_expiry` or `access_token`. Teacher v1 uses all 35 labels of `TARGETS` at inference.

Of these 35 labels, 12 are new: `title`, `age`, `sex`, `gender`, `date`, `time`, `building_number`, `company`, `coordinates`, `swift_bic_code`, `pin` and `employee_id`.

## The training subset

`src/pii_anonymizer/teacher_data.py` writes `data/train/teacher-v1.jsonl`, versioned with DVC:

```sh
uv run --group baselines python -m pii_anonymizer.public_data data/test/
uv run python -m pii_anonymizer.swiss data/test/t1-openpii-1m.jsonl data/test/gretel-test-iban.jsonl data/test/t1-swiss.jsonl --seed 0
uv run --group baselines python -m pii_anonymizer.teacher_data data/train/teacher-v1.jsonl \
    --exclude data/test/t1-openpii-1m.jsonl --exclude data/test/t1-open-pii-500k.jsonl \
    --exclude data/test/gretel-test-iban.jsonl --exclude data/test/t1-swiss.jsonl \
    --exclude data/test/t2-dev.jsonl --exclude-manifest data/test/t2-final-holdout.json
```

The first two commands rebuild the T1 and Swiss test sets. `uv run dvc pull data/test/t2-dev.jsonl.dvc data/test/t2-final-holdout.json.dvc` gets T2-dev and the manifest of T2-final. The third command reads them to check that no training row is a test row. It reads T2-final only through its manifest, and refuses `t2-final.jsonl` itself.

| Source | Split | Rows | Per language (FR, DE, IT, EN) |
|---|---|---|---|
| OpenPII-1M | train | 40,000 | 10,000 |
| Gretel | train | 10,000 | 2,500 |

- **80 % OpenPII-1M, 20 % Gretel.** OpenPII-1M holds the types that GLiNER2-PII misses most (title, age, sex, gender). Gretel adds IBANs, company names and the document formats where GLiNER2-PII misses IBANs (SWIFT messages, XML). Its documents are about ten times longer, so its 10,000 documents weigh about as much text as the 40,000 OpenPII-1M rows.
- **Seed 1.** The rows are drawn with seed 1, sorted by uid (OpenPII-1M) or index (Gretel) first, so the draw does not depend on the file order. The test samples use seed 42 and come from the validation and test splits, so the splits already keep them apart. The Swiss values use seed 3, the training seed of `swiss_training.py`: seeds 0, 1 and 2 are kept for the Swiss test sets (see [swiss-identifiers.md](swiss-identifiers.md)).
- **Pinned data.** Both datasets are read from the pinned commits of `PARQUET_REVISIONS` in `public_data.py`.
- **Checks.** The script stops if an entity has a label without a teacher label, or if a training row has the id or the text of a test row.

The frozen file tracked by `data/train/teacher-v1.jsonl.dvc` (MD5 `6bd031a7829dc8913c41b4a21d889c11`, 49,480,898 bytes):

- 50,000 rows: 10,000 OpenPII-1M rows and 2,500 Gretel documents per language. 26.3 million characters, 13.9 million from OpenPII-1M and 12.4 million from Gretel.
- No OpenPII-1M entity dropped. 76 Gretel entities dropped, because their span is empty, does not fit the text or has outer spaces (`convert_gretel_row` in `public_data.py`).
- 4,206 rows with Swiss values: 1,322 AVS numbers, 3,471 phone numbers and 121 IBANs. Every AVS number and IBAN passes the validators of `rules.py`.
- No training row has the source id or the text of a row of T1 (both samples), the Gretel test sample, the Swiss test set, T2-dev or T2-final, before and after the Swiss values. The check against the frozen T2 was added after the subset was built; the rebuild gave the same file, with the same md5.
- 665 OpenPII-1M phone numbers have a trailing space inside their span, as in the dataset. `to_example` strips it, so the teacher learns the number without the space.

The most frequent teacher labels are `date` (48,575 entities), `first_name` (34,013) and `last_name` (29,645). The rarest are Gretel's: `coordinates` (152) and `password` (142).

## The training job

One launcher, `src/pii_anonymizer/cloud_training.py`, runs every training job on Agent Platform. Its modes are configured in `training.modes` in `params.yaml`.

| Mode | Started by | Training rows | Epochs | Cap | Outputs |
|---|---|---|---|---|---|
| `ci` | `dvc repro` in GitHub Actions | 1,000, plus 100 held out | 2 | 30 min, inside the 90-minute runner | `.pipeline/` |
| `--trial` | a laptop | 2,000, plus 200 held out | 2 | 30 min | `.pipeline/teacher/<submission>/` |
| `--screen` | a laptop | 50,000 | 1 | 5 hours | `.pipeline/teacher/<submission>/` |
| `--full` | a laptop | 50,000 | 2 | 5 hours | `.pipeline/teacher/<submission>/` |

```sh
gcloud auth application-default login   # once, with the group account
export MLFLOW_TRACKING_URI='<tracking HTTPS URL>'
uv run python -m pii_anonymizer.cloud_training --trial --id <name>   # the short run
uv run python -m pii_anonymizer.cloud_training --screen --run lora --id <name>
uv run python -m pii_anonymizer.cloud_training --full --run lora --id <name>
```

Choose a recipe from `training.runs`. Use `--run` for every screen and to select a recipe for a full run. CI, trial and full runs without a named profile use the `v1-fixed` training settings.

| Profile | Recipe | Encoder learning rate | Head learning rate | Label supervision |
|---|---|---|---|---|
| `v1-legacy` | Full fine-tuning | 1e-5 | 5e-4 | All teacher labels, as in v1 |
| `v1-fixed` | Full fine-tuning | 1e-5 | 5e-4 | Labels annotated by the row's source and any injected positives |
| `lora` | Encoder attention LoRA | 1e-4 for adapters | 5e-4 | Source-aware |
| `low-lr` | Full fine-tuning | 3e-6 | 3e-5 | Source-aware |
| `v2-aug` | Full fine-tuning on the v2 augmentation | 1e-5 | 5e-4 | Source-aware |
| `v3-aug` | Full fine-tuning on the v3 augmentation | 1e-5 | 5e-4 | Source-aware |

The two v1 profiles form a matched comparison. LoRA adapts the encoder attention's query, key and value projections at rank 16, alpha 32 and dropout 0.05. Its task heads train in full at the baseline rate, so the screen tests the effect of adapting the encoder with LoRA.

- The launcher checks that the subset matches its DVC pointer. The `ci` mode also checks the frozen T2-dev and that the cap fits in the Actions runner; the laptop modes check that the tree is clean and the commit pushed. It uploads the job's files to `pipeline/inputs/<id>/` of the training bucket, creates one Agent Platform job, waits for it, and downloads the model and `training.json`, checked against their SHA-256. Running it again with the same `--id` (or the same Actions run) finds the first job instead of creating a second one.
- `training.machines` in `params.yaml` defines the GPU configurations in europe-west4. The default is one T4 on `n1-standard-4`. See the [cloud training guide](cloud-training.md#run-a-teacher-screen) for L4 and Flex Start.
- `training.data` defaults to the frozen `data/train/teacher-v1.jsonl` pointer. The augmented profiles override it with their own pointers. The worker verifies the subset MD5 and logs the effective recipe, learning rates, subset hash, row count, epochs, machine and scheduling strategy to MLflow and `training.json`.
- The worker trains in fp16 with batches of four rows and two batches per update. It exports a standalone model at the end of every epoch. It names intermediate archives `epoch-N.tar.gz` and the final archive `model.tar.gz`. A default screen also writes `rows-10000.tar.gz` at the first optimizer update at or after 10,000 rows. Set `training.modes.screen.checkpoint_rows` to null to disable that checkpoint.
- Every archive contains the full model and `labels.json`. For LoRA, the worker merges a copy for each intermediate archive and merges the trained model for the final archive. `training.json` records the SHA-256 and optimizer step of each archive. Laptop runs download them all. CI downloads the final archive for evaluation.
- The DVC `train` stage tracks the shared training parameters, `training.modes.ci` and `training.machines.t4`. `training_pipeline prepare` pulls the subset with DVC.

**The short run.** `--trial` trains on 2,000 rows of the subset, with 200 more held out to measure the recall before and after, and a cap of 30 minutes (`training.modes.trial`). It measures the speed on our data: `training.json` gives the characters per second and `full_run_hours_estimate`, the training time of the full subset at that speed. Our rows are longer than those of the first cloud run, because of the Gretel documents, so its 18 rows per second does not apply.

**Public validation for screens.** With the subset, T1, Swiss, Gretel-IBAN and T2-dev files and the frozen T2-final manifest in place, run the following command.

```sh
uv run --group baselines python -m pii_anonymizer.teacher_data \
    --validation data/test/teacher-public-val.jsonl --rows 1000
```

The sampler draws from the pinned public training splits with seed 4, using 80% OpenPII-1M and 20% Gretel, balanced across French, German, Italian and English for each source. It excludes matching source IDs and text hashes from the training subset, evaluation files and final manifest. Use a multiple of 20 rows to keep the balance exact.

## The run

The teacher v1 was trained on 2026-11-28 by `cloud_training --full` at commit `8c76c9c` (MLflow run `dae301b6953445f3b756dccfa1995ba6`): 50,000 rows, 2 epochs, 12,359 updates in 2 h 39 (5,499 characters per second), 15.4 GB of GPU memory at most. The first full run had stopped at update 4,012: a batch of long documents ran out of GPU memory inside DeBERTa's TorchScript code, which raises a plain `RuntimeError` that GLiNER2 does not skip. The trainer now skips such a batch and counts it (`skipped_batches`), and stops on any other error. The teacher skipped 173 batches of 4 rows (`skipped_batches` in `models/teacher-v1/training.json`). The run did not record how many batches it attempted, so the share of skipped batches is not given.

`models/teacher-v1/` holds both archives, versioned with DVC (remote `data`), and the `training.json` of the run:

| Archive | DVC md5 | SHA-256 |
|---|---|---|
| `model.tar.gz`, the teacher v1 | `91c273c657759469077982e11433d87c` | `5911bc56afd95c3884401550ceee1deb39cb8f088ddab598518a015b503bc65b` |
| `epoch-1.tar.gz`, the end of the first epoch (update 6,184) | `61104a0867700cf69267beac108a5c65` | `bb3ba5d0a110…` |

To score them, unpack each archive and give its folder to the detector:

```sh
uv run dvc pull models/teacher-v1/model.tar.gz.dvc models/teacher-v1/epoch-1.tar.gz.dvc
mkdir -p teacher-v1 && tar -xzf models/teacher-v1/model.tar.gz -C teacher-v1
TEACHER_V1_DIR=teacher-v1 uv run --group baselines python -m pii_anonymizer.evaluate teacher-v1 data/test/t2-dev.jsonl results/
```

`teacher-v1-epoch-1` reads `TEACHER_V1_EPOCH_1_DIR` the same way.

## Results

Scored on 2026-11-28 on a laptop CPU (Intel i7-1255U), in `results/`. The GLiNER2-PII rows of T1 and the Swiss set are those of [baselines.md](baselines.md), on the same files (same SHA-256). Nothing was tuned on T2-dev, and nothing read T2-final.

| Dataset | GLiNER2-PII | Teacher v1 | First epoch |
|---|---|---|---|
| T1, OpenPII-1M (7,275 entities) | 80.65 % (5,867) | **99.12 %** (7,211) | |
| T1, open-pii-masking-500k (2,324) | 81.80 % (1,901) | **95.35 %** (2,216) | |
| Swiss set (5,614) | 78.25 % (4,393) | **96.24 %** (5,403) | |
| T2-dev (1,080) | **88.80 %** (959) | 80.09 % (865) | 74.63 % (806) |

Strict recall, with the protected entities in brackets. The character precision of the teacher is 99.6 %, 99.0 %, 95.3 % and 94.5 % on the four sets.

- **On T1 and the Swiss set**, the teacher finds almost every entity. These sets come from the same datasets as the training subset (other splits), so this measures what it learned from them.
- **On T2-dev, the teacher is 8.7 points below GLiNER2-PII as published.** It gains the types it was trained on and that the card lacks: AVS numbers (47 → 83 of 84), titles (6 → 17 of 43), sex (0 → 5 of 5) and gender (1 → 3 of 3). It loses on types GLiNER2-PII already found: first names (44 → 25 of 44), last names (42 → 26 of 45), IBANs (72 → 53 of 72), cities (73 → 57 of 76), dates (76 → 62 of 86), employee ids (34 → 20 of 39), account ids (23 → 13 of 28) and user names (20 → 8 of 21). The model of the `--trial` run, trained on 2,000 rows only, had 88.5 % on T2-dev (not in `results/`). The longer the training on the public datasets, the further the teacher moves from the documents of T2.
- **First epoch and teacher v1 on T2-dev** (NoeBerdoz/tsm-machledata-anonymizer#67). They cover 806 and 865 of 1,080 entities, 74.63 % and 80.09 %, a gap of 5.46 points, more than the 3 points O5 asks for.

## Why the teacher is below GLiNER2-PII on T2-dev

We compared, entity by entity, what GLiNER2-PII and teacher v1 find on T2-dev (2026-11-29, after NoeBerdoz/tsm-machledata-anonymizer#56 and NoeBerdoz/tsm-machledata-anonymizer#60 were closed). The teacher misses 165 entities that GLiNER2-PII finds, and finds 71 that GLiNER2-PII misses (959 − 165 + 71 = 865). The training data does not look like the documents of T2, and the longer the training, the more the teacher forgets what GLiNER2-PII already did well.

- **No tables in training.** 74 of the 165 lost entities are in the CSV files of T2 (216 of its 1,080 entities). Our rows are sentences (OpenPII-1M) and financial documents (Gretel). In a row like `CUI-4036;Joséphine Noël;19.03.2026;…`, GLiNER2-PII marks the file number `CUI-4036`, the teacher no longer does. The same goes for employee ids, user names and cities in columns.
- **No Swiss dates in training.** None of the 35,424 OpenPII-1M dates of the subset has the `dd.mm.yyyy` form. They are mostly birth dates in other forms (`28/10/1989`, `2. Februar 1940`, `1962-11-12T00:00:00`). The teacher misses dates like `01.01.2025` in the PDF files.
- **Few Swiss IBANs.** The subset has 121 CH or LI IBANs out of 50,000 rows, all in Gretel documents. The teacher often marks `CH78 7210 5194 4049 5168` without the last ` 9`, so the IBAN is not fully masked, and misses some IBANs without spaces or in lower case. The training spans are right: the last group is inside them.
- **35 labels instead of 42.** GLiNER2-PII is asked for the labels of its card, which overlap (`person`, `address`, `sensitive_account_id`, `transaction_date`…): when one label misses an entity, another often covers it. The teacher is asked for our 35 labels only. Part of the gap comes from this, not from the training.

The model of the `--trial` run, trained on 2,000 rows, kept 88.5 % on T2-dev; the teacher, trained on 50,000 rows for 2 epochs, has 80.1 %.

This analysis informed the later teacher search. An earlier candidate on the original subset covered 942/1,080 on T2-dev and reached 91.50% on the Swiss set, below that round's 980/1,080 and 94% floors.

### Schema-scoped labels

For teacher v1, `to_example` gave every training row all 35 labels of `TARGETS`, with an empty list for each absent type. In GLiNER2 an empty list trains a negative, so Gretel rows taught the model that cities and titles were absent while OpenPII-1M rows taught the same for IBANs, companies, user names and account ids. `to_example` now takes the row's `source` and includes only the labels that source annotates (plus any injected Swiss label present in the row), leaving unannotated types out of the example.
