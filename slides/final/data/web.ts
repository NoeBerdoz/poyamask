// The web version (the browser delivery), for the workflow slide and the appendix page "The web
// version". The gate counts of the web channel are in data/gate.ts (WEB_DUEL).

// The site: Firebase Hosting site "poyamask" (web/firebase.json), https://poyamask.web.app.
// Hosting serves the page, the worker, the engine and the model files, and forwards /api/** to
// the Cloud Run service pii-backend-public in europe-west4 (the "rewrites" of web/firebase.json).
export const SITE = { host: 'poyamask.web.app', url: 'https://poyamask.web.app', backend: 'pii-backend-public' }

// In the browser: ONNX Runtime Web 1.31.1 (WebAssembly) runs the ONNX export of our student. The
// worker checks the SHA-256 of every model file before loading it, cache included, and refuses
// a file that differs by one byte (docs/browser-detection.md, "The live demonstration";
// web/browser/worker.js). The gate checks the same archive with native ONNX Runtime 1.32.0 at
// graph optimization basic, and compares the browser's labelled spans with it on 105 texts:
// 5 invented and 100 of T2-dev (docs/browser-detection.md, "The web delivery").
export const ENGINE = { web: 'ONNX Runtime Web 1.31.1', native: 'ONNX Runtime 1.32.0', parityTexts: 105, invented: 5, t2dev: 100 }

// The public backend: only POST /api/answer leaves the page with content, and it holds the masked
// text; the original prompt and the placeholder mapping stay in the browser, which puts the values
// back into the answer. The service calls Gemini 3.5 Flash-Lite, with Gemini 3.1 Flash-Lite as
// its free-tier fallback; the key stays on the server. It accepts up to 14,000 characters and does
// not log prompts or answers (docs/browser-detection.md, "The live demonstration").
export const LLM = { first: 'Gemini 3.5 Flash-Lite', fallback: 'Gemini 3.1 Flash-Lite', maxChars: 14000 }

// What is kept: no feedback is saved, conversations live in the tab only, and Sentry gets two
// times per message from the backend, never from the page: pseudonymization_time and
// full_response_time, tagged channel=web and with the model's short ID from the backend's own
// list (docs/browser-detection.md, "The live demonstration"; docs/architecture.md, "Monitoring",
// "The web version").
export const SENTRY = { metrics: ['pseudonymization_time', 'full_response_time'], channel: 'web' }

// After each deploy the deploy script compares the served index.html byte for byte with the staged
// page, checks /src/approved.js, and checks the four files under /models/<sha256>/ against the
// registry record (docs/browser-detection.md, "The web delivery", step 4; run 48298624542,
// web-deploy-evidence/served.json).
export const LIVE_CHECK = { files: 4 }
