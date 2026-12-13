# Detection in the browser (bonus)

Issue NoeBerdoz/poyamask#148 asks for a web page that finds the personal data in the visitor's browser. The page downloads the approved model, checks it, and runs it on the visitor's machine. Only the masked text goes to our backend, as in the app today.

**The goal for the final talk.** The class and the teacher can try the browser demo with invented examples. The browser detects and masks personal data, sends only the masked prompt to Gemini through the backend, and restores values in the answer locally.

**Status, 8 December 2026.** The browser uses the weight-only int8 per-channel student that passed the [browser-port equivalence check](#the-browser-port-amendment-7-december-2026). The web site is now a delivery target of the demo workflow: the gate exports and scores the browser archive, the registry publishes it when it beats the web champion (no human approval since 9 December, [the champion gate](demonstration.md#how-a-model-reaches-production-9-december-2026)), and the site is deployed from the registered version ([The web delivery](#the-web-delivery-8-december-2026)). The earlier ONNX candidates and the phase 2 prototype remain documented below.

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

`scripts/onnx/engine_cases.py` runs `tests/test_engine.py` and records every `mask()`, `detect()` and `restore_parts()` call with the answers of the tests' fake model, plus a corpus of unusual characters ([`engine-cases.json`](../web/browser/fixtures/engine-cases.json)). `web/test/engine.test.mjs` replays the `mask()` calls of that file without the npm packages, and pytest runs it when Node is installed (`tests/test_browser_engine.py`), so a change of the masking in one engine only fails the tests. After a change of `tests/test_engine.py` or of the masking, write the file again.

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

- `scripts/onnx/unicode_classes.py` writes Python's own `\w`, `\s`, `\d` and combining marks as JavaScript classes ([`unicode.js`](../web/browser/src/unicode.js)), and the classes of each `re.IGNORECASE` pattern as Python computes them: Python matches `i` with `İ` and `ı`, JavaScript's `i` flag does not. The patterns ported from Python's `re.IGNORECASE` patterns use these classes instead of the `i` flag. `engine._pattern`'s value is the exception: that whole regular expression takes the `i` flag (`giu`), with `i`, `I`, `İ` and `ı` written as one class, and holds no word edges. The edges are checked in code after each match, by `whole()` in the page and `_whole` in Python, so the `i` flag does not touch them.
- The page counts offsets in UTF-16 units; the tests convert them to code points.
- A known value is searched in an NFC copy of the text (issue #197). Both engines cut the text before each character that is not a combining mark (or a Hangul vowel or final jamo), normalize each piece alone and map each character of the copy back to its piece (a character that NFC leaves as it is at either end of a piece keeps its own place), so the offsets agree. The edges of a value are checked in code (`_whole`, `whole`), because Python's `re` cannot look back over any number of marks. `engine_cases.py` records `engine._search_value` for the pattern rows, and `engine.test.mjs` replays them. Both engines follow their runtime's Unicode tables for NFC, which may differ for characters added in recent Unicode versions.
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

Phase 2 used invented text. The live demo also asks visitors to use invented examples because detection can miss personal data.

## Results of phase 3

### Step 6: the ONNX detector

`pii_pseudonymizer.onnx_student` holds the shell (moved from `scripts/onnx/onnx_shell.py`, which now only imports it) and `OnnxDetector`. The detector scores a whole text like `Gliner2Detector.detect`, the path the gate scores for the PyTorch student: GLiNER2's long-text windows of 384 words with 64 shared, one graph call per window, and for a text of several windows GLiNER2's own merge function. The browser cuts texts into the engine's chunks first, and each chunk is one window.

The model ships as one archive: `model.onnx`, `tokenizer.json`, `labels.json` and a manifest `onnx-student.json` (variant, threshold, ordered `POLICY31`, source checkpoint, fp32 graph and the SHA-256 of each file). `python -m pii_pseudonymizer.onnx_gate package` writes it reproducibly: two builds give the same SHA-256. The loader checks the archive's SHA-256, then every file against the manifest. `python -m pii_pseudonymizer.evaluate onnx-student <set> <out> --model-file <archive>` writes the counts, the runtime (`onnxruntime 1.32.0 …`) and the archive's SHA-256.

Check before any score: on 61 public validation texts, including all 21 texts longer than one window, the fp32 ONNX detector gives exactly the spans of the PyTorch fp32 detector.

### Step 7: the variant, chosen on validation and frozen

The two variants differ only in the 55 dynamic int8 linear layers: one scale per weight tensor (`per-tensor`, the file of phase 1), or one scale per output channel (`per-channel`). In both, the six `output.dense` projections keep float activations with per-tensor int8 weights, and the stacked `[12, 64, 512]` attention weights stay per tensor, because ONNX Runtime's `MatMulInteger` refuses per-channel zero points on them. A first per-channel file did not have this exception and stopped on its first validation text, before any count was written. We fixed the quantizer (commit `5f5aa08`) and ran the choice once more.

The rule was committed with the code (commit `64d0f2f`) before any variant was scored. It pools T2-val and the public validation set. A variant meets the champion when its pooled model-only strict recall and, separately, its pooled character precision are each at least the champion's in the same run. Per-tensor wins if it meets the champion, then per-channel; otherwise the higher recall, then the higher precision, then per-tensor.

One run on an Apple silicon laptop, the champion with PyTorch 2.15.0 and QNNPACK, the ONNX files with ONNX Runtime 1.32.0 on the CPU, 4 threads. Full record: [onnx-variant-choice.json](../results/browser/onnx-variant-choice.json).

| Model | T2-val recall | Public val recall | Pooled recall | Pooled character precision |
|---|---:|---:|---:|---:|
| Champion (PyTorch int8) | 1,299/1,433 | 6,175/6,870 | 7,474/8,303 | 86,445/91,471 (94.51 %) |
| ONNX per-tensor | 1,305/1,433 | 6,163/6,870 | 7,468/8,303 | 86,365/91,355 (94.54 %) |
| ONNX per-channel | 1,305/1,433 | 6,175/6,870 | 7,480/8,303 | 86,398/91,476 (94.45 %) |

Neither variant meets the champion on both fractions. Per-tensor protects 6 entities fewer; per-channel protects 6 more but its character precision is 0.06 points lower. The rule's last step chooses the higher recall: **per-channel**.

| Frozen archive | Value |
|---|---|
| Variant | `per-channel` |
| Archive SHA-256 | `0eeb13e472b37c3a2f84802a27322132171fddda9b835d6b469edf2e133ba997` |
| Archive (tar.gz) | 124,013,312 bytes |
| Files after unpacking (graph, tokenizer, labels, manifest) | 145,783,501 bytes |
| O3 limit | 155,555,553 bytes |
| `model.onnx` SHA-256 | `c838fb3b39c84df9df9012f4b0a17e2649680aec619eb18f5a6ad62c162fc7e9` (140,585,586 bytes) |

Validation already says that the precision check is at risk on T2-dev. We score it anyway, once, because the rule chose before T2-dev was read.

### Step 8: the paired T2-dev score, run once

`python -m pii_pseudonymizer.onnx_gate score` refuses to run unless the choice file is committed and unchanged, loads the archive only if its SHA-256 equals the frozen one, checks T2-dev against its DVC pointer and `quality_gate.t2_dev_sha256`, verifies the champion like the release job (`verify_champion`, `load_release_int8`), and scores both in one run on the same machine. It compares exact fractions as the release gate does; equality passes. It never overwrites a verdict. Full record: [onnx-gate-t2dev.json](../results/browser/onnx-gate-t2dev.json).

One run on an Apple silicon laptop, choice commit `199111d`, benchmark job `onnx-release-…` in the record:

| Check | ONNX per-channel int8 | Champion (PyTorch int8, QNNPACK) | Result |
|---|---:|---:|---|
| Model-only strict recall | 952/1,080 | 954/1,080 | **FAIL** (2 entities fewer) |
| Character precision | 12,042/12,689 (94.90 %) | 12,052/12,724 (94.72 %) | PASS |
| Size of the unpacked files | 145,783,501 bytes | | PASS (limit 155,555,553) |

**Verdict: FAIL.** The champion's counts in this run equal its W5 counts on the same kind of laptop (954/1,080 and 12,052/12,724), so the champion side reproduces. Teacher recall, Swiss recall and the p95 latency were not scored here. The verdict stands; we do not rerun to pick another result, and per-tensor is not scored on T2-dev. A new candidate (for example a different int8 recipe, or an int8 ONNX file built from the champion's own int8 weights) would need its own choice on validation, frozen before its T2-dev score.

### Second candidate: int8 weights, float compute

**Why a second candidate.** The phase 2 parity check in Node showed that dynamic int8 kernels give other spans in native ONNX Runtime and in ONNX Runtime Web (72/105 texts equal), while fp32 matches to about 4e-6. The owner approved one new candidate whose purpose is behaviour that does not depend on the runtime. It is not a second try at the same file: the first verdict above stays as it is.

**The file.** `scripts/onnx/quantize_student.py --weight-only` stores each of the 58 constant MatMul weights in int8, symmetric as in PyTorch (scale = max|w| / 127.5), and expands it to float with `DequantizeLinear`. The word table is the same uint8 table with one scale and zero point per row. The graph has no `DynamicQuantizeLinear` and no `MatMulInteger`. The two Gemm weights of the count head and the GRU step stay in float, as in the first candidate's design. Two variants: one scale per weight tensor (`weight-only-per-tensor`), or one per output column (`weight-only-per-channel`).

**The rule, committed before any run** (commit `cae26f1`, `WEIGHT_ONLY_RULE` in `onnx_gate.py`). Pool T2-val and the public validation set. A variant meets the champion when its pooled recall and, separately, its pooled character precision are each at least the champion's in the same run. A variant over 155,555,553 bytes is set aside first. If exactly one variant meets the champion, it wins. If both or neither do, the higher pooled recall wins, then the smaller unpacked size, then per-tensor.

**Validation, one run** (commit `cae26f1` checked out, record [onnx-variant-choice-2.json](../results/browser/onnx-variant-choice-2.json)):

| Model | T2-val recall | Public val recall | Pooled recall | Pooled character precision | Unpacked files |
|---|---:|---:|---:|---:|---:|
| Champion (PyTorch int8) | 1,299/1,433 | 6,175/6,870 | 7,474/8,303 | 86,445/91,471 (94.51 %) | |
| Weight-only per-tensor | 1,305/1,433 | 6,165/6,870 | 7,470/8,303 | 86,418/91,510 (94.43 %) | 154,374,967 bytes |
| Weight-only per-channel | 1,306/1,433 | 6,176/6,870 | 7,482/8,303 | 86,475/91,575 (94.43 %) | 154,729,299 bytes |

Neither variant meets the champion on both fractions: both lose about 0.08 points of character precision. The rule's next step takes the higher recall: **weight-only-per-channel**, archive SHA-256 `154bdcf565b789c20eeccd44d79f2b756e38de03c04793eb643f5214106215a9` (135,583,266 bytes as tar.gz, `model.onnx` 149,531,372 bytes). The choice was committed as `928a27c` before T2-dev was read with this file.

**T2-dev, one run**, paired with the locked champion on the same Apple silicon laptop (record [onnx-gate-t2dev-2.json](../results/browser/onnx-gate-t2dev-2.json)):

| Check | ONNX weight-only per-channel | Champion (PyTorch int8, QNNPACK) | Result |
|---|---:|---:|---|
| Model-only strict recall | 952/1,080 | 954/1,080 | **FAIL** (2 entities fewer) |
| Character precision | 12,019/12,705 (94.60 %) | 12,052/12,724 (94.72 %) | **FAIL** |
| Size of the unpacked files | 154,729,299 bytes | | PASS (limit 155,555,553, 826,254 bytes to spare) |

**Verdict: FAIL.** The champion reproduces its counts of the first run. Both verdicts side by side:

| Candidate | Recall | Character precision | Size | Verdict |
|---|---:|---:|---:|---|
| 1. Dynamic int8, per-channel ([record](../results/browser/onnx-gate-t2dev.json)) | 952/1,080 | 12,042/12,689 (PASS) | 145,783,501 | FAIL |
| 2. Int8 weights, float compute, per-channel ([record](../results/browser/onnx-gate-t2dev-2.json)) | 952/1,080 | 12,019/12,705 (FAIL) | 154,729,299 | FAIL |

**Runtime agreement, with the frozen file.** The 105 texts of phase 2 (5 invented, 100 T2-dev; no score), spans compared exactly:

| Comparison | Texts with equal spans | Largest score difference |
|---|---:|---:|
| Native ORT, no optimization vs `basic` | 105/105 | 0 |
| Native ORT, `basic` vs `all` (the default) | 98/105 | 0.042 |
| ORT Web 1.31.1 (WebAssembly, `all`) vs native `basic` | **105/105** | 3.3e-6 |
| ORT Web vs native `all` | 98/105 | 0.042 |

The file does behave the same in the browser and in Python, but only against Python's unfused graph. At its `extended` and `all` levels, native ONNX Runtime 1.32.0 fuses 46 of the `DequantizeLinear` + `MatMul` pairs into `MatMulNBits`, an 8-bit kernel that does not compute in plain float. ORT Web's results equal the unfused graph's to 3.3e-6, so it computes in float. The T2-dev score above used the native default, `all`, so it scored the fused path, not the browser's. Of the span differences between ORT Web and native `all`, all 5 on T2-dev and 1 of 5 on the invented texts have a probability within 0.05 of the threshold. A score of the path the browser runs would need the native session at `basic` (or a graph the fusion does not match); that is a change of the scored path and would be a new, separately frozen run, not done here.

**Speed and memory on this laptop** (native ORT, 4 threads, the 30 latency texts, 10 calls each; not the reference laptop):

| File | p50 | p95 | Resident memory after load and one text |
|---|---:|---:|---:|
| Weight-only per-channel, `all` (fused) | 46.9 ms | 70.1 ms | +351 MB |
| Weight-only per-channel, `basic` (float, as the browser) | 64.1 ms | 74.7 ms | +339 MB |
| Dynamic per-channel (candidate 1) | 34.4 ms | 49.4 ms | +303 MB |
| fp32 | 27.1 ms (phase 1) | 40.1 ms (phase 1) | +828 MB |

The weights stay int8 in memory: `DequantizeLinear` is not folded at load, so the float weights exist only while each product runs.

### The browser-port amendment, 7 December 2026

**What we learned.** The release gate asks one question: is a new model at least as good as the champion? A browser file is not a new model. It is the same delivered student, run by another runtime. Two honest FAILs showed that the first question is the wrong one for it. Both candidates protected 952/1,080 entities against the champion's 954/1,080 ([record 1](../results/browser/onnx-gate-t2dev.json), [record 2](../results/browser/onnx-gate-t2dev-2.json)). The same champion file itself moves more than that from one CPU to another. A port needs an **equivalence** test: does it behave like the champion, within the variation that the champion shows by itself? We also learned that the second run scored a path the browser does not run (native `all` fuses the products into `MatMulNBits`, while ORT Web computes in float like native `basic`). Both FAIL verdicts stay on record as they are. The new rule is written here, dated and committed before any new score, and it is applied once.

**Rule 1.** Use native ONNX Runtime 1.32.0 at `basic` as the scoring proxy for the frozen weight-only per-channel archive. The page worker runs ORT Web 1.31.1 with WASM at `all` and leaves the `DequantizeLinear` + `MatMul` pairs unfused. The scorer requires a committed parity record matching the archive SHA-256 and the loaded native runtime version, with exact labelled-span agreement on all 105 texts. The maximum difference between matching span scores was about 3.3e-6. The result records the native optimization level and the parity record's commit. [Runtime parity record](../results/browser/onnx-runtime-parity-2.json)

**Rule 2.** The equivalence claim rests on two aggregate metrics, model-only strict recall and character precision. The port and the locked champion are scored in the same run on the same machine. Each exact fraction must fall within its own inclusive band around the champion's same-run fraction. Character precision is undefined with zero predicted characters and gives a FAIL verdict. The band comes from the recorded T2-dev scores of the **same champion file** on different machines. All were recorded on 5 and 6 December, before any ONNX file was scored. [Historical measurements](distillation.md#inputs-and-failures)

| Machine and runtime of the champion | Source | Recall | Character precision |
|---|---|---:|---:|
| An Apple silicon laptop, QNNPACK (reference) | W5, reproduced in both ONNX gate runs | 954/1,080 | 12,052/12,724 (94.719 %) |
| Hosted x86_64, engine not logged | Actions run 47450043902 | 951/1,080 | 12,032/12,683 (94.867 %) |
| Xeon 6975P-C, oneDNN reduced range (twice) | Actions runs 47679087504, 47682085708 | 958/1,080 | 12,083/12,735 (94.880 %) |
| Xeon Platinum 8573C, oneDNN reduced range | Actions run 47680488755 | 957/1,080 | 12,082/12,818 (94.258 %) |
| Unlogged CPUs, oneDNN reduced range | earlier NoeBerdoz/poyamask#153 runs | 956/1,080 | 12,063/12,754 (94.582 %) |

Each edge is the lowest or the highest recorded fraction minus the fraction on this laptop:

- Recall, lower edge: 951/1,080 − 954/1,080 = **−3/1,080** (3 entities fewer).
- Recall, upper edge: 958/1,080 − 954/1,080 = **+4/1,080** (4 entities more).
- Character precision, lower edge: 12,082/12,818 − 12,052/12,724 = −93,896/20,387,029 ≈ **−0.461 points**.
- Character precision, upper edge: 12,083/12,735 − 12,052/12,724 = +65,468/40,510,035 ≈ **+0.162 points**.

The band has an upper edge because the test asks "the same model?", not "a better model?". A port far above the champion would compute something else. A better model goes through the release gate. The band was taken from the measured spread alone. We did not look at the two ONNX scores to choose it, and it is the same for every port.

**Rule 3.** The unpacked files must fit 155,555,553 bytes. The archive's SHA-256 is checked against the committed choice before it loads. The champion is verified like the release job (archive SHA-256, file inventory, ordered `POLICY31`, 0.40). T2-dev must match its DVC pointer and `quality_gate.t2_dev_sha256`. Both rows must come from the same CPU, the run must be on an Apple silicon laptop, and the champion must reproduce 954/1,080 and 12,052/12,724 in the run or the verdict is FAIL.

Before evaluation, the scorer exclusively creates `onnx-gate-reservations/browser-equivalence/<archive-sha256>/reservation.json` in Git's common directory. All linked worktrees share the reservation, and it remains in place if the process is interrupted. The scoring worktree publishes a write-once verdict at `results/browser/score-attempts/browser-equivalence/<archive-sha256>/verdict.json` and copies it to the requested `--out` path if different. The champion rule requires its default native optimization level, `all`.

**What it does not change.** The release gate for new app models stays as it is: a candidate must match or beat the champion's same-job fractions (paired champion scoring, 6 December). Teacher recall, Swiss recall and the p95 latency are still not scored here. The two FAIL verdicts above stay as they are. A port that passes this rule is equivalent to the champion on this laptop only. A CI verdict on another runner would be a new verdict.

The rule is `EQUIVALENCE_RULE` and `EQUIVALENCE_BAND` in [onnx_gate.py](../src/pii_pseudonymizer/onnx_gate.py). The command that scores the second candidate once under it is in [Reproduce phase 3](#reproduce-phase-3).

### The web delivery, 8 December 2026

One approved model now has two delivery targets. The desktop app installs the PyTorch int8 student from `pii-student-demo`, as before. The web site serves the ONNX export of the same student from `pii-student-web`. Both come from one run of **Actions → Demo gate and publish** with the scenario `publish-delivered-student`, and one approval of the `demo-publish` environment releases both. The desktop path is unchanged.

The workflow runs four jobs after the existing `gate`:

1. **`web-gate`** (environment `training-gate`, only when the desktop gate recorded PASS for the delivered student and the `web` input is on). It downloads frozen T2-dev by its DVC pointer and the delivered student's fp32 checkpoint by its exact GCS generation, and checks the checkpoint's SHA-256 (`a551e7b5…`). `python -m pii_pseudonymizer.web_delivery export` runs the committed `scripts/onnx/export_student.py` and `quantize_student.py --weight-only --per-channel`, then packs the archive with `onnx_student.build_archive`. `score` loads that exact archive with native ONNX Runtime 1.32.0 at `basic` and scores it on T2-dev. `parity-reference` writes the native spans of every engine chunk of the 105 parity texts, and `web/browser/test/browser-parity.mjs` runs the same chunks with ONNX Runtime Web 1.31.1 (WebAssembly) in headless Chrome and compares them. `record` applies the rule below and records the verdict as a gate run in `tsm-gates`, with the archive's SHA-256, the parity count and the desktop gate run ID. The job uploads the sanitized evidence (`web-gate-evidence`) and, after a PASS, the archive itself (`web-onnx-archive`, kept three days).
2. **`publish`** is the desktop publication, unchanged. It now waits until `web-gate` has finished, so that both publishing jobs ask for the `demo-publish` approval at the same time. A failed or skipped web gate does not stop it.
3. **`publish-web`** (environment `demo-publish`, same approval) checks the downloaded archive against the web gate's SHA-256 and registers it in `pii-student-web` (`web_delivery publish`). The publisher accepts only a finished web gate run in `tsm-gates` with `gate_status=PASS`, `gate_channel=web`, the demonstration thresholds and T2-dev of the approved `params.yaml`, the same archive SHA-256, 105/105 browser parity and the delivered student's training run. It stores the archive once under `runs/web-students/models/<sha256>/model.tar.gz` and records its URI and generation in the version. The same job then switches to the deploy identity, downloads that registered generation, checks it against the registry record (`fetch-published`), stages the site from it with `web/stage-hosting.mjs --publication`, checks the staged folder again in a dry run, and deploys it to the Firebase Hosting site `poyamask` with `web/deploy-hosting.mjs`. The deploy script refuses to send anything if one staged model file, or the hosted `src/approved.js`, differs from the record.
4. After the release, the deploy script compares the served `https://poyamask.web.app/index.html` byte for byte with the staged page, checks `/src/approved.js` against the record, and checks the four files under `/models/<sha256>/`: the three archive files against the record and `tokenizer_config.json` against its pin. Its error messages name a fixed operation and an HTTP status, never a Hosting response body, and the parity check reports a failure by stage and text ID only, so no T2-dev text can reach the public logs. The served SHA-256 goes to the run's Summary, to the `web-deploy-evidence` artifact (`served.json`) and to the Hosting release message.

**The rule** (`WEB_RULE` in [web_delivery.py](../src/pii_pseudonymizer/web_delivery.py), written before any CI score). The browser archive is held to the same demonstration rule as the PyTorch archive: its model-only strict recall on frozen T2-dev, as an exact fraction, must be at least `quality_gate.demonstration.min_recall` (837/1080), and equality passes. The demonstration gate has no champion comparison, so none is applied. The score uses native ONNX Runtime at `basic`, the float path that ONNX Runtime Web runs. The verdict also needs browser parity for the same archive: equal labelled spans on all 105 texts (5 invented, 100 T2-dev). The reason for the rule does not depend on the expected score: the web site serves the same student as the desktop app, so it gets the same floor.

**Since 9 December 2026** the web channel is gated against its own champion instead of the floor, and publication needs no approval. `WEB_RULE` in [champion.py](../src/pii_pseudonymizer/champion.py) scores the CI export and the web champion (the `champion` alias of `pii-student-web`, fetched by its recorded generation and SHA-256) in the same job with native ONNX Runtime at `basic`: recall and character precision must each be at least the champion's same-job fraction, the size at most 1/8 of the teacher, and browser parity 105/105. The web gate no longer waits for the desktop gate, and the alias moves after the site serves the new version. The text above describes the 8 December floor and the single approval, which the runs from 8 to 9 December used.

**The archive identity.** The SHA-256 covers the tar.gz that holds `model.onnx`, `tokenizer.json`, `labels.json` and the manifest `onnx-student.json`. The page also loads `tokenizer_config.json`, which is the student checkpoint's own file. It is committed as `web/browser/tokenizer_config.json`, pinned in `web/browser/src/approved.js`, and the export checks that the checkpoint's copy is the same file. The committed `src/approved.js` names the 7 December archive. The staging script writes the hosted copy for the archive it stages, so the deployed page checks exactly the registered files.

**A CI export is a new artifact.** A CI export does not have to reproduce the laptop archive byte for byte, and it gets its own verdict. On an Apple silicon laptop the export reproduces `model.onnx` exactly (`1100610c…`), but the archive SHA-256 differs (`ba945296…` instead of `154bdcf5…`). The manifest records the SHA-256 of the intermediate fp32 graph, and the fp32 graph's bytes differ from the 7 December file (same nodes and the same 165 weight tensors; two exports on the same checkout give the same bytes). The hosted runner may also produce other bytes.

**The local run of the job steps** (an Apple silicon laptop, 8 December 2026, the delivered checkpoint, no MLflow write): the export took 22 seconds, the CI archive `ba94529641b469f4402d683bbb0b35987512d1b0fa4023b48ad2a8561513ed4f` protected **952/1,080** entities on T2-dev with native `basic` (character precision 12,019/12,688, the same counts as the 7 December browser-equivalence run, because `model.onnx` is the same file), and ONNX Runtime Web 1.31.1 in headless Chrome 158 agreed on **105/105** texts, largest score difference 3.3e-6. Under the rule this is a PASS (952/1,080 ≥ 837/1,080). The hosted runner's verdict is recorded by the workflow.

**What it does not change.** The release gate for new app models stays as it is. The browser-equivalence verdict of 7 December stays on record. The control student was not delivered to the web: its 0.65 cutoff would need another page build, and the site keeps the delivered student. Since 9 December the web gate also scores the control at the page's cutoff ([below](#the-control-student-on-the-web-9-december-2026)). Switch the `web` input off to run the desktop scenarios alone, for example during a live presentation: the desktop publication waits for the web gate, whose time on the hosted runner is not measured yet.

### The control student on the web, 9 December 2026

Until 9 December the web gate ran only for `publish-delivered-student`, the champion's own student, so it had never refused a model. It now also runs for `publish-control-student` with the `web` input on. `WEB_RULE` is unchanged: recall and character precision paired with the web champion as exact fractions, size at most 1/8 of the teacher, and 105/105 browser parity of the challenger.

**The source.** `web_delivery fetch --scenario publish-control-student` downloads the control's fp32 checkpoint, written by its training job (training run `3e8bb10357ba48f09fb9f188b7ad020e`), by its exact GCS generation, and checks its SHA-256 against `source_checkpoint_sha256` of `CONTROL` in `demo_students.py`:

| Student | Object in `gs://tsm-machledata-anonymizer-training` | Generation | SHA-256 |
| --- | --- | --- | --- |
| Delivered | `pipeline/outputs/7cc08848d4cfb9ace56eb784950ce5b0/model.tar.gz` | `1796316436668573` | `a551e7b5…` |
| Control | `pipeline/outputs/2046728e83a5557051cec2b618f63bcd/model.tar.gz` | `1796316536068179` | `45cd092b…` |

The export, quantization and packing are the committed ones (`export_student.py` now accepts either demo student's checkpoint; the graph outputs logits and does not depend on a cutoff).

**Why the web archive uses 0.40, not the control's 0.65.** The desktop gate scores the control at its own operating point, 0.65, because the desktop app applies the cutoff of the archive it installs. The page does not: `web/browser/worker.js` builds the detector with `THRESHOLD` from `web/browser/src/model.js` (0.40), whatever the archive's manifest says, and `web/hosting.mjs` refuses to stage an archive whose manifest names another cutoff. A web verdict at 0.65 would judge a detector the site cannot serve, and a PASS could not be released. So every web archive is exported with `WEB_THRESHOLD` = 0.40 in `web_delivery.py`, and the native score and the Chrome parity check run at that cutoff, the one the site would serve. The choice follows from the page's code and was made before the control was scored. For the record only, the same `model.onnx` repacked at 0.65 and scored natively at `basic` on the same laptop protected 909/1,080 entities (character precision 11,578/12,097): it would also fail, on recall instead of precision.

**The local run of the job steps** (an Apple silicon laptop, 9 December 2026, no MLflow write). The export took 23 seconds and gave the archive `9a44e961ef16cb0f04df7e02334b1c47b4c34e7524947ad80aa603794e023447` (135,589,086 bytes, unpacked 154,729,299 bytes). Native ONNX Runtime 1.32.0 at `basic` scored it and the web champion `de0e0f83…` (fetched from the registry by SHA-256) in the same process:

| Check | Control (challenger) | Web champion | Result |
| --- | --- | --- | --- |
| Recall on T2-dev | 973/1,080 | 952/1,080 | PASS |
| Character precision | 12,173/12,965 | 12,019/12,688 | FAIL |
| Size | 154,729,299 bytes | | PASS (≤ 155,555,553) |
| Browser parity | 105/105 texts, largest score difference 4.4e-6, ONNX Runtime Web 1.31.1 in Chrome 158 | | PASS |

Under `WEB_RULE` this is **FAIL**. A CI export on the hosted x86_64 runner is a new artifact with its own counts; its verdict is the one recorded.

**What the verdict does.** On FAIL nothing is registered and the site keeps its champion. The expected web verdict of each scenario (`web_verdict` in `demo_publish.py`: PASS for the delivered student, FAIL for the control) is reported in the Summary and in `web-gate.json` (`expected_verdict`, `expectation_differences`), never used to decide: a genuine control PASS would go through `publish-web` like any other, whose publisher accepts the control's training run and checkpoint and refuses a gate run that mixes the two students' tags. The web gate's identity needs read access to the control's checkpoint: `scripts/deploy/operator/champion-web-control.sh setup` ([setup](gcp-setup.md#automatic-promotion-and-rollback)).

### A browser runtime change on main

When **Deploy code** stages a site, it compares `web/browser/src/`, `worker.js`, the npm manifest and lock, and `tokenizer_config.json` with the commit that gated the served web champion. If they differ, the site job starts **Demo gate and publish** with `check-web-runtime` at the head of `main`. No one needs to move `DEMO_REV` or publish a student again.

The web gate fetches the champion's registered generation. It scores those same bytes twice on frozen T2-dev, once on each side of the comparison. The usual recall, character precision and size checks apply. Headless Chrome must agree with native ONNX Runtime on all 105 texts.

The parity page starts ONNX Runtime itself. To check the site's own startup and masking, the gate also stages the champion with `web/stage-hosting.mjs` at the deploy commit. In a fresh Chrome profile, `web/e2e/worker-smoke.mjs` loads the model through the page and sends the invented `short-en` prompt. The worker must run the model. The message received by the local stand-in for `/api/answer` must match the Python engine's mask using the native predictions for that prompt.

Actions keeps the scores, parity, worker result, verdict, commit, archive SHA-256, run ID and attempt in `web-runtime-evidence/web-runtime.json`. The texts stay on the runner. The deploy checks that evidence before staging for release. A different run attempt, commit or champion, a missing result or a FAIL stops the deploy. The registered version keeps its original gate. Until a model publication uses the new runtime, each site deploy that differs from that gate checks the pair again.

## Web channel results against the SMART goals

### The rules, 10 December 2026

The web app (https://poyamask.web.app) is now what people use. The project reports its SMART results for the desktop app (PyTorch int8). These rules say how we measure the web channel beside it. They are written and committed before any teacher export, browser load or score. The desktop verdicts of [final-results.md](final-results.md) do not change. No limit, threshold or text set moves after a number is seen. Every result is published as it comes, pass or fail.

**The served web model.** `pii-student-web` v3: archive SHA-256 `e3f3bf688b0679dcb5004ab6d413917e6a8386211e1339e8d0905deac9af083f`, `model.onnx` SHA-256 `45936eba2081f40a2ec3f82be0e50771ec35cfa7d3c718c37a89e53f42da4c61`, `tokenizer.json` `71890934…`, `tokenizer_config.json` `233beed1…`, `labels.json` `54c1110d…` (the values of NoeBerdoz/poyamask#198). We take the four files from `https://poyamask.web.app/models/<archive SHA-256>/` and check each SHA-256 before use.

**The teacher.** The O3 size reference of 1,244,444,426 bytes is GLiNER2-PII as published (`1cb4166`, digest `8ba9ef93…`, [final-results.md](final-results.md#earlier-measurement-gliner2-pii-as-published)). The O3 speed ratio of the desktop app was measured against our own fp32 teacher, teacher v2 run 2 (`v2-aug-run2-e1`, archive SHA-256 `425c8d1aee865a906ff309ea766fa7ce51443ce4bd8d0e2a193694f40476b712`, 1,244,445,146 bytes, the same architecture and 720 bytes larger), at 518.62 ms p95 ([o3-reference-timing.json](../results/o3/o3-reference-timing.json)). The web ratio uses the same teacher as the desktop ratio, so the two ratios can be compared: teacher v2 run 2, with ordered `POLICY31` and the cutoff of 0.40 of its operating point. It is exported to one ONNX graph in fp32 by the student's export path (`scripts/onnx/export_student.py`), with the same inputs, outputs, opset and factorized span scorer, its full vocabulary, no quantization and no other change. Before any timing, the teacher graph must pass the student's fp32 parity check (`scripts/onnx/parity.py`, 25 texts): labelled spans at 0.40 identical on every text.

**Web O3 speed.** In Chromium with ONNX Runtime Web 1.31.1 (WebAssembly, 4 threads), on the reference laptop (the i5-1130G7), with the 30 latency texts of `src/pii_pseudonymizer/latency_ids.txt` and the protocol of NoeBerdoz/poyamask#198 (the page's `?bench=` mode: 5 warm-up calls in total, then 10 timed calls per text, so 300 calls). The served web student and the fp32 teacher graph are timed in the same session on that laptop, each in a fresh browser profile, student first. The web student passes if its p95 is at most two thirds of the teacher's p95 in that session, compared as exact numbers, equality passes. The timing of NoeBerdoz/poyamask#201 (682.2 ms p95) stays on record beside it.

**Fallback, written now.** If the teacher graph cannot load or run in the browser on the reference laptop (out of memory, or a size limit of ONNX Runtime Web), we time both models with native ONNX Runtime 1.32.0 (the version pinned in the `web-export` group of `uv.lock`) at the graph optimization level `basic`, the float path the web gate scores, on the i5-1130G7: the same 30 texts, 5 warm-up calls, 10 timed calls per text, 4 intra-op threads. We report that ratio with the same two-thirds limit, labelled as native ONNX Runtime and not the browser. Timings on an Apple silicon laptop are informative only and decide nothing.

**Web O1.** The served web model is scored alone with the frozen evaluator (`python -m pii_pseudonymizer.evaluate onnx-student`, native ONNX Runtime 1.32.0 at `basic`, the scoring proxy of the [browser-port amendment](#the-browser-port-amendment-7-december-2026)) against the O1 floors of the desktop student, as exact fractions, equality passes:

- T1 (OpenPII-1M, SHA-256 `435e3d8321c53f8a5dc1c506eb9c096bfbd3227df3ff7a873f5012c4dbc6ffca`): recall at least 95/100 of teacher v1's 7,211/7,275, and at least the published floor of 5,867/7,275. Both counts come from the final evaluation ([final-evaluation.json](../results/t2-final/final-evaluation.json)) and are not measured again.
- **T2-final stays closed.** It served once, for the final evaluation of 7 December 2026 (README: "Never pull it, read it or train on it"; [distillation.md](distillation.md): "T2-final is read once at the end"; [smart-goals.md](smart-goals.md#models-and-test-sets): "we run the final test only on the selected models"). The web model was not one of them, so it is not scored on T2-final, and the T2-final lines of O1 (published floor, Swiss recall with the regex) and O2 (character precision) have no web result.

This is reporting only. No choice, no model, no threshold and no release depends on it.

### The results, 10 December 2026

All of this ran on an Apple silicon laptop, after the rules above were committed (`a827a6f`).

**The teacher graph.** `scripts/onnx/export_student.py` now also takes the teacher v2 run 2 archive and recognises it by its SHA-256 (`425c8d1a…`). It writes `teacher-fp32.onnx` through the same graph code as the student, prompted with ordered `POLICY31`, and a `labels.json` with the same bytes as the student's.

| Teacher export | Value |
|---|---|
| `teacher-fp32.onnx` | 1,226,300,636 bytes, SHA-256 `cb5b446e6cc22f2653b8bb9a688f37b3a0efc9db5c58a24969a7e562f13f83f4` (two exports, same bytes) |
| Model digest without stack traces (`scripts/onnx/graph_digest.py`) | `1e851bef76a50490634fe90aed6362fb08108a528c93d6621e7f2905d5231663` |
| Export manifest | [teacher-onnx-export.json](../results/browser/teacher-onnx-export.json) (a later export, `4fdd838e…`, same digest) |
| `tokenizer.json` (full vocabulary) | 16,020,604 bytes, `f6df10ec83bea993035b2dd7c39345a3d4fcf23421c2adb6cb4ffc1e6d1bc4b5` |
| `tokenizer_config.json`, `labels.json` | `233beed1…`, `54c1110d…`, the same files as the served student's |
| First GRU instance after 1, 2, 4 or 20 steps | identical (difference 0.0) |

The `.onnx` bytes depend on where the export runs: `torch.onnx.export` writes a stack trace into each node (`pkg.torch.onnx.stack_trace`), with the absolute paths of the Python files and their line numbers. The digest removes only that metadata entry and hashes the rest of the model as ONNX serializes it deterministically, IR version, producer, opsets, other metadata, nodes, weights, types and shapes included. So an export from another folder gives the same digest, while an export with another producer version or IR version gives another one. The student path is unchanged: the script before and after this change exports the delivered student to the same digest (`9c9e046f…`). The two files differ only in their stack traces, which name other script paths and line numbers (a copy of the old script against `scripts/onnx/export_student.py`); with those values cleared, the two serialized models are identical, all 561 nodes included.

**Teacher parity with PyTorch** (`scripts/onnx/parity.py`, the 25 texts of phase 1, cutoff 0.40, on the timed file `cb5b446e…` from source archive `425c8d1a…`, both named in the record). Full numbers: [teacher-onnx-parity.json](../results/browser/teacher-onnx-parity.json).

| Check | Result |
|---|---|
| Token ids and gather positions | identical on 25/25 texts (28 chunks) |
| Count logits | largest difference 5.7e-5; the predicted count is the same everywhere |
| Span scores after the sigmoid | largest difference 2.0e-5 |
| Span logits | largest difference 3.7e-3 (relative 9.7e-5); 3.5e-4 where \|logit\| ≤ 10 |
| Labelled spans at 0.40 with `POLICY31` | **identical on 25/25 texts, 399 spans**, including 8 candidates within 0.01 of the threshold |
| Masked text of `engine.mask()` | identical on 25/25 texts |

**The teacher in the browser, on an Apple silicon laptop** (informative only, it decides nothing). Headless Chrome 158, ONNX Runtime Web 1.31.1 (WebAssembly, 4 threads, `crossOriginIsolated`), the page's `?bench=approved` mode with a copy of the page whose `src/approved.js` names the model's files (`scripts/onnx/bench_approved.py`). 30 texts, 5 warm-up calls, 300 timed calls each. Student first, then the teacher, each in a fresh profile. The one-minute load average was 17.5 when the student started and 7.3 when the teacher started. The starting conditions differed, so other work on the laptop may have changed either timing; the records cannot say by how much or in which direction. Summary: [web-o3-mac.json](../results/browser/web-o3-mac.json).

| Model | Session start | p50 (ms) | p95 (ms) | Page memory after the timing | Largest sum of resident memory of the profile's Chrome processes, sampled once a second |
|---|---:|---:|---:|---:|---:|
| Served web student (`45936eba…`) | 0.25 s | 236.0 | 366.1 | 505 MB | 2.2 GB |
| fp32 teacher (`cb5b446e…`) | 0.90 s | 352.4 | 562.6 | 3,308 MB | 7.3 GB |

The teacher loads and runs in the browser on this laptop. Two memory observations, both from this laptop only: `performance.measureUserAgentSpecificMemory()` reported 3,308 MB for the page after the timing, and the summed resident memory of all Chrome processes of the profile reached 7.3 GB at the largest of the once-a-second samples. Neither measures the WebAssembly heap by itself, and neither says whether the 16 GB i5-1130G7 with Linux has enough memory: that stays open until the i5 runs the teacher. On this laptop the student's p95 is 0.65 times the teacher's (limit 2/3). This ratio does not count: the web O3 verdict comes from the i5-1130G7 only (rule above). The raw records are [browser-latency-mac-web-student.json](../results/browser/browser-latency-mac-web-student.json) and [browser-latency-mac-teacher-fp32.json](../results/browser/browser-latency-mac-teacher-fp32.json).

**Web O3 speed on the reference laptop, in the browser.** Measured on 10 December 2026 in Chrome 159.0.8154.58 (Chromium) on the i5-1130G7, ONNX Runtime Web 1.31.1 (WebAssembly, 4 threads), the 30 texts (SHA-256 `5fe0944c…`), 5 warm-up calls and 300 timed calls each, student first, each in a fresh profile. Served web student (`45936eba…`): p95 587.375999999966 ms. fp32 teacher (`model.onnx` `38affe2692f4d5f20cf6bcd8ef7794dd2d885d0b6d22770b38c350757aa1a6d4`, model digest `d18a6ea9ef57fe046e1e4b5636385270b35ddbcdad2bffaf9565838e77868c49`, parity 25/25 in [the parity record](../results/browser/teacher-onnx-parity-i5-1130G7.json)): p95 1535.9377499998313 ms. Limit, two thirds of the teacher's p95: 1023.958499999887533333333333 ms. Ratio 0.3824217485376803288733402813: **PASS**, O3 speed holds for the web app on the reference laptop. Memory of the teacher's page after the timing: 3307952305 bytes. System memory used (`free -m`): 8241 MiB at 17:50:56 (Timing… 30 of 300 calls) and 8288 MiB at 17:52:55 (Timing… 150 of 300 calls). Records: [student](../results/browser/browser-latency-i5-1130G7-web-student-2.json), [teacher](../results/browser/browser-latency-i5-1130G7-teacher-fp32.json), [export](../results/browser/teacher-onnx-export-i5-1130G7.json).

**Web O1 on T1** (native ONNX Runtime 1.32.0 at `basic`, 4 threads). The four files the site serves were downloaded and checked against the SHA-256 of the rules. The served archive itself is not public, so `onnx_student.build_archive` packed the served `model.onnx`, `tokenizer.json` and `labels.json` with a generated manifest (`onnx-student.json`, variant `weight-only-per-channel`, cutoff 0.40) as archive `7074d4ce…`. The scored path does not read the fourth file, `tokenizer_config.json`; it was checked separately (`233beed1…`). T1 was rebuilt with its SHA-256 `435e3d83…`. Records: [web-o1-t1-verdict.json](../results/browser/web-o1-t1-verdict.json), [web-o1-t1/results.csv](../results/browser/web-o1-t1/results.csv).

| Model on T1 | Strict recall | Character precision |
|---|---:|---:|
| Served web student (ONNX, `basic`) | 7,164/7,275 (98.5 %) | 71,453/71,981 (99.3 %) |
| Delivered desktop student (PyTorch int8, final evaluation) | 7,158/7,275 (98.4 %) | 71,382/71,872 (99.3 %) |

| Rule on T1 | Measured | Floor | Verdict |
|---|---:|---:|---|
| O1 teacher v1 retention, model only | 7,164/7,211 | 95/100 | PASS |
| O1 published recall, model only | 7,164/7,275 | 5,867/7,275 | PASS |

**T2-final: closed** by the rule above. The web channel has no T2-final result, so no web verdict for O1's T2-final lines or for O2's character precision.

The evaluator takes the level as `--graph-optimization basic` (default `all`, as before):

```sh
uv run --group web-export python -m pii_pseudonymizer.evaluate onnx-student \
  data/test/t1-openpii-1m.jsonl results/browser/web-o1-t1 \
  --model-file <archive of the served files> --graph-optimization basic
```

## The live demonstration

The [Poyamask demo](https://poyamask.web.app) is the desktop app's own page
(`src/pii_pseudonymizer/web/`), served by Firebase Hosting with the runtime and
model files. One extra script, `web/live/browser-api.js`, loads before the page's
`app.js` and answers its local `/api/` calls in the browser, with the JSON and the
NDJSON events of `app.py` and `chat.py`: model status and installation, messages,
conversations (kept in the tab), metrics and the feedback preview. Only
`POST /api/answer` leaves the page with content: Hosting forwards it to the public Cloud Run
service on the same origin. After each message, `web/live/timings.js` also sends
`POST /api/timings` to the same service, with two times in milliseconds and the
first 12 characters of the model archive's SHA-256, for Sentry (below). A thumb under an
answer goes to the same service, `POST /api/feedback`, with its comment pseudonymized in the
page first (`web/live/feedback.js`), and the service stores it for the project team
([architecture.md](architecture.md#monitoring)). The service calls Gemini 3.5 Flash-Lite first and
Gemini 3.1 Flash-Lite as its free-tier fallback. The Gemini key stays on the server.

The browser version reads PDF, DOCX, TXT and CSV attachments like the desktop app.
DOCX files are unzipped and read in the page without a library, and PDF files are
read by pdf.js and its CMaps, served from the same origin and loaded only when a PDF
is attached (`web/browser/test/files-parity.mjs` compares both with `files.read_text`).
Both readers give the text in NFC, and both read an embedded TrueType font flagged
symbolic, with no MacRoman, MacExpert or WinAnsi base encoding, as WinAnsiEncoding, the
way Windows writes it (`web/stage-hosting.mjs` patches the one line of pdf.js that read it
as MacRoman, in a worker pinned by SHA-256 before and after the patch).
A file with more than 2,000,000 characters of text, a PDF with more than 500 pages or
one that takes more than 30 seconds is refused with a message.
It differs from the desktop app in three places. It keeps no
local copy of the feedback. Like the desktop app, it sends the thumb, its reasons and the
comment to the project team, through the public backend, and it masks the comment in the
page before sending it, as its preview shows. Pilot hides CPU and shows the size of the model
engine's WebAssembly memory in decimal MB, including unused space. The worker
reads the shared buffer once after loading and again after each request. The
card stays hidden until a reading is available. This figure excludes the rest
of the page and differs from the page estimate in the timing tables above.
Conversations are gone when the tab is reloaded.

- Anyone can open the demo without an access code. There is no per-IP limit.
  The endpoint accepts up to 14,000 characters and does not log prompts or answers.
- The browser sends only the masked text. The original prompt and placeholder
  mapping stay in the browser, which restores the values in Gemini's answer.
- On 429 or 503, the service retries twice with short backoff, then moves to the
  next model if the current one is still busy. If all configured models remain
  busy, the service returns 429 and the page shows “Busy, please retry in a few
  seconds”. A temporary upstream timeout can also be retried within the same
  request budget.
- Sentry gets the times of the browser version from the backend, never from the page:
  the page loads no Sentry script and sends no text, file name, placeholder or value
  to `/api/timings`. The backend checks each body strictly and records the metrics
  `pseudonymization_time` and `full_response_time` with `channel=web`, like the
  desktop app's with `channel=desktop` ([monitoring](architecture.md#monitoring)).
  The browsers report these times themselves, so a visitor can send made-up numbers.
  The request is never awaited, so a lost report changes nothing in the chat.
  With `SENTRY_DSN` unset on the service, the times are checked and dropped.
- The model URL includes the [PASS archive's SHA-256](../results/browser/onnx-gate-t2dev-2-browser.json).
  The worker checks the SHA-256 of every file before loading it, including files
  from the browser's cache, and refuses a file that differs by one byte.

The workflow deploys the site (see [The web delivery](#the-web-delivery-8-december-2026)).
To stage it by hand, install the pinned browser dependencies from
`web/browser/package-lock.json` and run this command from the repository root:

```sh
node web/stage-hosting.mjs <ONNX archive.tar.gz> [--sha256 <archive SHA-256>]
```

Without `--sha256`, the archive must be the one named in `web/browser/src/approved.js`.
The staging command checks the archive's SHA-256 and every file against its manifest,
copies the desktop app's page to `/static/`, adds the browser API script to its
`index.html`, copies the worker, the JavaScript engine and the model files to
`web/.hosting`, and writes the hosted `src/approved.js` for that archive.
`node web/deploy-hosting.mjs --publication <record.json> --dry-run` checks the staged
folder against a publication record without sending anything. `node --test
web/test/hosting.test.mjs` tests both refusals. The backend
container uses `PII_BACKEND_PUBLIC=1` to serve the public route. The public service
must be reachable by Hosting, with `LLM_BASE_URL`, `LLM_MODEL` and `LLM_API_KEY`
configured on Cloud Run, and `SENTRY_DSN` to send its times and errors to Sentry.
`PII_WEB_MODEL_PREFIXES` lists the 12-character SHA-256 prefixes of the model archives
the page may serve. Its default is the archive committed in `web/browser/src/approved.js`
(read through `src/model.js`), and any other prefix is reported as `model=unknown`. A
deploy of a new web archive by the workflow serves another SHA-256, so add its prefix
(from the run's **Web deployment** Summary) to `PII_WEB_MODEL_PREFIXES` on the public
service to keep its Sentry times labelled.
Set `LLM_MODELS` to the comma-separated public
model order, for example `gemini-3.5-flash-lite,gemini-3.1-flash-lite`. When
`LLM_MODELS` is empty or unset, the public route uses `LLM_MODEL`.

### End-to-end tests

`web/e2e/app.e2e.mjs` runs the web app in headless Chrome, driven through the Chrome
DevTools Protocol with Node's standard library only. `web/e2e/stage.mjs` stages the site
with `web/stage-hosting.mjs` and the model files the live site serves: it reads the pins of
`https://poyamask.web.app/src/approved.js`, downloads the four files under `/models/<archive
SHA-256>/` (or takes them from its cache), checks each size and SHA-256 and packs them again
as an archive, so the staged `src/approved.js` names that new archive SHA-256. The site is
served on 127.0.0.1 with the headers of `web/firebase.json`, and `/api/answer` is a scripted
local stand-in that answers with Markdown and with placeholders in bold, in lists, side by
side, repeated and at line starts. No prompt leaves the machine.

The scenarios: no model on the first visit (Send points at the model card and sends nothing), a corrupted model download
refused, the install with its progress after a first byte held for 11.5 s (the waiting state, then
the percentage), a typed prompt with names and an AVS number, a TXT,
CSV, DOCX and PDF attachment (a name split across two PDF lines, accents, punctuation, two
names side by side), the PDF with the split name and a file with the same name on one line
(one placeholder for both, kept in the next message), a reload that loads the stored model, the light and dark themes, a
390 × 844 phone viewport and a console without errors or CSP violations. Each message checks
that only placeholders reach `/api/answer`, that the answer comes back with the values in
place, that each restored value sits on the line of its neighbours unless the answer breaks
the line there, and that no raw `**` or `__` remains. A check marked `knownFailure()` is a
bug of main (none today): it is reported as TODO until it passes, and its marker is then
removed.
The **Web end-to-end** workflow (`.github/workflows/web-e2e.yml`) runs them on every pull
request and push to main that touches `web/` or `src/pii_pseudonymizer/web/`, and uploads a
screenshot of each scenario when one fails. To run them locally, from the repository root:

```sh
(cd web/browser && npm ci --ignore-scripts)
node web/e2e/stage.mjs            # --offline reuses the files in .pipeline/e2e/model
node --test web/e2e/app.e2e.mjs   # CHROME_PATH=<binary> picks the browser
```

`uv run python web/e2e/make_fixtures.py web/e2e/fixtures` writes the attachments, and
`values.json` lists, per file, the invented values that must not be sent.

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

6. **ONNX detector in Python.** Move the shell to `src/pii_pseudonymizer/`, add the detector to `evaluate.py`, and add `onnxruntime` to the project's dependencies (owner's yes).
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
11. **Backend.** A public Cloud Run service with the Gemini key on the server, reached through a same-origin Hosting rewrite.
    *Done when:* a masked prompt gets an answer and the page restores it.
12. **Access and limits.** Public access, a maximum prompt length, and short retries on Gemini 429 or 503.
    *Done when:* an oversized prompt is refused, exhausted retries show the busy message, and the logs contain no prompt.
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

`npm ci` installs the exact versions of `package-lock.json`. Open `http://localhost:8731/?bench=int8` (or `fp32`) to time the 30 texts: the page posts its timings, never a text, to `serve.mjs --bench-out <file>`. For Firefox, open the same address with a fresh profile.

## Reproduce phase 3

Same environment, from the repository root, with T2-val, the public validation set, T2-dev and the champion archive pulled through their DVC pointers. Each command refuses to overwrite its output.

```sh
P=.venv-onnx/bin/python O=.pipeline/onnx
CKPT=a551e7b500eb9b05346356d81f684947b70d45db2b7a7a4ab1a7b107f05bfd3a
FP32=faf215a2b5ba92eaf759dc41b78213d9748de705596f6f3b2bdf839dddae74d4
export HF_HUB_OFFLINE=1
for V in per-tensor per-channel; do
  F=$([ $V = per-channel ] && echo --per-channel)
  $P scripts/onnx/quantize_student.py $O/student-fp32.onnx .pipeline/fp32 $O/$V.onnx $F
  $P -m pii_pseudonymizer.onnx_gate package $O/$V.onnx .pipeline/fp32/tokenizer.json \
    .pipeline/fp32/labels.json $O/student-int8-$V.tar.gz --variant $V \
    --source-checkpoint-sha256 $CKPT --fp32-onnx-sha256 $FP32
done
$P -m pii_pseudonymizer.onnx_gate choose --variant per-tensor=$O/student-int8-per-tensor.tar.gz \
  --variant per-channel=$O/student-int8-per-channel.tar.gz --out <new choice file>
$P -m pii_pseudonymizer.onnx_gate score $O/student-int8-per-channel.tar.gz \
  --choice results/browser/onnx-variant-choice.json --out <new verdict file>
```

The second candidate uses the same commands with `--weight-only` on `quantize_student.py`, the variants `weight-only-per-tensor` and `weight-only-per-channel`, and `choose --candidate weight-only`; its choice file is `results/browser/onnx-variant-choice-2.json`.

Under the [browser-port amendment](#the-browser-port-amendment-7-december-2026), the second candidate is scored once, using native `basic` with committed browser parity:

```sh
$P -m pii_pseudonymizer.onnx_gate score $O/student-int8-weight-only-per-channel.tar.gz \
  --choice results/browser/onnx-variant-choice-2.json \
  --out results/browser/onnx-gate-t2dev-2-browser.json \
  --rule browser-equivalence --graph-optimization basic
```

The web delivery of the workflow runs these steps from the repository root, with the fp32 checkpoint in `.pipeline/web/source.tar.gz` and T2-dev pulled. Locally, any Python with the `web-export` group of `uv.lock` (or the `.venv-onnx` above, which has the same versions) works. The commands below export the delivered student. For the control, put the control's checkpoint in `.pipeline/web/source.tar.gz` and use `--scenario publish-control-student`:

```sh
python -m pii_pseudonymizer.web_delivery export --scenario publish-delivered-student
python -m pii_pseudonymizer.web_delivery score
python -m pii_pseudonymizer.web_delivery parity-reference
digest=$(python3 -c 'import json; print(json.load(open(".pipeline/web/export.json"))["archive_sha256"])')
node web/browser/test/browser-parity.mjs --archive .pipeline/web/student-web.tar.gz \
  --sha256 "$digest" --reference .pipeline/web/native-reference.json \
  --out .pipeline/web/browser-parity.json
```

`record`, `publish` and `fetch-published` need the MLflow and GCS credentials of the workflow.

The two archives rebuild to the SHA-256 values above. The tests (`tests/test_onnx_student.py`, `tests/test_onnx_gate.py`) use small fixtures; the ones that need `onnx` and `onnxruntime` skip in the project environment.

## Considered and set aside: Rust with candle

The first study planned the whole pipeline in Rust with candle, compiled to WebAssembly. A check of candle 0.11 found three problems. Its DeBERTa-v2 model ([`debertav2.rs`](https://github.com/huggingface/candle/blob/0.11.0/candle-transformers/src/models/debertav2.rs)) is float only, so the 8-bit encoder would be a port of about 1,200 lines. Its quantized embedding expands the whole table to float when it loads, about 254 MB for our vocabulary. Its 8-bit matrix product is built for one token at a time, for language models, and runs on one thread. We estimated 6 to 12 days and several seconds per text, against 2 to 4 days for ORT Web. We would reconsider it only if candle gains a quantized DeBERTa with fast kernels.
