# Detection in the browser (bonus)

Issue NoeBerdoz/tsm-machledata-anonymizer#148 asks for a web page that finds the personal data in the visitor's browser. The page downloads the approved model, checks it, and runs it on the visitor's machine. Only the masked text goes to our backend, as in the app today.

**The goal for the final talk.** At the end of the talk, the class and the teacher open a link to our web page and our backend, hosted on a server of the project owner, and try the model themselves. Until the browser model passes the release gate, the page says "prototype" and the demonstration uses invented data only.

**Status, 7 December 2026.** Phase 1 is done: the delivered student runs as one ONNX file, and its fp32 version gives exactly the same spans as Python. A first int8 file fits the O3 size limit. Phase 3 steps 6 and 7 are done: the ONNX detector is in the package, and the int8 variant was chosen on validation and frozen (below). Nothing runs in a browser yet.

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

## The int8 plan

1. **Choose on validation, then freeze.** Before T2-dev is read with an ONNX file, compare at most two int8 variants on T2-val and the public validation set: this one, and the same with per-channel weights if it loses recall. Lock one file and write its SHA-256 here.
2. **Score it in the gate.** The browser file is a new artifact. It gets one SHA-256 over the `.onnx` file, `tokenizer.json` and `labels.json`. It is scored on T2-dev and paired against the champion in the same release job, on the same runner, with the same five checks as the app. It gets an MLflow record only if it passes.
3. **Prove that the browser runs the scored path.** The page must give the same spans as the Python ONNX detector on the 100 T2-dev texts, or list each difference with its probabilities.

Until step 2 passes, the page is a prototype and is never used on real data.

## Results of phase 3

### Step 6: the ONNX detector

`pii_anonymizer.onnx_student` holds the shell (moved from `scripts/onnx/onnx_shell.py`, which now only imports it) and `OnnxDetector`. The detector scores a whole text like `Gliner2Detector.detect`, the path the gate scores for the PyTorch student: GLiNER2's long-text windows of 384 words with 64 shared, one graph call per window, and for a text of several windows GLiNER2's own merge function. The browser cuts texts into the engine's chunks first, and each chunk is one window.

The model ships as one archive: `model.onnx`, `tokenizer.json`, `labels.json` and a manifest `onnx-student.json` (variant, threshold, ordered `POLICY31`, source checkpoint, fp32 graph and the SHA-256 of each file). `python -m pii_anonymizer.onnx_gate package` writes it reproducibly: two builds give the same SHA-256. The loader checks the archive's SHA-256, then every file against the manifest. `python -m pii_anonymizer.evaluate onnx-student <set> <out> --model-file <archive>` writes the counts, the runtime (`onnxruntime 1.32.0 …`) and the archive's SHA-256.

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

## The VPS demonstration

The page, the model files and the backend will run on a server of the project owner. The details of the server come later. Nothing is deployed before the owner says so.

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

## Considered and set aside: Rust with candle

The first study planned the whole pipeline in Rust with candle, compiled to WebAssembly. A check of candle 0.11 found three problems. Its DeBERTa-v2 model ([`debertav2.rs`](https://github.com/huggingface/candle/blob/0.11.0/candle-transformers/src/models/debertav2.rs)) is float only, so the 8-bit encoder would be a port of about 1,200 lines. Its quantized embedding expands the whole table to float when it loads, about 254 MB for our vocabulary. Its 8-bit matrix product is built for one token at a time, for language models, and runs on one thread. We estimated 6 to 12 days and several seconds per text, against 2 to 4 days for ORT Web. We would reconsider it only if candle gains a quantized DeBERTa with fast kernels.
