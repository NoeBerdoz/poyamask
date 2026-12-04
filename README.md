# On-device PII pseudonymizer for cloud LLMs

Group project for the course TSM_MachLeData (MLOps), MSE HES-SO, autumn 2026.

## What is PII?

PII means *Personally Identifiable Information*: any data that can tell who a person is. For example a name, an AVS number, an IBAN, an e-mail address or a phone number.

## Project idea

People send more and more prompts and documents to LLMs in the cloud. The app masks identifiers such as names, AVS numbers, IBANs and phone numbers, while leaving health facts such as “takes insulin for diabetes” in clear text so the LLM can use them in its answer.

We are building our own application. The user writes a prompt in our interface and can attach files (PDF, TXT, DOCX, CSV). A local engine finds the personal data in the prompt and in the files. It uses regex rules for structured identifiers and our own small ML model for the rest. It replaces each value with a placeholder such as `<PERSON_1>` (decided in issue #17), and it keeps the mapping table on the device only. Only the pseudonymized text goes to our backend (FastAPI), which sends it to an LLM through the OpenAI-compatible Chat Completions API: the local Ollama by default, or a hosted model such as OpenAI or Claude. When the response comes back, the application puts the real values back on the device. Neither the LLM nor our backend sees the real values that the engine detects. See [docs/architecture.md](docs/architecture.md).

The mapping table lets us put the real values back. So we call it pseudonymization, not anonymization: the data can still be linked to a person with extra information, here the mapping table kept on the device. The GDPR draws the same line between the two (Art. 4(5) and Recital 26).

The repository and the Python package keep their names (`tsm-machledata-anonymizer`, `pii_anonymizer`), while the method is pseudonymization. Renaming the package now would conflict with the open branches that add code to it, and the DVC bucket `tsm-machledata-anonymizer-dvc` cannot be renamed.

To make the model small and fast, we will use two techniques:

- **Distillation** uses teacher v2 run 2 to train a smaller student. [Distillation design](docs/distillation.md)
- **Quantization**: we store the numbers inside the model with fewer bits, so the model takes less space and can run faster.

## Repository structure

```
.
├── README.md                    this page
├── .gitignore                   files that git does not track (PDFs, node_modules, ...)
├── pyproject.toml               the Python project and its dependencies
├── uv.lock                      the exact version of every dependency
├── src/pii_anonymizer/          our code as a Python package: the app, the pseudonymization engine and the pipeline
├── tests/                       the tests
├── notebooks/                   explorations
├── data/                        the data, versioned with DVC
├── results/                     evaluation results, one row per model, test set and machine
├── .github/workflows/ci.yml     lint and tests on every pull request
├── docs/
│   ├── architecture.md          the app, the backend and the MLOps pipeline
│   ├── ui.md                    the chat interface: the design chosen, what it shows, how it is checked
│   ├── smart-goals.md           our goals, thresholds and test sets
│   ├── datasets.md              the datasets we plan to use, with their licences
│   ├── test-set-decision.md     why we build our own test set T2, and its format
│   ├── benchmark-protocol.md    how we will measure model size and speed
│   ├── evaluation.md            the test set format, the metrics and the results files
│   ├── baselines.md             what off-the-shelf detectors reach on the T1 candidates
│   ├── teacher-search.md        teacher experiments, selection rules and archived results
│   ├── swiss-identifiers.md     the Swiss test set: valid fake AVS, IBAN and phone values
│   ├── development.md           how the code is organised, and why
│   └── project-management.md    how we plan and share the work
├── report/
│   ├── README.md                how to build the report
│   ├── main.typ                 the report, written in Typst
│   └── refs.bib                 the references of the report
└── slides/
    ├── README.md                how to run and export the slides
    ├── package.json             the Slidev tools that the slides need
    ├── seminar/slides.md        the seminar talk
    └── final/slides.md          the final talk
```

[Teacher search and result archive](docs/teacher-search.md)

## Set up the project and run the tests

You need [uv](https://docs.astral.sh/uv/getting-started/installation/). It installs Python 3.13 and every dependency for you. From the repository root:

```sh
uv sync                  # creates .venv with the right Python and dependencies
uv run pytest            # runs the tests
uv run ruff check        # checks the code style
```

DVC comes with `uv sync`. To get the data, log in once per machine with the group's dedicated Google account (`gcloud auth application-default login`) and run `uv run dvc pull`. See [docs/development.md](docs/development.md) for the details, the project layout, the parameters and the daily commands.

## Run the local interface

The app is a chat with an LLM. Before a message leaves your laptop, it finds the personal data in it and in the attached files (regex rules and a local detection model) and replaces each value with a placeholder such as `<PERSON_1>`. The answer comes back with the placeholders, and the app puts your values back on the laptop.

`uv run python -m pii_anonymizer` starts it on `http://127.0.0.1:8501` and opens that page in your browser. Set `PII_APP_PORT` to use another port. The page has three columns:

- **Conversations** of this run of the app, and the card of the detection model: loading, ready, or what to do, with the install button in managed mode. The conversations live in the app's memory only and are gone when it stops.
- **The chat.** Write a message, attach PDF, TXT, DOCX or CSV files, or both. While it is sent, the values found turn red, flip into their placeholders, and flip back in the answer. Under each answer: copy, thumbs up, thumbs down. A thumbs down asks what went wrong (five reasons) and an optional comment, which is pseudonymized on the laptop before it is saved. Each choice goes to `feedback.jsonl` in the current folder with the model version and the times, never with the prompt or the answer.
- **Masking and Pilot.** The values of the last message by type, whether a rule or the model found them, and the button **Text sent to the LLM**, which shows the exact text that left. Under it: the model version, the masking time of each message with the session median and p95, the values per type, the CPU and memory of the app, and the LLM round trip. These numbers stay in memory and hold no prompt content.

A follow-up message sends the earlier messages of the conversation along, as the LLM needs them: the text of each earlier message as it was masked, and the LLM's earlier answers as it wrote them, with any new value in them masked on the laptop. The oldest messages are left out first when the whole would pass 14,000 characters.

The app is for one person on their own laptop. It listens on `127.0.0.1` only, refuses requests sent under another host name, and its page carries a token made at each start that every request must send back, so another website open in the same browser cannot use it. Another account on the same laptop could open the page, so use it on a laptop that only you use. The page, its fonts and its scripts are part of the repository: nothing is loaded from elsewhere, and only the pseudonymized text leaves the laptop.

### Install an approved model

Ask the backend operator for the service URL and access token for your channel. Set `PII_BACKEND_URL` and `PII_BACKEND_TOKEN` to those values, set `PII_MODEL_CHANNEL=release`, and start `uv run python -m pii_anonymizer`. For the rehearsal, set `PII_MODEL_CHANNEL=demo` and use the demo service URL and token. The laptop uses the backend token and needs no Google account.

Click **Install latest approved detection model** on the model card at the bottom left. The app shows the active version in the Pilot header; click it to see each installation under **Installed models**. Use **Install any available model update** to update it. If an update fails, you can keep using the previous version.

| App setting | Purpose |
| --- | --- |
| `PII_MODEL_CHANNEL` | `release` for the student or `demo` for the rehearsal teacher. Leave unset to use a manually configured folder. |
| `PII_MODEL_STORE` | Directory for the app-managed models and install history. Defaults to `~/.pii-anonymizer/models`. |
| `PII_BACKEND_URL` | HTTPS URL for a hosted backend in the chosen channel. The local default is `http://127.0.0.1:8000`. |
| `PII_BACKEND_TOKEN` | Access token provided by the backend operator. |
| `PII_MODEL_DIR` | Folder for a manually configured model when `PII_MODEL_CHANNEL` is unset. |

See [model delivery](docs/model-registry.md#delivery) for the version checks and the history format.

### Use a local model and backend

For local development, use the published GLiNER2-PII model (1.2 GB) or one of our checkpoints with its `labels.json`. Leave `PII_MODEL_CHANNEL` unset and set `PII_MODEL_DIR` to its folder. Inference runs offline.

The backend needs [Ollama](https://ollama.com) with the model `qwen3:4b` to answer. Ollama must run with a context of 16384 tokens: set `OLLAMA_CONTEXT_LENGTH=16384` in the environment of the Ollama server, then restart it. Without it, Ollama cuts long content from the backend without any error. The app only sends pseudonymized content to our backend (FastAPI), which returns the response. Both read the same shared token from `PII_BACKEND_TOKEN`; choose any long random string. From the repository root, in two terminals:

```sh
# first time only
uv run hf download fastino/gliner2-privacy-filter-PII-multi --revision 1cb4166094dc58fa8d836429f060d6c95f62b495 --include "*.json" --include "*.safetensors" --local-dir models/gliner2-pii
ollama pull qwen3:4b

export PII_BACKEND_TOKEN=change-me            # PowerShell: $env:PII_BACKEND_TOKEN = "change-me"
export PII_MODEL_DIR=models/gliner2-pii       # PowerShell: $env:PII_MODEL_DIR = "models/gliner2-pii"
uv run python -m pii_anonymizer.backend       # terminal 1: the backend on http://127.0.0.1:8000
uv run python -m pii_anonymizer               # terminal 2: opens the interface in your browser
```

The model loads when the app starts, which takes about 20 seconds, and longer the very first time. You can write meanwhile; **Send** waits for the model.

The app finds the backend at `PII_BACKEND_URL` (default `http://127.0.0.1:8000`). The backend refuses every request without the token, and it never logs a prompt or a response.

The same backend also runs on Cloud Run. To use it instead of the local one, skip terminal 1 and set `PII_BACKEND_URL` and `PII_BACKEND_TOKEN` as described in [docs/gcp-setup.md](docs/gcp-setup.md#use-it-from-the-app). It cannot reach your local Ollama, so it answers through the free tier of the Gemini API instead. Only pseudonymized content goes there.

To send errors and times to Sentry, set `SENTRY_DSN` before you start the app or the backend. Sentry never receives a prompt, a file text, a response or a mapping value. See [docs/architecture.md](docs/architecture.md#monitoring), which also explains the alert.

To send errors and times to Sentry, set `SENTRY_DSN` before you start the app or the backend. Sentry never receives a prompt, a file text, a response or a mapping value. See [docs/architecture.md](docs/architecture.md#monitoring), which also explains the alert.

The app sends nothing when the local model fails, or when a file cannot be read or holds no text. It tells the user instead.

By default the backend asks `qwen3:4b` through the local Ollama, so nothing leaves your machine, and the response keeps its placeholders.

`uv run python scripts/check_ui.py check` checks the page in a real browser, with a fake model and a fake backend. It needs Chrome and the [agent-browser](https://agent-browser.dev) command, which are not project dependencies.

### Use a hosted LLM

The backend talks to any endpoint of the OpenAI-compatible Chat Completions API. Three variables in the backend's environment choose it, and the code does not change:

| Variable | Default | Gemini (the cloud backend) | Example for OpenAI | Example for Claude |
|---|---|---|---|---|
| `LLM_BASE_URL` | `http://127.0.0.1:11434/v1` (local Ollama) | `https://generativelanguage.googleapis.com/v1beta/openai` | `https://api.openai.com/v1` | `https://api.anthropic.com/v1/` |
| `LLM_MODEL` | `qwen3:4b` | `gemini-3.5-flash-lite` | the chosen model | the chosen model |
| `LLM_API_KEY` | empty, Ollama needs none | a key from AI Studio | the API key | the API key |

The key stays on the backend side: it is never in the app, and it is sent only when it is set. A hosted model costs money for each request, so set a spending limit with the provider. Gemini's free tier costs nothing but limits the requests per minute and per day: see [docs/gcp-setup.md](docs/gcp-setup.md#the-llm-gemini-35-flash-lite). The backend still refuses content longer than 14,000 characters, the limit measured for the local model.

## Build the report

You need [Typst](https://typst.app). From the repository root:

```sh
typst compile report/main.typ
```

This writes `report/main.pdf`.

## Run the slides

You need [Node.js](https://nodejs.org). The slides use [Slidev](https://sli.dev).

```sh
cd slides
npm install            # first time only
npm run dev:seminar    # opens the seminar talk in your browser
```

Use `npm run dev:final` for the final talk.

## Deliverables

| What | When |
|---|---|
| Seminar talk (8 min + 3 min questions) | 2026-11-16 |
| Final talk (8 min + 3 min questions) | About mid-December 2026, date to confirm |
| Report (8 pages at most) | About mid-December 2026, date to confirm |
