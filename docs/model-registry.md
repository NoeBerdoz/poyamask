# Publish a gated archive

Run publication by hand with the exact archive evaluated by the gate, its MLflow
gate run ID, and the intended target. Use the tracked pipeline gate record,
which includes the training run ID. The CLI checks the active, finished PASS in
the real gate experiment and matches its logged thresholds, frozen T2-dev
SHA-256 and file SHA-256 against the approved `params.yaml`. The linked,
finished training run must have logged the expected source checkpoint SHA-256.
For a raw training archive that digest equals the gate archive SHA-256. For a
locked demo int8 export the two digests are recorded separately.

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
| web site | `demonstration`, `gate_channel=web` | `pii-student-web` |

The demo workflow publishes only the two locked student exports to
`pii-student-demo`, and the browser export of the delivered student to
`pii-student-web`. The registry CLI still accepts the teacher target for
historical workflows. Since 9 December 2026 a demo publication needs a gate run
that recorded `gate_rule=champion-challenger` and `gate_channel=desktop` (or
`web`): the model beat its channel's champion. Versions published earlier under
the demonstration floor stay verifiable, so a rollback can return to them.

## The champion alias

Code is reviewed by people and deployed after CI; models are promoted by the
champion/challenger gate without a click; people can roll back. Each delivery
channel's production model is the version that the registered-model alias
`champion` names: `pii-student-demo@champion` for the desktop app and
`pii-student-web@champion` for the web site. The MLflow server runs 3.18.0
(`mlflow-server` group in `uv.lock`), which has registered-model aliases since
2.3, so no tag stands in for them.

| Who | Moves the alias | When |
| --- | --- | --- |
| `publish` and `publish-web` in `demo-publish.yml` | to the version they just registered | after a champion/challenger PASS against the champion that is still current, checked before registration (`champion check`) and again at the move (`champion promote`) |
| `rollback.yml`, dispatched by a person | to an earlier version | after checking that version's gate, its archive generation and the SHA-256 given (`champion rollback-check`, then `champion move`); desktop: only the pinned archive; web: only with the browser runtime its gate checked |

Nothing else writes the alias, and no local command is documented for it. Every
move is a compare-and-set: it reads the alias, checks that it still names the
champion the caller's gate scored, sets it and reads it back. The two workflows
share the `demo-model-publish` concurrency group, so no two moves interleave.
Before the first promotion there is no alias: the desktop champion is the
newest verified version of the archive pinned in `quality_gate.release` of
`params.yaml`, and the web champion the newest verified version of
`WEB_BOOTSTRAP_SHA256` in `champion.py` (the archive the site served on 9
December). The gates and the demo backend use this same resolver. After the
first promotion, the alias is the only source of truth. The release
pins still serve the release job of `training.yml`, so the desktop gate fails
while the desktop champion differs from them: a reviewed pull request then
updates the pins to the new champion. Rules and evidence:
[the demonstration](demonstration.md#how-a-model-reaches-production-9-december-2026).

The publishing login needs `EDIT` on both registered models, which it already
has: in MLflow 3.18 setting an alias needs the update permission on the
registered model and read on its versions, and `EDIT` grants both. The gates
read the champion with their own read-only login, `actions-champion-reader`
(`READ` on the two registered models and on `tsm-gates` and `tsm-training`),
so no job gets the publishing credentials before its gate has passed.

The gate and training runs use the same private GCS bucket. On the publishing
machine, configure Google Application Default Credentials with
`storage.objects.get` and `storage.objects.create` for the exact archives, and `storage.objects.create` under
`runs/registry-publications/` for reservations. Keep the archive generations
and reservation objects available. Reserve deletion for administrators. The
publisher reads and writes archive bytes directly in GCS.

## Publish

The supported writer of `pii-student-demo` and `pii-student-web` is the publish
jobs of `demo-publish.yml`, which run one at a time in the `demo-model-publish`
concurrency group shared with `rollback.yml` (the web job also holds
`hosting-poyamask`). A demo publication through the command below goes through
the same checks: besides the gate's champion/challenger PASS, it refuses a gate
whose recorded champion is no longer the current one (`champion.check_current`),
before it stages or registers anything, in `registry.py` and in
`web_delivery.publish` alike. It does not move the alias, and it runs outside the
workflows' concurrency group: use it only for the release target, or when no run
of the two workflows is in progress.

From the repository root, using its trusted experiment configuration, run:

```sh
uv run --locked python -m pii_pseudonymizer.registry \
  --archive .pipeline/model.tar.gz \
  --gate-run-id "<finished gate run ID>" \
  --model student \
  --target release
```

For a historical gate, extract the Git-tracked `params.yaml` from the approved
revision with `git show <approved-revision>:params.yaml` and pass that exact
file with `--params`.

The command prints a `models:/<name>/<version>` registry identifier. A raw
training archive lives at `<training run artifact_uri>/models/<sha256>/model.tar.gz`. The version records the exact `archive_uri`,
`archive_generation` and `model_sha256` plus the gate and training run IDs and
their respective Git, data and configuration provenance.

Exact retrieval uses `archive_uri` and `archive_generation` together. Read that
generation directly in GCS with `storage.objects.get` and verify
`model_sha256` over the raw bytes. Treat a missing generation or hash mismatch
as a failure. MLflow's ordinary artifact reader resolves the live object.

## Locked demo student exports

The [demonstration workflow](demonstration.md) publishes the distilled and
gold-label control PTQ int8 exports to `pii-student-demo` following a
`demonstration` PASS for the same archive SHA-256. The
[demo student locks](../src/pii_pseudonymizer/demo_students.py) pin the archive,
installed files, int8 export, selection report, fp32 source checkpoint, and
original training run. The gate and registry version record
`export.artifact_sha256`, `export.selection_sha256` and
`export.source_checkpoint_sha256`. Publication checks the linked finished
training run's `model_sha256` against the locked fp32 source digest and
checks the gate's `model_sha256` against the int8 delivery archive. It also
checks the locked prompts and cutoff in the gate's operating point.

The delivery archive object is
`runs/demo-students/models/<archive_sha256>/model.tar.gz` in the common gate
and training artifact bucket. Its URI and generation identify the converted
archive. The MLflow version's run ID links back to the original fp32 training
run. Grant access before publication using the
[exact-object commands](gcp-setup.md#demo-publication-from-github-actions).

To reproduce the archives from the tracked export directories, pull
`models/student/student-distilled-int8.dvc` and
`models/student/student-control-int8.dvc`, then run:

```sh
uv run --locked --no-sync python -m pii_pseudonymizer.student_archive student-distilled-int8
uv run --locked --no-sync python -m pii_pseudonymizer.student_archive student-control-int8
```

The packer writes sorted USTAR regular-file entries with mode 0644, zero
timestamps and owner IDs, and a gzip header with zero timestamp and no
filename. The locked archives were produced with Python 3.13 and zlib 1.2.12.
The command verifies the result against the committed SHA-256 before replacing
a local archive. The workflow fetches the exact gzip bytes by DVC file pointer.

## The web channel

One student has two delivery targets: the desktop app installs the
PyTorch int8 archive from `pii-student-demo`, and the web site serves the ONNX
export of the same student from `pii-student-web`. The demonstration workflow
gates each channel against its own champion and publishes each one on its own
PASS, without approval.
[The web delivery](browser-detection.md#the-web-delivery-8-december-2026)

`python -m pii_pseudonymizer.web_delivery publish` is the web publisher. It
reuses this module's checks and storage steps with one difference in the
evidence: the gate run must record `gate_channel=web`,
`gate_rule=champion-challenger` with the champion it was scored against, PASS
under the approved `params.yaml`, the archive's SHA-256, 105/105 browser parity,
the weight-only per-channel variant and the delivered student's training run,
whose `model_sha256` must be the fp32 checkpoint the archive was exported from. A desktop gate run cannot publish to
`pii-student-web`, and a web gate run cannot publish to `pii-student-demo`,
because that registry accepts only the locked int8 archives.

The archive object is `runs/web-students/models/<archive_sha256>/model.tar.gz`
in the common artifact bucket. The version records `archive_uri`,
`archive_generation`, `model_sha256`, the web gate run ID (`gate_run_id`),
`gate_rule` and the provenance of the gate and training runs. Versions published
before 9 December 2026 also record `web.pytorch_gate_run_id`, the desktop gate
of the same run; the channels now decide independently, so newer ones do not. The deploy job reads that
generation, checks its SHA-256 and its files against the version, and deploys
the site from those bytes. Reservations live under
`runs/registry-publications/pii-student-web/`, and retries work as below.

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
and is the backend default. `PII_MODEL_CHANNEL=demo` serves `pii-student-demo`
from a separate service with its own token. Configure the app for the same
channel and backend. [App setup](../README.md#install-an-approved-model) ·
[Cloud Run permissions](gcp-setup.md#model-delivery-permissions)

Send `GET /models/{channel}/latest` with the backend bearer token. When the
registered model has a `champion` alias, the backend offers that version only:
if it fails its checks, it offers nothing rather than another version, so a
rollback is not undone by a newer one. Before it signs an offer it remembers,
every request asks MLflow for the alias, within the same three-second budget; a
changed alias drops the memory at once, so a rollback or a promotion reaches the
next request. When MLflow does not answer in time, the backend keeps the offer it
last confirmed, up to 24 hours, and a rollback takes effect as soon as MLflow
answers. Without an alias, the demo channel offers the newest approved version
of the archive pinned in `quality_gate.release`, as the gate resolves its
champion, and the release channel checks versions in descending version order. It uses the publisher's checks
against the active, finished gate and training runs and the `params.yaml`
shipped with the backend. The gate must have a `PASS`, the channel's profile and
the same archive SHA-256 as the published version. The linked training run
must identify the expected source checkpoint. Deploy the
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
`<store>/<directory>/versions/<version>-<sha256>/` and records the installation in
`<store>/<directory>/installed.sqlite3`. The directory is `release` for release
and `pii-student-demo` for demo, so old teacher demo version numbers cannot
conflict with student versions. The app identifies int8 exports from the
installed file digest and applies the locked ordered prompts and cutoff. Committing that record activates the
version and preserves the earlier entries. The app uses the newest recorded
model it can load. If the latest folder is unavailable, an earlier usable
version can still serve prompts. The highest committed version remains the
minimum accepted offer, and another download of that same version can repair
its local folder. After a desktop rollback the backend offers an
older version than an app may already have installed. That app refuses the older
offer and keeps its version; a fresh store installs the rolled-back version.

Before staging an install, the app removes abandoned staging directories and
version folders that have no committed record. The store's SQLite write lock
protects version moves and cleanup. Each active staging directory holds its own
SQLite write lock until the install finishes, so cleanup can skip concurrent
downloads and extraction.

The **Installed models** sheet (click the version in the app's Pilot header) shows
the version, archive SHA-256, local install time and gate run ID. The history stores the timestamp in UTC and contains only
model installation metadata. Use those fields to match each install to its
MLflow PASS when checking O5.
