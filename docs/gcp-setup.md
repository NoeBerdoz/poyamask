# GCP setup for cloud training

This note records the state of the GCP project for the first fine-tuning run
(NoeBerdoz/poyamask#7) and the steps to deploy MLflow.

Checked on **2026-11-02** in the Google Cloud console. Updated on **2026-11-09**
after the first training run (API, training quota and actions). The steps of that
run are in [cloud-training.md](cloud-training.md).

## Summary

| Item | Value | Status |
|---|---|---|
| Organisation | `tsmmachledata-org` | OK |
| Project | `tsmmachledata-projet` (number `517094606847`) | OK |
| Billing account | Billing Account for Education (paid account) | OK |
| Credits | "MachLeData sep26": **$50.00** left of $50.00, one-time | OK, but small |
| Credit validity | 2026-10-26 → **2027-09-29** | OK |
| Cost so far (Nov 2026) | $0.00 | OK |
| Training service | Agent Platform (formerly Vertex AI), managed training jobs | Decided |
| Region | `europe-west4` (Netherlands) | Decided |
| Target GPU | 1 × NVIDIA T4 (16 GB) or L4 (24 GB) | Decided |
| Compute Engine API | Enabled | OK |
| Vertex AI / Agent Platform API | Enabled on 2026-11-09 | OK |
| Agent Platform training quota (`custom_model_training_nvidia_t4_gpus` / `_l4_gpus`), europe-west4 | T4: 1 since 2026-11-09 (was 0). L4: not requested | OK |
| `NVIDIA_T4_GPUS`, europe-west4 (standard and preemptible) | 1 | OK |
| `NVIDIA_L4_GPUS`, europe-west4 (standard and preemptible) | 1 | OK |
| `GPUS_ALL_REGIONS` (global, Compute Engine) | 0 | Not needed (no VM) |
| Large GPUs (A100, H100, H200, B200), europe-west4 | 0 | Not needed |
| Quota request sent | T4 training quota, 1 GPU, accepted in about 20 min (2026-11-09) | Done |

## Findings

**Training service.** Training runs on **Agent Platform** (formerly Vertex AI)
as managed training jobs, not on a Compute Engine VM we manage ourselves. So the
quotas that matter are the **Agent Platform training quotas**, not the Compute
Engine ones.

**Agent Platform API.** The Vertex AI / Agent Platform API
(`aiplatform.googleapis.com`) was not enabled on 2026-11-02. Without it, training
jobs cannot run and their quotas do not appear in the console. We enabled it on
2026-11-09.

**Region and GPU.** We stay in europe-west4 (Netherlands). T4 and L4 GPUs are
available in zones a, b and c. A small model like GLiNER2-PII does not need a
large GPU: one T4 or one L4 is enough. The A100/H100 quotas are 0 and we do not
plan to request them.

**Compute Engine GPU quota.** `GPUS_ALL_REGIONS` is 0, so no GPU VM can start in
Compute Engine. This does not block managed training jobs. Request
`GPUS_ALL_REGIONS = 1` only if we ever need a GPU VM (e.g. for debugging).

**Budget.** $50 of credits is enough for the short test run of this issue, but
probably not for full teacher fine-tuning and distillation. Keep test runs
small, use the cheapest GPU that works (T4), and set a budget alert.

## Actions

- [x] Enable the Vertex AI / Agent Platform API (`aiplatform.googleapis.com`).
- [x] Check `custom_model_training_nvidia_t4_gpus` / `_l4_gpus` in europe-west4;
      request 1 if it is 0. Record date and status here.
- [ ] Set a budget alert on the billing account (50% and 90% of $50).
- [ ] Later, if we need a GPU VM: request `GPUS_ALL_REGIONS = 1` (Compute Engine).

## How to reproduce the check (console)

Select the project `tsmmachledata-projet` at the top left of
[console.cloud.google.com](https://console.cloud.google.com), then:

1. **Project**: Dashboard → *Project info* card (name, number, ID).
2. **Billing**: ☰ → *Billing* → *Overview* (billing account, cost this month).
   Billing account management → *Your projects* shows which billing account the
   project uses.
3. **Credits**: *Billing* → *Credits* (name, remaining value, start/end date).
4. **APIs**: ☰ → *APIs & Services* → *Enabled APIs & services*. Look for
   *Compute Engine API* and *Vertex AI API* (Agent Platform).
5. **Quotas**: ☰ → *IAM & Admin* → *Quotas & System Limits*. Filter on:
   - `custom_model_training_nvidia_t4_gpus` / `custom_model_training_nvidia_l4_gpus`
     + `europe-west4` (only listed once the Agent Platform API is enabled)
   - `NVIDIA_T4_GPUS` / `NVIDIA_L4_GPUS` + `europe-west4`
   - `GPUS_ALL_REGIONS`

## How to enable the Agent Platform API

☰ → *APIs & Services* → *Library*, search for "Vertex AI" (or "Agent Platform"),
open it and click **Enable**.

## How to request a quota increase

In *IAM & Admin* → *Quotas & System Limits*: filter on the quota, tick the row,
click **Edit quotas**, set the new value (ask for the smallest useful value: 1)
and add a short justification, for example:

> Master's project (HES-SO MSE, TSM MachLeData): fine-tuning a small NER model
> (GLiNER2-PII) for PII pseudonymization. One GPU for short training runs.

Approval can take from a few minutes to several days. Google may also ask for
some billing history on new accounts.

## How to set a budget alert

*Billing* → *Budgets & alerts* → *Create budget*: scope the project
`tsmmachledata-projet`, amount $50, alert thresholds at 50% and 90%, email to
the billing admins.

## After the first training run

- The first training run is done (2026-11-09), see [cloud-training.md](cloud-training.md).
- Its real cost goes in cloud-training.md once the billing report shows it (NoeBerdoz/poyamask#27).
- Run the MLflow proof below before teacher fine-tuning.

## MLflow tracking and model registry

Deploy NoeBerdoz/poyamask#62 from the clean pull request head in Bash. Work through the numbered steps in order. Repeat the definitions whenever you open a new shell. Verify IAM, CPU quota, TLS issuance and the three client writes during deployment.

Every command uses a gcloud configuration named `tsm-machledata`, so your active configuration never changes. If you do not have it yet, create it once:

```bash
gcloud config configurations create tsm-machledata --no-activate
gcloud --configuration=tsm-machledata auth login tsmmachledata@gmail.com
gcloud --configuration=tsm-machledata config set project tsmmachledata-projet
```

### 1. Set the deployment variables

```bash
gc() { gcloud --configuration=tsm-machledata "$@"; }
remote() { gc compute ssh "$V" --tunnel-through-iap --zone="$Z" --command="$1" -- -T; }
https_rule() { gc compute firewall-rules list --filter='name=mlflow-https' --format='value(name)'; }
P=tsmmachledata-projet A=tsmmachledata@gmail.com R=us-central1 Z=us-central1-a V=mlflow
B=gs://tsmmachledata-projet-mlflow J="mlflow-training@$P.iam.gserviceaccount.com"
D="$HOME/.config/tsm-mlflow" REV=$(git rev-parse HEAD) DOMAIN=${DOMAIN:-sslip.io}
IP=$(gc compute addresses describe mlflow-ip --region="$R" --format='value(address)' 2>/dev/null) || IP=
DNS=${IP:+${IP//./-}.$DOMAIN} URI=${IP:+https://$DNS}
```

### 2. Enable APIs and create the VM and bucket

The VM is an `e2-medium`, about $24 for 730 hours in Iowa, plus any paid disk usage. It started as a free-tier `e2-micro` (about $6.11 for 730 hours outside the allowance), which was too slow under gate runs, see [Resize the VM](#resize-the-vm). [Free Tier](https://docs.cloud.google.com/free/docs/free-cloud-features#compute), [Iowa VM pricing](https://cloud.google.com/products/compute/pricing/general-purpose).

```bash
test "$(gc config get-value core/account)" = "$A" &&
  test "$(gc config get-value core/project)" = "$P" &&
  gc services enable compute.googleapis.com iap.googleapis.com iam.googleapis.com \
    secretmanager.googleapis.com storage.googleapis.com aiplatform.googleapis.com &&
  (gc compute networks describe mlflow-net >/dev/null 2>&1 ||
    gc compute networks create mlflow-net --subnet-mode=auto) &&
  (gc compute addresses describe mlflow-ip --region="$R" >/dev/null 2>&1 ||
    gc compute addresses create mlflow-ip --region="$R")
```

Repeat step 1 to read back the reserved IPv4. Then create the VM and bucket.

```bash
# Keep the boot disk when the VM is deleted.
test -n "$IP" &&
  (gc compute instances describe "$V" --zone="$Z" >/dev/null 2>&1 ||
    gc compute instances create "$V" --zone="$Z" --network=mlflow-net --tags=mlflow \
      --metadata=block-project-ssh-keys=TRUE \
      --machine-type=e2-medium --image-family=debian-12 --image-project=debian-cloud \
      --boot-disk-type=pd-standard --boot-disk-size=30GB --no-boot-disk-auto-delete \
      --address="$IP" --no-service-account --no-scopes) &&
  (gc storage buckets describe "$B" >/dev/null 2>&1 ||
    gc storage buckets create "$B" --location=europe-west4 --default-storage-class=STANDARD \
      --uniform-bucket-level-access --public-access-prevention)
```

### 3. Allow SSH through IAP

The IAM condition limits the tunnel to this VM and port 22. If a recreated VM has a different internal IP, remove the exact saved grant before recording and granting the new one. The firewall uses [Google’s IAP TCP forwarding range](https://docs.cloud.google.com/iap/docs/using-tcp-forwarding#create-firewall-rule).

```bash
LAN=$(gc compute instances describe "$V" --zone="$Z" \
  --format='value(networkInterfaces[0].networkIP)') &&
  test -n "$LAN" &&
  IAP_EXPRESSION="destination.port == 22 && destination.ip == '$LAN'" &&
  (
    umask 077
    mkdir -p "$D" && chmod 700 "$D" || exit 1
    if [[ -e "$D/iap-condition" ]]; then
      IFS= read -r previous < "$D/iap-condition" && test -n "$previous" || exit 1
      if [[ $previous != "$IAP_EXPRESSION" ]]; then
        grants=$(gc projects get-iam-policy "$P" --flatten='bindings[].members' \
          --filter="bindings.role='roles/iap.tunnelResourceAccessor' AND bindings.members='user:$A' AND bindings.condition.title='mlflow-ssh'" \
          --format='value(bindings.condition.expression)') || exit 1
        if [[ $'\n'$grants$'\n' == *$'\n'"$previous"$'\n'* ]]; then
          gc projects remove-iam-policy-binding "$P" --member="user:$A" \
            --role=roles/iap.tunnelResourceAccessor \
            --condition="title=mlflow-ssh,expression=$previous" --quiet || exit 1
        fi
      fi
    fi
    temp=$(mktemp "$D/.iap-condition.XXXXXX") &&
    printf '%s\n' "$IAP_EXPRESSION" > "$temp" && mv -- "$temp" "$D/iap-condition") &&
  gc projects add-iam-policy-binding "$P" --member="user:$A" --role=roles/iap.tunnelResourceAccessor \
    --condition="title=mlflow-ssh,expression=$IAP_EXPRESSION" &&
  (gc compute firewall-rules describe mlflow-iap >/dev/null 2>&1 ||
    gc compute firewall-rules create mlflow-iap --network=mlflow-net --target-tags=mlflow \
      --allow=tcp:22 --source-ranges=35.235.240.0/20)
```

### 4. Make the passwords and grant job access

Generate the five passwords in mode-0600 files outside the checkout. Keep the admin password in Noé’s password manager. Keep the current files for reruns.

```bash
(
  umask 077
  set -o pipefail
  mkdir -p "$D" && chmod 700 "$D" || exit 1
  for u in admin team training actions actions-proof; do
    test -s "$D/$u.pass" || openssl rand -hex 32 | tr -d '\n' > "$D/$u.pass" || exit 1
    chmod 600 "$D/$u.pass" || exit 1
  done
)
```

The job reads its secret and the named objects under `proof/`. It can create artifacts under `runs/`. The secret and its first version have separate checks so this step can resume after the secret is created. Remove any older unconditional bucket grants for this service account before using these bindings. [Cloud Storage IAM conditions](https://docs.cloud.google.com/storage/docs/access-control/iam#conditions).

```bash
OBJECTS="projects/_/buckets/${B#gs://}/objects"
(gc iam service-accounts describe "$J" >/dev/null 2>&1 ||
  gc iam service-accounts create mlflow-training) &&
  gc iam service-accounts add-iam-policy-binding "$J" --member="user:$A" \
    --role=roles/iam.serviceAccountUser &&
  (gc secrets describe mlflow-training-password >/dev/null 2>&1 ||
    gc secrets create mlflow-training-password --replication-policy=automatic) &&
  VERSION=$(gc secrets versions list mlflow-training-password --limit=1 --format='value(name)') &&
  { [[ -n $VERSION ]] || gc secrets versions add mlflow-training-password \
    --data-file="$D/training.pass"; } &&
  gc secrets add-iam-policy-binding mlflow-training-password --member="serviceAccount:$J" \
    --role=roles/secretmanager.secretAccessor &&
  gc storage buckets add-iam-policy-binding "$B" --member="serviceAccount:$J" \
    --role=roles/storage.objectViewer \
    --condition="title=read-proof,expression=resource.name.startsWith('$OBJECTS/proof/')" &&
  gc storage buckets add-iam-policy-binding "$B" --member="serviceAccount:$J" \
    --role=roles/storage.objectCreator \
    --condition="title=create-runs,expression=resource.name.startsWith('$OBJECTS/runs/')"
```

### 5. Install MLflow and open HTTPS

Check that any existing firewall rules match the settings in this guide. The installer uses the hashed server export and takes the passwords over IAP SSH stdin. It enables a 2 GiB swap file to absorb short memory spikes. MLflow runs with one worker and Basic Auth on loopback. Caddy for a new install starts after the installer reports success. Keep port 80 closed.

```bash
# Use the pinned server group with hashes from uv.lock.
test -n "$DNS" &&
  uv export --only-group mlflow-server --locked -o "$D/mlflow-server-requirements.txt" &&
  remote 'mkdir -p "$HOME/mlflow-setup"' &&
  gc compute scp --tunnel-through-iap --zone="$Z" \
    ops/mlflow/{install.sh,ensure-swap.sh,mlflow.service,Caddyfile} "$D/mlflow-server-requirements.txt" \
    "${V}:~/mlflow-setup/" &&
  RULE=$(https_rule) &&
  { if [[ -n $RULE ]]; then HTTPS_STATE=open; else HTTPS_STATE=closed; fi; } &&
  (set -o pipefail; awk 1 "$D"/{admin,team,training,actions,actions-proof}.pass |
    remote "sudo bash ~/mlflow-setup/install.sh '$DNS' '$HTTPS_STATE'") &&
  (gc compute firewall-rules describe mlflow-https >/dev/null 2>&1 ||
    gc compute firewall-rules create mlflow-https --network=mlflow-net --target-tags=mlflow \
      --allow=tcp:443 --source-ranges=0.0.0.0/0) &&
  remote 'if sudo systemctl is-active --quiet caddy; then sudo systemctl reload caddy; else sudo systemctl enable --now caddy; fi'
```

The installer rotates the admin password before opening HTTPS and checks the experiment grants. Each login can edit its own experiment. The `team` login also reads `tsm-training` and `tsm-gates`. Admin creates experiments and registered models in the default workspace.

Caddy obtains and renews the certificate using TLS-ALPN-01 on TCP 443. Wait for trusted HTTPS and a 401 for anonymous tracking access.

```bash
status=
for attempt in {1..30}; do
  status=$(curl --silent --output /dev/null --write-out '%{http_code}' --max-time 5 \
    --header 'Content-Type: application/json' --data '{}' \
    "$URI/api/2.0/mlflow/experiments/search") || status=
  if [[ $status == 401 ]]; then break; fi
  sleep 3
done
test "$status" = 401
```

### 6. Run the three proofs

Check the smoke image and CPU quota in `europe-west4` before submitting this billable job. It uses one CPU-only `n1-standard-4` and a 600-second limit. It downloads three named objects and reads its Secret Manager password as the job service account. The job name includes the commit so a rerun can reuse an active or successful submission.

```bash
JOB="mlflow-proof-$REV"
(
  set -o pipefail
  for f in src/pii_anonymizer/tracking.py params.yaml data/test/t2_pilot.jsonl.dvc; do
    git cat-file -e "$REV:$f" &&
      git show "$REV:$f" | gc storage cp - "$B/proof/$REV/${f##*/}" || exit 1
  done
) &&
  JOB_IDS=$(gc ai custom-jobs list --region=europe-west4 --format='value(name)' \
    --filter="displayName=$JOB AND NOT state:(JOB_STATE_FAILED JOB_STATE_CANCELLED JOB_STATE_EXPIRED)") &&
  if [[ -n $JOB_IDS ]]; then
    printf '%s\n' "$JOB_IDS"
  else
    gc ai custom-jobs create --region=europe-west4 --display-name="$JOB" \
      --service-account="$J" --config=ops/mlflow/proof-job.yaml --args="$REV,$URI"
  fi
```

Give a teammate the HTTPS URL and share the `team` password through the password manager. They use a clean checkout of the same commit and a local mode-0600 password file.

```bash
(
  export MLFLOW_TRACKING_URI='<tracking HTTPS URL>' MLFLOW_TRACKING_USERNAME=team
  MLFLOW_TRACKING_PASSWORD=$(cat "$HOME/.config/tsm-mlflow/team.pass") || exit 1
  export MLFLOW_TRACKING_PASSWORD
  uv run --locked python -m pii_anonymizer.tracking laptop "$(git rev-parse HEAD)"
)
```

Run the [GitHub credential migration](#keep-the-production-gate-password-on-main) before the
Actions proof. The connectivity workflow uses `actions-proof` with access to `tsm-gates-proof`.
Draft PRs skip that proof. Mark the reviewed PR ready once the proof login works.

The proof prints experiment and run IDs. Open the matching runs in MLflow and keep the UI links privately. Check `connectivity=1`, the full commit SHA, each DVC path and hash, the parsed experiment parameters and the raw-file SHA-256.

### 7. Check the registry and restart

As admin, create `connectivity-proof` and set its `training_run_id` tag to the training proof’s run ID.

```bash
gc compute instances stop "$V" --zone="$Z" &&
  gc compute instances start "$V" --zone="$Z"
```

After boot, check that `remote 'sudo swapon --show'` lists about 2 GiB at `/swapfile-mlflow`. Check the three run IDs, the registry tag and the grants. The `team` login should see all three runs. Each job login should see its own experiment only.

### Cost and recovery

| Resource | Estimated USD for 30 days |
|---|---|
| Iowa VM and disk | About $24 per 730 hours for the `e2-medium`. The 30 GB-month standard disk stays within the shared Free Tier. [Free Tier](https://docs.cloud.google.com/free/docs/free-cloud-features#compute) |
| Static IPv4 | About $3.60 for 720 hours, including time attached to a stopped VM. [Network pricing](https://cloud.google.com/vpc/network-pricing#ipaddress) |
| European Cloud Storage | About $0.10 for 5 GiB-month of Standard storage, plus operations and downloads. [Storage pricing](https://cloud.google.com/storage/pricing) |
| Secret Manager and TLS | $0 within six secret versions and 10,000 accesses per month. Let’s Encrypt certificates are free. [Secret Manager pricing](https://cloud.google.com/secret-manager/pricing), [Let’s Encrypt](https://letsencrypt.org/) |
| Total | About $3.70 before variable charges, optional snapshots and the one-off CPU proof, against $50 in credits. |

If the auth database is missing, run `bash ops/mlflow/teardown.sh --close-https` before restoring it or rerunning step 5. This closes ingress and stops Caddy. Step 5 reopens ingress after the installer succeeds.

Keep the boot disk and Caddy’s state across restarts. For a Let’s Encrypt limit, honor `Retry-After`. For a shared domain limit, set `DOMAIN=nip.io`, repeat step 1, rerun step 5 and update the client URLs and Actions secret. One DNS operator serves both names. [Let’s Encrypt limits](https://letsencrypt.org/docs/rate-limits/), [DNS operator](https://nip.io/).

### Add swap to an existing VM

Use the variables and helpers from step 1. The script needs 3 GiB free on the root filesystem when it creates the file. It enables 2 GiB of swap immediately and records it in `/etc/fstab` for the next boot. This command leaves the running MLflow service up and is safe to rerun.

```bash
remote 'sudo -n bash -s' < ops/mlflow/ensure-swap.sh &&
  remote 'sudo swapon --show && free -m && systemctl show mlflow -p NRestarts -p ActiveState'
```

Reopen the MLflow pages that triggered the outage and check that the proof gate can still write a run while someone browses the UI. Check the kernel log and the service's restart count for new failures. If MLflow still runs out of memory or sustained swapping slows the demo, resize the VM. [Iowa VM pricing](https://cloud.google.com/products/compute/pricing/general-purpose).

### Resize the VM

The static address `mlflow-ip` keeps the HTTPS name across a restart, and `mlflow.service` and Caddy start at boot. Check that no gate run is in progress, then stop, resize and start. MLflow is down for about a minute.

```bash
gc compute instances stop mlflow --zone=us-central1-a &&
  gc compute instances set-machine-type mlflow --zone=us-central1-a --machine-type=e2-medium &&
  gc compute instances start mlflow --zone=us-central1-a
```

`stop` shuts the VM down, `set-machine-type` changes its CPU and memory (only allowed while it is stopped), and `start` boots it again with the same disk and address. Then check that `/health` answers 200 on the HTTPS name.

On 8 December 2026 the `e2-micro` (1 GB of memory, swapping) took about 9 s per version search while gate runs used it, so the demo backend timed out. We resized it to `e2-medium`.

### Optional daily backups

Recommended because the registry and tracking database are the O5 record. Same-region Standard snapshots are incremental and cost about $0.05 per billed GiB-month, or $0.25 for a 5 GiB average. The policy takes a daily snapshot at 04:00 UTC and keeps it for seven days. [Snapshot pricing](https://cloud.google.com/compute/disks-image-pricing#disk).

```bash
(gc compute resource-policies describe mlflow-daily --region="$R" >/dev/null 2>&1 ||
  gc compute resource-policies create snapshot-schedule mlflow-daily --region="$R" \
    --daily-schedule --start-time=04:00 --max-retention-days=7 --storage-location="$R" \
    --on-source-disk-delete=apply-retention-policy) &&
  POLICIES=$(gc compute disks describe "$V" --zone="$Z" --format='value(resourcePolicies)') &&
  { [[ $POLICIES == *"/mlflow-daily"* ]] ||
    gc compute disks add-resource-policies "$V" --zone="$Z" --resource-policies=mlflow-daily; }
```

### Teardown

Export the O5 evidence, keep any needed model files and cancel active proof jobs. Run `bash ops/mlflow/teardown.sh`, then check Billing for any remaining snapshots and soft-deleted objects.

## Training from GitHub Actions

Noé runs these blocks after review. Use the project's `tsm-machledata` gcloud configuration.
Check T4 quota in `europe-west4` and the existing training and DVC buckets first.

### Federate the main training workflow

```bash
gc() { gcloud --configuration=tsm-machledata "$@"; }
P=tsmmachledata-projet
PN=517094606847
REPO=NoeBerdoz/poyamask
POOL=github-training
PROVIDER=github
CI="github-training@$P.iam.gserviceaccount.com"
JOB="mlflow-training@$P.iam.gserviceaccount.com"
RID=$(gh api "repos/$REPO" --jq .id)
OID=$(gh api "repos/$REPO" --jq .owner.id)
REF="$REPO/.github/workflows/training.yml@refs/heads/main"
CONDITION="assertion.repository_owner_id=='$OID' && assertion.repository_id=='$RID' && assertion.ref=='refs/heads/main' && assertion.workflow_ref=='$REF'"

gc services enable iam.googleapis.com cloudresourcemanager.googleapis.com \
  iamcredentials.googleapis.com sts.googleapis.com aiplatform.googleapis.com \
  storage.googleapis.com secretmanager.googleapis.com --project="$P"
gc iam service-accounts create github-training --project="$P"
gc iam workload-identity-pools create "$POOL" --project="$P" --location=global
gc iam workload-identity-pools providers create-oidc "$PROVIDER" --project="$P" \
  --location=global --workload-identity-pool="$POOL" \
  --issuer-uri=https://token.actions.githubusercontent.com \
  --attribute-mapping=google.subject=assertion.sub,attribute.repository_id=assertion.repository_id \
  --attribute-condition="$CONDITION"
MEMBER="principalSet://iam.googleapis.com/projects/$PN/locations/global/workloadIdentityPools/$POOL/attribute.repository_id/$RID"
gc iam service-accounts add-iam-policy-binding "$CI" --project="$P" \
  --member="$MEMBER" --role=roles/iam.workloadIdentityUser
gh variable set WIF_PROVIDER --repo "$REPO" \
  --body "projects/$PN/locations/global/workloadIdentityPools/$POOL/providers/$PROVIDER"
gh variable set WIF_SERVICE_ACCOUNT --repo "$REPO" --body "$CI"
```

Repository rename (7 December 2026). The repository is now `NoeBerdoz/poyamask`; the condition's `workflow_ref` is `NoeBerdoz/poyamask/.github/workflows/training.yml@refs/heads/main`, set with `gcloud iam workload-identity-pools providers update-oidc github --attribute-condition=…`. The release service `pii-backend` was not redeployed: its image still runs `python -m pii_anonymizer.backend`.

The workflow uses a credential file that can request a fresh OIDC token.
Test access beyond the first token's lifetime. Verify WIF rejects a fork and a non-main ref.
For the negative checks, use an auth-only probe with no MLflow secrets or job submission.

[Google Cloud federation](https://docs.cloud.google.com/iam/docs/workload-identity-federation-with-deployment-pipelines#github-actions)

### Grant training and storage access

The training account reads `mlflow-training-password` through the MLflow setup above.
Check uniform bucket-level access on both buckets before adding conditional bindings.
If it is off, review current ACLs before Noé enables it.

```bash
gc projects add-iam-policy-binding "$P" --member="serviceAccount:$CI" --role=roles/aiplatform.user
gc iam service-accounts add-iam-policy-binding "$JOB" --project="$P" \
  --member="serviceAccount:$CI" --role=roles/iam.serviceAccountUser

DVC=tsm-machledata-anonymizer-dvc
TRAIN=tsm-machledata-anonymizer-training
DVC_OBJECTS="projects/_/buckets/$DVC/objects/"
TRAIN_OBJECTS="projects/_/buckets/$TRAIN/objects/pipeline/"
BUCKET_ONLY="resource.type=='storage.googleapis.com/Bucket'"
OBJECT_ONLY="resource.type=='storage.googleapis.com/Object'"
WORKER_INPUTS="resource.name.startsWith('${TRAIN_OBJECTS}inputs/')"
WORKER_OUTPUTS="resource.name.startsWith('${TRAIN_OBJECTS}outputs/')"

gc storage buckets add-iam-policy-binding "gs://$DVC" --member="serviceAccount:$CI" \
  --role=roles/storage.objectUser \
  --condition="title=dvc-cache,expression=resource.name.startsWith('${DVC_OBJECTS}dvcstore/') || resource.name.startsWith('${DVC_OBJECTS}pipeline-proof/')"
gc storage buckets add-iam-policy-binding "gs://$DVC" --member="serviceAccount:$CI" \
  --role=roles/storage.objectViewer --condition="title=list-bucket,expression=$BUCKET_ONLY"
for role in objectCreator objectViewer; do
  gc storage buckets add-iam-policy-binding "gs://$TRAIN" --member="serviceAccount:$CI" \
    --role="roles/storage.$role" \
    --condition="title=pipeline-objects,expression=resource.name.startsWith('$TRAIN_OBJECTS')"
done
gc storage buckets add-iam-policy-binding "gs://$TRAIN" --member="serviceAccount:$JOB" \
  --role=roles/storage.objectViewer \
  --condition="title=pipeline-worker-read,expression=$BUCKET_ONLY || ($OBJECT_ONLY && ($WORKER_INPUTS || $WORKER_OUTPUTS))"
gc storage buckets add-iam-policy-binding "gs://$TRAIN" --member="serviceAccount:$JOB" \
  --role=roles/storage.objectCreator \
  --condition="title=pipeline-worker-write,expression=$OBJECT_ONLY && $WORKER_OUTPUTS"
```

The worker reads `pipeline/inputs/<id>/` and writes `pipeline/outputs/<id>/`. CI owns the
separate `pipeline/<id>/claim` objects. Keep each claim while its run can be retried. A claim
prevents a second GPU job after a lost create response. If Actions reports a definitive HTTP
rejection, fix the cause and dispatch a new run. For an uncertain response, look up the job
by submission ID and cancel it if it is still active. [IAM resource names](https://docs.cloud.google.com/iam/docs/conditions-attribute-reference#resource-name)

```bash
gc ai custom-jobs list --project="$P" --region=europe-west4 --filter="labels.submission_id=$SUBMISSION_ID"
gc ai custom-jobs cancel "$JOB_NAME" --project="$P" --region=europe-west4
```

Clean up staged inputs and output copies after the job ends and the DVC cache is saved. Keep the claim.
To roll back, disable paid pushes and remove the new bindings with the same members, roles and conditions.
Disable the federation provider when it is unused.

### Evaluate the delivered student

The CPU-only student dispatch uses the existing `training.yml` federation,
`github-training` service account and `training-gate` environment. The documented
`dvc-cache` binding grants object reads under `dvcstore/`, covering T2-dev, the
student export's directory index and all seven files it names, as well as
the pinned teacher v1 archive. The `list-bucket`
binding covers DVC's bucket probe. With these bindings in place, the dispatch
requires no additional IAM grants. The MLflow `actions` login records both the
evaluation and gate in `tsm-gates`.

See the [delivered student dispatch](cloud-training.md#run-the-delivered-student-gate).

### Keep the production gate password on main

Use the updated installer to create `actions-proof` and `tsm-gates-proof`. It verifies that the proof
login gets HTTP 403 when creating a run in `tsm-gates`. Run it before enabling the connectivity proof.

In GitHub **Settings → Environments**, create `training-gate`. Select **Selected branches and tags**.
Add a branch rule for `main`. Leave tag rules empty. Remove the old repository-scoped password and
rotate the MLflow `actions` password. Use `D` and `URI` from the MLflow setup.

```bash
gh secret delete MLFLOW_TRACKING_PASSWORD --repo "$REPO"
(umask 077; openssl rand -hex 32 | tr -d '\n' > "$D/actions.next.pass")
python3 - "$URI" "$D" <<'PY'
import base64
import json
import sys
from pathlib import Path
from urllib.request import Request, urlopen

uri, directory = sys.argv[1], Path(sys.argv[2])
assert uri.startswith("https://")
admin = (directory / "admin.pass").read_text().strip()
password = (directory / "actions.next.pass").read_text().strip()
assert len(password) == 64
auth = base64.b64encode(f"admin:{admin}".encode()).decode()
request = Request(
    uri + "/api/2.0/mlflow/users/update-password",
    data=json.dumps({"username": "actions", "password": password}).encode(),
    headers={"Authorization": f"Basic {auth}", "Content-Type": "application/json"},
    method="PATCH",
)
with urlopen(request, timeout=10):
    pass
PY
```

After rotation succeeds, verify the previous password gets HTTP 401. Save the new password and
set the two separate Actions secrets.

```bash
mv "$D/actions.next.pass" "$D/actions.pass"
gh secret set MLFLOW_GATE_PASSWORD --repo "$REPO" --env training-gate < "$D/actions.pass"
gh secret set MLFLOW_PROOF_PASSWORD --repo "$REPO" < "$D/actions-proof.pass"
printf '%s' "$URI" | gh secret set MLFLOW_TRACKING_URI --repo "$REPO"
```

[GitHub environment restrictions](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments#deployment-branches-and-tags)

### Verify before enabling paid runs

Dispatch one approved synthetic proof on `main` once the workflow is available there.
Verify the summary says **Synthetic proof** and the verdict is in `tsm-gates-proof`.
Verify the normal path blocks before submission when the T2-dev pointer, frozen hash or floor is
missing or invalid. Enable automatic runs when ready.

```bash
gh variable set TRAINING_ON_PUSH --repo "$REPO" --body true
```

After WIF passes, audit consumers of `GOOGLE_SERVICE_ACCOUNT_KEY`. Noé can remove it from GitHub
and revoke the underlying key once its consumers have migrated.

### Demo publication from GitHub Actions

Run as an operator from the merged revision. Set up the demo backend service
account, its `delivery-demo` MLflow login and the `piiModelArchiveReader` role
first. Use uniform bucket-level access on both buckets.
[Model delivery permissions](#model-delivery-permissions)

**Upload the DVC inputs.** Use the local DVC cache containing the three new
outputs. The Actions jobs fetch the archive file pointers. The control
directory pointer supports reproducing the archive from its unpacked export.

```bash
set -euo pipefail
export DEMO_REV="$(git rev-parse HEAD)"
uv run --locked --no-sync dvc push \
  models/student/student-control-int8.dvc \
  models/student/student-distilled-int8.tar.gz.dvc \
  models/student/student-control-int8.tar.gz.dvc
```

**Check the original training runs.** Using an MLflow login with READ on
`tsm-training`, call `GET /api/2.0/mlflow/runs/get?run_id=<run_id>` for each
locked run. Check `FINISHED`, the recorded fp32 `model_sha256`, and the
`tsmmachledata-projet-mlflow` artifact bucket.

| Student | Training run ID | FP32 checkpoint SHA-256 |
| --- | --- | --- |
| Delivered | `68b15592b8674cc29f3685e9321796c0` | `a551e7b500eb9b05346356d81f684947b70d45db2b7a7a4ab1a7b107f05bfd3a` |
| Control | `3e8bb10357ba48f09fb9f188b7ad020e` | `45cd092b53e61c77c6eb37e6f84368ec19de4feeede7fffa658e6fa72eac5ea3` |

The int8 archive object names are `runs/demo-students/models/<archive_sha256>/model.tar.gz`.
Use the int8 archive hashes in the grant block below to grant access before
publication. [Registry archive layout](model-registry.md#locked-demo-student-exports)

**Federate the two jobs.** Reuse the existing demo WIF setup or create the separate pool below. The provider matches immutable
repository and owner IDs, `demo-publish.yml` on `main`, the dispatch event and the two
environments. Bind each environment to its own service account.

```bash
set -euo pipefail
set +x
gc() { gcloud --configuration=tsm-machledata "$@"; }
P=tsmmachledata-projet PN=517094606847 R=europe-west4
REPO=NoeBerdoz/poyamask POOL=github-demo PROVIDER=github
GATE="github-demo-gate@$P.iam.gserviceaccount.com"
PUBLISH="github-demo-publisher@$P.iam.gserviceaccount.com"
RID=$(gh api "repos/$REPO" --jq .id)
OID=$(gh api "repos/$REPO" --jq .owner.id)
REF="$REPO/.github/workflows/demo-publish.yml@refs/heads/main"
POOL_PATH="projects/$PN/locations/global/workloadIdentityPools/$POOL"
CLAIM="assertion.environment"
CONDITION="assertion.repository_owner_id=='$OID' && assertion.repository_id=='$RID' && assertion.ref=='refs/heads/main' && assertion.workflow_ref=='$REF' && assertion.event_name=='workflow_dispatch' && $CLAIM in ['training-gate','demo-publish']"
gc iam workload-identity-pools create "$POOL" --project="$P" --location=global
gc iam workload-identity-pools providers create-oidc "$PROVIDER" --project="$P" \
  --location=global --workload-identity-pool="$POOL" \
  --issuer-uri=https://token.actions.githubusercontent.com \
  --attribute-mapping="google.subject=assertion.sub,attribute.environment=$CLAIM" \
  --attribute-condition="$CONDITION"
bind_demo_wif() {
  gc iam service-accounts "$1" "$2" --project="$P" --role=roles/iam.workloadIdentityUser \
    --member="principalSet://iam.googleapis.com/$POOL_PATH/attribute.environment/$3"
}
gc iam service-accounts create github-demo-gate --project="$P"
gc iam service-accounts create github-demo-publisher --project="$P"
bind_demo_wif add-iam-policy-binding "$GATE" training-gate
bind_demo_wif add-iam-policy-binding "$PUBLISH" demo-publish
```

Repository rename (7 December 2026). The repository is now `NoeBerdoz/poyamask`; the condition's `workflow_ref` is `NoeBerdoz/poyamask/.github/workflows/demo-publish.yml@refs/heads/main`, set with `gcloud iam workload-identity-pools providers update-oidc github --attribute-condition=…`.

**Grant object access.** Use the following commands even if the WIF setup
already exists. For a fresh setup, run the one-time role creation command in
the block.
Keep the grant block with the rehearsal evidence so you can remove the same
conditions later.

```bash
gc() { gcloud --configuration=tsm-machledata "$@"; }
P=tsmmachledata-projet R=europe-west4
CACHE_BUCKET=tsm-machledata-anonymizer-dvc
ARCHIVE_BUCKET=tsmmachledata-projet-mlflow
GATE="github-demo-gate@$P.iam.gserviceaccount.com"
PUBLISH="github-demo-publisher@$P.iam.gserviceaccount.com"
BACKEND="pii-backend-demo@$P.iam.gserviceaccount.com"
DELIVERED_SHA=a450a8ca0c3acfc61f87dde1958cc4d094c0b47549b6498e19aba6f3a602dc11
CONTROL_SHA=2adadd6ea3e4a848b484f31c8646806d89f32c6442e7966f79840facc6c79599
READER="projects/$P/roles/piiModelArchiveReader"
CREATOR="projects/$P/roles/piiDemoObjectCreator"
# Once, if the role does not yet exist:
# gc iam roles create piiDemoObjectCreator --project="$P" --stage=GA \
#   --title='Demo publication object creator' --permissions=storage.objects.create

demo_binding() {
  local action=$1 bucket=$2 member=$3 role=$4 title=$5 expression=$6
  gc storage buckets "${action}-iam-policy-binding" "gs://$bucket" --project="$P" \
    --member="serviceAccount:$member" --role="$role" --condition="title=$title,expression=$expression"
}
demo_object() {
  local action=$1 bucket=$2 member=$3 role=$4 title=$5 object=$6
  demo_binding "$action" "$bucket" "$member" "$role" "$title" \
    "resource.name == 'projects/_/buckets/$bucket/objects/$object'"
}
dvc_object() {
  local digest
  digest=$(awk '$2 == "md5:" {print $3}' "$1") || return
  [[ $digest =~ ^[0-9a-f]{32}$ ]] || return 1
  printf 'dvcstore/files/md5/%s/%s\n' "${digest:0:2}" "${digest:2}"
}
demo_student_bindings() {
  local action=$1 variant digest object
  for variant in distilled control; do
    object=$(dvc_object "models/student/student-$variant-int8.tar.gz.dvc") || return
    demo_object "$action" "$CACHE_BUCKET" "$GATE" "$READER" "demo-student-$variant-dvc" "$object"
    demo_object "$action" "$CACHE_BUCKET" "$PUBLISH" "$READER" "demo-student-$variant-dvc" "$object"
  done
  for digest in "$DELIVERED_SHA" "$CONTROL_SHA"; do
    object="runs/demo-students/models/$digest/model.tar.gz"
    demo_object "$action" "$ARCHIVE_BUCKET" "$PUBLISH" "$READER" "demo-student-archive-read" "$object"
    demo_object "$action" "$ARCHIVE_BUCKET" "$PUBLISH" "$CREATOR" "demo-student-archive-create" "$object"
    demo_object "$action" "$ARCHIVE_BUCKET" "$BACKEND" "$READER" "demo-student-archive-serve" "$object"
  done
  demo_binding "$action" "$ARCHIVE_BUCKET" "$PUBLISH" "$CREATOR" demo-student-reservations \
    "resource.name.startsWith('projects/_/buckets/$ARCHIVE_BUCKET/objects/runs/registry-publications/pii-student-demo/')"
}
demo_student_bindings add
```

On a fresh demo setup grant GET on the three existing gate inputs as well.

```bash
for pointer in data/test/t2-dev.jsonl.dvc models/teacher-v1/epoch-1.tar.gz.dvc \
               models/teacher-v2/model.tar.gz.dvc; do
  object=$(dvc_object "$pointer")
  demo_object add "$CACHE_BUCKET" "$GATE" "$READER" demo-gate-input "$object"
done
```

Check inherited policies for broader access.

**Create the registered model and grant permissions.** The existing
`actions-demo-publisher` and `delivery-demo` accounts both need READ on
`tsm-gates` and `tsm-training`. Follow the
[MLflow login procedure](#model-delivery-permissions) if either account is new.
Set `MLFLOW_URI` to the HTTPS tracking origin and run this block as the MLflow
admin. Enter the admin password at the prompt.

```bash
demo_model_acl() {
python3 - "$MLFLOW_URI" "$@" <<'PY'
import base64
import getpass
import json
import sys
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

uri, action, model = sys.argv[1:]
if action not in ("grant", "revoke", "check"):
    raise SystemExit("Use grant, revoke, or check.")
if model not in ("pii-student-demo", "pii-teacher-demo") or (
    action == "grant" and model != "pii-student-demo"
):
    raise SystemExit("Choose the demo registry for this action.")
try:
    origin = urlsplit(uri)
    port = origin.port
except ValueError:
    raise SystemExit("Set MLFLOW_URI to the tracking server's HTTPS origin.") from None
if (
    origin.scheme != "https" or not origin.hostname or port == 0 or origin.username is not None
    or origin.path not in ("", "/") or origin.query or origin.fragment or "\\" in uri
    or any(char.isspace() for char in uri)
):
    raise SystemExit("Set MLFLOW_URI to the tracking server's HTTPS origin.")

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

opener = build_opener(NoRedirect())
admin = getpass.getpass("MLflow admin password: ")
auth = "Basic " + base64.b64encode(f"admin:{admin}".encode()).decode()

def request_json(path, data=None):
    url = f"https://{origin.netloc}/api/{path}"
    body = None if data is None else json.dumps(data).encode()
    request = Request(url, body, {"Content-Type": "application/json"})
    request.add_unredirected_header("Authorization", auth)
    with opener.open(request, timeout=20) as reply:
        raw = reply.read()
        return json.loads(raw) if raw else {}

if action == "grant":
    try:
        request_json("2.0/mlflow/registered-models/create", {"name": model})
    except HTTPError as error:
        if json.load(error).get("error_code") != "RESOURCE_ALREADY_EXISTS":
            raise
for login, permission in (("actions-demo-publisher", "EDIT"), ("delivery-demo", "READ")):
    payload = {"username": login, "resource_type": "registered_model", "resource_id": model}
    if action == "check":
        result = request_json("3.0/mlflow/users/permissions/get?" + urlencode(payload))
        expected = "NO_PERMISSIONS" if model == "pii-teacher-demo" else permission
        if result.get("permission") != expected:
            raise SystemExit(f"{login} on {model}: expected {expected}, got {result!r}")
        print(f"{login} on {model}: {expected}")
        continue
    if action == "grant":
        payload["permission"] = permission
    request_json(f"3.0/mlflow/users/permissions/{action}", payload)
PY
}
demo_model_acl grant pii-student-demo
```

Restrict both GitHub environments to the `main` branch with no tag rules. Turn
off **Allow administrators to bypass configured protection rules** on
`demo-publish` (`can_admins_bypass`). `demo-publish` requires the owner's
approval before each publication, and it keeps that reviewer after the champion
gate: the new publishing and rollback jobs run in a separate environment,
`model-publish`, without a reviewer
([Automatic promotion and rollback](#automatic-promotion-and-rollback)).
Reuse the existing repository `MLFLOW_TRACKING_URI` secret shared with
`training.yml`. Set the demo-specific entries below.

| Scope | Variables | Secrets |
| --- | --- | --- |
| Repository | `DEMO_WIF_PROVIDER` = `$POOL_PATH/providers/$PROVIDER` | Existing `MLFLOW_TRACKING_URI` |
| `training-gate` | `DEMO_GATE_SERVICE_ACCOUNT` = `$GATE`, `DEMO_REV` = full deployed main SHA | Existing `MLFLOW_GATE_PASSWORD` for `actions` |
| `demo-publish` | `DEMO_PUBLISH_SERVICE_ACCOUNT` = `$PUBLISH`, `DEMO_BACKEND_URL` = demo Cloud Run origin | `MLFLOW_DEMO_PUBLISH_PASSWORD`, `DEMO_BACKEND_TOKEN` from Secret Manager's `pii-backend-demo-token` |

**Deploy and pin the merged revision.** Since the code deployment workflow,
a merge to `main` deploys `pii-backend-demo` by itself after CI
([Code deployment from GitHub Actions](#code-deployment-from-github-actions)).
Run the `gc run deploy` line below only when that workflow is turned off. Setting
`DEMO_REV` stays a manual step. Deploy from the repository root. The existing demo
service keeps its runtime settings and token.

```bash
gc run deploy pii-backend-demo --project="$P" --region="$R" --source . \
  --service-account="$BACKEND" \
  --build-service-account="projects/$P/serviceAccounts/pii-backend-build@$P.iam.gserviceaccount.com"
gh variable set DEMO_REV --repo NoeBerdoz/poyamask \
  --env training-gate --body "$DEMO_REV"
```

**Migrate an existing teacher demo.** After deploying the student revision,
revoke the old registered-model grants. Remove the publisher's GET on both
final teacher DVC objects and the gate's GET on teacher v1 final. Keep the
gate's three exact input grants on T2-dev, teacher v1 epoch 1 and teacher v2
run 2 for the two refusal scenarios.

```bash
demo_model_acl revoke pii-teacher-demo
demo_object remove "$CACHE_BUCKET" "$GATE" "$READER" demo-gate-input \
  dvcstore/files/md5/91/c273c657759469077982e11433d87c
demo_object remove "$CACHE_BUCKET" "$PUBLISH" "$READER" demo-publish-input \
  dvcstore/files/md5/91/c273c657759469077982e11433d87c
demo_object remove "$CACHE_BUCKET" "$PUBLISH" "$READER" demo-publish-input \
  dvcstore/files/md5/df/1cfc5cf033a2a494532f5fd96206de
```

Use the saved teacher archive URIs and the live bucket policy to identify the
old publisher's GET and CREATE bindings and the demo backend's GET bindings
for the two teacher delivery objects. Also locate the publisher's CREATE
binding for `runs/registry-publications/pii-teacher-demo/`. Export the policy
and copy each original `condition` object to a JSON file. For each teacher
binding, set `OLD_MEMBER` to its original service account email, `OLD_ROLE`
to the role in the policy, and `OLD_CONDITION_FILE` to that JSON file.

```bash
gc storage buckets get-iam-policy "gs://$ARCHIVE_BUCKET" --project="$P" --format=json
# Once per old teacher binding, using its original values from the policy.
gc storage buckets remove-iam-policy-binding "gs://$ARCHIVE_BUCKET" --project="$P" \
  --member="serviceAccount:$OLD_MEMBER" --role="$OLD_ROLE" \
  --condition-from-file="$OLD_CONDITION_FILE"
```

Only remove the bindings for the demo accounts and exact teacher resources.
Keep the teacher registry versions, objects and reservation records.

**Check effective access.** Expect HTTP 403 on `pii-student` as the publisher. From
each environment run an auth-only probe at the same demo workflow ref. Before each
denial check, require a successful access token acquisition for the environment's
own service account through the demo provider. Then try the other environment's
account through the demo provider, the training account through the demo provider,
and the training account through the training provider. Require failure for each
denial attempt.

```bash
demo_model_acl check pii-student-demo
# After migrating an existing teacher setup:
demo_model_acl check pii-teacher-demo
gc storage buckets get-iam-policy "gs://$CACHE_BUCKET" --project="$P" --format=json
gc storage buckets get-iam-policy "gs://$ARCHIVE_BUCKET" --project="$P" --format=json
```

After migration, confirm that the policies no longer grant the gate GET on
teacher v1 final, the publisher GET on either final teacher DVC object, the
publisher or backend access to the teacher delivery objects, or the publisher
CREATE under the old reservation prefix. Check inherited grants for the same
permissions. Verify that the gate can still read the three refusal inputs
and both new student DVC archives.
Run the two refusal dispatches, then publish the delivered student. Each publication exercises the publisher's exact archive permissions,
the reservation grant and the backend's read and signing path. Check that each
offer matches the new version, gate run and archive digest.

For the demo backend check, choose one of the old teacher delivery objects
that still exists after migration. For a fresh setup, use an existing object
outside the two archive grants.
Obtain the `pii-backend-demo` access token in a separate checked
`gc auth print-access-token --impersonate-service-account=...` step. Confirm the
object exists via `gc storage objects describe` as the operator. Use the backend
token for a Cloud Storage JSON API `GET /storage/v1/b/<bucket>/o/<encoded object>`
metadata request. Capture the HTTP status without `curl --fail` and require 403.
Treat a failed token acquisition, missing object, transport error, or any other
status as a failed check. [Demo rehearsal](demonstration.md)
Use the gate's own WIF access token in the same metadata check for
`dvcstore/files/md5/91/c273c657759469077982e11433d87c` on the DVC bucket.
On migration, require HTTP 403 for that object.

With the publisher's own WIF access token from the `demo-publish` environment,
run the same metadata GET against both final teacher DVC objects listed in
the migration block. Confirm each object exists as the operator and require
HTTP 403 for each publisher request. Using the same publisher identity, read
both student archives in the DVC bucket, using the exact names from
`dvc_object models/student/student-distilled-int8.tar.gz.dvc` and
`dvc_object models/student/student-control-int8.tar.gz.dvc`. Require HTTP 200
on each metadata GET and a successful content fetch with size and MD5 checks
in each student publication job.

**Remove access.** Run `demo_student_bindings remove` using the saved Bash
block from the same revision. Run `demo_model_acl revoke pii-student-demo` to
remove both student registered-model grants. Keep the registered
versions and reservations with the rehearsal evidence. For a full teardown,
remove the three gate input grants with their original conditions, remove both
WIF bindings using the same role and member, and delete the demo pool, its two
GitHub service accounts, the creator role, the publishing login, the
`demo-publish` environment, the repository provider variable and the two demo
variables in `training-gate`. Keep the shared gate environment and credentials.

### Web delivery from GitHub Actions

The demo workflow also delivers the approved student to the web site
(`web-gate` and `publish-web` in `demo-publish.yml`,
[the web delivery](browser-detection.md#the-web-delivery-8-december-2026)).
Run the steps below once, as an operator, after the pull request merges. They
reuse the `github-demo` pool and provider, whose condition already accepts only
`demo-publish.yml` on `main`, dispatched by hand, in `training-gate` or
`demo-publish`. Nothing here creates a key.

| Identity | New access | Why |
| --- | --- | --- |
| `github-demo-gate` (`training-gate`) | GET on the delivered student's fp32 checkpoint object | `web_delivery fetch` exports the ONNX archive from it |
| `github-demo-publisher` (`demo-publish`) | GET and CREATE under `runs/web-students/models/`, CREATE under `runs/registry-publications/pii-student-web/` | `web_delivery publish` stores the content-addressed archive once and reserves the version |
| `pii-web-deploy` (new, `demo-publish`) | GET under `runs/web-students/models/`, `roles/firebasehosting.admin` on the project | the deploy job reads the registered archive and releases the site |

The archive SHA-256 of a CI export is only known after the gate, so the web
grants use a prefix instead of an exact object. `piiDemoObjectCreator` holds
only `storage.objects.create`, so the publisher can add an archive but cannot
replace or delete one.

Firebase Hosting does not accept custom roles, so the deploy identity gets the
predefined **Firebase Hosting Admin** role (`roles/firebasehosting.admin`) on the
project. That role is broader than one deploy: it can create, change and delete
every Hosting site of the project, not only `poyamask`. It has no Cloud Storage
or Cloud Run permission. We accept it because the identity is dedicated to this
one job, has no key, and only workflow jobs that the `github-demo` provider
accepts can impersonate it: `demo-publish.yml` on `main`, dispatched by hand, in
the `demo-publish` environment, which waits for the owner's approval, and, after
the champion gate's cutover, `demo-publish.yml` or `rollback.yml` in
`model-publish`, without a reviewer: a deploy there follows a champion/challenger
PASS or a person's rollback dispatch. Administrator bypass is off in both
([Automatic promotion and rollback](#automatic-promotion-and-rollback)). The `/api/**` rewrite targets the
public Cloud Run service by name, and the deploy only calls the Hosting API.

What each flag does: `--condition` limits a bucket binding to one object
(`resource.name ==`) or one prefix (`resource.name.startsWith`);
`--member=principalSet://…/attribute.environment/demo-publish` lets only
workflow jobs in the `demo-publish` environment that the provider already
accepted impersonate the account; `--role` names the predefined or custom role;
`--condition=None` adds a project binding without a condition.

```bash
set -euo pipefail
set +x
gc() { gcloud --configuration=tsm-machledata "$@"; }
P=tsmmachledata-projet PN=517094606847
POOL_PATH="projects/$PN/locations/global/workloadIdentityPools/github-demo"
GATE="github-demo-gate@$P.iam.gserviceaccount.com"
PUBLISH="github-demo-publisher@$P.iam.gserviceaccount.com"
DEPLOY="pii-web-deploy@$P.iam.gserviceaccount.com"
SOURCE_BUCKET=tsm-machledata-anonymizer-training
SOURCE_OBJECT=pipeline/outputs/7cc08848d4cfb9ace56eb784950ce5b0/model.tar.gz
ARCHIVE_BUCKET=tsmmachledata-projet-mlflow
READER="projects/$P/roles/piiModelArchiveReader"
CREATOR="projects/$P/roles/piiDemoObjectCreator"
WEB_PREFIX="projects/_/buckets/$ARCHIVE_BUCKET/objects/runs/web-students/models/"
WEB_RESERVATIONS="projects/_/buckets/$ARCHIVE_BUCKET/objects/runs/registry-publications/pii-student-web/"

web_bindings() {
  local action=$1
  gc storage buckets "${action}-iam-policy-binding" "gs://$SOURCE_BUCKET" --project="$P" \
    --member="serviceAccount:$GATE" --role="$READER" \
    --condition="title=web-source-checkpoint,expression=resource.name == 'projects/_/buckets/$SOURCE_BUCKET/objects/$SOURCE_OBJECT'"
  gc storage buckets "${action}-iam-policy-binding" "gs://$ARCHIVE_BUCKET" --project="$P" \
    --member="serviceAccount:$PUBLISH" --role="$READER" \
    --condition="title=web-archive-read,expression=resource.name.startsWith('$WEB_PREFIX')"
  gc storage buckets "${action}-iam-policy-binding" "gs://$ARCHIVE_BUCKET" --project="$P" \
    --member="serviceAccount:$PUBLISH" --role="$CREATOR" \
    --condition="title=web-archive-create,expression=resource.name.startsWith('$WEB_PREFIX')"
  gc storage buckets "${action}-iam-policy-binding" "gs://$ARCHIVE_BUCKET" --project="$P" \
    --member="serviceAccount:$PUBLISH" --role="$CREATOR" \
    --condition="title=web-reservations,expression=resource.name.startsWith('$WEB_RESERVATIONS')"
  gc storage buckets "${action}-iam-policy-binding" "gs://$ARCHIVE_BUCKET" --project="$P" \
    --member="serviceAccount:$DEPLOY" --role="$READER" \
    --condition="title=web-archive-deploy,expression=resource.name.startsWith('$WEB_PREFIX')"
  gc projects "${action}-iam-policy-binding" "$P" \
    --member="serviceAccount:$DEPLOY" --role=roles/firebasehosting.admin --condition=None
  gc iam service-accounts "${action}-iam-policy-binding" "$DEPLOY" --project="$P" \
    --role=roles/iam.workloadIdentityUser \
    --member="principalSet://iam.googleapis.com/$POOL_PATH/attribute.environment/demo-publish"
}

# Once: the deploy identity.
gc iam service-accounts create pii-web-deploy --project="$P" \
  --display-name="Web site deploy from demo-publish.yml"
web_bindings add
gh variable set WEB_DEPLOY_SERVICE_ACCOUNT --repo NoeBerdoz/poyamask \
  --env demo-publish --body "$DEPLOY"
```

Create `pii-student-web` in MLflow and give the publishing login `EDIT` on it.
Set `MLFLOW_URI` to the HTTPS tracking origin and enter the admin password at
the prompt.

```bash
python3 - "$MLFLOW_URI" <<'PY'
import base64
import getpass
import json
import sys
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

origin = urlsplit(sys.argv[1])
if origin.scheme != "https" or not origin.hostname or origin.username is not None:
    raise SystemExit("Set MLFLOW_URI to the tracking server's HTTPS origin.")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


opener = build_opener(NoRedirect())
auth = "Basic " + base64.b64encode(
    f"admin:{getpass.getpass('MLflow admin password: ')}".encode()
).decode()


def post(path, data):
    request = Request(
        f"https://{origin.netloc}/api/{path}", json.dumps(data).encode(),
        {"Content-Type": "application/json"},
    )
    request.add_unredirected_header("Authorization", auth)
    with opener.open(request, timeout=20) as reply:
        reply.read()


try:
    post("2.0/mlflow/registered-models/create", {"name": "pii-student-web"})
except HTTPError as error:
    if json.load(error).get("error_code") != "RESOURCE_ALREADY_EXISTS":
        raise
post(
    "3.0/mlflow/users/permissions/grant",
    {
        "username": "actions-demo-publisher",
        "resource_type": "registered_model",
        "resource_id": "pii-student-web",
        "permission": "EDIT",
    },
)
print("pii-student-web: actions-demo-publisher has EDIT")
PY
```

Then set `DEMO_REV` in `training-gate` to the merged `main` commit, so the gate
runs the web delivery code, as in [Deploy and pin the merged revision](#demo-publication-from-github-actions).
The web jobs change nothing in the backend, so the existing demo backend keeps
working. Follow the usual procedure if you redeploy it from the same revision.

The deploy job records the served archive SHA-256 in the run's Summary, in the
`web-deploy-evidence` artifact and in the Hosting release message, after
`commit <DEMO_REV>. Actions run <run ID>`. The code deployment reads that commit back.
Firebase Hosting refuses a release message over 255 characters (HTTP 400), so the
deploy script puts the commit first, keeps it whole, and shortens the rest. To keep the
SHA-256 next to `DEMO_REV`, copy it into an environment variable after a deploy:

```bash
gh variable set WEB_MODEL_SHA256 --repo NoeBerdoz/poyamask --env demo-publish \
  --body "<served archive SHA-256 from the run Summary>"
```

That copy in `demo-publish` is a record only. The code deployment reads the served
archive from the live site and never from this variable.

**Remove access.** Run `web_bindings remove` from the same block, then delete
`pii-web-deploy`, the two GitHub variables and the MLflow grant. Keep the registered versions, the archive objects and the
reservations with the evidence.

### Automatic promotion and rollback

Code is reviewed by people and deployed after CI; models are promoted by the
champion/challenger gate without a click; people can roll back
([the rules](demonstration.md#how-a-model-reaches-production-9-december-2026)).
Run these steps once, as an operator, after the pull request merges and before
the first dispatch. Two scripts do them. Nothing creates a key, and no run or
evidence is deleted.

**Two environments.** The new `publish`, `publish-web`, `rollback-desktop` and
`rollback-web` jobs run in a new environment, `model-publish`: `main` only, no
required reviewer, administrator bypass off. `demo-publish` is not changed and
keeps the owner as required reviewer. A job rerun runs the workflow file and the
inputs of its original run, up to 30 days after it, so a rerun of a `publish` or
`publish-web` job from before the cutover still names `demo-publish`, runs the
floor-based code, and still waits for the owner's approval. The provider keeps
accepting `demo-publish` for `demo-publish.yml`, so such a rerun, once approved,
behaves exactly as before; an unapproved one never starts. Nothing has to be
retired, and the evidence of the earlier runs stays.

| What | Change | Why |
| --- | --- | --- |
| `model-publish` environment (new) | `main` only, no reviewer, no administrator bypass; variables `DEMO_PUBLISH_SERVICE_ACCOUNT`, `DEMO_BACKEND_URL`, `WEB_DEPLOY_SERVICE_ACCOUNT` copied from `demo-publish`; secrets `MLFLOW_DEMO_PUBLISH_PASSWORD`, `DEMO_BACKEND_TOKEN` set from their sources | the four new jobs publish and roll back after a PASS or a person's dispatch, without a click |
| `demo-publish` environment | none: the owner stays the required reviewer | earlier floor-based publish jobs, if rerun, still wait for the owner |
| MLflow login `actions-champion-reader` (new), secret `MLFLOW_CHAMPION_READER_PASSWORD` in `training-gate` | `READ` on `pii-student-demo`, `pii-student-web`, `tsm-gates`, `tsm-training` | the gates resolve the champion without the publishing credentials |
| `github-demo-gate` (`training-gate`) | GET on the teacher v1 DVC object again, GET under `runs/web-students/models/` | the desktop rule compares with teacher v1's same-job recall and p95; the web gate downloads the web champion by its generation |
| `github-demo-publisher`, `pii-web-deploy` | `roles/iam.workloadIdentityUser` for `attribute.environment/model-publish`, in addition to `demo-publish` | the new jobs use the same identities from the new environment |
| WIF provider `github` of `github-demo` | `demo-publish.yml` in `training-gate`, `demo-publish` or `model-publish`; `rollback.yml` in `model-publish` only | the new jobs run in `model-publish`; earlier runs still match in `demo-publish` |
| `actions-demo-publisher` | none | its `EDIT` on both registered models lets it set aliases in MLflow 3.18 |

**1. Create the read-only login.** Run as the MLflow admin. `setup` asks for the
admin password, a new password for the login, and then the same password for the
GitHub secret. `check` only reads: it asks for the admin password, prints the
login's permission on the two registered models and the two experiments (each
must be `READ`) and checks that `training-gate` has the secret.

```bash
bash scripts/deploy/operator/champion-reader.sh setup "$MLFLOW_URI"
bash scripts/deploy/operator/champion-reader.sh check "$MLFLOW_URI"
```

**2. Create `model-publish` and set its secrets.** The first `setup` creates the
environment with its `main` rule and copies the three variables from
`demo-publish`. Secret values cannot be read back, so it then stops and prints
the two commands that set them from their sources: the publisher password from
`~/.config/tsm-mlflow/actions-demo-publisher.pass` and the demo backend token
from Secret Manager's `pii-backend-demo-token`, both without a trailing newline.
Run them, then run `setup` again: every step is safe to repeat.

```bash
bash scripts/deploy/operator/champion-gate.sh setup
printf %s "$(cat ~/.config/tsm-mlflow/actions-demo-publisher.pass)" |
  gh secret set MLFLOW_DEMO_PUBLISH_PASSWORD --repo NoeBerdoz/poyamask --env model-publish
printf %s "$(gcloud --configuration=tsm-machledata secrets versions access latest \
  --project=tsmmachledata-projet --secret=pii-backend-demo-token)" |
  gh secret set DEMO_BACKEND_TOKEN --repo NoeBerdoz/poyamask --env model-publish
```

**3. Grants and provider.** The second `setup` finds both secrets, then adds the
two gate bindings and the two `model-publish` identity bindings, replaces the
provider condition with the paired one below, and prints the `check` reads. It
ends with `Done: model-publish is ready and demo-publish keeps its reviewer.`

```bash
bash scripts/deploy/operator/champion-gate.sh setup
```

The provider condition becomes:

```text
assertion.repository_owner_id=='<owner id>' && assertion.repository_id=='<repository id>'
&& assertion.ref=='refs/heads/main' && assertion.event_name=='workflow_dispatch'
&& ((assertion.workflow_ref=='NoeBerdoz/poyamask/.github/workflows/demo-publish.yml@refs/heads/main'
     && assertion.environment in ['training-gate','demo-publish','model-publish'])
    || (assertion.workflow_ref=='NoeBerdoz/poyamask/.github/workflows/rollback.yml@refs/heads/main'
        && assertion.environment=='model-publish'))
```

The environment `PUT` the script sends for `model-publish` is:

```bash
gh api --method PUT repos/NoeBerdoz/poyamask/environments/model-publish --input - <<'JSON'
{
  "wait_timer": 0,
  "prevent_self_review": false,
  "reviewers": null,
  "deployment_branch_policy": {"protected_branches": false, "custom_branch_policies": true},
  "can_admins_bypass": false
}
JSON
```

The `check` reads must show the paired provider condition, the two bindings
titled `champion-gate-teacher-v1` and `champion-gate-web-archives`, the
`model-publish` member on both identities, `model-publish` with
`can_admins_bypass: false`, a `branch_policy` rule and no `required_reviewers`
rule, and `demo-publish` still with its `required_reviewers` rule. `runs` lists,
for the record, the runs of the last 30 days and marks the floor-based ones
whose publish jobs could still be rerun behind the reviewer. `undo` deletes
`model-publish`, removes the four bindings and restores the 9 December condition;
it does not touch `demo-publish`. `TEACHER_V1_OBJECT` in the script is the MD5
of `models/teacher-v1/model.tar.gz.dvc`.

**The control on the web.** With the `web` input on, `publish-control-student`
also runs the web gate, which exports the control student from its fp32
checkpoint (`pipeline/outputs/2046728e83a5557051cec2b618f63bcd/model.tar.gz`,
generation `1796316536068179`, SHA-256 `45cd092b…`, pinned in `SOURCES` of
`web_delivery.py`). `github-demo-gate` can read only the delivered student's
checkpoint (binding `web-source-checkpoint` above), so grant it the same
exact-object read on the control's. `setup` first checks that the object still
has the pinned generation, then adds one binding titled
`web-source-checkpoint-control`; `check` prints it; `undo` removes it.

```bash
bash scripts/deploy/operator/champion-web-control.sh setup
bash scripts/deploy/operator/champion-web-control.sh check
```

**4. Pin the merged revision.** The merge deploys `pii-backend-demo` after CI
([Code deployment from GitHub Actions](#code-deployment-from-github-actions)), so
its offer follows the `champion` alias. Check that the **Deploy code** run of the
merge succeeded, then set `DEMO_REV` in `training-gate` to the merge commit.
The web bootstrap is `WEB_BOOTSTRAP_SHA256` in `champion.py`; the
`WEB_MODEL_SHA256` variable is no longer read by the gate.

**Check.** No alias exists before the first promotion. Dispatch
`publish-delivered-student`: the gates should name `pii-student-demo` v4 and
`pii-student-web` v1 as `bootstrap` champions and record PASS with equal
fractions, and both publishing jobs should start in `model-publish` without a review request,
pass their champion check and end with the `champion` alias on the new versions.
Then dispatch `publish-control-student` with `web` on and check the desktop
FAIL, the web FAIL (the **Web delivery gate** section) and that nothing was
published.

**Roll back.** Open **Actions → Roll back a model channel**, choose the channel,
and give the earlier version and its archive SHA-256. Run it from `main`. The
desktop job checks that the demo backend then offers that version; the web job
redeploys https://poyamask.web.app from it and checks the live files.

## Code deployment from GitHub Actions

Code is deployed automatically after CI passes on `main`. Models are published
only through the champion/challenger gate of `demo-publish.yml`, without
approval ([Automatic promotion and rollback](#automatic-promotion-and-rollback)).
The two never mix: the code deployment never registers, promotes or chooses a
model. It redeploys the site with the web champion the site already serves,
after checking it, and stops if it cannot check it.

`.github/workflows/deploy.yml` deploys the two Cloud Run backends of the web
version, `pii-backend-public` and `pii-backend-demo`, and the site
https://poyamask.web.app. The release backend `pii-backend` is not part of it and
is still deployed by hand ([Deploy](#deploy)).

### When it runs

- **After CI on `main`.** When the CI workflow finishes with success for a push to
  `main`, the workflow deploys that commit. If a newer commit is already on `main`,
  the run does nothing: the newer commit's own CI run deploys it.
- **After a model publication.** When a model scenario of `demo-publish.yml` finishes with success,
  the workflow deploys the head of `main` if CI passed on it. `publish-web` stages
  the site with the code of `DEMO_REV`, which can be older than `main`, so this run
  puts the newest site code back, with the model `publish-web` just released. If
  CI has not passed on the head of `main` yet, its own CI run does the same later.
- **By hand.** **Actions → Deploy code → Run workflow** on `main` deploys the head
  of `main`, or the full SHA given in `commit`. `force` deploys every target even
  if nothing changed.

Only one run deploys at a time (concurrency group `deploy-code`). A run that
waits is replaced by a newer one, never cancelled while it deploys.

### What a run trusts

One commit supplies everything a run executes. GitHub takes `deploy.yml` from the
head of `main` when the run starts, and the provider of the deploy identities
accepts tokens only from that file on `main`. The first step of the run uses
nothing but that file and the GitHub API. It requires, for the head of `main` and
for the commit to deploy:

- at least one successful CI run of a push to `main`, read from the API: an API
  error, an error body or a count that is not a positive integer stops the run;
- a merged pull request whose merge commit is that commit, or a run that the
  repository owner dispatched. The owner is matched by account ID, with the account
  that started the run (`github.actor_id`), which stays the original dispatcher when
  someone re-runs it.

A run started by CI or by `demo-publish.yml` deploys the head of `main` only, so
the workflow file and the code come from the same commit. Only after these checks
does the run check out that commit, run its scripts and authenticate. Every later
job checks out the same commit: the backend deploy script, the registry checks,
`params.yaml`, the shared site action and the site itself.

`main` is not protected, by the owner's choice. GitHub therefore does not enforce
a review. The workflow's own check is the gate: an automatic run deploys only a
commit that is the merge of a pull request into `main` with green CI. A direct push
to `main` deploys only if the owner dispatches the run himself.

### What each job checks

| Job | What it does and checks |
| --- | --- |
| `changes` | Runs the checks above, then reads the commit each target runs: the `commit-sha` label of the Cloud Run revision that serves all the traffic, and `commit <sha>` in the message of the live Hosting release. It fetches `main` again, so that a newer deployed commit is always known. A target is deployed when the files it is built from changed since that commit, or when no commit is recorded. The site is built from `web/**` and `src/pii_pseudonymizer/web/**`. The backends are built from `src/pii_pseudonymizer/**` except `web/`, `Dockerfile`, `.gcloudignore`, `pyproject.toml`, `uv.lock` and `params.yaml`, which the backend reads at run time. A run started by another workflow never deploys a commit older than the one a target runs, and stops if a target runs a commit that is not on `main`. A dispatch may do both: that is how a rollback works. The plan is in the run's Summary. |
| `backends` | For `pii-backend-public`, then `pii-backend-demo`. Reads the revision that serves all the traffic (the old one) and its settings. `gcloud run deploy --source` builds the commit's `Dockerfile` and creates a revision with no traffic, labelled `commit-sha=<sha>`, whose name suffix `r<run id>-<attempt>` and traffic tag `c-<run id>-<attempt>` are unique to the run. It refuses to start if any traffic tag is already on the service. The new revision must have the old revision's service account, environment variables and secret references: the script compares the two revisions, not the service template. It probes the candidate URL. On the public backend, `POST /api/timings` with valid times must answer 204 and with invalid times 422. The probe never calls `/api/answer`, whose Gemini quota is shared. On the demo backend, `GET /models/demo/latest` with the token from Secret Manager must answer 200 with a positive version and a 64-hex SHA-256, the same as the live service before the deploy. Only then does all the traffic move to that exact revision, by name, and the live URL gets the same probe again. |
| `site` | Runs after `backends` when both run, and only if they succeeded. Reads the live Hosting release and the archive SHA-256 that the live `src/approved.js` names. Resolves the web champion as the gates do (`champion.py`): the exact version the `champion` alias of `pii-student-web` names, or before the first promotion the newest verified version of `WEB_BOOTSTRAP_SHA256`, rechecked with the publication's checks (a READY version that is not archived, whose web gate run records PASS for its SHA-256 under the committed `params.yaml`, and whose run, source and tags are the ones `publish-web` registered). The served archive must be the champion's, and when the live release message names a `pii-student-web` version it must be the champion's version, since two versions can hold the same bytes. Downloads that exact generation and checks its SHA-256 and every file against the archive's manifest. Requires a fresh web PASS on the head of main if the browser runtime (`web/browser/src/`, `worker.js`, `package.json`, `package-lock.json`, `tokenizer_config.json`) differs from the commit the web gate ran at. Then the shared steps of `.github/actions/deploy-site`, also used by `publish-web`: stage the site with the commit's code, dry-run, check that the live release is still the one it read, deploy, and check that the live site serves the staged `index.html`, the `src/approved.js` of the record and the four model files. |

**When a backend deploy fails.** Before it changes anything, the script records,
in the runner's temporary folder, the revision that serves, the name of the
revision it will create and its tag. On any failure its exit trap runs
`scripts/deploy/restore-backend.sh`, which only ever changes this run's tag and
this run's revision:

- it first waits until Cloud Run has finished reconciling the current generation
  (`observedGeneration` equals `generation`, and Ready is not in progress), because
  an update that was interrupted may still be applying;
- it reads both the requested route (`spec.traffic`) and the observed traffic
  (`status.traffic`). It leaves everything alone and fails if either list is empty,
  if a revision this run did not create has traffic in either, or if this run's tag
  names another revision. It then prints both routes and asks the operator to find
  out who made the change, without a ready-made command;
- otherwise it sends 100 % to the old revision and removes this run's tag, never
  another one, and checks again after the next reconciliation.

The log says "checked at generation N" only when, at the current generation, the
requested and the observed traffic both send 100 % to the old revision without this
run's tag, and Ready (and RoutesReady, when Cloud Run lists it) is True. A failed
reconciliation never counts as a recovery. Otherwise it shows both routes and the
`gcloud run services update-traffic … --to-revisions=<old>=100 --remove-tags=c-<run id>-<attempt>`
command that restores this run's own change. The job fails in every case and the site is not
deployed.

**When a run is cancelled or times out.** GitHub stops the deploy step by signalling
its root process, so the script's own trap may not run. The next step, *Restore the
old revisions after a failed, cancelled or timed-out deploy*, runs when the deploy
step failed or the run was cancelled, and calls the same restore for each backend
from the recorded state. It does nothing for a backend whose deploy finished or
never started. The deploy step has a 40-minute limit inside the job's 55, so a
timeout leaves time for this step. A second cancellation, or the end of the job,
can stop the restore step too, and the recovery on a hosted runner during an
in-flight Cloud Run operation has only been tested against a stand-in: if the log
has no "checked" line, run the printed command by hand.

**When a site deploy fails.** Any failure before the release leaves the live site
as it was. The live check runs after Firebase Hosting has released the new
version. If it fails, the deploy releases the version that was live before again,
with its earlier message, checks that the live channel serves it, and fails. If
that restore fails too, the log names the version to release by hand.

**Model and code changes.** The code deployment never chooses a model. A model
that is not registered and approved, or a `champion` alias that names another
archive, stops the site job without any change. Publish or roll back the model
through `demo-publish.yml` first. A backend change that the demo backend cannot
serve with the published model is refused too: a commit that changes `params.yaml`
makes every gate of the published model differ from the approved policy, so the
candidate offers no model and its probe fails.

**When the browser runtime changes on main**, only the `site` job gets
`actions: write` to start `demo-publish.yml` with `check-web-runtime`. That
workflow already has access to frozen T2-dev in `training-gate`. It checks the
dispatch commit and runs only the web gate on the champion. It takes neither
the publication lock nor the Hosting lock. Its completion skips the follow-up
deploy. The waiting `site` job checks the exact run, commit, version, generation,
archive and [web gate evidence](browser-detection.md#a-browser-runtime-change-on-main)
before it refreshes its Hosting token and stages the site. If main moved before
the dispatch, the check fails and the newer commit's CI handles deployment.
No secret, grant or change to `DEMO_REV` is needed.

**One Hosting writer at a time.** The `site` job and `publish-web` share the
concurrency group `hosting-poyamask`, from reading the served model to the live
check. Each workflow runs one deploy at a time, so at most one job of each waits
for the group and GitHub never cancels a waiting one. The deploy also refuses to
start if the live release changed since it read the served model.

### What each identity can do

| Identity | Can | Cannot |
| --- | --- | --- |
| `pii-backend-deploy` (new) | Deploy and manage revisions and traffic of `pii-backend-public` and `pii-backend-demo` only (Cloud Run Developer on each service). Act as `pii-backend-demo` (the runtime account of both services) and `pii-backend-build` (Service Account User on these two accounts only), so a build it starts can run as either. Start Cloud Build builds (Cloud Build Editor on the project, the narrowest role that can). Upload source archives to `run-sources-tsmmachledata-projet-europe-west4` and list the project's bucket names, which `gcloud` needs to check the bucket's owner. Read the `cloud-run-source-deploy` repository. Read the secret `pii-backend-demo-token`, for the probe. | Change IAM, secrets or any other service. Publish a model. Deploy the site. Directly, it cannot read a bucket or a secret other than the demo token, but see **Builds** below: through a build as the runtime account it reaches what that account reaches. |
| `pii-backend-build` (narrowed) | Read the uploaded sources in the source bucket, push images to `cloud-run-source-deploy`, write build logs. | Read any other bucket. Delete images. Act as another account. |
| `pii-web-deploy` (existing) | Release the site (Firebase Hosting Admin, unchanged). Read the registered web archives under `runs/web-students/models/` (unchanged). The new binding only lets `deploy.yml` in `web-site` use it too. | Write any bucket. Touch Cloud Run. Publish a model. |
| MLflow login `actions-web-deploy` (new) | READ on `pii-student-web`, `tsm-gates` and `tsm-training`, to recheck the served version and read the `champion` alias. | Register, edit, alias or approve anything. |

Both deploy accounts accept only tokens that a new provider `github-deploy` in the
`github-demo` pool issues. Its condition accepts only this repository and its
owner by their immutable IDs, the ref `refs/heads/main`, the workflow `deploy.yml`
on `main`, the events `workflow_run` and `workflow_dispatch`, and the environment
`web-site`. The existing provider `github` keeps its own condition, unchanged, so
`demo-publish.yml` gains nothing and `deploy.yml` cannot use `training-gate` or
`demo-publish`. All three jobs run in `web-site`, so the separation inside the
workflow is by account, not by job. Nothing here creates a key.

`web-site` restricts deployments to the `main` branch, has no reviewer and does
not let administrators bypass that rule. The approval stays where a model is
published: in `demo-publish`. Code reaches the deploy accounts only as the merge of
a pull request with green CI, or through the owner's own dispatch.

**Builds.** Cloud Build has no per-resource roles, so Cloud Build Editor applies to
the whole project. A build runs as an account its caller may act as. The deploy
script always names `pii-backend-build`, which the setup narrows to the source
bucket, the image repository and the logs. But the deploy account must also act as
the runtime account `pii-backend-demo` to deploy revisions, and nothing restricts
which of the two a build it submits runs as. Code merged to `main` can therefore
submit a build that runs as `pii-backend-demo`, which reads the demo backend token,
the Gemini key, the demo MLflow password and the Sentry DSN, signs URLs for the
model archives it may read, and creates files in the feedback bucket. We accept this residual risk: `main` is not protected,
by the owner's choice, so anyone with write access to the repository can already
change the workflows, and this path gives them nothing a workflow change would not.
Separating build submission from the account that attaches the runtime identity
would close it. The deploy account may not act as the Compute Engine default
account, the project's default build account. The project still has
the legacy Cloud Build account `517094606847@cloudbuild.gserviceaccount.com`, which
needs no grant to be used and holds Cloud Build Service Account on the whole
project, with read and write access to every bucket. On 9 December 2026 nothing
used it: all twelve builds in `europe-west4` since 23 November ran as
`pii-backend-build`, there were no global builds and no triggers, and Cloud Functions and App Engine are not
enabled. [Remove the legacy account's role](#retire-the-legacy-build-account)
after the first successful run.

### Set it up (operator)

The setup is in scripts under `scripts/deploy/operator/`. Run each one in bash, as
an operator, from a clone of the repository at the merged revision, and in this
order. Each script first checks that the tools it uses (`gh`, `gcloud`, `jq`,
`python3`) are on the PATH, and stops before any change if one is missing. They change IAM, Workload Identity Federation, the GitHub environment and
MLflow, so read them before running them. Run them before the pull request
merges: otherwise the first run after the merge fails at authentication, deploys
nothing, and needs a manual run afterwards. Each script stops at the first
command that fails.

What each flag does: `create-oidc --attribute-condition` sets the claims a GitHub
token must have before Google accepts it; `--attribute-mapping` copies the
token's `environment` claim into `attribute.environment`;
`--member=principalSet://…/attribute.environment/web-site` lets only the jobs of
the `web-site` environment, as the pool accepted them, act as the account;
`--role` names a predefined or custom role; `--condition=None` adds or removes a
project binding without a condition; `run services … --region` scopes a binding to
one Cloud Run service; `artifacts repositories … --location` to one repository;
`storage buckets` to one bucket; `secrets` to one secret.

#### Identities, federation and the environment

Run in bash:

```bash
bash scripts/deploy/operator/identities.sh setup
```

It does, in order:

1. Create the provider `github-deploy` in the pool `github-demo`, with the
   condition of [What each identity can do](#what-each-identity-can-do). It reads
   the repository and owner IDs from GitHub.
2. Create the account `pii-backend-deploy` and the custom role
   `piiSourceBucketLister` (`storage.buckets.list` only).
3. Grant `pii-backend-deploy`: Cloud Run Developer on `pii-backend-public` and
   `pii-backend-demo`; Service Account User on `pii-backend-demo` and
   `pii-backend-build`; Cloud Build Editor, Service Usage Consumer and
   `piiSourceBucketLister` on the project; Storage Object Creator and Storage
   Legacy Bucket Reader on the source bucket; Artifact Registry Reader on
   `cloud-run-source-deploy`; Secret Manager Secret Accessor on
   `pii-backend-demo-token`.
4. Let the jobs of `web-site` act as `pii-backend-deploy` and `pii-web-deploy`
   (Workload Identity User for the `web-site` principal set).
5. Narrow `pii-backend-build`: Storage Object Viewer on the source bucket,
   Artifact Registry Writer on `cloud-run-source-deploy`, Logs Writer on the
   project, then remove its project-wide Cloud Run Builder role.
6. Create or replace the environment `web-site` (no wait, no reviewer,
   administrators cannot bypass it), add its branch rule `main`, and set its
   variables `DEPLOY_WIF_PROVIDER`, `BACKEND_DEPLOY_SERVICE_ACCOUNT` and
   `WEB_DEPLOY_SERVICE_ACCOUNT`.

The narrowed build account also builds the release backend `pii-backend`, deployed
by hand. Cloud Run Builder held object read on every bucket, Artifact Registry
upload, download and delete on every repository, and log writing. A source build
needs only the first two on the source bucket and the image repository, and the
logs. If a build then fails for a permission, the deploy stops before any traffic
moves. Put the old role back with the last two commands of the undo below and tell
the reviewer.

#### MLflow login

Run in bash, with the HTTPS origin of the tracking server:

```bash
bash scripts/deploy/operator/mlflow-login.sh setup 'https://<tracking host>'
```

It creates the MLflow login `actions-web-deploy` with READ on `pii-student-web`,
`tsm-gates` and `tsm-training`. It asks for the admin password and for a new
password for the login. Save the new password in the password manager, then paste
it once more when `gh` asks for the value of the secret
`MLFLOW_WEB_DEPLOY_PASSWORD` of `web-site`. The workflow reuses the repository
secret `MLFLOW_TRACKING_URI`.

#### Check before the first run

Run in bash. It only reads.

```bash
bash scripts/deploy/operator/identities.sh check
```

It prints both provider conditions, then one line per grant of the code
deployment, with its resource, identity, role and condition, including both
`workloadIdentityUser` principals of `pii-web-deploy`: the project, the four
service accounts (`pii-backend-deploy`, `pii-web-deploy`, the runtime account
`pii-backend-demo` and `pii-backend-build`), the two Cloud Run services, the source
bucket, the image repository and the demo token secret. A resource with no such
grant says so. Then the environment, its branch rule, variables and secrets.

The new condition must name `deploy.yml`, the two events and `web-site`. The
`github` provider must still name `demo-publish.yml`, `workflow_dispatch` and its
two environments. `pii-web-deploy` must have two `workloadIdentityUser` members,
`…/attribute.environment/demo-publish` and `…/attribute.environment/web-site`. The
project roles must be Cloud Build Editor, Service Usage Consumer and
`piiSourceBucketLister` for the deploy account, and only Logs Writer for the build
account. The environment must show `can_admins_bypass: false` and the single
branch rule `main`.

#### Remove it (undo)

Run in bash:

```bash
bash scripts/deploy/operator/identities.sh undo
```

It disables `deploy.yml`, removes every grant of step 3 and the `web-site` members
of step 4, deletes `pii-backend-deploy`, `piiSourceBucketLister`, the provider and
the environment, then gives `pii-backend-build` its project-wide Cloud Run Builder
role back and removes its three narrow grants. It works before the merge, when
`deploy.yml` is not on `main` yet, and after a partial setup. It skips a step only
when the target is confirmed absent: GitHub answers 404 on the exact workflow or
environment, `gcloud` describes the exact account, role or provider as NOT_FOUND or
deleted, or `gcloud` refuses to remove a binding because that member has no binding
with that role. Any other error, such as a denied permission or a server error,
stops it. The `demo-publish` member of `pii-web-deploy` and its
Hosting and archive grants stay for `publish-web`. A deleted provider stays in the
pool, deleted, for 30 days, and its ID cannot be reused in that time.

Then delete the MLflow login and its secret. Run in bash:

```bash
bash scripts/deploy/operator/mlflow-login.sh undo 'https://<tracking host>'
```

It sends `DELETE /api/2.0/mlflow/users/delete` with `{"username": "actions-web-deploy"}`
as the body, as MLflow 3.18 expects. The login counts as already absent only when
MLflow answers 404 with its own error code `RESOURCE_DOES_NOT_EXIST` for this
username; any other answer, such as a 404 page from a proxy, stops the script and
keeps the secret. Once MLflow confirmed, it deletes the secret
`MLFLOW_WEB_DEPLOY_PASSWORD`, unless GitHub answers 404 for it. The revisions, the
`commit-sha` labels and the Hosting releases stay as history.

#### Retire the legacy build account

After the first successful run, remove the project role of the legacy Cloud Build
account. Nothing used it on 9 December 2026 (see [Builds](#what-each-identity-can-do)).
Run in bash, and check first: the first list must show only `pii-backend-build`,
the second no build.

```bash
bash scripts/deploy/operator/legacy-build-account.sh check
bash scripts/deploy/operator/legacy-build-account.sh retire
```

To undo, run in bash:

```bash
bash scripts/deploy/operator/legacy-build-account.sh restore
```

### Roll back

Open **Actions → Deploy code → Run workflow**, choose `main`, and give the full
SHA of an older `main` commit in `commit`. The run deploys that commit's code to
every target whose deployed files differ from it, and keeps the model the site
serves. Turn `force` on to redeploy every target. The commit must have passed CI on
`main`, be the merge of a pull request (or the owner dispatches the run), include
the code deployment (this pull request), and keep the browser runtime the web gate
checked. The next push to `main` deploys the newest code again.

The code deployment never rolls back a model. A model goes back through the model
workflow: `demo-publish.yml`, or the champion rollback workflow when it exists. Its
`champion` alias then names the version the site must serve, and the code
deployment stops until the site serves it.

### `DEMO_REV` stays manual

The code deployment does not change `DEMO_REV`. `DEMO_REV` is the code the model gate
runs, the code that exports and scores the web archive, and the code `publish-web`
stages and deploys the site with, including the shared deploy steps. Moving it with
every push would change what the next gate runs without the owner choosing it. It
must be an ancestor of the dispatched commit, and any older `main` commit stays
one, so the code deployment never breaks `demo-publish.yml`. The demo backend then
runs newer code than `DEMO_REV`, which its probe checks: it must offer the same
model as before.

The `gate` job of `demo-publish.yml` now stops at once, before the gate and the
approval, unless `DEMO_REV` has a successful CI push run on `main` (an API error
stops it too), is the merge of a pull request into `main` or the owner dispatched
the run (by account ID), and, for a web release, has the shared deploy steps of
this pull request. Both jobs that select the archive run that selection from the
`DEMO_REV` checkout, never from the dispatched head. After
the merge, set `DEMO_REV` to the merge commit before the next model
publication. Setting it needs a token that can write environment variables, which
the workflow does not have and should not have:

```bash
gh variable set DEMO_REV --repo NoeBerdoz/poyamask --env training-gate \
  --body "$(git rev-parse origin/main)"
```

## Backend on Cloud Run

The backend of NoeBerdoz/poyamask#64 runs as the Cloud Run service `pii-backend` in europe-west4, the region of our training jobs. Cloud Run builds the image from the `Dockerfile` with Cloud Build, so no local Docker is needed. `.gcloudignore` uploads only the files that the image needs.

The service is open to the Internet, because the app on a laptop calls it without a Google account. The backend still refuses every request without `PII_BACKEND_TOKEN`. At most one instance runs, and none when nobody uses it, so the cost stays small.

Two service accounts keep the permissions apart:

- `pii-backend` runs the service. It can read `pii-backend-token` and `gemini-api-key`. Model delivery adds the scoped access below.
- `pii-backend-build` builds the image. It has the Cloud Run Builder role, so the default Compute Engine account needs no extra rights.

### Deploy

Run these commands in Bash, logged in to the project as in step 1 of the MLflow section. The first two blocks are needed only once.

```sh
P=tsmmachledata-projet R=europe-west4
SA="pii-backend@$P.iam.gserviceaccount.com" B="pii-backend-build@$P.iam.gserviceaccount.com"

# Once: the APIs, the token, and the two service accounts.
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com --project "$P"
python -c "import secrets; print(secrets.token_urlsafe(32), end='')" |
  gcloud secrets create pii-backend-token --project "$P" --replication-policy=automatic --data-file=-
gcloud iam service-accounts create pii-backend --project "$P"
gcloud secrets add-iam-policy-binding pii-backend-token --project "$P" \
  --member="serviceAccount:$SA" --role=roles/secretmanager.secretAccessor
gcloud iam service-accounts create pii-backend-build --project "$P"
gcloud projects add-iam-policy-binding "$P" --member="serviceAccount:$B" --role=roles/run.builder

# Once: the Gemini API key from https://aistudio.google.com, without a trailing newline.
read -rs KEY && printf '%s' "$KEY" |
  gcloud secrets create gemini-api-key --project "$P" --replication-policy=automatic --data-file=- && unset KEY
gcloud secrets add-iam-policy-binding gemini-api-key --project "$P" \
  --member="serviceAccount:$SA" --role=roles/secretmanager.secretAccessor

# Each deploy, from the repository root, on main. deploy.yml deploys pii-backend-public and
# pii-backend-demo after CI (Code deployment from GitHub Actions); pii-backend is deployed here.
gcloud run deploy pii-backend --project "$P" --region "$R" --source . \
  --service-account "$SA" --build-service-account "projects/$P/serviceAccounts/$B" \
  --set-env-vars LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai,LLM_MODEL=gemini-3.5-flash-lite \
  --set-secrets PII_BACKEND_TOKEN=pii-backend-token:latest,LLM_API_KEY=gemini-api-key:latest \
  --allow-unauthenticated --min-instances 0 --max-instances 1
```

First deployed on **2026-11-23** at `https://pii-backend-517094606847.europe-west4.run.app`. That day, a request without the token and one with a wrong token got a 401, and one with the token got a 502, because no LLM is reachable from the cloud yet. The service's logs held only uvicorn's access lines (method, path, status): a marker written in the request text was in none of them.

The service keeps the same URL across deploys. Print it with `gcloud run services describe pii-backend --project "$P" --region "$R" --format='value(status.url)'`.

### Model delivery permissions

Set up a reader login and a backend service account for each channel. Use
`pii-backend` for release and a separate `pii-backend-demo` service, service
account and backend token for the rehearsal. For the demo, create these with
the deploy steps above using `pii-backend-demo` and `pii-backend-demo-token`.
Run the following as an administrator after the model and its two experiments
exist in MLflow's default workspace.

```bash
gc() { gcloud --configuration=tsm-machledata "$@"; }
P=tsmmachledata-projet R=europe-west4 BUCKET=tsmmachledata-projet-mlflow
CHANNEL=release                       # Set to demo for the rehearsal service.
MLFLOW_URI='https://<tracking host>'  # Use the HTTPS URL from the MLflow setup.
case "$CHANNEL" in
  release) SERVICE=pii-backend; REGISTRY_MODEL=pii-student ;;
  demo) SERVICE=pii-backend-demo; REGISTRY_MODEL=pii-student-demo ;;
esac
SA="$SERVICE@$P.iam.gserviceaccount.com"
LOGIN="delivery-$CHANNEL" SECRET="pii-model-mlflow-$CHANNEL-password"

# Once per project. The runtime account signs only as itself and reads only model archives.
gc services enable iamcredentials.googleapis.com --project="$P"
gc iam roles create piiModelArchiveReader --project="$P" --stage=GA \
  --title='PII model archive reader' --permissions=storage.objects.get
gc iam roles create piiModelUrlSigner --project="$P" --stage=GA \
  --title='PII model URL signer' --permissions=iam.serviceAccounts.signBlob

# Once per service account.
gc iam service-accounts add-iam-policy-binding "$SA" --project="$P" \
  --member="serviceAccount:$SA" --role="projects/$P/roles/piiModelUrlSigner"
```

For each version you intend to deliver, copy its `archive_uri` tag from the
selected channel's registered model after checking its gate approval. The two
channels share a bucket and the publisher derives object names from training
runs, so grant the channel's service account access to that exact object. This
also scopes the rehearsal account to the approved student archive. Add the
new version's grant before delivery and retain grants for versions the backend
may still offer.

```bash
ARCHIVE_URI='gs://<bucket>/<object from the approved version archive_uri tag>'
(
  PREFIX="gs://$BUCKET/"
  OBJECT=${ARCHIVE_URI#"$PREFIX"}
  if [[ $OBJECT == "$ARCHIVE_URI" || ! $OBJECT =~ ^runs/([A-Za-z0-9_.-]+/)+models/[0-9a-f]{64}/model\.tar\.gz$ ]]; then
    printf '%s\n' 'Set ARCHIVE_URI to the approved channel archive in the registry bucket.' >&2
    exit 1
  fi
  RESOURCE="projects/_/buckets/$BUCKET/objects/$OBJECT"
  gc storage buckets add-iam-policy-binding "gs://$BUCKET" --project="$P" \
    --member="serviceAccount:$SA" --role="projects/$P/roles/piiModelArchiveReader" \
    --condition="title=registry-$CHANNEL-archive,expression=resource.name == '$RESOURCE'"
)
```

If a previous setup granted broader bucket access to this account, remove that
binding once the needed object grants are in place.

Grant the delivery login `READ` on `tsm-gates`, `tsm-training` and its channel's
registered model. Use a new password for this login and save it in the password
manager. These commands use the MLflow 3.18 API with Basic Auth over HTTPS.

```bash
python3 - "$MLFLOW_URI" "$LOGIN" "$REGISTRY_MODEL" <<'PY'
import base64
import getpass
import json
import sys
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

uri, login, model = sys.argv[1:]
invalid_origin = "Set MLFLOW_URI to the tracking server's HTTPS origin."
try:
    origin = urlsplit(uri)
    port = origin.port
except ValueError:
    raise SystemExit(invalid_origin) from None
if (
    origin.scheme != "https" or not origin.hostname or port == 0 or origin.username is not None
    or origin.path not in ("", "/") or origin.query or origin.fragment or "\\" in uri
    or any(char.isspace() for char in uri)
):
    raise SystemExit(invalid_origin)
uri = f"https://{origin.netloc}"

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

opener = build_opener(NoRedirect())
admin = getpass.getpass("MLflow admin password: ")
password = getpass.getpass(f"New MLflow password for {login}: ")
auth = "Basic " + base64.b64encode(f"admin:{admin}".encode()).decode()

def call(path, data=None):
    body = None if data is None else json.dumps(data).encode()
    request = Request(uri + "/api/" + path, body, {"Content-Type": "application/json"})
    request.add_unredirected_header("Authorization", auth)
    with opener.open(request, timeout=20) as reply:
        payload = reply.read()
        return json.loads(payload) if payload else {}

call("2.0/mlflow/users/create", {"username": login, "password": password})
resources = [("registered_model", model)]
for name in ("tsm-gates", "tsm-training"):
    query = urlencode({"experiment_name": name})
    experiment = call(f"2.0/mlflow/experiments/get-by-name?{query}")["experiment"]
    resources.append(("experiment", experiment["experiment_id"]))
for kind, identifier in resources:
    call("3.0/mlflow/users/permissions/grant", {
        "username": login, "resource_type": kind, "resource_id": identifier, "permission": "READ",
    })
PY

read -rs -p 'Repeat the delivery login password: ' DELIVERY_PASSWORD
printf '\n'
printf '%s' "$DELIVERY_PASSWORD" |
  gc secrets create "$SECRET" --project="$P" --replication-policy=automatic --data-file=-
unset DELIVERY_PASSWORD
gc secrets add-iam-policy-binding "$SECRET" --project="$P" \
  --member="serviceAccount:$SA" --role=roles/secretmanager.secretAccessor
```

Deploy the backend image from the approved gate configuration. Include these
delivery variables in `--set-env-vars` and the password mapping in
`--set-secrets` on subsequent deploys. For an already deployed image with
delivery support, add the configuration with the following command.

```bash
gc run services update "$SERVICE" --project="$P" --region="$R" \
  --update-env-vars="PII_MODEL_CHANNEL=$CHANNEL,PII_DELIVERY_BUCKET=$BUCKET,MLFLOW_TRACKING_URI=$MLFLOW_URI,MLFLOW_TRACKING_USERNAME=$LOGIN,MLFLOW_ALLOW_HTTP_REDIRECTS=false,MLFLOW_HTTP_REQUEST_TIMEOUT=20,MLFLOW_HTTP_REQUEST_MAX_RETRIES=0" \
  --update-secrets="MLFLOW_TRACKING_PASSWORD=$SECRET:latest"
```

The backend remembers the last version MLflow confirmed, per instance, and
offers it without asking MLflow again for 60 seconds. When MLflow is slower
than 3 seconds or fails, it offers that remembered version for up to 24 hours,
reads its archive again, signs a new URL and logs that it did so. A new
instance with no remembered version still waits for MLflow and answers 503 if
MLflow fails. `PII_OFFER_FRESH_SECONDS`, `PII_OFFER_BUDGET_SECONDS` and
`PII_OFFER_STALE_SECONDS` change these limits.

This changes how fast a revocation takes effect. When MLflow answers normally,
a version whose gate is set to FAIL, or that is archived, stops being offered
within 60 seconds. When MLflow is unreachable, the backend cannot learn about
the revocation, so it keeps offering the last version MLflow confirmed for up
to 24 hours. The revocation then takes effect as soon as MLflow answers again.
As soon as a lookup sees that the remembered version is no longer approved, the
backend forgets it and answers 404 or 503, never the revoked version.

The runtime uses Cloud Run's service account credentials and the IAM
Credentials API to sign the exact generation. [Cloud Storage signing permissions](https://docs.cloud.google.com/storage/docs/access-control/signing-urls-with-helpers)

### Use it from the app

The app reads the backend's address from `PII_BACKEND_URL` and the token from `PII_BACKEND_TOKEN`. Read the token without writing it into a file or the shell history:

```sh
export PII_BACKEND_URL="$(gcloud run services describe pii-backend --project "$P" --region "$R" --format='value(status.url)')"
export PII_BACKEND_TOKEN="$(gcloud secrets versions access latest --secret pii-backend-token --project "$P")"
```

These two lines point the app at the release backend `pii-backend`. It is deployed by hand, still runs older code and has no role on the [feedback bucket](#user-feedback-bucket), so a laptop that uses it keeps its feedback in `feedback.jsonl` only, until that service moves to the deploy workflow. To have their thumbs reach the team, testers get the URL and the token of the demo backend `pii-backend-demo`, which `deploy.yml` deploys:

```sh
export PII_BACKEND_URL="$(gcloud run services describe pii-backend-demo --project "$P" --region "$R" --format='value(status.url)')"
export PII_BACKEND_TOKEN="$(gcloud secrets versions access latest --secret pii-backend-demo-token --project "$P")"
```

### User feedback bucket

The thumbs of the web version and of the laptop app are stored in the bucket `gs://tsmmachledata-projet-feedback`, one JSON file per thumb (issue #222, [architecture.md](architecture.md#monitoring) describes the files). The bucket is in europe-west4, like the backends, and public access prevention is enforced on it. A lifecycle rule deletes each file 365 days after it was created.

The runtime account of `pii-backend-public` and `pii-backend-demo`, `pii-backend-demo@tsmmachledata-projet.iam.gserviceaccount.com`, has one role on this bucket, Storage Object Creator (`roles/storage.objectCreator`), and no project role for it. It can create files, but it cannot read, list, overwrite or delete them, nor read the bucket's settings. The backend therefore writes each file with a new name and the precondition that no file of that name exists yet, and it never asks for the bucket's metadata. The release service `pii-backend` runs as `pii-backend`, which has no role on the bucket. It is deployed by hand and still runs older code, so a laptop app that uses it keeps its feedback in `feedback.jsonl` only, until that service moves to the deploy workflow. Laptop feedback reaches the bucket through the demo backend `pii-backend-demo`, which `deploy.yml` deploys: to have their thumbs reach the team, testers get the demo backend's URL and token ([Use it from the app](#use-it-from-the-app)).

The project's owners, editors and viewers can read the files, through the bucket's default project roles. `pii-backend-demo` has no other role in the project.

The bucket was created on 13 December 2026 with these commands:

```sh
# feedback-lifecycle.json: {"rule":[{"action":{"type":"Delete"},"condition":{"age":365}}]}
gcloud storage buckets create gs://tsmmachledata-projet-feedback --location=europe-west4 \
  --default-storage-class=STANDARD --uniform-bucket-level-access --public-access-prevention \
  --lifecycle-file=feedback-lifecycle.json
gcloud storage buckets add-iam-policy-binding gs://tsmmachledata-projet-feedback \
  --member=serviceAccount:pii-backend-demo@tsmmachledata-projet.iam.gserviceaccount.com \
  --role=roles/storage.objectCreator
```

The bucket name is a constant in `backend.py`. The variable `PII_FEEDBACK_BUCKET` replaces it for a local run or a test, and the Cloud Run services do not set it.

Check the settings and the single grant with an account that may read them:

```sh
gcloud storage buckets describe gs://tsmmachledata-projet-feedback
gcloud storage buckets get-iam-policy gs://tsmmachledata-projet-feedback
```

Read the files with an account that may read the bucket, for example the project owner's. Each file is one line of JSON, so the output of `cat` reads as JSON Lines, like `feedback.jsonl`:

```sh
gcloud storage ls "gs://tsmmachledata-projet-feedback/web/**"
gcloud storage cat "gs://tsmmachledata-projet-feedback/web/**"
gcloud storage cat "gs://tsmmachledata-projet-feedback/desktop/**"
```

### The LLM: Gemini 3.5 Flash-Lite

The deployed backend cannot reach the local Ollama of a laptop, so it answers through the Gemini API (#110). The API has an OpenAI-compatible endpoint, so the code of #100 needs only its three settings: `LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai`, `LLM_MODEL=gemini-3.5-flash-lite`, and `LLM_API_KEY` from the secret `gemini-api-key`. The key belongs to the group's Google account and uses the free tier, so it costs nothing. Daily use stays on the local Ollama.

We tested two free models through the backend on 2026-11-24:

| Model | Result |
|---|---|
| `gemma-4-31b-it` | Kept the placeholders, but took 47 to 71 s and wrote its reasoning in a `<thought>` block inside the response. The API refuses every option that turns the reasoning off. 3 of 5 calls got a 503 "high demand", as did `gemma-4-26b-a4b-it` |
| `gemini-3.5-flash-lite` | Kept the placeholders and answered in about 6 s, with no reasoning in the response |

**Free tier limits.** Google shows each model's limits on the rate limit page of AI Studio, and they change over time. On 2026-11-24, third-party guides reported about 15 requests per minute and 500 per day for Flash-Lite, against 30 per minute and 14,400 per day for Gemma, and only 20 per day for the larger Flash models. We did not check these numbers in AI Studio. 500 per day is enough for tests and the demonstration. A request over the limit gets a 502 from the backend.

**Data.** On the free tier, Google may use the prompts and responses to improve its products. The backend only sends pseudonymized content, but a value that the detector misses goes with it. Check the current terms in AI Studio, and do not send real personal data through the cloud backend.

**Rotate the key.** Create a new key in AI Studio, add it as a new version of the secret, and deploy a new revision so that the service reads it. Then disable the old version and delete the old key in AI Studio.

```sh
read -rs KEY && printf '%s' "$KEY" |
  gcloud secrets versions add gemini-api-key --project "$P" --data-file=- && unset KEY
gcloud run services update pii-backend --project "$P" --region "$R" \
  --update-secrets LLM_API_KEY=gemini-api-key:latest
gcloud secrets versions disable OLD_VERSION --secret gemini-api-key --project "$P"
```

Redeployed with Gemini on **2026-11-24** (revision `pii-backend-00002-wgz`). That day, the real app on a laptop, with its local detection, sent a pseudonymized prompt through the deployed backend to Gemini, and the restored answer showed on screen. A request without the token and one with a wrong token still got a 401. The service's logs held only uvicorn's access lines: neither the prompt, the response, the placeholders nor the key were in them. The Gemini URL appears only in the audit log of the deployment, which records the service's settings.

### Cost and teardown

Cloud Run bills only while it handles a request, and Artifact Registry keeps each built image in the repository `cloud-run-source-deploy`. Delete old images there if the storage grows. To remove the backend, run `gcloud run services delete pii-backend --project "$P" --region "$R"`.
