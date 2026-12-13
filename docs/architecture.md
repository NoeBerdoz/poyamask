# Architecture

This page describes the two parts of the project: the application that pseudonymizes data on the user's device, and the MLOps pipeline that trains, delivers and monitors its model. Many details are still open. This page gives the structure, not the final choices.

The diagrams are in `docs/diagrams/`. The editable version is in Figma: [Schémas – anonymiseur PII](https://www.figma.com/design/EZFkhnWaznd3MO2BQZWDYB).

## Why our own interface and backend

We first planned to plug the pseudonymizer into Claude Code with hooks. We now build our own application instead: the user writes the prompt in our interface, we detect the personal data, we replace it, and we send the pseudonymized text to an LLM through our backend.
- **Advantage:** we control the whole path, from the prompt to the response. This is much simpler than working around the limits of the hooks of an existing agent.
- **Drawback:** it only protects requests made through our interface. We assume that users send their LLM requests only through our application.

## 1. Main application architecture

![Main application architecture](diagrams/architecture.png)

The idea is simple: the personal data that the engine detects never leaves the user's device. Only pseudonymized content goes to the cloud.

### On the user's device (private zone)

1. **User interface.** A chat in the browser, served by the app itself on `127.0.0.1` ([ui.md](ui.md)). The user writes a message and can attach files (PDF, TXT, DOCX, CSV). While the message is sent, the page shows what was found, what replaces it, and the exact text that leaves the device; the answer comes back with the user's values. The user can give each answer a thumbs up or down; a thumbs down can add one of five reasons and a comment, which the engine pseudonymizes before it is saved. Each record keeps the model version, the masking time and the response time, never the prompt or the answer. It goes to a local file for now.
2. **Local pseudonymization engine.** The engine finds personal data in the prompt and in the files. It has two parts that work together:
   - **Regex rules** for structured identifiers, which follow a fixed format.
   - **Our ML model** for contextual entities, such as names or addresses, which need context to be found. The pipeline in part 2 trains and quantizes the student.

   The engine masks identifiers and leaves health facts in clear text so the LLM can use them in its answer. A rare condition together with other clues such as a small village, a job or a date can still identify a person.

   The engine first finds the values (`detect()` in `engine.py`), then replaces them. The replacement (step 3) and the model can therefore change separately, and the evaluation script can measure `detect()` like any other detector.
3. **Replacement.** Each value that the engine finds is replaced by a placeholder, such as `<PERSON_1>` or `<IBAN_1>`. The same text of the same type always gets the same placeholder, even when its white space differs. We chose placeholders over fake values (a fake name such as `Jean Martin` in place of the real one) in issue #17, for three reasons:
   - They work the same way for every type. Fake values would need a generator for each type (names, AVS numbers, IBANs, phone numbers).
   - The restoration is exact. The LLM usually copies `<PERSON_1>` as it is, while it may shorten or change a fake name.
   - A miss stays visible. A placeholder left in an answer is obvious, while a fake name left in an answer looks real.

   The price is that LLMs tend to write better answers from realistic text, and a placeholder does not tell the LLM whether to write "he" or "she". Goal O2 measures this cost, because its 20 test prompts run with and without pseudonymization ([smart-goals.md](smart-goals.md)). Fake values remain a possible continuation of the project, and step 2 already keeps the replacement apart from detection.

   The engine records each pair in a **mapping table** (placeholder ↔ real value), which is kept on the device only. The key of a value is its type and its text with each run of white space (spaces, tabs, line breaks, non-breaking spaces) as one space, case included: `Marie Dupont` and a name that a PDF breaks over two lines get one placeholder, so the LLM sees one person, and the restoration writes back `Marie Dupont` on one line. `MARIE DUPONT` gets a placeholder of its own. Passwords and user names (`SECRET`, `USERNAME`) keep their exact text, because their spaces belong to the value. A spelling that a conversation already holds keeps its placeholder, and a new spelling of a value that has several (a mapping of an earlier version) gets the first one. A value found once is searched in the other texts and in the later messages, whole words only (issue #197): also in another Unicode form (`é` as one character or as `e` and a combining accent) and with a word broken by a hyphen at a line end or a soft hyphen, and these forms get the same placeholder. A combining mark after a letter goes on with its word, and so does a soft hyphen between two letters, so a known `Té` is never found at the end of `côté`, in any form, while a name right after an emoji (`❤️Émile`, whose variation selector is a mark) or before a soft hyphen and a full stop is still found. The text as it is written is searched too, so that no form found before is lost: NFC writes `I` and a combining dot as `İ`, which no longer matches a known `i` and combining dot, ignoring the case. A placeholder that the LLM damages, such as `<PERSON-1>` or `<PERSON 1>`, is not restored but shown as it is, with a warning.
4. **Privacy boundary.** Only the pseudonymized content goes past this point.

### In the cloud

5. **Backend API (FastAPI).** It receives the pseudonymized request and handles authentication and request control.
6. **The LLM.** By default the local Ollama, or a hosted model such as OpenAI or Claude when the backend is set to one (see the table below). It processes the pseudonymized prompt and sends back a response. The response contains the placeholders, not the real values that the engine detected.

### Back on the device

7. **Response restored locally.** The application reads the response, finds each placeholder in it, and looks it up in the mapping table. It then swaps it back to the real value, for example `<PERSON_1>` → `Marie Dupont`, and shows the restored response to the user.

The restoration happens on the device because the mapping table never leaves it. Neither the backend nor the LLM sees the real values that the engine detects.

## 2. Training and deployment pipeline (MLOps)

![Training and deployment pipeline](diagrams/mlops.png)

This pipeline produces the ML model used by the local pseudonymization engine. Training happens in the cloud. The model then runs on the user's device, and its use is monitored.

### Source and automation

1. **GitHub.** It holds the code, the configuration and the small DVC files that point to the data and the models.
2. **GitHub Actions.** It runs the automated tests on every pull request. The training run is expensive (distillation in particular uses a lot of GPU time and credits), so it does not run on every merge: it starts only by hand, or when the code, the data or the parameters of the pipeline change. DVC reruns only the stages whose inputs changed.

### Training on Google Cloud (Agent Platform)

The pipeline runs on Agent Platform, Google Cloud's platform for training and managing models (formerly Vertex AI). It has five steps:

1. **Data preparation.** Collect the training datasets, clean them and format them for training. The pipeline does not create the test sets: T1 and the split of T2 into T2-dev and T2-final are fixed in advance (see [smart-goals.md](smart-goals.md)) and versioned with DVC.
2. **Teacher fine-tuning.** Fine-tune a large PII detection model on our data. This large model is the "teacher".
3. **Distillation.** Train a smaller student on the gold labels and targets from teacher v2 run 2. [Distillation design](distillation.md)
4. **Quantization.** Store the student's numbers with fewer bits, so that it is smaller and can be faster on a laptop.
5. **Evaluation and quality gates.** Measure the student on T2-dev, then compare the results with thresholds fixed in advance. The metrics cover detection quality (how much personal data is found, and how much is masked by mistake) and performance (size and speed). The gates use T2-dev only: T2-final is kept for the final report.

Two tools support every step:

- **DVC** versions the data, the models and the pipeline stages. Its remote storage is a Cloud Storage bucket.
- **MLflow** tracks each run: parameters, metrics and artifacts, so that runs can be compared.

MLflow runs on a Debian VM in Iowa. It is an `e2-medium` (2 shared vCPUs, 4 GB of memory) with a 30 GB standard disk. It started as a free-tier `e2-micro` and was resized on 8 December 2026, because version searches took about 9 s while gate runs used it. Tracking and the model registry share a SQLite database on the retained disk. Authentication has its own SQLite database, and Caddy serves HTTPS.

Training jobs upload model files directly to a private Standard Cloud Storage bucket in `europe-west4`, where training runs. This keeps the roughly 1.2 GB teacher and 140 MB student transfers off the small Iowa VM. A run reserves `<run.artifact_uri>/models/<sha256>/model.tar.gz` for each model. The release step will record the Cloud Storage object generation and sign delivery after a PASS for the same hash. See [the MLflow setup](gcp-setup.md#mlflow-tracking-and-model-registry).

### Release

- **PASS.** If every threshold is met, the model is published to the MLflow model registry. Delivery requires a passing gate record for the same file hash.
- **FAIL.** If one threshold is not met, the model is rejected and is not delivered to users.

Only admin can create registered models. Before NoeBerdoz/poyamask#15 publishes, admin creates `pii-teacher` and `pii-student` and grants the publishing login access to both.

The [operator guide](model-registry.md) lists the manual publication command and the separate demo model names.

### Local application

The registry identifies the approved model. The local application downloads the approved file from Cloud Storage through a signed URL and runs it on the device.

### Monitoring

Once the model runs in the application, we monitor how it behaves in real use with Sentry:

- **Response times**, to check that pseudonymization stays fast enough.
- **Errors**, in the application and in the backend.
- **User feedback**, from the thumbs, the reasons and the comments in the interface, stored in Cloud Storage (below).

What is in place (issue #65). The app and the backend start the Sentry SDK when `SENTRY_DSN` is set, from `src/pii_pseudonymizer/monitoring.py`. Without it, nothing is sent. For each request, the app records two metrics in milliseconds: `pseudonymization_time`, the on-device detection and replacement, and `full_response_time`, from the start of detection to the restored response. Both carry the attribute `channel=desktop`. Errors reach Sentry: unreadable files, engine and backend failures in the app, and LLM failures in the backend.

**The web version.** The [browser version](browser-detection.md#the-live-demonstration) has no Sentry SDK in the page, and its content security policy still allows requests to its own origin only. After each message, the page sends the same two times to the public backend on the same origin, `POST /api/timings`, with the first 12 characters of the approved archive's SHA-256. The body is a JSON object of at most 1 KB with exactly these fields: `pseudonymization_time_ms` (required), `full_response_time_ms` (only when the answer was restored, and `null` means the same as leaving it out) and `model` (12 lowercase hexadecimal characters). Each time is a finite number from 0 to 600,000, and the full time cannot be shorter than the masking time. The backend refuses anything else, an unknown field included, and then records `pseudonymization_time` and `full_response_time` with the attributes `channel=web` and `model`.

The `model` attribute is never copied from the request. The backend compares the prefix with its own list, `PII_WEB_MODEL_PREFIXES` (comma-separated prefixes). The default is `154bdcf565b7`, the archive that `web/browser/src/model.js` serves. A listed prefix becomes the attribute, and any other prefix is recorded as `model=unknown` with its times kept, so a page still cached from an older model keeps reporting. When the web version gets a new model, its prefix must be added to the variable on the public service.

The public backend starts Sentry like the other backends, with the same hooks, so its errors carry no request, no address and no message either. These times are reported by the visitors' browsers themselves: anyone can send made-up numbers. We accept that for a public demonstration. Each request is checked on its own, and there is no state per visitor. A body is refused before parsing once it is over 1 KB, and the whole read must finish within 5 seconds (408 otherwise). A visitor who leaves during the read ends the request without a metric or an error.

Trace headers (`sentry-trace`, `baggage`, `traceparent` and `tracestate`) are chosen by whoever sends the request. The desktop app and both backends are served without them (`monitoring.without_trace_headers`), so Sentry's instrumentation never continues a trace from them. As a second layer, the hooks remove the trace context of every error and the trace and span IDs of every metric, so nothing of a continued trace leaves in an envelope.

To compare the two versions, group or filter a metric by `channel` in Sentry, for example `channel:web` or `channel:desktop`. The O5 alert rule is unchanged. Its evidence ([results/o5](../results/o5/README.md)) was measured on the desktop app, before the attribute existed. The public backend can report to another Sentry project than the app's, through its own `SENTRY_DSN`. If it reports to the app's project, the rule also counts the web times unless it is filtered on `channel:desktop`.

No prompt, file text, response or mapping value goes to Sentry. The SDK sends no request body, no user details, and of each stack frame only its file, line and function. A hook removes the message of every exception and log entry and every breadcrumb before an event leaves, because a message can quote content. Neither the host name of the laptop, the absolute paths of the code, nor the request (its address and headers, with the page's token) is sent: the app gives Sentry a fixed server name and the hook removes the rest. `tests/test_app.py` and `tests/test_backend.py` check it on what would be sent, and the O4 run with `--monitoring` scans the real envelopes for the planted values.

**User feedback.** The thumbs, their reasons and the comments reach the team as files in the Cloud Storage bucket `tsmmachledata-projet-feedback`, one JSON file per thumb (issue #222). The laptop app still writes each thumb to `feedback.jsonl` in the folder where it runs, and it also sends the same record to its backend with the backend token (`POST /feedback`). The web version sends its thumbs to the public backend on the same origin (`POST /api/feedback`). The backend names each file after the channel, the UTC date and time and a random part, for example `web/2026-12-14/142530.123Z-<32 hex>.json`, and it never overwrites a file.

A file holds the time, the channel (`web` or `desktop`), the response ID, the rating, the reasons and the comment, the model and the two times of the answer. The rating is `up`, `down`, or `null` when the user takes the thumb back. When the user changes a thumb, a new file is written, and the last file of a response ID counts, as in `feedback.jsonl`. Reasons and a comment are kept with a thumbs down only. The web version gives the model as the archive's SHA-256 prefix, checked against `PII_WEB_MODEL_PREFIXES` as for the timings, and the times in milliseconds (`pseudonymization_time_ms`, `full_response_time_ms`). The laptop app gives its model label, the SHA-256 and gate run ID of the installed model when there is one, and the times in seconds (`masking_seconds`, `response_seconds`). No file holds the message, the answer, the placeholder mapping, the IP address or any header of the request.

The comment is pseudonymized on the device before it is sent. In the browser, the page masks it with the placeholders of the conversation, as the preview shows it, and only the masked text leaves the page (`web/live/feedback.js`). If the comment cannot be masked, the thumb is sent without it and the page says so, as the laptop app does. If the laptop app cannot reach its backend, the thumb stays in `feedback.jsonl` and the app says that it is saved on this laptop only. If the laptop's masked comment is longer than 2,000 characters, the team gets the thumb and the reasons without it, the whole comment stays in `feedback.jsonl`, and the app says so.

Like the timings, the public route accepts feedback from any visitor, so made-up feedback is possible. Each request is checked on its own: the body must arrive within 5 seconds and is refused before parsing once it is over about 26 KB, enough for a comment of 2,000 characters in any JSON escape. An unknown field, rating or reason, a response ID that is not a UUID or a longer comment is refused with 422. If Cloud Storage refuses the file, the backend answers 503 with a fixed message, and Sentry gets the error without its message. How to read the files is in [gcp-setup.md](gcp-setup.md#user-feedback-bucket).

**The alert.** Its window and threshold are in the `monitoring` section of `params.yaml`. In Sentry, create one alert on the metric `pseudonymization_time` of the app's project: the aggregate is p95, the time window is `alert_window_minutes`, and the critical threshold is above `alert_p95_threshold_ms`. When these values change, change the rule too. To fire it in a test run, start the app with `PII_TEST_SLOWDOWN_SECONDS` set to more than the threshold, for example 15. The app then waits that long before detection. The variable is unset by default, so the slowdown is off.


## Tools per block

| Block | Tool | Status |
|---|---|---|
| User interface | FastAPI and uvicorn on `127.0.0.1`, with one page in plain HTML, CSS and JavaScript (`src/pii_pseudonymizer/web/`). The page shows each stage of a message as the server streams it, which Streamlit's rerun of the whole page could not do. No build step, and the fonts are in the repository, so nothing is loaded from another site. The server checks the `Host` header and a token made at each start, so only its own page can call it. | chosen |
| Regex rules | Python `re` | planned |
| ML model on the device | PyTorch CPU with eager int8. The folder reloads offline and stores the linear weights and word embeddings in 8 bits. The loader uses QNNPACK on ARM and prefers oneDNN on x86. The encoder's feed-forward output projections use float activations. The other linears use the activation range validated on that CPU. PyTorch has deprecated `torch.ao.quantization`. The app uses `qwen3:4b` with Ollama until the student is ready. | chosen |
| Backend API | FastAPI | chosen |
| Backend hosting | Cloud Run in europe-west4, the region of our training jobs. It builds the `Dockerfile` itself, scales to zero when nobody uses it and keeps one fixed HTTPS URL, so it costs almost nothing and needs no server to maintain. Deploy steps in [gcp-setup.md](gcp-setup.md#backend-on-cloud-run) | chosen |
| LLM | Any endpoint of the OpenAI-compatible Chat Completions API, chosen with `LLM_BASE_URL`, `LLM_MODEL` and `LLM_API_KEY` on the backend. By default the local Ollama with `qwen3:4b`, so daily use costs nothing and nothing leaves the machine. A hosted model such as OpenAI or Claude only needs other values, for example for a demonstration. | chosen |
| Code and CI | GitHub, GitHub Actions | in place |
| Data and model versioning | DVC, remote on Cloud Storage | in progress (#8) |
| Training | Agent Platform (custom training jobs) | chosen |
| Experiment tracking | MLflow on Compute Engine, SQLite for runs, Cloud Storage for files | setup ready for cloud proof |
| Model registry | MLflow on the same VM and SQLite store | setup ready for cloud proof |
| Monitoring | Sentry | in place, alert rule set by hand |

The x86 timing in NoeBerdoz/poyamask#73 can reopen the runtime choice.

## Still to decide

Since 2026-11-02, we decided the datasets and T1 ([test-set-decision.md](test-set-decision.md)), the teacher GLiNER2-PII and the goals ([smart-goals.md](smart-goals.md)), the metrics ([evaluation.md](evaluation.md)) and the model registry, MLflow ([smart-goals.md](smart-goals.md), O5). The student has 6 layers, and its candidate starting weights, vocabularies and loss weights are in [distillation.md](distillation.md). These points are still open:

- The values of the thresholds that depend on T2-dev.
- The tools marked "to decide" in the table above.
- How and when the local application checks for a new model.
- What monitoring measures beyond the pseudonymization time of O5.
