# Detection in the browser (bonus)

Issue NoeBerdoz/tsm-machledata-anonymizer#148 asks for a web page that finds the personal data in the visitor's browser. The page downloads the approved model, checks it, and runs it on the visitor's machine. Only the masked text goes to our backend, as in the app today.

**The goal for the final talk.** At the end of the talk, the class and the teacher open a link to our web page and our backend, hosted on a server of the project owner, and try the model themselves. Until the browser model passes the release gate, the page says "prototype" and the demonstration uses invented data only.

**Status, 7 December 2026.** Phase 1 is done: the delivered student runs as one ONNX file, and its fp32 version gives exactly the same spans as Python. A first int8 file fits the O3 size limit. Phase 2 runs the page on a laptop: the JavaScript shell, rules and masking give exactly Python's results with the fp32 file, the page checks and runs the model offline, and the int8 file differs from native ONNX Runtime on some texts (see [Results of phase 2](#results-of-phase-2)).

## The decision: ONNX Runtime Web

On 7 December 2026 we chose [ONNX Runtime Web](https://onnxruntime.ai/docs/get-started/with-javascript/web.html) (ORT Web) and set aside the Rust plan of the first study. Two independent reviews reached the same conclusion for these reasons:

1. **One graph holds all the neural network.** A GLiNER2 exporter for the same encoder family (mDeBERTa-v3) already puts the encoder, the span head, the count head and one step of the count GRU into a single ONNX graph ([`onnx-community/gliner2-multi-v1-agent-ONNX`](https://huggingface.co/onnx-community/gliner2-multi-v1-agent-ONNX), `conversion/export_onnx.py`). Entity extraction only reads the first instance of the GRU, so one step is enough. We adapted this idea to our student (below).
2. **The JavaScript stays thin.** It computes no layer. It splits words, builds the prompt, reads the scores above 0.40 and masks the text, in about 300 lines. JavaScript regular expressions support lookbehind, so the rules of `rules.py` port as they are.
3. **The gate scores the same file.** Python runs the same `.onnx` file with ONNX Runtime in CI. One file, one SHA-256, one verdict.
4. **The other options cost more.** candle has no quantized DeBERTa (see the last section). tract cannot run int8 on WebGPU and needs an ONNX export anyway.

What we accept: dynamic int8 runs on the CPU (WebAssembly with SIMD and threads), not on WebGPU. Threads need the COOP and COEP headers on the page. A WebGPU file (for example `MatMulNBits`) would be another artifact with its own gate.

## The single-graph export

`scripts/onnx/export_student.py` exports the delivered fp32 student: checkpoint SHA-256 `a551e7b5…3bfd3a`, training run `68b15592…`, 6 layers, 82,857-token vocabulary, ordered `POLICY31` prompts. The script checks the archive hash before it reads anything.

| Inputs | Shape | Meaning |
|---|---|---|
| `input_ids`, `attention_mask` | `[1, tokens]` | the GLiNER2 prompt, then the words of the text |
| `word_positions` | `[1, words]` | the first token of each word |
| `schema_positions` | `[1, 32]` | the `[P]` token, then the 31 `[E]` tokens |

| Outputs | Shape | Meaning |
|---|---|---|
| `count_logits` | `[1, 20]` | if the largest is at index 0, the text has no entity |
| `span_logits` | `[1, 31, words, 8]` | a score for each (label, first word, width of 1 to 8 words), before the sigmoid; `-inf` past the last word |

What we changed from the upstream exporter:

- **No classifier.** Entities do not use it.
- **GLiNER2 2.1.0's own span scorer.** The graph uses the same factorized scorer (`score_queries`) as the Python detector, so both compute the same operations.
- **One file with the weights inside.** `student-fp32.onnx` is 541,166,056 bytes, opset 18, standard operators only.
- **A check of the GRU step on our weights.** The first instance is identical after 1, 2, 4 or 20 steps (difference 0.0).

Two exports from the same checkpoint and the same versions give the same SHA-256: `faf215a2…ddae74d4`. The versions are torch 2.15.0, onnx 1.23.2, onnxscript 0.7.2 and onnxruntime 1.32.0. The upstream exporter is under the Apache License 2.0. The script credits it in its header.

## The thin JavaScript shell

`scripts/onnx/onnx_shell.py` is the shell in Python. It does not import GLiNER2, so the parity check below proves that its rules are complete. The browser will do the same steps in JavaScript:

1. Cut the text into the engine's chunks of 384 words with 64 words of overlap (`engine.py`).
2. In each chunk, keep the text from the first to the last GLiNER2 word. Add a `.` if it does not end with `.`, `!` or `?`.
3. Split the words with GLiNER2's word pattern (URLs, e-mails, `@names`, words joined by `-` or `_`, any other visible character). Lowercase them and keep the first 384.
4. Build `( [P] entities ( [E] account_id … [E] username ) ) [SEP_TEXT]` and the words. Tokenize each piece on its own with `tokenizer.json`, without `[CLS]` or `[SEP]`.
5. Run the graph. If the count's largest logit is at index 0, there is nothing.
6. For each label, keep the spans with sigmoid ≥ 0.40 that end inside the text. Sort them by score (a stable sort) and keep a span only if it overlaps no span already kept.
7. Move the offsets back to the whole text, then apply the rules and the masking of `engine.py`.

Points that need care in JavaScript:

- Python's `\w` is not JavaScript's `\w`. The port needs `\p{L}\p{N}_` plus the Unicode marks, with the `u` flag.
- Python counts offsets in code points, JavaScript in UTF-16 units. Emoji and other characters outside the basic plane shift the offsets.
- The tokenizer must give the same ids as Python for every word (Unigram, Metaspace, NFC). We test it before anything else.
- For the threshold, `float32 ≥ 0.4` and the double comparison give the same result, as long as the sigmoid is computed the same way.

## Results of phase 1

### fp32 parity with Python

`scripts/onnx/parity.py` runs each text through the PyTorch student in GLiNER2 2.1.0, as the app and the gate run it, and through the shell with ONNX Runtime on the CPU. Hooks record what Python computes. The 25 texts are 5 invented fixtures and 20 T2-dev texts, the first five of each language. The fixtures are short, multilingual, no entity, unusual characters, and a long text of four engine chunks. T2-dev is used for parity only: no score is computed. Full numbers: [onnx-parity.json](../results/browser/onnx-parity.json).

| Check | Result |
|---|---|
| Token ids and gather positions | identical on 25/25 texts (28 chunks) |
| Count logits | largest difference 2.1e-5; the predicted count is the same everywhere (smallest gap between the top two counts: 0.19) |
| Span scores after the sigmoid | largest difference 8.2e-6 |
| Span logits | largest difference 1.15e-3, at logits around -100 (relative difference 3.9e-5); 5.8e-5 where \|logit\| ≤ 10, the range where the threshold can be crossed |
| Labelled spans at 0.40 with `POLICY31` | **identical on 25/25 texts, 449 spans**, including 14 candidates within 0.01 of the threshold |
| Masked text of `engine.mask()` | identical on 25/25 texts |

The aim of 1e-5 holds for the scores, not for every raw logit. The rest is float32 rounding from different matrix kernels, not a code difference: ONNX Runtime with all its graph optimizations off still differs from PyTorch by about 2e-4 on the largest logits.

### Int8 first look (no gate, no score)

`scripts/onnx/quantize_student.py` builds the int8 file from the fp32 graph. It follows our Python policy ([baselines.md](baselines.md#why-we-changed-the-int8-policy-2026-11-18)):

- 55 linear layers with a constant weight use ONNX Runtime's dynamic int8: int8 weights per tensor, uint8 activations quantized at run time.
- The six feed-forward output projections keep float activations. Their weights stay in int8 (per tensor, symmetric, as in PyTorch) and a `DequantizeLinear` node expands them.
- The word table uses uint8 with one scale and one float zero point per row, as PyTorch's quantized embedding. These weights equal the delivered PyTorch int8 student's weights, apart from about 80 of 63.6 million table values that round one step apart.

| File | Bytes |
|---|---:|
| `student-int8.onnx` (SHA-256 `cf2c7bcb…4c8c152`) | 140,263,386 |
| plus `tokenizer.json` and `labels.json` | 5,196,663 |
| Total to download | 145,460,049 |
| O3 limit | 155,555,553 |

Span agreement on the same 25 texts:

| Comparison | Result |
|---|---|
| ONNX int8 and the delivered PyTorch int8 student | 427 and 427 spans, 421 in both; identical on 16/25 texts |
| ONNX int8 and PyTorch fp32 | identical on 16/25 texts |
| PyTorch int8 and PyTorch fp32 (for scale) | identical on 17/25 texts |

PyTorch int8 ran with QNNPACK on this ARM laptop, not with the oneDNN settings of the x86 gate. The two int8 versions differ about as much from each other as each differs from fp32. Only the gate can say whether the ONNX file protects as much as the champion.

### Speed of native ONNX Runtime on this laptop

An Apple silicon laptop, macOS 27.2.1, 4 intra-op threads, 1 inter-op thread, the 30 latency texts, 5 warm-up calls and 10 timed calls per text, so 300 calls. The load average was about 2.3. These are not reference-laptop numbers. Full numbers: [onnx-latency.json](../results/browser/onnx-latency.json).

| Runtime and file | p50 (ms) | p95 (ms) |
|---|---:|---:|
| ONNX Runtime 1.32.0, fp32 | 27.10 | 40.11 |
| ONNX Runtime 1.32.0, int8 | 30.98 | 45.80 |
| PyTorch 2.15.0, fp32 student | 44.65 | 59.42 |
| PyTorch 2.15.0, int8 student (QNNPACK) | 106.37 | 146.48 |

The ONNX int8 file is not faster than fp32 on this ARM CPU. In the browser, WebAssembly is slower than native code: we must measure it, on the reference laptop too.

## Results of phase 2

The page lives in [`web/browser/`](../web/browser/). It has its own `package.json`, with two packages at exact versions: `onnxruntime-web` 1.31.1 and `@huggingface/transformers` 4.3.2. The page uses the tokenizer that transformers.js 4.3.2 runs inside, `@huggingface/tokenizers` 0.2.0 (36 KB), so it does not load the whole library. The Node test checks that both give the same ids. ORT Web 1.31.1 runs the opset-18 graph of both files.

### Step 1: reference fixtures

`scripts/onnx/browser_fixtures.py` writes what `onnx_shell.py` computes with native ONNX Runtime on one thread, for the fp32 and the int8 file: the chunks, token ids, gather positions, word offsets, spans with their scores, and the result of `engine.mask()`. Two runs give the same SHA-256.

- The invented texts of `parity.py` are in [`web/browser/fixtures/reference-invented.json`](../web/browser/fixtures/reference-invented.json).
- The 100 T2-dev texts stay out of git, like T2-dev itself: their token ids would give the texts back. That file is written to `.pipeline/browser/`, and its SHA-256 is in [`reference-manifest.json`](../web/browser/fixtures/reference-manifest.json), so a rebuild can be compared byte for byte.

`scripts/onnx/engine_cases.py` runs `tests/test_engine.py` and records every `mask()`, `detect()` and `restore_parts()` call with the answers of the tests' fake model, plus a corpus of unusual characters ([`engine-cases.json`](../web/browser/fixtures/engine-cases.json)).

### Steps 2 and 3: parity in Node

`web/browser/test/parity.mjs` runs the same files with ORT Web (WebAssembly, 4 threads) and compares exactly. Offsets are compared in code points. Full numbers: [js-parity.json](../results/browser/js-parity.json).

| Check | fp32 | int8 |
|---|---|---|
| Chunks, token ids, gather positions, word offsets | 105/105 texts | 105/105 texts |
| Labelled spans | **105/105** (1,392 spans) | 72/105 |
| Masked text, mapping, masked spans | **105/105** | 87/105 |
| Largest score difference on common spans | 3.9e-6 | 0.156 |
| Python's spans replayed through the JavaScript masking | 105/105 | 105/105 |

The 105 texts are the 5 invented texts and the 100 T2-dev texts, which hold the 20 T2-dev texts of the 25 parity texts (25/25 equal with fp32). The engine cases are all equal: 65 `mask()`, 4 `detect()` and 86 `restore_parts()` calls, and the 27 corpus checks of rules, word patterns and placeholders. Four test calls are skipped because the test replaces `engine._detect` or the call raises.

How the port matches Python:

- `scripts/onnx/unicode_classes.py` writes Python's own `\w`, `\s`, `\d` and combining marks as JavaScript classes ([`unicode.js`](../web/browser/src/unicode.js)), and the classes of each `re.IGNORECASE` pattern as Python computes them: Python matches `i` with `İ` and `ı`, JavaScript's `i` flag does not. The page uses no `i` flag except inside `engine._pattern`'s value, where the regular expression modifier `(?i:…)` keeps the word boundaries case-sensitive, as in Python.
- The page counts offsets in UTF-16 units; the tests convert them to code points.
- A digit of any script reads as its value, as in Python's `int()`.

**A bug found in `rules.py`.** `find_iban` raises `ValueError` on a text such as `lİ21 0881 0000 2324 013A A`: `re.IGNORECASE` lets `İ` match the `I` of `LI`, then `int("İ", 36)` fails. The page raises the same error, so the parity holds. The fix belongs to `rules.py`.

**Why int8 differs.** The token ids are identical and fp32 agrees to 4e-6, so the shell is not the cause. The dynamic int8 kernels round differently: native ONNX Runtime 1.32.0 on this ARM laptop gives span logits up to 15.6 apart between its fused graph (`all`) and its unfused graph (`basic`), and ORT Web differs from both by a similar amount. Each int8 path is about as far from fp32 (mean 0.2 to 0.4 on logits between -10 and 10). The gate will run native x86, another kernel again. Of the 45 span differences on T2-dev, 21 have a probability within 0.05 of the threshold; the others are overlapping spans that swap their order, such as two e-mail spans at 0.985 and 0.983. Each difference with its probability is in `js-parity.json`.

So step 3 of the int8 plan ("the page gives the same spans as the Python ONNX detector") cannot hold exactly with dynamic int8. Two ways out: score the browser's own output in the gate (the browser path becomes the scored path), or use an int8 file with float activations (int8 weights expanded by `DequantizeLinear`), whose results should agree like fp32. The second needs a variant and its own validation run.

### Step 4: the page

`web/browser/serve.mjs` serves the page with `Cross-Origin-Opener-Policy: same-origin` and `Cross-Origin-Embedder-Policy: require-corp`, and logs every request. Checked in Chrome:

- `crossOriginIsolated` is true, ORT Web runs 4 threads in a Web Worker.
- Each file is checked with WebCrypto SHA-256 against the value in [`src/model.js`](../web/browser/src/model.js), after a download and every time it comes from the browser's cache. A file served with one byte changed (`serve.mjs --corrupt`) is refused, not run and not stored; a stored file changed in the cache is refused and removed.
- With the server stopped, the page reloads from its service worker, checks the stored model, and masks a text.
- The server log of a whole session holds only `GET` requests with empty bodies: no text leaves the page.

### Step 5: browser speed

Chrome 158 (headless) on an Apple silicon laptop, 4 threads, the 30 latency texts, 5 warm-up calls and 10 timed calls per text, the whole detection. Full numbers: [browser-latency.json](../results/browser/browser-latency.json).

| File | p50 (ms) | p95 (ms) | Memory of the page |
|---|---:|---:|---:|
| int8 | 199.3 | 267.4 | 477 MB |
| fp32 | 176.6 | 246.3 | 1,377 MB |

Memory is `performance.measureUserAgentSpecificMemory()`. The browser is 6 to 7 times slower than native ONNX Runtime on this laptop (27 to 31 ms at p50). Firefox and the reference laptop are not measured yet: headless Firefox did not start in our test environment. The command is below.

## The int8 plan

1. **Choose on validation, then freeze.** Before T2-dev is read with an ONNX file, compare at most two int8 variants on T2-val and the public validation set: this one, and the same with per-channel weights if it loses recall. Lock one file and write its SHA-256 here.
2. **Score it in the gate.** The browser file is a new artifact. It gets one SHA-256 over the `.onnx` file, `tokenizer.json` and `labels.json`. It is scored on T2-dev and paired against the champion in the same release job, on the same runner, with the same five checks as the app. It gets an MLflow record only if it passes.
3. **Prove that the browser runs the scored path.** The page must give the same spans as the Python ONNX detector on the 100 T2-dev texts, or list each difference with its probabilities.

Until step 2 passes, the page is a prototype and is never used on real data.

## The live demonstration

For the final talk the page and the model files are served by Firebase Hosting on our Google Cloud project, and the backend keeps running on Cloud Run behind the same address. Any static host that sets the headers below, plus the backend container, can serve it later. Nothing is deployed before the owner says so.

- **What leaves the browser.** Only the masked text goes to the backend, as in the app. The page never holds the Gemini key.
- **Access.** One access code for the talk, shown on the last slide and stored as a hash on the server. The code expires after the talk.
- **Limits.** A limit per IP address and a global limit below the free Gemini quota. A maximum text length. A switch that turns the LLM call off. No prompt or answer in the logs.
- **Data.** Only invented examples, which the page offers as buttons.

## Implementation plan

One pull request per step, each about half a day of work. Each step ends with a check that anyone can run.

**Phase 2: the page on a laptop**

1. **Reference fixtures.** A Python command writes, for the 25 parity texts and the 100 T2-dev texts, the token ids, the positions and the spans of `onnx_shell.py`, for fp32 and int8.
   *Done when:* the JSON file is in the repository and the command rebuilds it identically.
2. **JavaScript shell.** Port `onnx_shell.py` to a module, with ORT Web and the tokenizer (`onnxruntime-web` and `@huggingface/transformers` at pinned versions, installed only with the owner's yes).
   *Done when:* in Node, the token ids, positions and spans equal the fixtures exactly, for fp32 and int8.
3. **Rules and masking in JavaScript.** Port `rules.py`, `mask()` and `restore()`.
   *Done when:* the masked texts and mappings equal Python's on the cases of `tests/test_engine.py` and on the 100 T2-dev texts.
4. **The static page.** Download, cache, SHA-256 check with WebCrypto against the value built into the page, detection in a Web Worker, the masked text and the time per text.
   *Done when:* it works offline after the first load, it refuses a modified model file, `crossOriginIsolated` is true, and the network panel shows that no text leaves the page.
5. **Browser speed.** The 30 latency texts in Chrome and Firefox, on the reference laptop and on an Apple silicon laptop.
   *Done when:* p50 and p95 are in this page.

**Phase 3: the gate**

6. **ONNX detector in Python.** Move the shell to `src/pii_anonymizer/`, add the detector to `evaluate.py`, and add `onnxruntime` to the project's dependencies (owner's yes).
   *Done when:* the evaluation of the ONNX file writes counts, the runtime and the SHA-256, and the tests pass.
7. **Variant choice on validation.** Step 1 of the int8 plan.
   *Done when:* the chosen SHA-256 is written here before any T2-dev score of an ONNX file.
8. **Paired release job.** The job scores the ONNX archive and the champion together and records the verdict in MLflow.
   *Done when:* the job writes PASS or FAIL for the archive's SHA-256, with exact counts, and a FAIL publishes nothing.
9. **Browser against gate.** A headless browser runs the 100 T2-dev texts.
   *Done when:* the spans equal the Python ONNX detector's, or each difference is listed.

**Phase 4: the server**

10. **Hosting.** HTTPS, the COOP and COEP headers, `application/wasm`, long cache for the model files.
    *Done when:* the page loads from a phone and a laptop on another network and runs with threads.
11. **Backend.** The existing backend container, the Gemini key on the server only, CORS for the page's origin.
    *Done when:* a masked prompt gets an answer and the page restores it.
12. **Access and limits.** The access code, the limits, the switch and the logs without content.
    *Done when:* a script shows a refusal without the code and beyond each limit, and the logs contain no prompt.
13. **Rehearsal.** A dry run with three devices, and a fallback (a local copy and a recording).
    *Done when:* the dry run passes and the link and QR code are on the last slide.

## Reproduce phase 1

In a separate environment (`.venv-onnx`, not in `uv.lock`) with the locked project versions plus onnx 1.23.2, onnxscript 0.7.2 and onnxruntime 1.32.0. `.pipeline/` is ignored by git.

```sh
P=.venv-onnx/bin/python A=<delivered fp32 model.tar.gz> O=.pipeline/onnx
export HF_HUB_OFFLINE=1
$P scripts/onnx/export_student.py $A $O
mkdir -p .pipeline/fp32 && tar -xzf $A -C .pipeline/fp32
$P scripts/onnx/quantize_student.py $O/student-fp32.onnx .pipeline/fp32 $O/student-int8.onnx
$P scripts/onnx/parity.py .pipeline/fp32 $O/student-fp32.onnx results/browser/onnx-parity.json \
  --int8 $O/student-int8.onnx --int8-folder models/student/student-distilled-int8
$P scripts/onnx/latency.py results/browser/onnx-latency.json \
  --onnx fp32=$O/student-fp32.onnx --onnx int8=$O/student-int8.onnx \
  --pytorch-fp32 .pipeline/fp32 --pytorch-int8 models/student/student-distilled-int8
```

The fp32 archive is the delivered student's training checkpoint in the MLflow artifacts ([model-registry.md](model-registry.md)).

## Reproduce phase 2

From the repository root, with the exports of phase 1 in `$O` and T2-dev pulled with DVC:

```sh
P=.venv-onnx/bin/python
PYTHONPATH=src $P scripts/onnx/unicode_classes.py web/browser/src/unicode.js
PYTHONPATH=src $P scripts/onnx/browser_fixtures.py $O/student-fp32.onnx $O/student-int8.onnx \
  --invented-out web/browser/fixtures/reference-invented.json \
  --t2-dev-out .pipeline/browser/reference-t2-dev.json \
  --manifest web/browser/fixtures/reference-manifest.json
PYTHONPATH=src uv run python scripts/onnx/engine_cases.py web/browser/fixtures/engine-cases.json
cd web/browser && npm ci
node test/parity.mjs --models ../../$O --t2-dev ../../data/test/t2-dev.jsonl \
  --t2-dev-fixtures ../../.pipeline/browser/reference-t2-dev.json --out ../../.pipeline/browser/js-parity.json
node serve.mjs --models ../../$O --latency-texts <JSON list of the 30 latency texts>
```

`npm ci` installs the exact versions of `package-lock.json`. Open `http://localhost:8731/` for the page, and `http://localhost:8731/?bench=int8` (or `fp32`) to time the 30 texts: the page posts its timings, never a text, to `serve.mjs --bench-out <file>`. For Firefox, open the same address with a fresh profile.

## Considered and set aside: Rust with candle

The first study planned the whole pipeline in Rust with candle, compiled to WebAssembly. A check of candle 0.11 found three problems. Its DeBERTa-v2 model ([`debertav2.rs`](https://github.com/huggingface/candle/blob/0.11.0/candle-transformers/src/models/debertav2.rs)) is float only, so the 8-bit encoder would be a port of about 1,200 lines. Its quantized embedding expands the whole table to float when it loads, about 254 MB for our vocabulary. Its 8-bit matrix product is built for one token at a time, for language models, and runs on one thread. We estimated 6 to 12 days and several seconds per text, against 2 to 4 days for ORT Web. We would reconsider it only if candle gains a quantized DeBERTa with fast kernels.
