# Publish a gated archive

Run publication by hand with the exact archive evaluated by the gate, its MLflow
gate run ID, and the intended target. Use the tracked pipeline gate record,
which includes the training run ID. The CLI checks the active, finished PASS in
the real gate experiment and matches its logged thresholds, frozen T2-dev
SHA-256 and file SHA-256 against the approved `params.yaml`. The linked,
finished training run must have logged the same archive SHA-256.

## Access

Follow the [MLflow deployment guide](gcp-setup.md#mlflow-tracking-and-model-registry).
An MLflow admin creates the required model names once and grants the publishing
login `EDIT` on those names. The login also needs `READ` on the real gate and
training experiments, as the `team` login has. Supply the HTTPS tracking URL and
Basic Auth credentials through `MLFLOW_TRACKING_URI`, `MLFLOW_TRACKING_USERNAME`
and `MLFLOW_TRACKING_PASSWORD`.

| Target | Gate profile | Registered models |
| --- | --- | --- |
| `demo` | `demonstration` | `pii-student-demo`, `pii-teacher-demo` |
| `release` | `release` | `pii-student`, `pii-teacher` |

The gate and training runs use the same private GCS bucket. On the publishing
machine, configure Google Application Default Credentials with
`storage.objects.get` and `storage.objects.create` for archives under the
training artifact prefix, and `storage.objects.create` under
`runs/registry-publications/` for reservations. Keep the archive generations
and reservation objects available. Reserve deletion for administrators. The
publisher reads and writes archive bytes directly in GCS.

## Publish

From the repository root, using its trusted experiment configuration, run:

```sh
uv run --locked python -m pii_anonymizer.registry \
  --archive .pipeline/model.tar.gz \
  --gate-run-id "<finished gate run ID>" \
  --model student \
  --target demo
```

For a historical gate, extract the Git-tracked `params.yaml` from the approved
revision with `git show <approved-revision>:params.yaml` and pass that exact
file with `--params`.

The command prints a `models:/<name>/<version>` registry identifier. The version source is
`<training run artifact_uri>/models/<sha256>/`, and the archive is
`model.tar.gz` beneath it. The version records the exact `archive_uri`,
`archive_generation` and `model_sha256` plus the gate and training run IDs and
their respective Git, data and configuration provenance.

Exact retrieval uses `archive_uri` and `archive_generation` together. Read that
generation directly in GCS with `storage.objects.get` and verify
`model_sha256` over the raw bytes. Treat a missing generation or hash mismatch
as a failure. MLflow's ordinary artifact reader resolves the live object.

## Retry

Retry with the same inputs. The command reuses a matching version after verifying
its recorded generation. Before creating a version, the publisher claims
`runs/registry-publications/<registered-model>/<gate-run-id>.json` with a GCS
create-only precondition. An overlapping caller returns the verified version
when available or reports that publication is pending.

If a reservation stays pending, an administrator should check the registry for
the gate run ID and determine from the publisher and MLflow request logs whether
a create was sent or could still finish. When the request is confirmed to have
never reached MLflow or to have failed without creating a version, delete only
that reservation using its generation as the delete precondition, then retry.
Keep the reservation when the outcome is uncertain or a version exists.

## Delivery

Deploy one channel per backend. `PII_MODEL_CHANNEL=release` serves `pii-student`
and is the backend default. `PII_MODEL_CHANNEL=demo` serves `pii-teacher-demo`
from a separate service with its own token. Configure the app for the same
channel and backend. [App setup](../README.md#install-an-approved-model) ·
[Cloud Run permissions](gcp-setup.md#model-delivery-permissions)

Send `GET /models/{channel}/latest` with the backend bearer token. The backend
checks versions in descending version order. It uses the publisher's checks
against the active, finished gate and training runs and the `params.yaml`
shipped with the backend. The gate must have a `PASS`, the channel's profile and
the same archive SHA-256 as the published version and training run. Deploy the
backend from the approved configuration used to run the gate. An older gate
using another configuration will need a new pass under the deployed policy.

The response has `channel`, `model`, `version`, `sha256`, `size_bytes`,
`gate_run_id` and `download_url`. The URL is valid for 15 minutes and addresses
the exact GCS object generation recorded by the publisher. The backend reads
object metadata and the laptop downloads the bytes directly from GCS. A missing
approved version returns 404. If a verified archive is missing or its object
grant is pending, the backend tries earlier verified versions. It returns 503
if none can be delivered because an archive is unavailable.

The app streams the archive, checks its size and SHA-256, then extracts it into
a temporary folder. It allows regular files and directories, caps the download
at 2 GiB and the extracted files at 4 GiB, and checks that the model loads before
activating it. When packaging a checkpoint with `tar -czf model.tar.gz -C checkpoint .`
on macOS, set `COPYFILE_DISABLE=1` to keep AppleDouble metadata files out of the
archive. The app moves the verified folder into
`<store>/<channel>/versions/<version>-<sha256>/` and records the installation in
`<store>/<channel>/installed.sqlite3`. Committing that record activates the
version and preserves the earlier entries. The app uses the newest recorded
model it can load. If the latest folder is unavailable, an earlier usable
version can still serve prompts. The highest committed version remains the
minimum accepted offer, and another download of that same version can repair
its local folder.

Before staging an install, the app removes abandoned staging directories and
version folders that have no committed record. The store's SQLite write lock
protects version moves and cleanup. Each active staging directory holds its own
SQLite write lock until the install finishes, so cleanup can skip concurrent
downloads and extraction.

The **Installed models** sheet (click the version in the app's Pilot header) shows
the version, archive SHA-256, local install time and gate run ID. The history stores the timestamp in UTC and contains only
model installation metadata. Use those fields to match each install to its
MLflow PASS when checking O5.
