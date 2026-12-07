<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme/header-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/readme/header-light.svg">
  <img alt="On-device PII pseudonymizer. Keeping personal data on the laptop. A Swiss paper cut of a herd of cows with bells walking down from the alp." src="docs/assets/readme/header-light.svg">
</picture>

A prompt to a cloud LLM often carries personal data, such as a name, an AVS number (the Swiss social security number) or an IBAN. Our app runs on your laptop and stands between you and the LLM. It finds the personal data in your message and in the files you attach, replaces each value with a placeholder such as `<PERSON_1>`, and sends only that text. When the answer comes back, the app puts the real values back, still on your laptop.

The detector is a small model that we trained ourselves. We fine-tuned a large model, the teacher. Then we distilled it into a smaller one, the student, which learns to give the same answers. Last, we quantized the student to 8-bit integers so that it runs fast on a normal CPU. An MLOps pipeline in the cloud decides which version of the model may reach a laptop.

We call it pseudonymization, not anonymization, because the mapping table on the laptop can put the real values back. The repository and the Python package keep their first names, `tsm-machledata-anonymizer` and `pii_anonymizer`.

## How it works

This is a real run of the app with our delivered model. The LLM was `qwen3:4b` in [Ollama](https://ollama.com), and everything ran on one laptop. The values are fake.

```mermaid
sequenceDiagram
    actor You
    box Your laptop
        participant App as App<br/>rules and small model
    end
    box Server or your machine
        participant Server as Backend and LLM
    end
    You->>App: Write a one-line reminder to<br/>Marie Dupont, AVS 756.1234.5678.97,<br/>to sign her contract.
    Note over App: Finds 2 values and keeps<br/>the mapping table
    App->>Server: Write a one-line reminder to<br/>#lt;PERSON_1#gt;, AVS #lt;AVS_1#gt;,<br/>to sign her contract.
    Note over Server: The LLM sees<br/>placeholders only
    Server-->>App: Reminder: #lt;PERSON_1#gt;,<br/>AVS #lt;AVS_1#gt;,<br/>please sign her contract.
    Note over App: Puts the real values back
    App-->>You: Reminder: Marie Dupont,<br/>AVS 756.1234.5678.97,<br/>please sign her contract.
```

- **Detection** combines regex rules for AVS numbers, IBANs, phone numbers and e-mail addresses with the small model for names, addresses and the rest (`engine.py`, `rules.py`).
- **The same text always gets the same placeholder.** The mapping table stays in the app's memory and never leaves the laptop.
- **The backend** forwards the text to any OpenAI-compatible Chat Completions endpoint (`backend.py`). For development you run it yourself, with Ollama on your own machine, as in the quick start. Our deployed backend runs on Cloud Run and uses Gemini. The app and the backend share a token, `PII_BACKEND_TOKEN`, and the backend refuses any request without it.
- **Nothing is sent when something fails**, for example when the model is missing or a file cannot be read. The app tells you instead.

## The MLOps pipeline

This part is the team's work in the cloud. You need it only to train, check or release a model.

```mermaid
flowchart TB
    subgraph build ["Train and check, in the cloud"]
        direction LR
        data[("Data and model files<br/>DVC on Cloud Storage")] --> train["Train<br/>Vertex AI GPU job,<br/>tracked in MLflow"]
        train --> eval["Evaluate<br/>on the frozen<br/>dev set T2-dev"] --> gate{"Quality gate<br/>GitHub Actions"}
        gate -- FAIL --> stop(["Stopped"])
    end
    subgraph ship ["Release, only after a PASS"]
        direction LR
        approve["A person<br/>approves"] --> registry[("MLflow<br/>model registry")] --> backend["Backend on Cloud Run<br/>offers only versions<br/>with a PASS"]
        backend --> app["App on the laptop<br/>checks the SHA-256,<br/>then installs"] --> sentry["Sentry<br/>times and errors,<br/>never content"]
    end
    build -- PASS --> ship
```

1. **Version.** Datasets, test sets and model archives live in a Cloud Storage bucket. Git keeps only small DVC pointer files (`*.dvc`) that name each file by its hash, and `dvc.yaml` chains the stages train, evaluate and gate.
2. **Train.** `dvc repro` starts a GPU job on Vertex AI with a time cap (`cloud_training.py`, `scripts/training/`). The full teacher and student runs use the same module with other settings.
3. **Track.** Every training and gate run logs its parameters, metrics and the SHA-256 of its model archive to our MLflow server (`tracking.py`, `ops/mlflow/`).
4. **Evaluate.** The candidate model is scored on T2-dev for recall, character precision, size and p95 latency, the time that 95 of 100 requests stay under (`training_pipeline.py`, `evaluate.py`). T2 is our own test set, split before any tuning. T2-dev is frozen for development and the gate, and T2-final served only for the final evaluation.
5. **Gate.** GitHub Actions checks the scores against the thresholds in `params.yaml`. For a release, the candidate must also do at least as well as the champion, the model in use today, which the same job scores on the same machine (`gate.py`).
6. **Approve.** A person reads the gate summary and approves the publication. In the demonstration workflow this is a GitHub environment review. For a real release, the person runs the publication command of `registry.py` by hand ([model-registry.md](docs/model-registry.md)).
7. **Register.** `registry.py` publishes the exact archive to the MLflow model registry, but only after it finds a PASS for the same SHA-256.
8. **Deliver.** The backend offers the newest version with such a PASS, through a download link that is valid for 15 minutes. The app checks the size and the SHA-256 and test-loads the model before it uses it. If anything fails, it keeps the previous version (`delivery_service.py`, `model_delivery.py`).
9. **Monitor.** Sentry receives response times and errors from the app and the backend, never a prompt or a value. It sends an alert when masking gets slow, which means that in a 10-minute window more than 5 % of the messages took over 10 seconds to mask (`monitoring.py`, `monitoring` in `params.yaml`).

| Workflow | Runs | Does |
| --- | --- | --- |
| `ci.yml` | every pull request and push to `main` | `ruff check`, `ruff format --check`, `pytest` |
| `quantization.yml` | changes to the compression or evaluation code | the int8 and pruning tests |
| `training.yml` | by hand, and on pipeline changes to `main` when the repository variable `TRAINING_ON_PUSH` is `true` | By hand you choose `train` or `delivered-student`. `train` runs `dvc repro`, which trains on Vertex AI and gates the result. `delivered-student` runs the release gate on the delivered model |
| `demo-publish.yml` | by hand | the gate scenarios of the demonstration, then approval and publication |
| `mlflow-proof.yml` | pull requests that change `ops/mlflow/` | a login proof against the MLflow server |
| `slides.yml` | changes to `slides/` on `main` | publishes the seminar talk on GitHub Pages |

## Results

We fixed five goals before the seminar talk ([smart-goals.md](docs/smart-goals.md)). This is where they stand on 7 December 2026.

| Goal | What we promised | Status |
| --- | --- | --- |
| O1 Protection | The student keeps 95 % of the teacher's recall and never falls below GLiNER2-PII as published | Missed, on T2-final the student protects 905 of 1,121 values and the published model 951 |
| O2 Utility | Answers stay useful with placeholders (90 %), and the student masks no more text by mistake than the published model | Missed, 85 % utility and a lower precision than the published model |
| O3 Compression | At least 8 times smaller and 1.5 times faster than the teacher | Met, 8.07 times smaller and 1.71 times faster at p95 on the reference laptop |
| O4 No app leak | The app adds no leak, restores placeholders exactly and never fails silently | Met, 0 app leaks on 100 planted values |
| O5 MLOps | No installed model without a passing gate, and an alert when masking gets slow | Pending, demonstration on 7 December 2026 |

Missed means that the student did not reach a bar we fixed before we saw the results. It is still the model that the pipeline delivers. The measures and what they mean are in [final-results.md](docs/final-results.md), from the single run on T2-final in NoeBerdoz/tsm-machledata-anonymizer#159 and the utility run in NoeBerdoz/tsm-machledata-anonymizer#162.

## Quick start

You need git and [uv](https://docs.astral.sh/uv/), and [Ollama](https://ollama.com) to run the app. uv installs Python 3.13 and the locked dependencies, about 1.3 GB with PyTorch. The tests need no model, no account and no GPU. Run every command from the repository folder.

```sh
git clone https://github.com/NoeBerdoz/tsm-machledata-anonymizer.git
cd tsm-machledata-anonymizer
uv sync                     # dev, tracking and engine groups, with PyTorch and GLiNER2
uv run pytest               # the tests, none should fail
uv run ruff check           # lint, as in CI
uv run ruff format --check  # formatting, as in CI
```

GLiNER2 is the model family of our detector. The commands are for macOS and Linux. In Windows PowerShell, replace each `export NAME=value` with `$env:NAME = "value"`, and the `\` at the end of a line with a backtick.

### Run the app with a local model

The app needs a detection model in a folder. The setting `PII_MODEL_DIR` tells the app where it is. Choose one of these two models.

**Anyone, no account needed.** The public GLiNER2-PII model, a 1.2 GB download from Hugging Face. The `hf` command comes with `uv sync`.

```sh
uv run hf download fastino/gliner2-privacy-filter-PII-multi \
  --revision 1cb4166094dc58fa8d836429f060d6c95f62b495 \
  --include "*.json" --include "*.safetensors" --local-dir models/gliner2-pii
```

**Team members only.** Our delivered model, 154 MB, with the Google Cloud CLI and the group's Google account. If you are not on the team, use the public model above. Always pull one pointer like this, because a plain `dvc pull` would fetch every file, the final test set included.

```sh
gcloud auth application-default login                      # once per machine
uv run dvc pull models/student/student-distilled-int8.dvc
```

The backend answers through Ollama with `qwen3:4b`. Ollama must run with a context of 16,384 tokens, or it cuts long messages without any error. Quit the Ollama desktop app, or stop the Ollama service, so that its port 11434 is free. Then start the server yourself in a first terminal.

```sh
export OLLAMA_CONTEXT_LENGTH=16384
ollama serve
```

In a second terminal, get the LLM once (2.5 GB) and start the backend. The token is any string you choose. The app must send the same one.

```sh
ollama pull qwen3:4b                                       # once
export PII_BACKEND_TOKEN=local-dev-token
uv run python -m pii_anonymizer.backend                    # http://127.0.0.1:8000
```

In a third terminal, start the app with the same token and the model folder of your choice.

```sh
export PII_BACKEND_TOKEN=local-dev-token
export PII_MODEL_DIR=models/gliner2-pii                    # or models/student/student-distilled-int8
uv run python -m pii_anonymizer                            # opens the app in your browser
```

The app runs on http://127.0.0.1:8501, which only your laptop can open, and loads the model in the background. It works when the model card at the bottom left says **Model ready** and your message comes back with your own values, as below. Without a model, the app starts but sends nothing, and the model card says what to set.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/ui/restored-dark.png">
  <img alt="The app after an answer. The values found in the message are red, the masking panel lists each value and its placeholder, and the answer shows the real values again." src="docs/ui/restored-light.png">
</picture>

This screenshot comes from an earlier run with the public model and a backend on port 8077. With the commands above, the page shows port 8000.

### Install an approved model

You need this only to test model delivery. The local model above is enough to use the app. Ask the team for the URL and the token of a channel. The `release` channel serves the models that passed the release gate, and `demo` the models of the O5 demonstration.

```sh
export PII_MODEL_CHANNEL=release
export PII_BACKEND_URL=https://...                         # the backend of that channel
export PII_BACKEND_TOKEN=...                               # its token
uv run python -m pii_anonymizer
```

Click **Install latest approved detection model** on the model card at the bottom left. The Pilot panel on the right shows the active version. A failed update keeps the previous one. See [model delivery](docs/model-registry.md#delivery).

### Settings

The app and the backend read these environment variables.

| Setting | Read by | Default | What it does |
| --- | --- | --- | --- |
| `PII_MODEL_DIR` | app | none | Model folder, when `PII_MODEL_CHANNEL` is not set |
| `PII_MODEL_CHANNEL` | app, backend | not set in the app, `release` in the backend | `release` or `demo`. The app installs the approved models of this channel, and the backend offers them |
| `PII_MODEL_STORE` | app | `~/.pii-anonymizer/models` | Where installed models and their history live |
| `PII_BACKEND_URL` | app | `http://127.0.0.1:8000` | The backend the app calls |
| `PII_BACKEND_TOKEN` | app, backend | none | Shared token, the same on both sides |
| `PII_APP_PORT` | app | `8501` | Port of the app |
| `SENTRY_DSN` | app, backend | not set | Sends times and errors to Sentry |
| `LLM_BASE_URL` | backend | `http://127.0.0.1:11434/v1` | The LLM endpoint, local Ollama by default |
| `LLM_MODEL`, `LLM_API_KEY` | backend | `qwen3:4b`, empty | The model name and the key of that endpoint |

With the local Ollama, the text never leaves your machine. The deployed backend uses the free tier of Gemini, and Google may use what it receives to improve its products. The detector can miss a value, so do not send real personal data through the deployed backend ([gcp-setup.md](docs/gcp-setup.md#the-llm-gemini-35-flash-lite)).

## Repository map

```text
src/pii_anonymizer/        the Python package
  __main__.py, app.py, chat.py, web/       the local app and its page
  engine.py, rules.py, spans.py            detection, placeholders, restoration
  backend.py, delivery_service.py          the FastAPI backend and its model offers
  local_model.py, model_delivery.py        the model on the laptop, download and install
  cloud_training.py, training_pipeline.py  training jobs and the DVC stages
  gate.py, registry.py, demo_publish.py    quality gate and publication
  evaluate.py, metrics.py, baselines.py    evaluation
  student*.py, quantiz*.py, vocab.py       distillation and int8
  monitoring.py, tracking.py               Sentry and MLflow
tests/                     the pytest suite
dvc.yaml, params.yaml      pipeline stages, thresholds, pins and settings
data/, models/             DVC pointers and small JSON records, the files are in the bucket
scripts/training/          the job that runs on Vertex AI
ops/mlflow/                the MLflow server on a small Compute Engine VM
results/                   recorded results
docs/                      design notes, setup guides, results
report/, slides/           the report (Typst) and the talks (Slidev)
Dockerfile                 the backend image for Cloud Run
```

Some files are frozen on purpose. Please leave them alone.

- `data/test/t2-dev.jsonl` is the frozen dev set. Its SHA-256 is pinned in `params.yaml`, and the gate refuses any other file.
- `data/test/t2-final*` is the final test set. It served once, for the final evaluation. Never pull it, read it or train on it. Several commands refuse it on purpose.
- Any change to `params.yaml` needs a new gate run before the backend offers a model again, because gate records include its SHA-256. Its `delivery` and `quality_gate` sections also pin the delivered model and the champion by hash.
- `uv.lock` changes only through `uv add`, `uv remove` or `uv lock`.

## Documentation

| Read | For |
| --- | --- |
| [architecture.md](docs/architecture.md) | The app, the backend and the pipeline in more detail |
| [smart-goals.md](docs/smart-goals.md) and [final-results.md](docs/final-results.md) | The five goals, their thresholds and the results |
| [evaluation.md](docs/evaluation.md) | Test set formats, metrics, and how to run O2 and O4 |
| [teacher.md](docs/teacher.md) and [distillation.md](docs/distillation.md) | How we trained the teacher and the student |
| [cloud-training.md](docs/cloud-training.md) and [gcp-setup.md](docs/gcp-setup.md) | Team setup on Google Cloud, with the training jobs, the MLflow server and the Cloud Run backend |
| [model-registry.md](docs/model-registry.md) and [demonstration.md](docs/demonstration.md) | Publishing a gated model, delivery, the O5 demonstration |
| [ui.md](docs/ui.md) | The chat interface, with screenshots |
| [test-set-decision.md](docs/test-set-decision.md) and [datasets.md](docs/datasets.md) | Data choices and licences |

The report is in `report/` and builds with `typst compile report/main.typ report/main.pdf`. The talks are in `slides/` ([how to run them](slides/README.md)), and the [seminar talk](https://noeberdoz.github.io/tsm-machledata-anonymizer/seminar/) is online.

## Team

Raul Santos Barreira, Michael Strefeler, Noé Berdoz and Nicolas Hertling. A student project of the MLOps course TSM_MachLeData at the MSE HES-SO, autumn 2026. Questions are welcome as GitHub issues.

We work in issues and pull requests. Team members push branches to this repository, and anyone else can work from a fork. A branch is named after its issue, such as `4-public-datasets`, commits follow Conventional Commits, and the pull request says `Closes #4` before a squash merge. CI runs the lint and the tests on every pull request. The details are in [project-management.md](docs/project-management.md).
