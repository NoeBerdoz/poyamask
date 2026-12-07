// The live demo slide (pages/09-demo.md): the numbers the simulated app shows.
// The simulation replays what our client app does (src/pii_anonymizer/web/). The values with a
// source below are real. The download speed and the CPU and memory curves are an illustration:
// components/app/sim.ts draws them, and the slide's source line and speaker notes say so.

// The archive the app downloads: the delivered int8 student, published as pii-student-demo v1.
// Exact gzip bytes: models/student/student-distilled-int8.tar.gz.dvc:3 "size: 126190785", the same
// object as models/champion/champion-int8.tar.gz.dvc:3 (both md5 f73ec434dd20888c7c3923830f0b9f4d),
// whose SHA-256 is pinned in params.yaml:172. The app prints it as "126 MB"
// (src/pii_anonymizer/web/app.js, downloadSize: Math.round(bytes / 1e6) + ' MB').
export const ARCHIVE_BYTES = 126_190_785

// Unpacked, the student's files are 154,172,538 bytes (params.yaml:153 delivery.artifact_bytes),
// the "154 MB" of the other slides. Only the notes use it, to explain 126 against 154.
export const STUDENT_BYTES = 154_172_538

// The published version and its archive SHA-256; the app's Pilot header shows the first seven
// characters ("pii-student-demo v1 / a450a8c", web/app.js applyStatus).
// Version: the evidence comment on issue #67, row 3, "published as pii-student-demo v1"
// (also data/gate.ts). SHA-256: params.yaml:172 champion_archive_sha256, and
// docs/demonstration.md:162 "the SHA-256 starts with a450a8ca".
export const MODEL_NAME = 'pii-student-demo'
export const MODEL_VERSION = 1
export const ARCHIVE_SHA256 = 'a450a8ca0c3acfc61f87dde1958cc4d094c0b47549b6498e19aba6f3a602dc11'

// The masking time in the Pilot panel: our student's median on the reference laptop, an Intel
// Core i5-1130G7, model alone, 4 threads. results/o3/o3-reference-timing.json:255
// points.student-int8 "p50_ms": 209.94291 (also data/latency.ts REFERENCE). The app prints it
// rounded, 210 ms. The real app measures its own time on the laptop it runs on.
export const MASKING_MS = 209.94
export const MASKING_CPU = 'Intel Core i5-1130G7'
