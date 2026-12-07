// The live demo slide (pages/09-demo.md): the numbers the simulated app shows.
// The simulation replays what our client app does (src/pii_pseudonymizer/web/). The values with a
// source below are real, including the memory figures. The CPU curve, and the memory curve
// between the measured points, are an illustration: components/app/sim.ts draws them, and the
// speaker notes say so.

// The archive the app downloads: the delivered int8 student, published as pii-student-demo v1.
// Exact gzip bytes: models/student/student-distilled-int8.tar.gz.dvc:3 "size: 126190785", the same
// object as models/champion/champion-int8.tar.gz.dvc:3 (both md5 f73ec434dd20888c7c3923830f0b9f4d),
// whose SHA-256 is pinned in params.yaml:172. The app prints it as "126 MB"
// (src/pii_pseudonymizer/web/app.js, downloadSize: Math.round(bytes / 1e6) + ' MB').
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

// The memory of the app's process, as the app shows it (web/app.js: rss_bytes / 1024 ** 3, two
// decimals, "GB"). Measured on an Apple silicon laptop, 7 December 2026: the app of this branch
// (python -m pii_anonymizer, PyTorch 2.15.0) on port 8510, resident memory read with
// `ps -o rss= -p <pid>` (KiB) and the app's own /api/metrics rss_bytes. No backend was running,
// so the prompt was checked on the laptop and the send then failed, as nothing could answer.
// 1. No model installed (empty model store, demo channel): ps 110,352 KiB, /api/metrics
//    113,016,832 bytes, shown as 0.11 GB.
// 2. The delivered int8 student loaded (PII_MODEL_DIR = an unpacked copy of
//    student-distilled-int8.tar.gz, SHA-256 a450a8ca..., the archive above): ps 1,226,016 KiB =
//    1,255,440,384 bytes, shown as 1.17 GB.
// 3. After one fake prompt ("Write a contract reminder to Marie Dupont, AVS 756.1234.5678.97.",
//    2 values found, masking 223.7 ms): ps 1,374,096 KiB, /api/metrics 1,407,074,304 bytes,
//    shown as 1.31 GB. A second prompt left it at 1,379,376 KiB (1.32 GB).
export const RSS_EMPTY_BYTES = 113_016_832
export const RSS_LOADED_BYTES = 1_226_016 * 1024
export const RSS_AFTER_PROMPT_BYTES = 1_407_074_304
export const RSS_SOURCE = 'measured on an Apple silicon laptop, December 7th, 2026'
