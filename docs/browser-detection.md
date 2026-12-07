# Detection in the browser (bonus)

Issue NoeBerdoz/tsm-machledata-anonymizer#148 asks for a web page that finds the personal data in the visitor's browser. The page downloads the approved model, checks it, and runs it on the visitor's machine. Only the masked text goes to our backend, as in the app today.

This page records the choices and the plan. Nothing here is built yet.

## The decision

**We use [candle](https://github.com/huggingface/candle), compiled to WebAssembly, for the whole pipeline.** The tokenizer, the label prompts, the encoder, the GLiNER2 heads, the span decoding, the threshold and the app's placeholder rules are all typed Rust in one crate. The page is a thin HTML and JavaScript shell around it.

What decided it:

1. **candle already has our encoder.** `candle-transformers` 0.11 has a DeBERTa-v2 model ([`debertav2.rs`](https://github.com/huggingface/candle/blob/0.11.0/candle-transformers/src/models/debertav2.rs)) with everything our student's config uses: disentangled attention with `c2p` and `p2c`, `share_att_key`, log-bucket relative positions (`position_buckets` 256), and layer norm on the relative embeddings. Its weight names are the Hugging Face names, so our encoder weights load without renaming. The other options would need us to write this attention ourselves, or to export it to ONNX first.
2. **Int8 runs on the CPU in WebAssembly.** candle's quantized matrix product has WebAssembly SIMD kernels for its 8-bit format `Q8_0` ([`simd128.rs`](https://github.com/huggingface/candle/blob/0.11.0/candle-core/src/quantized/simd128.rs)). The heads are small and also run in candle.
3. **The tokenizer compiles to WebAssembly.** The [`tokenizers`](https://github.com/huggingface/tokenizers) crate (0.23) reads our `tokenizer.json` as it is. For WebAssembly it is built without default features and with `unstable_wasm`, which replaces the C regex library with `fancy-regex`. candle's own BERT example in the browser does the same ([Cargo.toml](https://github.com/huggingface/candle/blob/0.11.0/candle-wasm-examples/bert/Cargo.toml)).
4. **One language, one file.** Everything that decides a span is Rust, so the same code runs natively for the gate and in the browser for the visitor.

What we give up: **candle has no WebGPU backend** (its backends in 0.11 are CPU, CUDA and Metal). The page runs on the CPU, single-threaded at first. If the measured time per text is too slow, the fallback is to run only the encoder with tract and its WebGPU backend, and keep the rest of the crate (see below). The crate keeps the encoder behind one function so that this swap stays small.

### The options we compared

| | candle | tract | burn |
|---|---|---|---|
| DeBERTa-v2 disentangled attention | Built in (`debertav2.rs`) | Through an ONNX export of the encoder | Not built in: we would write it |
| How the weights get in | safetensors or GGUF, Hugging Face names | ONNX or NNEF | safetensors or PyTorch import into a model we write, or ONNX converted to Rust code |
| 8-bit in WebAssembly | `Q8_0` weights with SIMD kernels, activations quantized in blocks of 32 | ONNX `DynamicQuantizeLinear`, `MatMulInteger`, `QLinearMatMul`, with int8 kernels for WebAssembly | Quantization exists, not checked on our model |
| WebGPU | No | Yes (`tract-wgpu` 0.23) | Yes (CubeCL WebGPU backend) |
| Tokenizer | `tokenizers` crate, same as the others | same | same |
| Maturity | Hugging Face, many models, browser examples in the repository | Sonos, in production, browser demos | Active, but no ready DeBERTa |

Sources: candle [0.11.0 source](https://github.com/huggingface/candle/tree/0.11.0) (crates.io has 0.11.1, which has no tag yet), tract [README](https://github.com/sonos/tract) and [ONNX ops at v0.23.11](https://github.com/sonos/tract/tree/v0.23.11/onnx/src/ops), burn [README](https://github.com/tracel-ai/burn). ONNX Runtime Web was left out by the project owner's choice: it would put the GLiNER2 logic in JavaScript.

## The model artifact

**This is a new artifact.** It has new weights on disk, a new 8-bit scheme and new code that runs it. It must be scored on T2-dev and pass the release gate, paired against the champion in the same job, before anyone uses it. Until then the page may only say "prototype".

The export path:

1. Start from the **fp32 checkpoint** of the delivered student, SHA-256 `a551e7b5…3bfd3a`, from its training run ([gcp-setup.md](gcp-setup.md)). We do not start from the int8 state dict: it is PyTorch's own packed format, and quantizing its values again would round twice.
2. A Python script writes the fp32 weights to one safetensors file, with the Hugging Face names for the encoder and GLiNER2's names for the heads, plus the configs and the reference outputs used for parity.
3. A native Rust command converts it to one GGUF file: every 2-D weight in `Q8_0`, the biases, layer norms and relative embeddings in f32. The unused classification head is dropped.
4. The page downloads this GGUF file and `tokenizer.json`.

Sizes, from the parameter count of the student (136,119,573 parameters):

| Form | Bytes |
|---|---|
| Delivered int8 folder today | 154,172,538 |
| fp32 safetensors (export step only) | about 545 MB |
| `Q8_0` GGUF without the classification head | about 143.6 MB |
| plus `tokenizer.json` | 5.2 MB |
| Download, gzip on the wire (estimate) | about 125 MB |

The `Q8_0` file stays under the O3 limit of 155,555,553 bytes. A 4-bit file (about 80 MB) is possible later, as another new artifact with its own gate.

Two numeric choices are fixed before T2-dev is read. The prompts stay `POLICY31` in order, and the threshold stays 0.40. Our int8 student keeps float activations in the six feed-forward output projections because one outlier erased small values ([baselines.md](baselines.md#why-we-changed-the-int8-policy-2026-11-18)). `Q8_0` quantizes activations in blocks of 32, so one outlier only affects its own block. We compare two variants on T2-val and the public validation set: all weights in `Q8_0`, and the same with those six projections kept in f32. We lock one of them before scoring T2-dev, by agreement with the fp32 student.

## Parity with Python

The Rust pipeline must give the same spans as Python on the same texts. We check it stage by stage, on the 100 T2-dev texts, with the fp32 weights first, so that a difference points to code and not to quantization.

| Stage | What we compare | Tolerance |
|---|---|---|
| Word split | GLiNER2's word regex and the engine's 384-word chunks: words, start and end offsets | Exact. Offsets are counted in Unicode code points, as in Python. JavaScript uses UTF-16, so the shell converts. |
| Text normalization | The `.` that GLiNER2 adds when a text does not end with `.`, `!` or `?`, and the lowercasing of words | Exact |
| Token ids | The prompt `( [P] entities ( [E] account_id … ) )`, `[SEP_TEXT]`, then each word's sub-tokens, without `[CLS]` or `[SEP]`, and the position of each word's first sub-token | Exact |
| Encoder output | Hidden states for every token | Max absolute difference ≤ 1e-3, cosine ≥ 0.9999 |
| Count head | The predicted count (zero means no entities) | Exact |
| Span probabilities | Sigmoid of each (label, start, width) score | Max absolute difference ≤ 1e-3 |
| Decoding | Spans above 0.40 per label, then greedy by confidence, no overlaps within a label | Exact when fed Python's probabilities. With Rust's own probabilities, any difference must come from a Python probability within 0.01 of 0.40, and each one is listed. |
| Placeholders | Rules (AVS, IBAN, phone, e-mail), the search for repeated values, the merge, and the numbering of `<PERSON_1>` | Exact on the same spans |

Then the int8 artifact. Exact parity with the Python champion is not expected, because the 8-bit scheme differs. That difference is what the gate measures. We also report how many T2-dev spans agree with the champion, for information.

Finally, native against WebAssembly: the same artifact must give the same spans in the browser as the native command that the gate scores. Any difference is listed with its probabilities.

## The LLM call from a public page

The page cannot carry the backend token, because anyone can read a page's code.

- **Access.** We hand out one invite code per person. The backend keeps only a hash of each code, in Secret Manager. The page sends the code with each request.
- **Limits.** Each code has a daily number of requests. A global limit stays below the free Gemini quota, for example 10 requests per minute. We set Cloud Run to at most one instance, so a counter in memory is exact. A restart resets it, which is acceptable for a demonstration.
- **Browser rules.** The backend accepts only the page's origin (CORS). It still receives only masked text, as today.

### The model download and its check

1. The page has the approved model's SHA-256 and gate run ID built in, from the passing gate record. A new model means a new page version.
2. It downloads the GGUF file and `tokenizer.json` from a public Cloud Storage object (with CORS for the page's origin) and keeps them in the browser's Cache Storage.
3. Before each load, it computes the SHA-256 with WebCrypto (`crypto.subtle.digest`) and compares it with the built-in value. A mismatch deletes the cached copy and stops: no detection runs on an unchecked file.

WebCrypto hashes the whole file in memory, about 150 MB. Expect a peak of roughly 300 to 450 MB of memory while the model loads.

## The implementation plan

One step per pull request. Each step ends with a check that anyone can run.

1. **Install the toolchain.** Only with the owner's yes: `rustup` with stable Rust, the `wasm32-unknown-unknown` target, and `wasm-bindgen-cli` at the version of the `wasm-bindgen` crate in `Cargo.lock`.
   *Done when:* `cargo --version`, `rustup target list --installed` and `wasm-bindgen --version` print versions.
2. **Reference export (Python).** A script writes the fp32 student to safetensors with the configs, and a reference file for the first five T2-dev texts: word offsets, token ids, encoder output, predicted count, span probabilities and final spans.
   *Done when:* the script reloads the safetensors into GLiNER2 and gets the same spans as the fp32 checkpoint on those five texts.
3. **Tokenizer and prompts in Rust.** A native crate `browser/detector` with the word split, the label prompt and the token ids.
   *Done when:* the token ids are exactly the reference ids on all 100 T2-dev texts.
4. **Encoder in fp32.** Load the safetensors with candle's DeBERTa-v2.
   *Done when:* the hidden states meet the tolerance on the five reference texts. This step is the feasibility spike: if it fails, stop and reconsider the runtime.
5. **Heads and decoding.** Count head, count GRU, span scoring, sigmoid, threshold 0.40, the greedy decoding, and the 384-word chunking of the engine.
   *Done when:* the spans equal Python's fp32 spans on all 100 T2-dev texts, apart from listed near-threshold cases.
6. **Placeholder rules.** Port `rules.py` and `mask()` from `engine.py`. Rust's `regex` has no lookbehind, so the boundary checks are written as code.
   *Done when:* the masked texts and mappings equal Python's for the same spans on all 100 texts and on the tests of `tests/test_engine.py`.
7. **`Q8_0` export.** The native command writes the GGUF file and prints its SHA-256 and size. Choose between the two variants on T2-val and the public validation set, and lock the choice.
   *Done when:* the file is under 155,555,553 bytes and the choice is written in this page before any T2-dev score.
8. **Gate scoring.** A detector `rust-q8` in `evaluate.py` runs the native command and reads its spans. The release job scores it paired with the champion.
   *Done when:* the job writes PASS or FAIL for the artifact's SHA-256, with exact counts.
9. **WebAssembly build.** Build the crate for `wasm32-unknown-unknown` with SIMD, with `wasm-bindgen` exports `load(model, tokenizer)` and `detect(text)`.
   *Done when:* a headless browser gives the same spans as the native command on the 100 T2-dev texts, or each difference is listed.
10. **The page.** Download, cache, SHA-256 check, detection, masking, the call to the backend with an invite code, and restoration.
    *Done when:* the page works offline after the first load, refuses a modified model file, and shows the time per text.
11. **Speed.** Measure the time per text on the reference laptop on the 30-text latency sample, in Chrome and Firefox.
    *Done when:* p50 and p95 are in [final-results.md](final-results.md). If they are too slow, open an issue for tract with WebGPU on the encoder.

## Status

- Toolchain: not installed. The study found no `rustup`, `cargo`, `rustc`, `wasm-pack` or `wasm-bindgen` on the development laptop, so the Rust spike (step 4) has not run.
- Python side of the spike: the delivered int8 student, run on the first T2-dev text, builds a 297-token input for 98 words. The input starts with `(` and has no `[CLS]`. It finds 12 spans in 0.10 s, natively on an Apple M5 Max with PyTorch's default threads. These are the reference numbers that the Rust pipeline must reach.
