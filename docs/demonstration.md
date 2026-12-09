# O5 demonstration, 7 December 2026

The demonstration gate uses strict recall on frozen T2-dev and compares exact fractions against the `837/1080` floor (77.50%) in `params.yaml`. On CPU, teacher v1 epoch 1 protected 806/1,080 spans and failed. On an Apple silicon laptop, the delivered int8 student protected 954/1,080 spans at 0.40, and the int8 control protected 895/1,080 spans at 0.65. Both students use ordered `POLICY31` and pass. The int8 result depends on the CPU's quantized engine, so the count on GitHub's hosted runner may differ slightly from the Mac count. The workflow accepts a student when the gate records PASS for its exact archive SHA-256 on frozen T2-dev with a count at or above the floor, and it records the measured count and the int8 engine in the Summary and the evidence. The two refusal scenarios still require their exact counts. Evaluation selects the ordered prompts and cutoff by archive SHA-256 and records both in the gate report. [Teacher operating point](teacher.md#operating-point)

## One approved model, two delivery targets

The workflow delivers the approved student to the desktop app and to the web site. For `publish-delivered-student`, the jobs run in this order: `gate` scores the PyTorch archive, `web-gate` exports the ONNX archive of the same student in CI, scores it on frozen T2-dev with the same `837/1080` floor and checks it in headless Chrome, then `publish` (desktop, `pii-student-demo`) and `publish-web` (`pii-student-web`, then the Firebase Hosting deploy of https://poyamask.web.app) wait together for one approval of **demo-publish**. The desktop publication does not depend on the web result. The control student is delivered to the desktop only. Turn the `web` input off to skip the web jobs, for example during the live presentation. [The web delivery](browser-detection.md#the-web-delivery-8-december-2026)

## Code and models are delivered separately

Code is deployed automatically after CI passes on `main`, for commits that are the merge of a pull request with green CI (`main` is not protected: a direct push deploys only if the owner dispatches the run): `.github/workflows/deploy.yml` deploys the public and demo backends with a staged revision that must pass a probe before it gets traffic, then the site with the commit's code and the model the site already serves. Models are published only through this workflow's gate and the owner's approval in **demo-publish**. The code deployment never registers, approves or chooses a model: it checks that the gate approved the served archive, and stops if not. It also refuses a site whose browser runtime differs from the one the web gate checked. After this workflow publishes, the code deployment runs again and puts the newest site code back with the new model. The `gate` job stops at once, before the approval, unless `DEMO_REV` passed CI on `main`, is the merge of a pull request or the owner dispatched the run, and, for a web release, includes the shared deploy steps. [Code deployment from GitHub Actions](gcp-setup.md#code-deployment-from-github-actions)

## Prepare the rehearsal

Set `DEMO_REV` to the full commit SHA from `main` after the demo student delivery and release policy changes have both merged. Set the `DEMO_REV` variable in GitHub’s `training-gate` environment to that SHA by hand: the code deployment does not change it. The merge itself deploys `pii-backend-demo` after CI, so the backend runs that commit or a newer one. The Actions gate and the local fallback both use this revision. Keep `params.yaml` byte-for-byte as committed. The deployed backend checks its SHA-256 against every gate before offering a version. Use GCP access for DVC and the archive, a login that can write to `tsm-gates`, and a publishing login with access to `pii-student-demo`. Follow the [Cloud Run deployment steps](gcp-setup.md#model-delivery-permissions) and the [registry access steps](model-registry.md#access).

Before the rehearsal, pre-pull the archives, time one install on the presentation network, and warm up the backend with a short synthetic request. Use a fresh app store for each rehearsal and for the presentation. The registry keeps its version numbers. When a rehearsal has already published both students, use fresh passing gate runs and record the actual version numbers for the next pair.

For scenarios 1–4, open **Actions → Demo gate and publish → Run workflow**, choose **main**, then select the scenario below. Open the run's **Summary** for the verdict, gate run ID, archive and policy SHA-256, and evaluation metrics when available. Download `demo-gate-evidence` for the gate report, DVC pipeline and lock, and gate and verdict logs. For scenarios 3 and 4, the repository owner checks the gate summary and uses **Review deployments → demo-publish → Approve and deploy**, including for their own dispatch. Set up the two environments and pre-grant backend access to both archives before dispatching. [Demo publication setup](gcp-setup.md#demo-publication-from-github-actions)

### Prepare the local fallback

Run the commands in order in one Bash session if using the local fallback for the gates. The temporary DVC `train` stage stages an existing archive for evaluation. The teacher metadata and the demonstration student locks identify their original cloud training runs. Keep the temporary `dvc.yaml` and its lock with the evidence.

```bash
set -euo pipefail
: "${DEMO_REV:?Set DEMO_REV to the approved full main SHA}"
REHEARSAL_DIR="$(mktemp -d)/demo"
git worktree add --detach "$REHEARSAL_DIR" "$DEMO_REV"
cd "$REHEARSAL_DIR"
uv sync --locked --group gliner2-tests --group model-delivery
uv run --locked --no-sync dvc pull data/test/t2-dev.jsonl.dvc \
  models/teacher-v1/epoch-1.tar.gz.dvc models/teacher-v2/model.tar.gz.dvc \
  models/student/student-distilled-int8.tar.gz.dvc \
  models/student/student-control-int8.tar.gz.dvc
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
    cmd: python -m pii_pseudonymizer.training_pipeline evaluate
    deps:
      - .pipeline/model.tar.gz
      - data/test/t2-dev.jsonl
      - src/pii_pseudonymizer/model_identity.py
      - src/pii_pseudonymizer/operating_points.py
      - src/pii_pseudonymizer/teacher_labels.py
    outs:
      - .pipeline/evaluation
YAML
```

### Start the slowdown app before the first install

Start the separate app on port 8502 from a second laptop shell at `DEMO_REV`, with the demo backend URL, token and app `SENTRY_DSN` already set. Use ordinary connectivity. Unpack teacher v2 run 2 so this app can warm up while the foreground store is still empty.

```sh
(
  set -e
  unset PII_MODEL_CHANNEL PII_MODEL_STORE
  SLOW_MODEL_DIR=$(mktemp -d "${TMPDIR:-/tmp}/pii-slow-model.XXXXXX")
  tar -xzf models/teacher-v2/model.tar.gz -C "$SLOW_MODEL_DIR"
  export PII_MODEL_DIR="$SLOW_MODEL_DIR" PII_APP_PORT=8502 PII_TEST_SLOWDOWN_SECONDS=12
  uv run --locked --no-sync python -m pii_pseudonymizer
)
```

Wait for **Model ready**. Leave this app running and follow [scenario 5](#5-an-injected-slowdown-fires-the-alert) for the early slow requests and the evidence to capture.

## 1. The first epoch fails the frozen floor

Dispatch `degraded-epoch-1`. The Summary shows **FAIL**, strict recall of `806/1080`, and verdict exit status 1. The run succeeds when the refusal is verified and **publish** is skipped.

### Local fallback for scenario 1

```sh
cp models/teacher-v1/epoch-1.tar.gz .pipeline/input.tar.gz
cp models/teacher-v1/training.json .pipeline/training.json
uv run --locked --no-sync dvc repro evaluate
uv run --locked --no-sync python -m pii_pseudonymizer.training_pipeline gate \
  > .pipeline/epoch-1-gate.log 2>&1
cat .pipeline/epoch-1-gate.log
cp .pipeline/gate.json .pipeline/epoch-1-gate.json
cp dvc.lock .pipeline/epoch-1-dvc.lock
if uv run --locked --no-sync python -m pii_pseudonymizer.training_pipeline verdict \
    > .pipeline/epoch-1-verdict.log 2>&1; then
  verdict_status=0
else
  verdict_status=$?
fi
cat .pipeline/epoch-1-verdict.log
if [ "$verdict_status" -ne 1 ] ||
    ! grep -Eq '^demonstration recall: FAIL - 806/1080( |$)' .pipeline/epoch-1-gate.log ||
    ! grep -Fxq 'The gate did not record PASS' .pipeline/epoch-1-verdict.log; then
  printf '%s\n' 'Scenario 1 did not produce the expected recall failure and verdict.' >&2
  exit 1
fi
```

The gate logs `demonstration recall: FAIL` with `806/1080`. The separate `verdict` command must exit with status 1. Keep both logs, the report and the MLflow gate run link. Continue in the same shell. This needs the epoch-one archive from [NoeBerdoz/poyamask#117](https://github.com/NoeBerdoz/poyamask/pull/117).

## 2. An archive without evaluation results is refused

Dispatch `missing-evaluation`. The Summary shows **FAIL** with “no T2-dev evaluation results for checkpoint in this job,” a recorded MLflow gate run, and verdict exit status 1. The run succeeds when this refusal is verified and **publish** is skipped.

### Local fallback for scenario 2

Before evaluating teacher v2 run 2, give the gate a results file with only a header. This is the archive whose mapped operating point uses ordered `POLICY31` at 0.40.

```sh
mkdir .pipeline/no-evaluation
printf '%s\n' model,dataset,benchmark_job > .pipeline/no-evaluation/results.csv
gate_git_sha=$(git rev-parse HEAD)
if uv run --locked --no-sync python -m pii_pseudonymizer.gate checkpoint \
    --model-file models/teacher-v2/model.tar.gz --thresholds demonstration \
    --benchmark-job demo-no-evaluation --git-sha "$gate_git_sha" \
    --results-dir .pipeline/no-evaluation > .pipeline/no-evaluation-gate.log 2>&1; then
  gate_status=0
else
  gate_status=$?
fi
cat .pipeline/no-evaluation-gate.log
expected='T2-dev evaluation: FAIL - no T2-dev evaluation results for checkpoint in this job'
if [ "$gate_status" -ne 1 ] || ! grep -Fxq "$expected" .pipeline/no-evaluation-gate.log; then
  printf '%s\n' 'Scenario 2 did not produce the expected missing-evaluation failure.' >&2
  exit 1
fi
```

Expect exit status 1 and the missing-evaluation FAIL line. Keep the log and the MLflow run link showing `gate_status=FAIL` and the archive SHA-256. Continue to scenario 3 in the same shell once both failures match.

## 3. Publish the delivered int8 student and install it on the laptop

Dispatch `publish-delivered-student`. Check **PASS**, a measured recall of at least `837/1080` and `student-distilled-int8` with ordered `POLICY31` at 0.40 in the Summary. The Mac measured `954/1080`. The hosted count may differ slightly and is recorded in the Summary. With the `web` input on, also check the **Web delivery gate** section: PASS, the ONNX recall (the Mac measured `952/1080`), 105/105 browser parity and the web archive SHA-256. Approve **demo-publish** once: both publishing jobs are waiting. Wait for the publication Summary with the version, archive URI and generation, gate run ID, and verified offer, and for the **Web publication** and **Web deployment** sections with the `pii-student-web` version and the SHA-256 the site serves. Continue to the laptop install below.

### Local fallback for scenario 3

Run this in the fallback worktree after preserving the scenario 1 and 2 files. Use the gate login for `gate` and switch to the publishing login before `publish_student`.

```bash
mv .pipeline .pipeline-scenarios-1-2
gate_student() {
  uv run --locked --no-sync python -m pii_pseudonymizer.demo_publish "$1" stage &&
    uv run --locked --no-sync dvc repro evaluate &&
    uv run --locked --no-sync python -m pii_pseudonymizer.training_pipeline gate &&
    uv run --locked --no-sync python -m pii_pseudonymizer.training_pipeline verdict &&
    cp dvc.yaml dvc.lock .pipeline/
}
publish_student() {
  local gate_run_id
  gate_run_id=$(python3 -c 'import json; print(json.load(open(".pipeline/gate.json"))["run_id"])') || return
  uv run --locked --no-sync python -m pii_pseudonymizer.registry \
    --archive .pipeline/model.tar.gz --gate-run-id "$gate_run_id" \
    --model student --target demo
}
gate_student publish-delivered-student
```

Expect `demonstration recall: PASS` with `954/1080` and the 0.40 operating point. Use the publishing login after the verdict succeeds.

```bash
publish_student
```

In MLflow, check the version's gate run, archive hash, `archive_uri` and `archive_generation`. Confirm the backend offers this version and the SHA-256 starts with `a450a8ca`. Use the actual registry version in the evidence. The first publication in an empty registry is v1. [Pre-grant both exact objects](gcp-setup.md#demo-publication-from-github-actions)

### Install on the laptop

In the laptop shell at `DEMO_REV`, load the demo token from Secret Manager. Keep tracing off and keep the same shell and store for scenario 4. Supply the app project's `SENTRY_DSN` privately if collecting the normal Sentry baseline.

```sh
set +x
PII_BACKEND_URL=$(gcloud --configuration=tsm-machledata run services describe pii-backend-demo \
  --project=tsmmachledata-projet --region=europe-west4 --format='value(status.url)') || exit 1
PII_BACKEND_TOKEN=$(gcloud --configuration=tsm-machledata secrets versions access latest \
  --project=tsmmachledata-projet --secret=pii-backend-demo-token) || exit 1
PII_MODEL_STORE=$(mktemp -d "${TMPDIR:-/tmp}/pii-demo-store.XXXXXX") || exit 1
test -n "$PII_BACKEND_URL" && test -n "$PII_BACKEND_TOKEN" || exit 1
export PII_BACKEND_URL PII_BACKEND_TOKEN PII_MODEL_STORE PII_MODEL_CHANNEL=demo PII_APP_PORT=8501
unset PII_MODEL_DIR PII_TEST_SLOWDOWN_SECONDS
uv run --locked --no-sync python -m pii_pseudonymizer
```

Click **Install latest approved detection model**, then send a short prompt with fake data. Open **Installed models** and keep the screenshot, the installation record, the `models:/pii-student-demo/<version>` identifier, the MLflow version link and the PASS report. Match the installed hash and gate run ID to the published version. Keep the signed URL and token out of the evidence.

## 4. A failed download keeps the installed version

Once the laptop installation in scenario 3 is recorded, dispatch `publish-control-student`. Check **PASS**, a measured recall of at least `837/1080` and `student-control-int8` with ordered `POLICY31` at 0.65 in the Summary. The Mac measured `895/1080`. The hosted count may differ slightly and is recorded in the Summary. Approve **demo-publish** and wait for the Summary to confirm the backend offers the new version and full archive SHA-256. Continue to the laptop proxy steps below.

### Local fallback for scenario 4

After installing the delivered student, switch back to the gate login. Keep scenario 3's evidence and stage the control.

```bash
mv .pipeline .pipeline-scenario-3
gate_student publish-control-student
```

Expect a separate demonstration PASS with `895/1080` at 0.65. Switch to the publishing login once the verdict succeeds.

```bash
publish_student
```

Retain the backend's read grants on both exact archives. Confirm `/models/demo/latest` offers the new control version and the SHA-256 starts with `2adadd6e`. An unreadable object makes the backend fall back before the laptop can attempt the download.

### Block the archive download on the laptop

Record the active hash from the app and stop it. In the same laptop shell, take a read-only snapshot of the installation rows and point the app's HTTPS proxy at a closed loopback port. Use a subshell so only this app launch inherits the proxy settings. Both the offer and archive requests use the proxy-aware Python opener. `NO_PROXY` lets the exact backend and Sentry hostnames and loopback connect directly. The Cloud Storage download goes to the closed proxy port. Any other HTTPS host outside the bypass list would also use that proxy.

```sh
DB="$PII_MODEL_STORE/pii-student-demo/installed.sqlite3"
EVIDENCE=$(mktemp -d "${TMPDIR:-/tmp}/pii-demo-evidence.XXXXXX")
installed_rows() {
  sqlite3 -readonly -header -tabs "$DB" \
    'SELECT version, sha256, gate_run_id, size_bytes, installed_at FROM installed ORDER BY version;'
}
installed_rows > "$EVIDENCE/installed-before.tsv"
(
  set -e
  set +x
  PROXY_PORT=18888
  python3 - "$PROXY_PORT" <<'PY'
import socket
import sys

try:
    with socket.create_connection(("127.0.0.1", int(sys.argv[1])), timeout=1):
        raise SystemExit("Choose a closed loopback port for the proxy.")
except ConnectionRefusedError:
    pass
PY
  NO_PROXY=$(python3 - <<'PY'
import os
from urllib.parse import urlsplit

backend = urlsplit(os.environ["PII_BACKEND_URL"]).hostname
sentry = urlsplit(os.environ.get("SENTRY_DSN", "")).hostname
if not backend or not backend.endswith(".run.app"):
    raise SystemExit("Set PII_BACKEND_URL to the demo Cloud Run origin.")
if os.environ.get("SENTRY_DSN") and not sentry:
    raise SystemExit("Check the Sentry DSN before starting the app.")
hosts = [backend, "localhost", "127.0.0.1", "::1", "[::1]"]
if sentry:
    hosts.append(sentry)
print(",".join(hosts))
PY
  )
  unset HTTP_PROXY http_proxy ALL_PROXY all_proxy
  export HTTPS_PROXY="http://127.0.0.1:$PROXY_PORT" NO_PROXY
  export https_proxy="$HTTPS_PROXY" no_proxy="$NO_PROXY"
  uv run --locked --no-sync python -m pii_pseudonymizer
)
```

Click **Install any available model update**. On the first pair, the warning reads “The download for v2 could not start, so the app is still using pii-student-demo v1.” Save the warning and active hash for the actual version numbers. Send another short fake prompt with the retained model. Stop the app and compare the rows.

```sh
installed_rows > "$EVIDENCE/installed-after.tsv"
diff -u "$EVIDENCE/installed-before.tsv" "$EVIDENCE/installed-after.tsv"
```

Expect no differences. Check that the active hash is still the one recorded in scenario 3 and the second version has no installation entry. Restart from the original shell to resume ordinary connectivity.

## 5. An injected slowdown fires the alert

Record a normal masking time during rehearsal. Before the presentation, confirm that the app project's `pseudonymization_time` rule is resolved (`OK`) and uses p95 above 10,000 milliseconds over 10 minutes. Check that the app has that project's `SENTRY_DSN`. [Alert setup](architecture.md#monitoring) · [NoeBerdoz/poyamask#65](https://github.com/NoeBerdoz/poyamask/issues/65)

Early in the demo, send three to five short fake requests from the warmed app on port 8502 started during preparation. Keep it alive for at least 15 seconds after the last request so the metrics can flush. Watch the Sentry rule for a new incident and record its window, threshold and observed p95. If the alert arrives too late to show live, use the dated rehearsal link or screenshot and say when it was captured. Stop the separate process after collecting evidence.

## Rehearsal checklist

- [ ] Pin `DEMO_REV` after both PRs merge. Check that each gate uses that revision, that the last **Deploy code** run on `main` succeeded, and that `params.yaml` is unchanged since `DEMO_REV`.
- [ ] Confirm access to the four DVC archives, frozen T2-dev, MLflow, the demo backend and the app's Sentry project.
- [ ] Pre-pull the archives, time one install on the presentation network, and warm up the backend.
- [ ] Rehearse all five scenarios with a fresh foreground store. Check the exact refusal counts, record the measured student counts, and check that the degraded checkpoint trails by at least 3 percentage points.
- [ ] Publish the delivered int8 student first and the int8 control second, each after its own demonstration PASS. Check the exact-object read grants and record the registry version numbers.
- [ ] Check the refused archive download, unchanged SQLite rows and active hash, and a successful fake prompt after the failure. Match all installs to same-hash PASS runs and record zero unmatched installs.
- [ ] Check the Sentry rule is resolved before presenting. Warm the separate app, record a dated rehearsal alert as fallback and keep the slow app alive for the flush.
- [ ] With the `web` input on, check the web gate PASS, the `pii-student-web` version and the served SHA-256 under `/models/` on https://poyamask.web.app. Keep `web-gate-evidence` and `web-deploy-evidence`.
- [ ] Link the five pieces of evidence in [NoeBerdoz/poyamask#67](https://github.com/NoeBerdoz/poyamask/issues/67).
