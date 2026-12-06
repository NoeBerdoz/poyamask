# Cloud training: first run on Google Cloud

For NoeBerdoz/tsm-machledata-anonymizer#7, we checked whether we could fine-tune
GLiNER2-PII on Google Cloud and how much a short run cost. The smoke job ran
before the [MLflow setup](gcp-setup.md#mlflow-tracking-and-model-registry).

**Result: it works.** On 2026-11-09, a fine-tuning of GLiNER2-PII on 900 rows ran on Agent
Platform (formerly Vertex AI) with one NVIDIA T4 in europe-west4. Training took 2 minutes, the
whole job about 13 minutes, for about USD 0.13.

## What the test does

The smoke script, `scripts/cloud-smoke/train.py`, has since been replaced by the training job of the teacher (see [teacher.md](teacher.md#the-training-job)); it is in the Git history. It took 1,000 rows of ai4privacy OpenPII-1M (train split only,
EN, FR, DE, IT), keeps 100 aside, and:

1. measures the recall of the published GLiNER2-PII (`fastino/gliner2-privacy-filter-PII-multi`)
   on the 100 rows;
2. fine-tunes it on the 900 others (2 epochs, batch size 8, fp16);
3. measures the recall again, prints a `SUMMARY` line and saves the model.

Recall = share of the PII entities whose characters are all masked (as in
[smart-goals.md](smart-goals.md)). ai4privacy labels are mapped to GLiNER2-PII labels with a
small draft mapping in the script.

It ran as an Agent Platform **custom job** (`scripts/cloud-smoke/job.yaml`, now `scripts/training/job.yaml`): one
n1-standard-4 machine with one T4, using Google's prebuilt PyTorch image. There is no Docker
image to build: the job installs the libraries, then runs the script, which it reads from a
Cloud Storage bucket (mounted at `/gcs/` in the job).

## What we did, step by step

All commands were run in PowerShell on Windows, from the root of the repository, with the
group account **tsmmachledata@gmail.com**.

### 1. Install the Google Cloud CLI

`gcloud` was not installed. We installed it with:

```sh
winget install --id Google.CloudSDK
```

(or with the official installer: https://dl.google.com/dl/cloudsdk/channels/rapid/GoogleCloudSDKInstaller.exe)

PowerShell then refused to run `gcloud` ("l'exécution de scripts est désactivée sur ce
système"), because `gcloud` is a PowerShell script. We allowed local scripts for our Windows
user, then reopened PowerShell:

```sh
Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned
```

If this is not allowed on a machine, use `gcloud.cmd` instead of `gcloud` in every command.

### 2. Historical login and project selection

These commands record the setup on 2026-11-09. The runnable examples below use
the saved `tsm-machledata` configuration.

```sh
gcloud auth login tsmmachledata@gmail.com
gcloud config set project tsmmachledata-projet
gcloud auth list      # the active account (*) must be tsmmachledata@gmail.com
gcloud config list    # account = tsmmachledata@gmail.com, project = tsmmachledata-projet
```

### 3. Enable the Agent Platform API

```sh
gcloud --configuration=tsm-machledata services enable aiplatform.googleapis.com
gcloud --configuration=tsm-machledata services list --enabled --filter="config.name:aiplatform.googleapis.com"
```

The second command shows `aiplatform.googleapis.com  Agent Platform API`.

### 4. Get the GPU quota for training

The first job was refused with:

```
429 RESOURCE_EXHAUSTED: The following quota metrics exceed quota limits:
aiplatform.googleapis.com/custom_model_training_nvidia_t4_gpus
```

Agent Platform training jobs have their **own GPU quotas**, separate from Compute Engine. The
project had `NVIDIA_T4_GPUS` = 1 (Compute Engine, for VMs we would manage ourselves), but
`custom_model_training_nvidia_t4_gpus` = 0. We asked for 1:

1. Console → *IAM & Admin* → *Quotas & System Limits*
   (https://console.cloud.google.com/iam-admin/quotas?project=tsmmachledata-projet).
2. Filter on `custom_model_training_nvidia_t4_gpus`, tick the row **region : europe-west4**.
3. *Edit quotas*, new value **1**, justification:
   > Master's project (HES-SO MSE, TSM MachLeData): fine-tuning a small NER model
   > (GLiNER2-PII) for PII pseudonymization. One T4 GPU for short training runs.
4. Submit.

The request is free. It was accepted within about 20 minutes: the quota now reads
*Custom model training Nvidia T4 GPUs per region, europe-west4: 1*.

### 5. Create a bucket and upload the script

```sh
gcloud --configuration=tsm-machledata storage buckets create gs://tsm-machledata-anonymizer-training --location=europe-west4
gcloud --configuration=tsm-machledata storage ls gs://tsm-machledata-anonymizer-training/smoke/
```

### 6. Choose the PyTorch image

We listed Google's prebuilt PyTorch GPU images:

```sh
gcloud --configuration=tsm-machledata artifacts docker images list europe-docker.pkg.dev/vertex-ai/training --include-tags --filter="package~pytorch-gpu" --format="value(package,tags)"
```

The newest one is `pytorch-gpu.2-4.py310:latest` (PyTorch 2.4, Python 3.10). All of them are
marked *deprecated*, but they still run.

### 7. How the original job was launched

The original job read the script from `smoke/train.py`. To follow a job, stream its logs.

```sh
gcloud --configuration=tsm-machledata ai custom-jobs stream-logs "projects/517094606847/locations/europe-west4/customJobs/<JOB_ID>"
```

In the console: *Agent Platform* → *Training* → *Custom jobs*. Check that the region selector
shows **europe-west4**, otherwise the list looks empty.

It took three attempts:

| Job ID | Result | Cause and fix |
|---|---|---|
| `7388277303211458560` | Failed | The current `transformers` needs PyTorch ≥ 2.6, the image has 2.4. Fix: install PyTorch 2.6 first. |
| `4951829904804020224` | Failed | The image's torchvision (0.19) only works with PyTorch 2.4 (`operator torchvision::nms does not exist`). Fix: install torch 2.6.0, torchvision 0.21.0 and torchaudio 2.6.0 together. |
| `4829106814958174208` | **Succeeded** | |

The first attempt waited about 6 minutes for Agent Platform to set up the first job of the
project. Later jobs started much faster. The `pip` warnings about `protobuf`, `pydantic` and
other packages of the image are harmless.

## Results

Successful run on **2026-11-09**, job `4829106814958174208`:

| | |
|---|---|
| Machine | n1-standard-4 + 1 × NVIDIA T4, europe-west4 |
| Data | 900 training rows, 100 test rows |
| Job duration (submitted → completed) | about 13 min (09:54 → 10:07) |
| Script (data, scores, training, saving) | 3.2 min |
| Training (2 epochs, 224 steps, about 18 samples/s) | 2.0 min |
| Training loss, epoch 1 → epoch 2 | 66.7 → 32.1 |
| GPU memory used (out of 16 GB) | 10.5 GB |
| **Recall on the 100 test rows, before → after** | **0.765 → 0.954** |
| Model saved | `gs://tsm-machledata-anonymizer-training/smoke/output/final/` (1.2 GB, 307M parameters), deleted on 2026-11-10 |

Log line printed at the end:

```
SUMMARY {"train_rows": 900, "test_rows": 100, "recall_before": 0.765, "recall_after": 0.954, "train_minutes": 2.0, "total_minutes": 3.2, "gpu_max_memory_gb": 10.5}
```

Most of the job time is spent starting the machine and installing the libraries, not
training.

The recall gain only shows that training works. The 100 test rows come from the same
synthetic dataset as the training rows, and part of the gain probably comes from the model
learning our label names and span boundaries. It is not a result to report.

## Cost

List prices for custom training ([pricing page](https://cloud.google.com/vertex-ai/pricing),
checked on 2026-11-09):

| Resource | USD per hour |
|---|---|
| n1-standard-4 | 0.219 |
| NVIDIA T4 | 0.4025 |
| **Total** | **≈ 0.62** |

| | Estimate |
|---|---|
| Successful run (about 13 min) | ≈ USD 0.13 |
| Whole test, with the two failed attempts (about 10 min each) | ≈ USD 0.30 to 0.40 |
| Storage of the saved model (1.2 GB) | ≈ USD 0.02 per month |
| Real cost of the three jobs of 2026-11-09 (*Billing* -> *Reports*, project `tsmmachledata-projet`, before credits) | **USD 0.20** (T4 0.12, n1-standard-4 0.07, disk 0.01) |

The real cost is lower than the estimate because only the running time of the jobs is billed
(9 + 3 + 6 = 18 min of a T4 on an n1-standard-4, about USD 0.19 at list price, plus the disk), not the time from
submission to completion. The education credits covered all of it (USD 0.00 after credits).

This is well within our USD 50 of credits. Delete the saved model when it is no longer needed:

```sh
gcloud --configuration=tsm-machledata storage rm -r gs://tsm-machledata-anonymizer-training/smoke/output
```

### The teacher v1 (#46)

The jobs of the teacher ([teacher.md](teacher.md#the-training-job)). The real cost comes from the billing export of the project (BigQuery dataset `billing_export`, read on 2026-11-29), whose rows carry the `submission_id` label of each job. It is before credits. Three more attempts, on 2026-11-23 and 2026-11-28, got no T4 ("Resources are insufficient in region"), never started and cost nothing.

| Job | Date | Running time | T4 | n1-standard-4 (cores, memory) | Disk | Real cost |
|---|---|---|---|---|---|---|
| `--trial` (batch 8) | 2026-11-22 | 16.1 min | 0.11 | 0.06 | 0.01 | USD 0.18 |
| `--trial` (batch 4 × 2) | 2026-11-23 | 14.1 min | 0.09 | 0.06 | 0.01 | USD 0.16 |
| `--full`, stopped by an out-of-memory error | 2026-11-28 | 56.8 min | 0.38 | 0.23 | 0.03 | USD 0.64 |
| `--full`, the teacher v1 | 2026-11-28 | 165.4 min | 1.11 | 0.66 | 0.08 | USD 1.85 |
| **Total** | | **252.4 min** | **1.69** | **1.01** | **0.13** | **USD 2.83** |

The billed GPU time matches the running time (2.756 T4 hours for the teacher). The disk, about 5 % of the cost, is not in the list price of the smoke test above, so the real cost is a little higher than the USD 2.61 of the list price. The education credits covered USD 2.80 of it.

```sql
SELECT (SELECT value FROM UNNEST(labels) WHERE key = 'submission_id') AS submission,
       sku.description, SUM(cost) AS cost
FROM `tsmmachledata-projet.billing_export.gcp_billing_export_v1_01FE24_7664CE_7D86A8`
WHERE DATE(_PARTITIONTIME) >= '2026-11-21' AND service.description LIKE '%Vertex%'
GROUP BY 1, 2 ORDER BY 1, 2
```

The teacher took 2 h 39 of training for 50,000 rows and 2 epochs, 5,499 characters per second. Its two archives (1.1 GB each) are stored twice, in the training bucket and in the DVC remote, about USD 0.09 per month together.

## Run a teacher screen

From a clean, pushed checkout with the training subset and its DVC pointer, set up the Google login and MLflow URL as described in [the teacher guide](teacher.md#the-training-job). Start a named profile with `uv run python -m pii_anonymizer.cloud_training --screen --run <profile> --id <name>`. The default screen trains on all 50,000 rows of the frozen v1 subset for one epoch. Use `--full --run <profile> --id <name>` for the two-epoch run.

On 2026-11-30, a screen waited 36 minutes and failed because T4 capacity was exhausted in `europe-west4`. Use `--machine l4` to select one L4 on `g2-standard-8`, or keep the default T4. Add `--flex-start` on L4 to queue for capacity through Dynamic Workload Scheduler. The queue limit is 24 hours by default and can be set with `--max-wait-seconds` (0 waits indefinitely). The five-hour screen cap begins when the job runs. In `europe-west4`, Flex Start uses the Vertex training quota `custom_model_training_preemptible_nvidia_l4_gpus`. On-demand L4 uses `custom_model_training_nvidia_l4_gpus`.

Use `--region` with `europe-west1`, `europe-west3`, `us-central1`, `us-east4` or `us-west1` to submit in another region. Each region needs its own L4 training quota. The default is `europe-west4`, and switching regions requires a fresh `--id`.

Re-run the same command to re-attach to the job. The submission includes the mode, profile, run name and machine. When the job succeeds, the launcher downloads the standalone checkpoints and `training.json` into `.pipeline/teacher/<submission>/` and verifies the archives against the recorded hashes. The default screen produces `rows-10000.tar.gz` and `model.tar.gz`.

## Build the promoted teacher target cache

The full NoeBerdoz/tsm-machledata-anonymizer#68 cache uses one L4 on
`g2-standard-8`, under the same training service account and five-hour job
cap as the teacher screens. Set up Google login and the MLflow HTTPS URL as
for a teacher screen. From a clean committed checkout, recover the DVC inputs
and submit the job when approved.

```sh
uv run dvc pull data/train/teacher-v2-aug.jsonl.dvc models/teacher-v2/model.tar.gz.dvc
uv run python -m pii_anonymizer.cloud_targets --id teacher-v2-targets-full
```

Add `--dry-run` to print the job without contacting cloud services. The job
defaults to `europe-west4`. Add `--flex-start` to queue for L4 capacity. Reuse
the same ID and arguments from the same commit to reattach.

The worker publishes `teacher-v2-targets.sqlite` and its JSON summary under
`gs://tsm-machledata-anonymizer-training/pipeline/outputs/<submission_id>/`.
It publishes both before opening the MLflow run. The run in `tsm-training`
logs the submission ID, output URI, verified provenance, row and sample counts,
run time, size and SHA-256. A separate tracking receipt records the finished
run ID. Without that receipt the recovered summary shows tracking as pending.
The launcher verifies the download and places it at `data/train/teacher-v2-targets.sqlite`.

If the job fails during tracking, use the same `--id` value to
recover the verified cache. With an MLflow login that can write to
`tsm-training`, retry tracking from the published output. Both commands use
the existing Cloud Storage output and skip job submission.

```sh
uv run python -m pii_anonymizer.cloud_targets --id teacher-v2-targets-full --recover
uv run python -m pii_anonymizer.cloud_targets --id teacher-v2-targets-full --retry-tracking
```

Use the submission ID to look up actual charges in the billing export after
the run and record them here. Version the verified cache with DVC.

```sh
uv run dvc add data/train/teacher-v2-targets.sqlite
uv run dvc push data/train/teacher-v2-targets.sqlite.dvc
```

### Full cache run on 2 December 2026

| Region | Job ID | Outcome | Compute cost before credits |
|---|---|---|---:|
| `europe-west4` | `3133762689264779264` | L4 capacity unavailable during provisioning | USD 0 |
| `us-west1` | `3063581411819651072` | L4 capacity unavailable during provisioning | USD 0 |
| `us-east4` | `6538781769049571328` | Published and verified all 50,000 rows | USD 0.71 estimated |

The `us-east4` job used one NVIDIA L4 on `g2-standard-8` with standard
scheduling. It ran from 22:43:06 to 23:26:21 UTC (43 min 15 s). Using the
published `g2-standard-8` reference rate of USD 0.98181 per hour gives USD 0.71
for the worker before credits and separate disk or storage charges. The billing
export had no rows for these submissions when checked on 3 December. The paid
submission ID for the next billing lookup is `819bf37e86ffeb6f4f74c1aa71159326`.
[Google Cloud custom training pricing](https://cloud.google.com/products/gemini-enterprise-agent-platform/pricing?hl=en#custom_training)

The worker exited with an MLflow artifact-upload error after publishing the
cache. Retrying tracking from the durable output finished
`tsm-training` run `051fac0f1fb34b6884ecebb9ec3fd413` and uploaded its summary
artifact. The worker installation now pins the GCS client used by MLflow.

For a local build, unpack the promoted archive into a fresh checkpoint
directory and start the builder with the frozen training file in `data/train/`.

```sh
mkdir -p .pipeline/teacher-v2-targets-model
tar -xzf models/teacher-v2/model.tar.gz -C .pipeline/teacher-v2-targets-model
HF_HUB_OFFLINE=1 uv run --offline python -m pii_anonymizer.teacher_targets \
  --teacher-dir .pipeline/teacher-v2-targets-model
```

To measure a prefix, use `--limit 200 --cache .pipeline/teacher-v2-trial.sqlite`.
The local builder requires clean tracked build sources. Re-running the command
resumes a cache with matching provenance and validates the stored row digests.
The training loader requires the complete 50,000-row cache.

## Run the DVC pipeline

Complete the [training setup](gcp-setup.md#training-from-github-actions) first.
Dispatch **Train and evaluate** from `main`. Choose **synthetic_proof** for the wiring check.
It uses a synthetic JSONL and a separate MLflow gate experiment. The normal run needs the
frozen T2-dev pointer, hash and demonstration floor. It stops before submitting if they are missing.
Paid push runs start after Noé enables `TRAINING_ON_PUSH`.

To run the same pipeline locally, use a disposable checkout for the synthetic proof. Set up
Application Default Credentials with `gcloud --configuration=tsm-machledata auth application-default login`.
Export the MLflow HTTPS URL and the appropriate tracking username and password. Use `actions-proof` for
the synthetic proof. Set a unique `TRAINING_SUBMISSION_ID` for each new approved run and keep it
for retries.

```sh
uv sync --locked --group gliner2-tests
uv run --no-sync python -m pii_anonymizer.training_pipeline prepare --proof
uv run --no-sync dvc repro --pull
uv run --no-sync python -m pii_anonymizer.training_pipeline summary --proof
uv run --no-sync python -m pii_anonymizer.training_pipeline verdict
```

Omit `--proof` from both commands for the normal run. The `train` stage trains the teacher on
1,000 rows of its subset (`training.modes.ci`). `max_hours` limits the whole
Agent Platform job, including worker setup and packaging. The ci cap is 30 minutes.
The 90-minute Actions job reserves at least 10 minutes for runner setup, 20 for queueing and
15 for cancellation, evaluation and reporting. The largest training cap is 45 minutes, and
slow runner setup reduces the time available. GitHub shows the cap or failure reason in the summary.
Record the actual cost of the new proof after the run.

## Run the delivered student gate

In GitHub, open **Actions → Train and evaluate → Run workflow**. Select the
`main` branch, set **evaluate** to `delivered-student`, leave **synthetic_proof**
unchecked and click **Run workflow**. The 45-minute student job uses a CPU
runner and pulls T2-dev, the locked int8 export, the locked champion archive
and the pinned teacher v1 archive from DVC.

The summary shows the measured recall and character-precision counts, size,
each release check, and the MLflow evaluation and gate run IDs. It also logs
the runner image, architecture, PyTorch version and int8 engine selected by
the loader, and records them in MLflow. The job also scores the locked
champion in the same run, and the candidate must match or exceed its
same-job recall and character precision. PASS is expected while the
delivered student is the champion, because it ties itself. The founding
static floors were 951/1,080 and 12,032/12,683 from Actions run 47450043902.
That run applied the old release policy and failed it by eight entities
against the published floor of 959/1,080. In W5 on the Apple M5 Max the
student scored 954/1,080, five entities short, and the shortfall triggered
QAT. Only a fresh passing gate under the amended policy confirms release.
The job measures the counts and times both models on the same CPU using the
same 30 snippets.
The summary lists measured threshold misses first, then passed checks and
missing evidence. It labels the timing ratio **CI p95 (hosted runner)**.
Official O3 timing requires the reference laptop. The final verdict step
makes the job red after the summary if any release check fails or lacks evidence.

See [evaluation and provenance](evaluation.md#delivered-student-ci) and
[training identity and storage access](gcp-setup.md#evaluate-the-delivered-student).
