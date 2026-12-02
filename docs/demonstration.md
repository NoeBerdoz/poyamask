# O5 demonstration, 7 December 2026

The demonstration gate uses strict recall on frozen T2-dev and compares exact fractions against the `837/1080` floor (77.50%) in `params.yaml`. On CPU, teacher v1 epoch 1 protected 806/1,080 spans and failed. Teacher v2 run 2 protected 991/1,080 spans and passed. Evaluation selects the ordered prompts and cutoff by archive SHA-256 and records both in the gate report. [Teacher operating point](teacher.md#operating-point)

## Prepare the rehearsal

Use an approved commit that includes the frozen recall and alert settings and the teacher's DVC pointers. Set `DEMO_REV` to that commit. Use GCP access for DVC and the archive, a login that can write to `tsm-gates` for the gate checks, and a publishing login with the registry permissions for scenario 3. See [GCP setup](gcp-setup.md#mlflow-tracking-and-model-registry) and [registry access](model-registry.md#access).

Run the commands in order in a disposable worktree. The temporary DVC `train` stage stages an existing archive for evaluation. Each teacher's `training.json` identifies its original cloud training run. Keep the temporary `dvc.yaml` and its lock with the evidence.

```sh
REHEARSAL_DIR="$(mktemp -d)/demo"
git worktree add --detach "$REHEARSAL_DIR" "$DEMO_REV"
cd "$REHEARSAL_DIR"
uv sync --locked --group gliner2-tests
uv run --locked --no-sync dvc pull data/test/t2-dev.jsonl.dvc \
  models/teacher-v1/epoch-1.tar.gz.dvc models/teacher-v2/model.tar.gz.dvc
mkdir -p .pipeline
cat > dvc.yaml <<'YAML'
stages:
  train:
    cmd: cp .pipeline/input.tar.gz .pipeline/model.tar.gz
    deps:
      - .pipeline/input.tar.gz
    outs:
      - .pipeline/model.tar.gz
  evaluate:
    cmd: python -m pii_anonymizer.training_pipeline evaluate
    deps:
      - .pipeline/model.tar.gz
      - data/test/t2-dev.jsonl
      - src/pii_anonymizer/model_identity.py
      - src/pii_anonymizer/operating_points.py
      - src/pii_anonymizer/teacher_labels.py
    outs:
      - .pipeline/evaluation
YAML
```

## 1. The first epoch fails the frozen floor

```sh
cp models/teacher-v1/epoch-1.tar.gz .pipeline/input.tar.gz
cp models/teacher-v1/training.json .pipeline/training.json
uv run --locked --no-sync dvc repro evaluate
uv run --locked --no-sync python -m pii_anonymizer.training_pipeline gate
cp .pipeline/gate.json .pipeline/epoch-1-gate.json
cp dvc.lock .pipeline/epoch-1-dvc.lock
uv run --locked --no-sync python -m pii_anonymizer.training_pipeline verdict
```

Expect `demonstration recall: FAIL` with `806/1080` and exit status 1 from `verdict`. Keep the log line, report and MLflow gate run link. This needs the epoch-one archive from [NoeBerdoz/tsm-machledata-anonymizer#117](https://github.com/NoeBerdoz/tsm-machledata-anonymizer/pull/117).

## 2. An archive without evaluation results is refused

Before evaluating teacher v2 run 2, give the gate a results file with only a header. This is the archive whose mapped operating point uses ordered `POLICY31` at 0.40.

```sh
mkdir .pipeline/no-evaluation
printf '%s\n' model,dataset,benchmark_job > .pipeline/no-evaluation/results.csv
uv run --locked --no-sync python -m pii_anonymizer.gate checkpoint \
  --model-file models/teacher-v2/model.tar.gz --thresholds demonstration \
  --benchmark-job demo-no-evaluation --git-sha "$(git rev-parse HEAD)" \
  --results-dir .pipeline/no-evaluation
```

Expect exit status 1 and `T2-dev evaluation: FAIL - no T2-dev evaluation results for checkpoint in this job`. Keep that line and the MLflow run link showing `gate_status=FAIL` and the archive SHA-256.

## 3. Publish the final checkpoint and install it on the laptop

```sh
cp models/teacher-v2/model.tar.gz .pipeline/input.tar.gz
cp models/teacher-v2/training.json .pipeline/training.json
uv run --locked --no-sync dvc repro evaluate
uv run --locked --no-sync python -m pii_anonymizer.training_pipeline gate
uv run --locked --no-sync python -m pii_anonymizer.training_pipeline verdict
```

Expect `demonstration recall: PASS` with `991/1080` and an operating point of `v2-aug-run2-e1` with ordered `POLICY31` at 0.40. After `verdict` succeeds, set `GATE_RUN_ID` to the MLflow run ID in `.pipeline/gate.json` and use the publishing login.

```sh
uv run --locked --no-sync python -m pii_anonymizer.registry \
  --archive .pipeline/model.tar.gz --gate-run-id "$GATE_RUN_ID" \
  --model teacher --target demo
```

Start the app with `uv run python -m pii_anonymizer` using the [Cloud Run backend settings](gcp-setup.md#use-it-from-the-app) and the demo delivery configuration. Ask the app to install the latest approved demo version. For a local launch, point `PII_MODEL_DIR` at the installed folder. The engine identifies the teacher from its files. You can set `PII_MODEL_ARCHIVE_SHA256` from the installation record to require that exact archive identity. Send a short prompt with fake data to check that the installed model runs. Keep the PASS report, the printed `models:/pii-teacher-demo/<version>` identifier, the MLflow version link, the version screenshot and the installation record. Match the SHA-256 in the installation record to that version and its passing gate run. [App delivery](https://github.com/NoeBerdoz/tsm-machledata-anonymizer/issues/15)

## 4. A failed download keeps the installed version

Keep the approved version installed in scenario 3. Offer a newer approved demo version through the rehearsal backend so the app attempts an update. Allow the backend to return the signed URL and make the archive download fail using the delivery team's rehearsal setup. Trigger the update. Keep a screenshot of the error and the previous version, and compare the installation record and active archive hash before and after the failure. Run a short fake prompt again with the retained model. This needs the update and failure path from [NoeBerdoz/tsm-machledata-anonymizer#15](https://github.com/NoeBerdoz/tsm-machledata-anonymizer/issues/15) and the engine from [NoeBerdoz/tsm-machledata-anonymizer#114](https://github.com/NoeBerdoz/tsm-machledata-anonymizer/pull/114).

## 5. An injected slowdown fires the alert

Use the test-only slowdown setting and request sequence delivered with issue 65. Record the normal pseudonymization timing, turn on the slowdown and send the scripted fake requests. Wait for the configured p95 window and verify that Sentry fires the pseudonymization alert. Restore the normal setting after the run. Keep the Sentry alert link or screenshot from issue 65 with the threshold, window and observed p95. This needs the alert, the frozen settings and the slowdown procedure from [NoeBerdoz/tsm-machledata-anonymizer#65](https://github.com/NoeBerdoz/tsm-machledata-anonymizer/issues/65).

## Rehearsal checklist

- [ ] Record the approved Git revision and check the recall floor, alert window and alert threshold in its `params.yaml`.
- [ ] Confirm access to both DVC archives, frozen T2-dev, MLflow, the demo backend and Sentry.
- [ ] Rehearse all five scenarios. Check the exact recall counts and that the degraded checkpoint trails by at least 3 percentage points.
- [ ] Compare every installed version and archive hash with its matching PASS gate record. Record zero unmatched installs.
- [ ] Link the five pieces of evidence in [NoeBerdoz/tsm-machledata-anonymizer#67](https://github.com/NoeBerdoz/tsm-machledata-anonymizer/issues/67).
