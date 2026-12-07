# Evaluation

How we measure every model, from the first baseline to the quantized student, so that all our numbers can be compared. The code is in `src/pii_anonymizer/`: `spans.py` (the format and the interface), `metrics.py`, `benchmark.py` (size and latency), `results.py` and `evaluate.py`. Size and latency follow [benchmark-protocol.md](benchmark-protocol.md).

## Test set format

A test set is a JSONL file: one JSON record per line.

```json
{"id": "t2-0001", "text": "Pay to CH93 0076 2011 6238 5295 7 today.", "entities": [{"start": 7, "end": 33, "label": "IBAN"}]}
```

- `id` is unique in the file.
- `start` and `end` are Python string indices, so they count code points, not bytes. `end` is exclusive: `text[start:end]` is the entity.
- `label` is the type as the dataset writes it. The evaluation script does not map labels between datasets and detectors. The converters of each dataset do that.
- `lang` is optional: the language code of the text (`fr`, `de`, `it`, `en`). The evaluation script passes it to the detector.
- Other keys, such as `source` or `group`, are allowed. The evaluation script ignores them.

The loader refuses a file with a duplicate `id` or an entity that does not fit inside its text, and it gives the line number.

## Scripted O4 requests

The O4 fixtures live in `data/test/o4_requests/`, versioned together in DVC. Its UTF-8 manifest, `requests.jsonl`, has one line per request. This example uses a shortened prompt and a single attachment.

```json
{"id":"o4-fr","lang":"fr","prompt":"Vérifie Élise Burnier.","files":["suivi.txt"],"values":[{"id":"o4-fr-001","label":"PERSON","value":"Élise Burnier","occurrences":[{"source":"prompt","start":8,"end":21},{"source":"suivi.txt","start":23,"end":36}]}]}
```

- `files` lists the attachments in upload order, as paths relative to the manifest. The app uses their filenames.
- `values` holds 100 distinct planted values across the manifest. Each has a globally unique `id`, an entity type (`label`), and the exact `value`. All repetitions of that value in the request share its ID.
- Each occurrence identifies its source as `prompt` or the attachment's filename. Offsets are zero-based Python string indices with an exclusive `end`. Use the manifest prompt verbatim and extract each attachment with `pii_anonymizer.files.read_text(filename, bytes)`. Every `text[start:end]` slice must equal `value`.
- The French request repeats a name and IBAN across the prompt and two files. Its notes contain the literal `<PERSON_1>` as fixture text outside the planted values.

Generate the files locally with `uv run python scripts/generate_o4_requests.py`. The test in `tests/test_o4_requests.py` generates its own copy in a temporary directory, so it runs without a DVC download.

### Leak and restoration checks

With the `gliner2-tests` dependencies and the published GLiNER2-PII checkpoint already available locally, run:

```sh
uv run --no-sync python scripts/generate_o4_requests.py
HF_HUB_OFFLINE=1 uv run --no-sync python -m pii_anonymizer.o4 gliner2 data/test/o4_requests/requests.jsonl
```

For the delivered student, materialize `models/student/student-distilled-int8.dvc` and run:

```sh
HF_HUB_OFFLINE=1 uv run --no-sync python -m pii_anonymizer.o4 delivered-student data/test/o4_requests/requests.jsonl
```

This command verifies the export and selection report in `params.yaml` and uses ordered `POLICY31` at 0.40. Set `PII_MODEL_DIR` if the export has been relocated.

The harness posts each request to the app's own route (`POST /api/messages`, with FastAPI's `TestClient`), the prompt and the fixture files as a multipart upload, as the page does. It reads the masked texts and the displayed answer from the events that the page receives, and checks that the values the page highlights are the values that were masked. It runs the real upload parsing, file extraction, regex rules, masking and restoration. It supplies the selected model's spans in place of the app's own model. The harness maps model labels to placeholder types with the app's table (`engine.PLACEHOLDER_TYPES`), using `PERSON` as a fallback for a label the table does not have. The adapter keeps every span's original offsets. The harness captures the client request, forwards it through the backend route in process, and captures the backend's payload to the LLM. A fake reply echoes every placeholder occurrence, including literal placeholder text, so the harness can compare each displayed value with the local mapping after normalizing whitespace. The Sentry capture is filled with `--monitoring` (below).

The JSON report traces occurrences and mask spans by source and offset. A planted ID is detected when all its occurrences meet the coverage rule below. The harness checks every planted ID against the captures from the entire run and compares IBANs without whitespace within each decoded field. Each detected ID whose full value appears in any capture counts once as an app leak. The overall leak count includes all detector misses, including partial matches. `restored` and `intact` give the restoration counts for generated placeholders. Changed literal tokens appear in the per-request restoration failures.

Add `--monitoring` to run the app with Sentry as with `SENTRY_DSN` set: a test transport keeps every envelope, and the harness decodes them into the `sentry` capture before it scans the captures. Without the flag, the `sentry` capture stays empty.

With `--monitoring`, published GLiNER2-PII and the delivered student, each with the app rules, detected 100 of 100 planted IDs, with zero app leaks and detector misses in the backend, LLM and Sentry captures (6 decoded Sentry envelope lines per request on the Windows run, headers included). They restored all 112 and all 111 intact placeholders. See the [O4 results](../results/o4.md).

## O2 test prompts

The prompts of O2 ([smart-goals.md](smart-goals.md#o2-utility)) live in `data/test/o2_prompts/`, versioned together in DVC and never used for training. Its UTF-8 manifest, `prompts.jsonl`, has one line per prompt: 20 test prompts, 5 in each of French, German, Italian and English, and 5 stress prompts. Every value in them is synthetic.

```json
{"id":"o2-fr-01","lang":"fr","stress":false,"task":"extraction","prompt":"Voici la facture du garage pour Chloé Vuilleumier. Sur quel IBAN dois-je payer ? Réponds uniquement avec l'IBAN.","files":["facture_garage.pdf"],"check":{"type":"exact","value":"CH10 2117 2745 4686 1187 8"},"repeated":["Chloé Vuilleumier"]}
```

- `id` is unique. `lang` is `fr`, `de`, `it` or `en`.
- `stress` is `true` for the 5 prompts that need to link two forms of one person, such as `Marie Dupont` in the prompt and `Marie` and `Dupont` in two cells. The app does not link them, so they are counted apart, outside the 90 %.
- `task` is `summary`, `extraction` or `table`.
- `prompt` is sent as the user typed it. `files` lists the attachments in upload order, as paths relative to the manifest. The runner reads each one with `pii_anonymizer.files.read_text(filename, bytes)`, as the app does. Ten or more test prompts have at least one file.
- `repeated` lists values that appear verbatim in two or more sources of the prompt (the prompt text or a file), so the app gives them one placeholder. It is documentation for the reader; the runner ignores it.
- `check` is the answer check, fixed in advance. It is applied to the answer the user sees, so after `restore()`.

Before any comparison, the answer and the expected values are normalized: Unicode NFC, `casefold()`, runs of whitespace collapsed to one space, and a space, `'` or `’` between two digits removed. So `CH10 2117 …`, `ch102117…`, `1'930` and `1930` compare equal. Dots and dashes stay, so a date or an AVS number must keep its separators.

| `type` | Keys | Passes when |
|---|---|---|
| `exact` | `value`: a string or a list of strings | every value matches in the normalized answer. Quantities must match a complete signed number, email addresses must match a complete address, and other values must match a whole token |
| `json` | `fields`: an object of key to string | the first JSON object in the answer, optionally in a code fence, contains every expected key. Quantities compare numerically. Other fields must be strings and follow the same text matching rules as `exact` |
| `label` | `options`, `expected` | the entire normalized answer equals the expected option, with an optional final period |

An expected value is a quantity when its whole string follows JSON number syntax before grouping separators are removed, so dates, formatted phone numbers, IBANs and dotted AVS numbers keep their text formats. The runner compares quantities as decimals. For `exact`, `210.60` and `210,60` match `210.6`. The whole number includes its sign even when separated by whitespace, so `230`, `23.5`, `-23` and `− 23` fail for `23`. In JSON a quantity can be a JSON number or a string containing only a number after normalization. So `342.60` matches `342.6` and `1342.60` fails. An email address can be wrapped in single quotes, Markdown emphasis or inline code and can be followed by sentence punctuation. Its complete local part and domain must match. For other text, a whole token has no letter or digit immediately before or after it. In a text field, `Petra Huber, Verwaltung Huber AG` matches `Petra Huber`. The label prompts ask for the option alone, so `REFUSÉE` passes for `refusée` and `pas refusée` fails.

Generate the files locally with `uv run python scripts/generate_o2_prompts.py`. The test in `tests/test_o2_prompts.py` generates its own copy in a temporary directory and checks the mix of languages, tasks and files, the checks, the file extraction and the repeated values, so it runs without a DVC download.

### Run O2

Start Ollama with the settings in [O2 Utility](smart-goals.md#o2-utility), then run the baseline from the repository root.

```sh
uv run python -m pii_anonymizer.utility data/test/o2_prompts/prompts.jsonl results/o2/ --baseline
```

The runner calls the app's backend LLM code in the same process. Each run saves a new JSON report with the prompt file SHA-256, the LLM configuration, and the answer and check result for each of the three attempts per prompt. It saves the report after each attempt. A request failure is recorded and makes the run unscored. After each Ollama request, the runner reads the loaded model's context length from `/api/ps` and records it with that attempt. The LLM metadata contains the latest observed context. If the context differs from the pinned value, or if it cannot be verified for a response, the runner preserves the attempts so far and stops with an unscored report. Test and stress counts are reported separately.

For NoeBerdoz/tsm-machledata-anonymizer#61, review the full baseline candidate and, once approved, save it as `results/o2/baseline-<prompts-sha256>.json` and commit it with the manifest hash. Subsequent detector runs require that frozen file and check that its prompt hash, extracted input texts and LLM settings match.

The frozen `prompts.jsonl` has SHA-256 `5725dc50928a833f160626463c6b5725aecd3576784212944770ec7037bc93a2`. Its baseline, [`results/o2/baseline-5725dc50….json`](../results/o2/baseline-5725dc50928a833f160626463c6b5725aecd3576784212944770ec7037bc93a2.json), solves 20 of the 20 test prompts and 5 of the 5 stress prompts with `qwen3:4b` and the settings in `params.yaml`. A first run with a maximum of 4,096 generated tokens solved 17 of 20: on 8 of its 60 answers the model returned an empty answer, most likely because its reasoning used up the limit, and `o2-it-03` returned the budget with its currency. So we raised the limit to 8,192 tokens and asked for the budget as a number only.

```sh
uv run python -m pii_anonymizer.utility data/test/o2_prompts/prompts.jsonl results/o2/
```

The paired run verifies the delivered student before contacting Ollama. Supply a model directory to use a relocated copy of the same export. For a comparison with a different checkpoint, supply its model directory and `--checkpoint`. Reports record the model mode.

Utility uses the intersection of prompts solved in the two conditions divided by those solved in the baseline. A group with zero solved baseline prompts has undefined utility.

## Detector interface

A detector takes one text and returns the character spans to mask, each with a type (`Span(start, end, label)`). It also gives its runtime and version (`runtime`, for example `"torch 2.9.1"`) and the files it needs to run (`files`, used for the size). The `Detector` protocol in `spans.py` has the exact signature:

```python
class Detector(Protocol):
    runtime: str
    files: Sequence[Path]

    def detect(self, text: str, lang: str | None = None) -> list[Span]: ...
```

`lang` is the `lang` of the record. When a record has no `lang`, the script calls `detect(text)` and the detector gets `None`. The regex and GLiNER2 ignore the language. Presidio needs it, because it runs one spaCy model per language. So Presidio receives the true language of each text, which our app will not always know. This slightly favours Presidio in the comparison.

To make a detector available to the command line, add a function that loads it to the `DETECTORS` dict in `evaluate.py`. The script loads it once, before any timing. The function imports the detector's heavy libraries itself, so that the script can set the thread variables first. The baselines are in `baselines.py` and `rules.py`. See [baselines.md](baselines.md) for the detectors and how to run them.

## Metrics

**Protected entity.** A gold entity is protected if every one of its characters is masked by a predicted span. The type of the predicted span does not matter: any mask protects. The predicted spans are merged first, so a gold entity covered by two overlapping or adjacent spans is protected. Whitespace inside a gold entity does not need to be masked. An IBAN masked group by group, with its spaces visible, is protected. An IBAN with its last digits visible is a leak.

**Strict recall** is the number of protected gold entities divided by the number of gold entities, over the whole test set (micro-average). One minus strict recall is the leak rate.

**Recall per type** is the same rule, grouped by the gold label.

**Character precision** is the share of masked characters that belong to a gold entity. We count only non-whitespace characters, and a character masked by two spans counts once. Over the whole test set, it is the number of masked characters inside a gold entity divided by the number of masked characters. A model that masks everything gets a low precision. When a detector masks nothing on the whole test set, precision is undefined, and its cell stays empty (never 0 or 1).

## Run it

```sh
uv run python -m pii_anonymizer.evaluate <detector> <test-set.jsonl> results/
```

The same command works on Linux, macOS and Windows, in bash, zsh, fish or PowerShell. The dataset name in the results is the file name without `.jsonl`, for example `t2-dev`. `--latency-ids` gives another list of snippet IDs for the latency sample. The default is `src/pii_anonymizer/latency_ids.txt`.

## Output files

The script writes three files into the output folder. A rerun replaces rows for the same detector, dataset and CPU. For `gliner2-int8`, the runtime record also has to match, so each checkpoint and activation policy keeps its own rows.

`results.csv` has one row per detector, dataset and CPU, with separate runtime records for `gliner2-int8`. Latency numbers only compare within one machine. The official numbers for the goals come from the reference laptop named in [benchmark-protocol.md](benchmark-protocol.md). The quality gate of the CI (NoeBerdoz/tsm-machledata-anonymizer#14) compares the student with the teacher in the same job. It checks the size (at least 8 times smaller, O3) and the latency ratio (student p95 at most two thirds of the teacher's, O3). So it needs no reference machine.

| Column | Meaning |
|---|---|
| `model`, `dataset` | the detector name and the test set name |
| `dataset_sha256` | the hash of the test set file, to check that two rows used the same data |
| `runtime` | the runtime and its version. For `gliner2-int8`, it includes the engine, activation range, number of float-activation linears, source model and one SHA-256 digest covering the weights, tokenizer and inference configs |
| `n_texts`, `n_entities`, `n_protected` | the counts behind the recall |
| `strict_recall`, `char_precision` | the metrics above, between 0 and 1 |
| `correct_chars`, `predicted_chars` | the counts behind character precision |
| `size_bytes`, `size_mb` | the size on disk. For converted GLiNER2 checkpoints, the manifest lists the files counted |
| `threads` | the thread count of the protocol |
| `latency_inputs`, `latency_calls` | the texts timed and the calls recorded |
| `latency_p50_ms`, `latency_p95_ms` | latency per call |
| `latency_p95_ms_raw`, `latency_ids_sha256` | p95 before rounding for display and the hash of the latency sample ID file |
| `latency_p50_ms_per_100_words`, `latency_p95_ms_per_100_words` | latency per 100 words |
| `cpu` | the CPU model name, read from the operating system |
| `os`, `python`, `date` | the OS, the Python version and the day of the measurement |
| `benchmark_job`, `model_sha256` | evaluation job ID and SHA-256 of the supplied model archive or locked student export |

An empty cell means "not measured" or "undefined", never zero.

`recall_per_type.csv` uses the same keys as `results.csv` and adds the gold label. Quantized engines can change recall, so each CPU keeps its own counts. Older rows may have empty CPU and runtime fields. Each row has the number of gold entities of that label, the number protected, and the recall. The dataset hash, job ID and model archive hash tie the per-type counts to the gate evaluation.

`summary.md` is made from `results.csv`. It has one small Markdown table per CPU, with recall, precision, size and p95 latency for every row. Local int8 rows show a short artifact digest beside the detector name. The reference laptop's table comes first.

## Quality gate

Use a fresh results directory for each evaluation job. Evaluate the candidate and fine-tuned teacher without regex and the candidate with regex under the name `regex+<candidate>`. Pass the same unique `--benchmark-job` to all evaluations and the same `--model-file` to both candidate evaluations.

Load the candidate from the packaged checkpoint and keep its files and archive unchanged throughout the job. The supplied `.tar.gz` must contain exactly the regular files listed by the detector, with matching paths relative to their common model root and matching bytes. Package the contents of that root, for example `tar -czf model.tar.gz -C checkpoint .`. The evaluator verifies these files before recording the archive SHA-256. Size is measured over the detector's runtime files.

```sh
uv run python -m pii_anonymizer.gate student --model-file model.tar.gz \
  --thresholds release --benchmark-job "$BENCHMARK_JOB" --git-sha "$(git rev-parse HEAD)" \
  --results-dir "$RESULTS_DIR"
```

The gate matches evaluation rows to the frozen T2-dev SHA-256 from `params.yaml` and records the T2-dev DVC pointer in MLflow. Release checks use exact counts and compare p95 latencies from the same job and sample, with 30 inputs and 300 timed calls per detector. The `demonstration` profile uses its own model-only recall floor. Missing evidence or an unset threshold fails the gate. The command exits with 0 after recording PASS and 1 for a failed gate or tracking error.

Every release candidate must match or exceed the champion's model-only recall
and character precision on frozen T2-dev, both measured in the same release
job (paired scoring, 6 December 2026). The gate needs exactly one champion
row from that job that matches the champion lock in `quality_gate.release`.
Both rows need the same gold entity count. The report shows both sets of
counts and identifies the champion by its artifact SHA-256. Teacher retention,
pooled Swiss recall, model size and paired p95 are required for release.

For publishing, look up a finished run in the gate experiment by the immutable parameters `model_sha256` (the SHA-256 of the exact archive bytes), `gate_profile` (`release` or `demonstration`) and `gate_status = 'PASS'`. The Git SHA, DVC hash and parameter file SHA-256 are recorded by the tracked run.

### Delivered student CI

The [manual CPU dispatch](cloud-training.md#run-the-delivered-student-gate)
uses the same scorer and release gate. It verifies the export against the
delivery lock and selection report, checks ordered `POLICY31` and the 0.40
cutoff, then runs the int8 model alone and with the Swiss regex rules on
frozen T2-dev. The same benchmark job verifies the teacher v1 archive and
scores it with ordered `TARGETS` at its recorded 0.50 cutoff. Both models
use the [CI latency protocol](benchmark-protocol.md) with the frozen
30-snippet sample and 300 timed calls per model. The evaluation run in
`tsm-gates` records the Git SHA, T2-dev SHA-256, `params.yaml` SHA-256, the
export's `artifact_sha256` and the teacher's `teacher_archive_sha256`.
The MLflow evaluation run ID is the benchmark job ID used by the release gate.
Archive publication requires gate evidence keyed to the SHA-256 of the
archive bytes.

While the delivered student is the champion, it ties itself and the
champion checks pass. The job verifies the champion archive through its own
DVC pointer and scores it as a separate model-only row. The founding static
floors came from the CI release job (Actions run 47450043902),
which applied the old policy and failed it by eight entities. Its W5 recall
of 954/1,080 on T2-dev was five entities below the old published floor of
959/1,080. The W5 shortfall triggered QAT. Only a fresh passing gate under
the amended policy confirms release, with teacher recall and latency from the
same benchmark job. The evaluation run records the runner image,
architecture, PyTorch version and int8 engine selected by the loader. The Actions
summary and MLflow distinguish measured threshold misses from missing
evidence. Either outcome blocks release. The summary labels the timing ratio
**CI p95 (hosted runner)**.
Official O3 timing requires the reference laptop. See the
[distillation results](distillation.md#development-recall-and-precision) for the
development measurement of 954/1,080.

## Final evaluation

The single attempt ran on 7 December 2026 at commit `ebe1d47`. The attempt record's SHA-256 is `f8c9943c7168cb87a1ee581a4c0382a6d7a9f913880519f088bac241c7b46eb3`. [Aggregate evaluator report](../results/t2-final/final-evaluation.json) · [Final results](final-results.md#t2-final-7-december-2026)

The commands below record the procedure used from the final evaluation worktree after both independent reviewers said READY. The procedure uses the sibling W5 environment and inputs, the locked delivery worktree, and the cached published GLiNER2 snapshot.

```sh
set -eu
w5=../tsm-machledata-anonymizer-w5dev
delivery_tree=../tsm-machledata-anonymizer-lock
export UV_PROJECT_ENVIRONMENT="$PWD/$w5/.venv" PYTHONPATH=src HF_HUB_OFFLINE=1
t1="$w5/data/test/t1-openpii-1m.jsonl"
printf '%s  %s\n' 435e3d8321c53f8a5dc1c506eb9c096bfbd3227df3ff7a873f5012c4dbc6ffca "$t1" | shasum -a 256 -c -
student=models/student/student-distilled-int8
test -d "$student" || cp -R "$delivery_tree/$student" "$student"
test -z "$(git status --porcelain=v1 --untracked-files=all)"
uv run --no-sync --offline dvc pull data/test/t2-final.jsonl.dvc data/test/t2-final-holdout.json.dvc
uv run --no-sync --offline python -m pii_anonymizer.final_evaluation \
  --t1 "$t1" \
  --teacher-v1 "$w5/models/teacher-v1/model.tar.gz" \
  --full-selection "$w5/.pipeline/student-full.json" \
  --control-int8 "$w5/.pipeline/student-control-int8" \
  --control-int8-selection "$w5/.pipeline/student-control-int8.json"
```

The evaluator checks the clean Git commit, the paired release settings and T1, and verifies and loads every model before opening the final inputs. The `quality_gate.release` block in `params.yaml` must equal the paired release gate pinned in the evaluator, value for value, or the run stops before any final text is read. Once those inputs pass their hash checks, the evaluator saves a durable record in `.pipeline/final-evaluation.attempts/` before decoding the final rows. It checks the decoded IDs and text hashes against the manifest before inference. The evaluator writes `.pipeline/final-evaluation.json` with the exact counts and every O1 and O2 precision verdict, including failures. A started attempt blocks another run even if scoring or publication failed. An explicit `--allow-rerun` preserves and references earlier attempts and archives any existing report.

On Apple silicon, the final evaluator uses automatic int8 engine and activation range selection. The report records the CPU and architecture under `runtime`, and the PyTorch version and selected int8 engine and range in each int8 model's runtime string.

T2-final is judged on the frozen SMART rules only. The evaluator pins them as constants and never reads them from `quality_gate.release`:

| Rule | Floor on T2-final | Floor on T1 |
|---|---|---|
| O1 teacher v1 retention, model only | 95/100 of teacher v1's recall | 95/100 of teacher v1's recall |
| O1 published floor, model only | the published GLiNER2-PII recall measured in the same run | 5,867/7,275 |
| O1 Swiss recall, regex and model, pooled AVS, IBAN and phone | 99/100 | not measured |
| O2 character precision, model only | the published GLiNER2-PII character precision measured in the same run | not measured |

Every comparison uses exact counts, so equality passes and one count below fails. The report lists these rules under `smart_rules` next to the verdicts. It also stores the release block under `release_settings_provenance`, as provenance only. The release gate's same-job champion comparison applies to T2-dev.

## O4 response corruptions

Inject each example into a mocked backend response. The response on screen must keep the corrupt text as sent, and the app must show a warning identifying it. A warning counts as a flagged corruption only.

| Corruption | Example | Prior coverage |
|---|---|---|
| Unknown number | `<PERSON_3>` | Restoration and app |
| Missing angle brackets | `PERSON_1` | Restoration |
| Changed label case | `<person_1>` | Restoration |
| Missing closing bracket | `<PERSON_1` | Restoration |
| Square brackets | `[PERSON_2]` | Restoration |
| Hyphen separator | `<PERSON-1>` | Restoration |
| Space separator | `<PERSON 1>` | Restoration |
| Spaces inside brackets | `< PERSON_1 >` | Restoration |
| Changed case and separator on another label | `<email-1>` | Restoration |

The examples come from the restoration tests in NoeBerdoz/tsm-machledata-anonymizer#85 (`tests/test_engine.py`). The app test for the unknown number already used a mocked backend as of NoeBerdoz/tsm-machledata-anonymizer#84. The cases now run through the app in `tests/test_app.py`. For square brackets, the warning identifies the inner `PERSON_2` while the response keeps `[PERSON_2]`.

Swapping two valid placeholders from the same request is outside the guarantee. For example, the app has no way to tell that `<PERSON_2>` should have been `<PERSON_1>` when both were sent.
