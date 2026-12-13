// The web version (the browser delivery), for the workflow slide, the closing slide and the
// appendix page "The web version". The gate counts of the web channel are in data/gate.ts (WEB_DUEL).
import type { Count } from './util'

// The site: Firebase Hosting site "poyamask" (web/firebase.json), https://poyamask.web.app.
// Hosting serves the page, the worker, the engine and the model files. Most of the page's local
// /api/ calls are answered inside the browser (web/live/browser-api.js); Hosting forwards the
// answer and timing requests to the Cloud Run service pii-backend-public in europe-west4 (the
// "rewrites" of web/firebase.json; docs/browser-detection.md, "The live demonstration").
export const SITE = { host: 'poyamask.web.app', url: 'https://poyamask.web.app', backend: 'pii-backend-public' }

// The three files of the web champion's archive, from
// run 48298624542, web-gate-evidence/web-gate.json "files": model.onnx 149,531,376 bytes,
// tokenizer.json 5,196,244 and labels.json 419, together 154,728,039 bytes (about 155 MB). The
// worker also checks tokenizer_config.json (711 bytes). Since 10 December the site serves v5
// (run 48651436770, archive 4628a111..., data/gate.ts WEB_RELEASE): the same model.onnx, and
// the same sizes for the three files (https://poyamask.web.app/src/approved.js).
export const WEB_STUDENT_ONNX_BYTES = 149_531_376

// The same student before rounding, as one 32-bit ONNX graph, for the quantization slide:
// student-fp32.onnx of the delivered checkpoint (a551e7b5...), 541,166,056 bytes
// (results/browser/onnx-export-fp32.json:52 "model_bytes": 541166056; docs/browser-detection.md:39).
// scripts/onnx/quantize_student.py --weight-only --per-channel rounds this graph into model.onnx
// (docs/browser-detection.md, "Second candidate: int8 weights, float compute", and "The web
// delivery", step 1). The release workflow exports the checkpoint again: the same nodes and the
// same 165 weight tensors, in other bytes (docs/browser-detection.md:342). Shown as about 541 MB.
export const WEB_STUDENT_FP32_ONNX_BYTES = 541_166_056
// The four files the browser downloads and checks, as the model road slide lists them.
export const WEB_FILES = [
  { name: 'model.onnx', bytes: WEB_STUDENT_ONNX_BYTES },
  { name: 'tokenizer.json', bytes: 5_196_244 },
  { name: 'labels.json', bytes: 419 },
  { name: 'tokenizer_config.json', bytes: 711 },
]
export const MODEL_BYTES = WEB_FILES.reduce((sum, file) => sum + file.bytes, 0)

// The 32-bit student with the files it needs to run, for the appendix size rows ("all files"):
// the 32-bit ONNX graph (WEB_STUDENT_FP32_ONNX_BYTES, results/browser/onnx-export-fp32.json:52)
// plus the same tokenizer.json, labels.json and tokenizer_config.json as the web archive
// (WEB_FILES above, run 48298624542). The fp32 graph and the int8 graph share the 82,857-token
// tokenizer (docs/browser-detection.md, "The single-graph export"). 546,363,430 bytes, about
// 546 MB. A sum of measured files: no 32-bit archive was published.
export const WEB_STUDENT_FP32_FILES_BYTES = WEB_STUDENT_FP32_ONNX_BYTES + MODEL_BYTES - WEB_STUDENT_ONNX_BYTES

// Compare only the two ONNX graphs timed in Chrome (data/latency.ts WEB_REFERENCE).
// results/browser/teacher-onnx-export-i5-1130G7.json:52-54, model_bytes for 38affe26.
// docs/browser-detection.md:434 identifies both files by their hashes.
export const WEB_TEACHER_ONNX_BYTES = 1_226_257_136

// The 32-bit teacher in native ONNX Runtime on T2-dev, the same engine and test texts as the web
// student's quality (data/gate.ts WEB_DUEL): results/browser/teacher-onnx-t2dev.json, 12 December
// 2026, onnxruntime 1.32.0 on CPU at graph optimization basic, POLICY31 at 0.40 (the operating
// point of its PyTorch score), one run after the 25-text parity check ("spans_equal": 25,
// "masked_text_equal": 25). "strict_recall": "991/1080" and "char_precision": "12417/12990",
// the same counts as in PyTorch (data/build.ts TEACHER_V2). The scored file (teacher-fp32.onnx,
// sha256 5f5013b2...) and the file timed in Chrome (38affe26..., WEB_TEACHER_ONNX_BYTES) are two
// exports of the same checkpoint (425c8d1a...); the timed one passed the same 25-text parity
// check (results/browser/teacher-onnx-parity-i5-1130G7.json; NoeBerdoz/poyamask#203 and PR
// NoeBerdoz/poyamask#205).
export const TEACHER_ONNX_T2DEV = {
  recall: { n: 991, of: 1080 } as Count,
  charPrecision: { n: 12417, of: 12990 } as Count,
  engine: 'ONNX Runtime 1.32.0',
  parityTexts: 25,
}

// In the browser: ONNX Runtime Web 1.31.1 (WebAssembly) runs the ONNX export of our student. The
// worker checks the SHA-256 of every model file before loading it, cache included, and refuses
// a file that differs by one byte (docs/browser-detection.md, "The live demonstration";
// web/browser/worker.js). The gate checks the same archive with native ONNX Runtime 1.32.0 at
// graph optimization basic, and compares the browser's labelled spans with it on 105 texts:
// 5 invented and 100 of T2-dev (docs/browser-detection.md, "The web delivery"). Agreement can
// include values both miss.
export const ENGINE = { web: 'ONNX Runtime Web 1.31.1', native: 'ONNX Runtime 1.32.0', parityTexts: 105, invented: 5, t2dev: 100 }

// The public backend: POST /api/answer carries the text in which the browser replaced the values
// it found; a value the detector missed goes through as it is. The original prompt and the
// placeholder mapping stay in the browser, which puts the values back into the answer. The service
// tries Gemini 3.5 Flash-Lite first and can fall back to Gemini 3.1 Flash-Lite; the key stays on
// the server. It accepts up to 14,000 characters and does not log prompts or answers
// (docs/browser-detection.md, "The live demonstration").
export const LLM = { first: 'Gemini 3.5 Flash-Lite', fallback: 'Gemini 3.1 Flash-Lite', maxChars: 14000 }

// What this app keeps: conversations live in the tab's memory only, and thumbs are sent to the
// team's feedback bucket (web/live/feedback.js). After each message the browser reports the
// masking time and, when an answer was restored, the total response time, with the first 12
// characters of the model's SHA-256 and no message text
// (web/live/timings.js). The backend checks the report and records pseudonymization_time and
// full_response_time in Sentry, tagged channel=web, when its SENTRY_DSN is set. A report can be
// lost or made up by a visitor (docs/architecture.md, "Monitoring", "The web version").
export const SENTRY = { metrics: ['pseudonymization_time', 'full_response_time'], channel: 'web' }

// After each deploy the deploy script checks the served page and selected files: index.html byte
// for byte against the staged page, /src/approved.js, the three registered model files and the
// pinned tokenizer_config.json under /models/<sha256>/, and the pinned PDF worker. It does not hash
// every staged file or run a conversation (docs/browser-detection.md, "The web delivery", step 4;
// web/deploy-hosting.mjs; run 48298624542, web-deploy-evidence/served.json).
export const LIVE_CHECK = { modelFiles: 3 }
