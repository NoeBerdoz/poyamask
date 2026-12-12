# O5 demonstration, 7 December 2026

## How a model reaches production (9 December 2026)

Code is reviewed by people in pull requests and deployed after CI. Models are promoted by the champion/challenger gate without a click: each delivery channel compares the new model with the model it serves today, and publishes the new one only when it is at least as good. People can roll a channel back to an earlier version with one workflow dispatch. Humans keep two powers: reviewing code, and triggering a rollback.

Each channel has one production model, its **champion**: the version that the MLflow registered-model alias `champion` names. The desktop app gets it from `pii-student-demo`, the web site from `pii-student-web`. **Actions → Demo gate and publish** scores a challenger against its channel's champion in the same job, on the same runner, and decides with exact fractions. Equality passes, so republishing the same model passes when its scores are identical. The two channels decide independently. The rules are `DESKTOP_RULE` and `WEB_RULE` in [champion.py](../src/pii_pseudonymizer/champion.py).

| Channel | Challenger | Champion | It passes when, as exact fractions |
| --- | --- | --- | --- |
| Desktop (`pii-student-demo`) | the scenario's PyTorch archive | the desktop champion's int8 archive, scored in the same job with the same int8 runtime (onednn reduced range on x86_64) | strict recall ≥ the champion's; character precision ≥ the champion's; recall ≥ 95/100 of teacher v1's same-job recall; Swiss recall of regex plus the model ≥ 99/100; size ≤ 1/8 of the teacher (`teacher_size_bytes`); p95 latency ≤ 2/3 of teacher v1's same-job p95; the champion is the archive pinned in `quality_gate.release` |
| Web (`pii-student-web`) | the ONNX archive exported in CI from the dispatched student's fp32 checkpoint (delivered or control), at the page's 0.40 cutoff | the web champion's ONNX archive, downloaded from the registry by its recorded generation and SHA-256 | strict recall ≥ the champion's; character precision ≥ the champion's; size ≤ 1/8 of the teacher; 105/105 browser parity of the challenger (ONNX Runtime Web 1.31.1 in headless Chrome against native ONNX Runtime 1.32.0 at `basic`) |

All scores are model-only on frozen T2-dev. The thresholds are those of `quality_gate.release` in `params.yaml`, unchanged. The ONNX archive is never compared with the PyTorch champion.

**Why the floor was not enough.** From 7 to 9 December the demonstration gate compared one model with a fixed floor (`quality_gate.demonstration.min_recall`, `837/1080`) and a person then approved the publication in the `demo-publish` environment. Those runs, including run 48262866085 on 9 December, used the floor and the human approval. The int8 control student protected 895/1,080 spans on the laptop: it passed the floor although it is worse than the delivered student that the app already served. A floor answers "is this model good enough?", not "is it better than production?". The champion/challenger gate answers the second question, so the control now fails and nothing is published. The floor stays in `params.yaml` for the training pipeline's own check (`training.yml`).

**The champion before the first promotion.** No alias exists until the first promotion. The desktop champion is then the newest verified version of the archive pinned in `quality_gate.release.champion_archive_sha256` (`a450a8ca…`, version 4 on 9 December), and the web champion the newest verified version of `WEB_BOOTSTRAP_SHA256` in `champion.py`, the archive the site served on 9 December (`de0e0f83…`, version 1). The demo backend uses the same resolver, so it offers what the gate takes as the champion. The bootstrap is pinned by archive, not by version number: it is the newest verified version of the pinned bytes. If a first publication fails after it registered its version (same bytes, the pin) and before it moved the alias, that new version becomes the bootstrap champion for every later gate, while the site may still serve v1, and a new web promotion then refuses because the site does not serve the champion. Recover by rerunning the failed publish job of that same run while its `web-onnx-archive` artifact exists (three days): its checks leave out its own registration, so it finishes the promotion and the alias then decides. After that window, release the registered version with a web rollback once the alias exists, or ask an MLflow admin to set the `champion` alias on the version the site serves. After the first promotion the alias is the single source of truth. The release pins are still read by the release job of `training.yml`, so until they are retired the desktop rule also checks that the desktop champion is the pinned archive. When a new desktop archive wins, its promotion moves the alias, and every later desktop gate fails on that check until a reviewed pull request updates the pins to the new champion. A desktop rollback therefore only goes back to versions of the pinned archive: a rollback to another archive is refused, because every later gate would fail and the pin update would change the policy digest that the champion's own gate run is checked against. To serve another desktop archive, change the pin in a reviewed pull request and let that archive win a gate.

**Who can do what.** The gates resolve the champion with a read-only MLflow login (`actions-champion-reader`) and the gate identity in `training-gate`. Only the two publish jobs and the two rollback jobs enter the `model-publish` environment, which has no reviewer, and get the publishing identity and login. `demo-publish` keeps the owner as required reviewer: a rerun of a publish job from a run before the cutover names that environment, so it still waits for the owner's approval, and the earlier runs and their evidence stay.

**Promotion.** On PASS, a channel's publish job first checks that the champion is still the one its gate scored, before it registers anything. A rerun of an old PASS after another promotion or a rollback therefore stops there. The job then registers the challenger and moves the alias by compare-and-set: it reads the alias, checks that it still names the champion the gate scored (or, before the first promotion, that no alias is set and the bootstrap champion is unchanged), sets it and reads it back. The publication also refuses any gate run without `gate_rule=champion-challenger`. The desktop job then checks that the demo backend offers the new version. Right after the alias moves, the backend asks MLflow again within its short budget and answers 503 when MLflow is slow, so this check, like the one after a desktop rollback, tries up to six times over about 90 seconds while the backend answers 502, 503, 504 or cannot be reached. Any other status, or an offer for another version, gate or SHA-256, fails at once. On FAIL nothing is published and the channel keeps its champion.

**The web site and the web alias move together.** The web job reads the live Hosting release before it changes anything. Each release message starts with `commit <sha>. Actions run <id>. pii-student-web vN. Replaces <Hosting version>`: that part is never cut when Hosting's 255-character limit shortens the message. A version put back keeps the message of its own last release. If the site already serves the champion, the job releases the new version, checks the live files, then moves the alias. If an earlier attempt released the new version but did not move the alias, a retry checks the live files and moves it. If the site serves anything else, the job first releases again the version that release replaced. If a step fails or the run is cancelled after the release and before the alias moved, a last step releases the earlier version again, so the site and the alias name the same version. Every job that writes to Hosting (this one, the web rollback and the code deployment) runs in one concurrency group, `hosting-poyamask`, until the alias has moved.

**Rollback.** Open **Actions → Roll back a model channel → Run workflow** on **main**, choose the channel, and give an earlier version number and its archive SHA-256 (from that version's run Summary or the registry). The job checks the version against its own gate run and the approved `params.yaml`, downloads its archive at the recorded GCS generation, checks the SHA-256 you gave, checks that the commit the target's own gate ran at passed CI on `main` and is the merge of a pull request (or that the owner dispatched the rollback), and only then moves the alias by compare-and-set. A desktop rollback stays on the pinned archive (see above). A web rollback is refused when the browser runtime of the approved revision (`web/browser/src/`, `worker.js`, the npm manifest and lock, `tokenizer_config.json`) differs from the one at the target version's gate commit, because its browser parity PASS was for that runtime. The web site is redeployed from the target's bytes with the same staging, live checks and recovery as a promotion, then the alias follows. For the desktop channel the backend confirms the alias with MLflow on every request before it signs an offer, so a new install gets the rolled-back version at the next request. When MLflow does not answer within the backend's short budget, the backend keeps offering what it last confirmed (up to 24 hours), so a rollback takes effect as soon as MLflow answers. A desktop app that has already installed a newer version keeps it, because the app refuses an offer older than its newest installed version. A rollback only goes back: a newer model reaches a channel through the gate. Versions published under the floor stay verifiable, so a rollback can return to them.

**Determinism.** On one laptop with the locked environment, four exports of the browser archive (two in one process, two in separate processes) gave the same bytes, and two scores of the same archive gave the same counts. A laptop export and the CI export differ in bytes (`model.onnx` and the fp32 graph differ between the arm64 and x86_64 builds) but scored the same counts: 952/1,080 and character precision 12,019/12,688. The determinism of two exports on the hosted runner image is not measured. If a CI re-export differs from the web champion by one entity, the web verdict is FAIL, the site keeps its champion, and the run's evidence shows both counts. No tolerance is applied: none was decided before scoring for a reason that does not depend on the expected result. On the desktop channel, the delivered student and the champion, the same archive loaded twice in one process on the laptop, gave identical counts (954/1,080, character precision 12,052/12,724). The p95 check is the release rule's and is meant for the hosted x86_64 runner: there the release job of 7 December (Actions 47905785573, onednn reduced range) measured the student at 27.2% of teacher v1's p95, while on Apple silicon (qnnpack) the int8 student is barely faster than the teacher and fails it. The Actions verdict is the one that counts.

## One model, two delivery channels

For `publish-delivered-student` the jobs run in this order. `revision` reads `DEMO_REV`. `gate` resolves the desktop champion with the read-only login and scores the challenger, the champion and teacher v1 in one job. `web-gate`, which does not wait for `gate`, resolves the web champion the same way, downloads its archive by generation, exports the ONNX archive in CI, scores both in one job and checks the challenger in headless Chrome. `publish` (desktop) runs on a desktop PASS and `publish-web` (web) on a web PASS, without approval. `publish-control-student` runs the same jobs for the control student: its web archive is exported from its own fp32 checkpoint and judged by the same web rule. Turn the `web` input off to skip the web jobs, for example during the live presentation. [The web delivery](browser-detection.md#the-web-delivery-8-december-2026)

```text
revision ─┬─ gate ───── publish (desktop PASS only: check champion, register, move alias, check offer)
          └─ web-gate ─ publish-web (web PASS only: check champion, register, release, move alias)
```

## Code and models are delivered separately

Code is deployed automatically after CI passes on `main`, for commits that are the merge of a pull request with green CI (`main` is not protected: a direct push deploys only if the owner dispatches the run): `.github/workflows/deploy.yml` deploys the public and demo backends with a staged revision that must pass a probe before it gets traffic, then the site with the commit's code and the model the site already serves. Models are published only through this workflow's champion/challenger gate, without approval. The code deployment never registers, promotes or chooses a model: it keeps the web champion, checks that the live site serves that very version (the alias, or the bootstrap version before the first promotion), and stops if not. After this workflow publishes, the code deployment runs again and puts the newest site code back with the new model. The `revision` job stops the run at once, before any gate, unless `DEMO_REV` passed CI on `main`, is the merge of a pull request or the owner dispatched the run, includes the champion gate and, for a web release, the shared deploy steps. The rollback workflow applies the same checks to the revision it stages. [Code deployment from GitHub Actions](gcp-setup.md#code-deployment-from-github-actions)

**When the browser runtime changes on main**, **Deploy code** starts the `check-web-runtime` scenario of **Demo gate and publish** and waits for it. It checks the very archive the site serves, with the code about to go live. Follow the link in the deploy Summary for the two scores, size, browser parity and the staged worker's masking check. Only a PASS for that version, archive and commit lets the site deploy. A failed check leaves the site as it was. There is no desktop gate, new version or alias move. Leave `DEMO_REV` where it is for this check. It still selects the code for model publication and rollback.

## Prepare the rehearsal

Set `DEMO_REV` to the full commit SHA from `main` after the champion gate has merged, and set the `DEMO_REV` variable in GitHub’s `training-gate` environment to that SHA by hand: the code deployment does not change it. The merge itself deploys `pii-backend-demo` after CI, so the backend runs that commit or a newer one, and its offer follows the alias. The Actions gate and the local fallback both use this revision. Keep `params.yaml` byte-for-byte as committed. The deployed backend checks its SHA-256 against every gate before offering a version. Use GCP access for DVC and the archives, the read-only login `actions-champion-reader` and a login that can write to `tsm-gates`. Follow the [Cloud Run deployment steps](gcp-setup.md#model-delivery-permissions), the [registry access steps](model-registry.md#access) and the [champion gate setup](gcp-setup.md#automatic-promotion-and-rollback).

Before the rehearsal, pre-pull the archives, time one install on the presentation network, and warm up the backend with a short synthetic request. Use a fresh app store for each rehearsal and for the presentation. The registry keeps its version numbers. Each passing `publish-delivered-student` run publishes a new version of the same archive and moves the alias to it; record the actual version numbers.

For scenarios 1–4, open **Actions → Demo gate and publish → Run workflow**, choose **main**, then select the scenario below. Open the run's **Summary** for the verdict, the challenger and champion fractions, the champion's registry version, gate run ID, archive and policy SHA-256, and evaluation metrics when available. Download `demo-gate-evidence` for the gate report (`gate.json`: checks, fractions, champion record, runtime), DVC pipeline and lock, and gate log. The measured verdict alone decides publication. When it differs from what the scenario expects, the Summary and `gate.json` (`expectation_differences`) report it, and a genuine PASS is still published. Nothing waits for an approval. [Demo publication setup](gcp-setup.md#demo-publication-from-github-actions)

### Prepare the local fallback

The local fallback gates the scenarios on a laptop and records each verdict in MLflow. It never publishes: publication and the alias move only run in Actions, under the workflow's lock and checks. The delivered student cannot reach PASS on a laptop, because the release rule's p95 check is measured for the hosted x86_64 runner and the int8 student is barely faster than teacher v1 on Apple silicon. For scenario 3, show the hosted run's PASS and Summary instead. Run the commands in one Bash session, with the read-only login `actions-champion-reader` for `resolve` and the gate login for `record`. The champion is resolved again before each evaluation, so a promotion between two scenarios is taken into account.

```bash
set -euo pipefail
: "${DEMO_REV:?Set DEMO_REV to the approved full main SHA}"
REHEARSAL_DIR="$(mktemp -d)/demo"
git worktree add --detach "$REHEARSAL_DIR" "$DEMO_REV"
cd "$REHEARSAL_DIR"
uv sync --locked --group gliner2-tests --group model-delivery
uv run --locked --no-sync dvc pull data/test/t2-dev.jsonl.dvc \
  models/teacher-v1/epoch-1.tar.gz.dvc models/teacher-v1/model.tar.gz.dvc \
  models/teacher-v2/model.tar.gz.dvc \
  models/student/student-distilled-int8.tar.gz.dvc \
  models/student/student-control-int8.tar.gz.dvc
gate_scenario() {
  rm -rf .pipeline .champion dvc.yaml dvc.lock
  MLFLOW_TRACKING_USERNAME=actions-champion-reader MLFLOW_TRACKING_PASSWORD="$READER_PASSWORD" \
    uv run --locked --no-sync python -m pii_pseudonymizer.champion resolve \
      --channel desktop --out .champion/desktop.json &&
    uv run --locked --no-sync python -m pii_pseudonymizer.demo_publish "$1" stage \
      --champion .champion/desktop.json &&
    uv run --locked --no-sync dvc repro "$2" &&
    MLFLOW_TRACKING_USERNAME=actions MLFLOW_TRACKING_PASSWORD="$GATE_PASSWORD" \
      uv run --locked --no-sync python -m pii_pseudonymizer.demo_publish "$1" record
}
```

Set `READER_PASSWORD` and `GATE_PASSWORD` in the shell without echoing them (for example with `read -rs`), and `MLFLOW_TRACKING_URI`.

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

## 1. The first epoch fails against the champion

Dispatch `degraded-epoch-1`. The Summary shows **FAIL**, a challenger recall of `806/1080` against the champion's same-job recall, and the failed size check (the fp32 checkpoint is as large as the teacher). The run succeeds when the refusal is verified, and **publish** is skipped.

### Local fallback for scenario 1

```sh
gate_scenario degraded-epoch-1 evaluate
mv .pipeline/demo-evidence .pipeline-epoch-1
```

The gate log shows `champion recall: FAIL - challenger 806/1080 < champion …`, and `gate.json` has no `expectation_differences`. Keep the evidence folder and the MLflow gate run link. This needs the epoch-one archive from [NoeBerdoz/poyamask#117](https://github.com/NoeBerdoz/poyamask/pull/117).

## 2. An archive without evaluation results is refused

Dispatch `missing-evaluation`. The Summary shows **FAIL** with “no T2-dev evaluation results for checkpoint in this job” and a recorded MLflow gate run. The run succeeds when this refusal is verified, and **publish** is skipped.

### Local fallback for scenario 2

The DVC `train` stage runs, `evaluate` does not, and the gate receives a results file with only a header.

```sh
gate_scenario missing-evaluation train
mv .pipeline/demo-evidence .pipeline-missing-evaluation
```

Expect `T2-dev evaluation: FAIL - no T2-dev evaluation results for checkpoint in this job` and a recorded MLflow run with `gate_status=FAIL` and the archive SHA-256.

## 3. Publish the delivered int8 student and install it on the laptop

Dispatch `publish-delivered-student`. The delivered student is the champion's archive, so its same-job scores are equal to the champion's and the Summary shows **PASS** with equal fractions (`student-distilled-int8`, ordered `POLICY31` at 0.40). **publish** starts at once: it registers a new `pii-student-demo` version, moves the `champion` alias to it and checks the backend's offer. With the `web` input on, also check the **Web delivery gate** section: PASS, the challenger and champion ONNX fractions (the CI export of 9 December protected `952/1080`), 105/105 browser parity, and then the **Web publication** and **Web deployment** sections with the new `pii-student-web` version and the SHA-256 the site serves. Continue to the laptop install below.

### Local fallback for scenario 3

There is none for the PASS: on a laptop the p95 check fails (see [Prepare the local fallback](#prepare-the-local-fallback)). Show the Summary of the last hosted `publish-delivered-student` run: PASS, the equal fractions, the `champion` alias moved to its version and the verified backend offer. In MLflow, check that version's gate run, archive hash, `archive_uri`, `archive_generation`, and that the `champion` alias names it. Confirm the backend offers it and that its SHA-256 starts with `a450a8ca`. [Pre-grant both exact objects](gcp-setup.md#demo-publication-from-github-actions)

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

## 4. The control is refused, and a failed download keeps the installed version

Once the laptop installation in scenario 3 is recorded, dispatch `publish-control-student`. The Summary shows **FAIL**: the control's recall is below the champion's in the same job (on the laptop, 895/1,080 against 954/1,080). Its character precision is higher (11,518/11,990 against 12,052/12,724), but each of the two must be at least the champion's. On 7 December it passed the `837/1080` floor and was published. Now nothing is published and the backend keeps offering the champion.

With the `web` input on, the same run also shows the web channel refusing the control. Its **Web delivery gate** section shows **FAIL (the scenario expects FAIL)**: the web gate exported the control's fp32 checkpoint to the browser archive in CI, scored it and the web champion in the same job, and checked it in headless Chrome. At the page's 0.40 cutoff the control finds more entities than the web champion but is less precise. On an Apple silicon laptop on 9 December: recall 973/1,080 against 952/1,080 (PASS), character precision 12,173/12,965 against 12,019/12,688 (FAIL), size and 105/105 browser parity PASS. **publish-web** is skipped and the site keeps its champion. The hosted runner's counts are the ones that count; if it ever recorded PASS, the Summary would say that the scenario expected FAIL and the PASS would be published like any other. [Why 0.40](browser-detection.md#the-control-student-on-the-web-9-december-2026)

To show that a failed download keeps the installed version, dispatch `publish-delivered-student` once more. It passes against itself and publishes a new version of the same archive, which becomes the champion. Do not install it yet: block its download on the laptop as below.

### Local fallback for scenario 4

```bash
gate_scenario publish-control-student evaluate
mv .pipeline/demo-evidence .pipeline-control
```

Expect `champion recall: FAIL`. The local fallback publishes nothing. For the failed download, dispatch `publish-delivered-student` in Actions as above and confirm `/models/demo/latest` offers the new version.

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

Click **Install any available model update**. The warning reads “The download for v<new> could not start, so the app is still using pii-student-demo v<installed>.” with the actual version numbers. Save the warning and active hash. Send another short fake prompt with the retained model. Stop the app and compare the rows.

```sh
installed_rows > "$EVIDENCE/installed-after.tsv"
diff -u "$EVIDENCE/installed-before.tsv" "$EVIDENCE/installed-after.tsv"
```

Expect no differences. Check that the active hash is still the one recorded in scenario 3 and the second version has no installation entry. Restart from the original shell to resume ordinary connectivity.

## 5. An injected slowdown fires the alert

Record a normal masking time during rehearsal. Before the presentation, confirm that the app project's `pseudonymization_time` rule is resolved (`OK`) and uses p95 above 10,000 milliseconds over 10 minutes. Check that the app has that project's `SENTRY_DSN`. [Alert setup](architecture.md#monitoring) · [NoeBerdoz/poyamask#65](https://github.com/NoeBerdoz/poyamask/issues/65)

Early in the demo, send three to five short fake requests from the warmed app on port 8502 started during preparation. Keep it alive for at least 15 seconds after the last request so the metrics can flush. Watch the Sentry rule for a new incident and record its window, threshold and observed p95. If the alert arrives too late to show live, use the dated rehearsal link or screenshot and say when it was captured. Stop the separate process after collecting evidence.

## Rehearsal checklist

- [ ] Pin `DEMO_REV` after the champion gate merges. Check that each gate uses that revision, that the last **Deploy code** run on `main` succeeded, and that `params.yaml` is unchanged since `DEMO_REV`.
- [ ] Confirm access to the four DVC archives, teacher v1, frozen T2-dev, MLflow, the demo backend and the app's Sentry project. Check that `model-publish` has no required reviewer and that `demo-publish` still has one.
- [ ] Pre-pull the archives, time one install on the presentation network, and warm up the backend.
- [ ] Rehearse all five scenarios with a fresh foreground store. Check the degraded count `806/1080`, the challenger and champion fractions of each student, and the champion version each run names.
- [ ] Check that the delivered student publishes a new version and moves the `champion` alias without approval, and that the control is refused on the desktop and, with `web` on, on the web. Check the exact-object read grants and record the registry version numbers.
- [ ] Rehearse one rollback per channel to the version before the last promotion, and check the offer or the site afterwards. Promote again with `publish-delivered-student`.
- [ ] Check the refused archive download, unchanged SQLite rows and active hash, and a successful fake prompt after the failure. Match all installs to same-hash PASS runs and record zero unmatched installs.
- [ ] Check the Sentry rule is resolved before presenting. Warm the separate app, record a dated rehearsal alert as fallback and keep the slow app alive for the flush.
- [ ] With the `web` input on, check the web gate PASS, the `pii-student-web` version and the served SHA-256 under `/models/` on https://poyamask.web.app. Keep `web-gate-evidence` and `web-deploy-evidence`.
- [ ] Link the five pieces of evidence in [NoeBerdoz/poyamask#67](https://github.com/NoeBerdoz/poyamask/issues/67).
