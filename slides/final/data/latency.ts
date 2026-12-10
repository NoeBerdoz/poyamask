// Latency (goal O3), for the goals slide and the appendix. p95 = 95 of 100 calls are faster than this time.
// Frozen protocol: 30 T2-dev texts, 10 timed runs each, so 300 calls per model, batch 1,
// 4 threads (docs/benchmark-protocol.md; docs/final-results.md:65).
//
// The official O3 verdict uses the reference laptop, an Intel Core i5-1130G7
// (docs/benchmark-protocol.md:9, docs/smart-goals.md:69). Its timing is in
// results/o3/o3-reference-timing.json (merged in PR #156), see REFERENCE at the end of this file.

export type LatencyRow = { id: string; label: string; p50: number; p95: number }

// Intel Core i7-1355U, oneDNN for int8. docs/distillation.md, "O3 development timings",
// lines 498 to 501 (columns "Intel p50 (ms)" and "Intel p95 (ms)").
export const INTEL_CPU = 'Intel Core i7-1355U'
export const INTEL: LatencyRow[] = [
  { id: 'teacher', label: 'Teacher, 32-bit', p50: 758.27, p95: 1082.65 }, // docs/distillation.md:498
  { id: 'pruned', label: 'Smaller dictionary', p50: 783.15, p95: 1124.26 }, // docs/distillation.md:499
  { id: 'int8', label: 'Teacher, int8', p50: 589.27, p95: 864.64 }, // docs/distillation.md:500
  { id: 'student', label: 'Student, int8', p50: 331.76, p95: 483.97 }, // docs/distillation.md:501
]
// docs/distillation.md:503-504 "the student-to-fp32-teacher p95 ratio was 0.447, below the
// two-thirds limit. This is a non-reference CPU." 1,082.65 / 483.97 = 2.237, printed 2.2.
export const INTEL_P95_RATIO = 0.447
export const INTEL_SPEEDUP = '2.2'

// The Apple silicon laptop of docs/distillation.md, QNNPACK for int8: the int8 student was slower than the 32-bit teacher here.
// docs/distillation.md:492-493 and table lines 498 and 501 (columns "Apple p50/p95 (ms)").
export const MAC = {
  teacherP95: 109.54, // docs/distillation.md:498
  studentP95: 148.78, // docs/distillation.md:501
}

// The O3 speed rule: student p95 at most two thirds of the 32-bit teacher's p95, so at least
// 1.5 times faster. params.yaml:187 max_p95_ratio "2/3"; docs/smart-goals.md:70.
export const O3_MAX_P95_RATIO = 2 / 3
export const O3_SPEEDUP_GOAL = '1.5'

// The reference laptop, the official O3 timing. results/o3/o3-reference-timing.json:
//   line 3 "cpu": "11th Gen Intel(R) Core(TM) i5-1130G7 @ 1.10GHz", same protocol (30 T2-dev
//   texts, 5 warm-up and 10 timed calls each, 4 threads), oneDNN ("x86") for int8;
//   points.fp32 lines 99-100 p50_ms 387.8797, p95_ms 518.6228;
//   points.student-int8 lines 255-256 p50_ms 209.9429, p95_ms 303.8422;
//   o3_speed lines 261-264 "pass": true, "reference_laptop": true.
// Limit: 2/3 x 518.62 = 345.75 ms, the student's 303.84 is under it. Speed-up at p95:
// 518.62 / 303.84 = 1.707, printed 1.7. At p50: 387.88 / 209.94 = 1.848, printed 1.85.
export const REFERENCE_CPU = 'Intel Core i5-1130G7'
export const REFERENCE: LatencyRow[] = [
  { id: 'teacher', label: 'Teacher, 32-bit', p50: 387.88, p95: 518.62 }, // o3-reference-timing.json:99-100
  { id: 'student', label: 'Student, int8', p50: 209.94, p95: 303.84 }, // o3-reference-timing.json:255-256
]
export const REFERENCE_P95_LIMIT = 345.75 // 2/3 of the teacher's p95
export const REFERENCE_SPEEDUP = '1.7' // at p95
export const REFERENCE_SPEEDUP_P50 = '1.85'
export const REFERENCE_O3_SPEED_PASS = true // o3-reference-timing.json:262

// The web app on the reference laptop, in the browser: the O3 speed rule applied to the file the
// site serves. docs/browser-detection.md:434, "Web O3 speed on the reference laptop, in the
// browser" (rule committed before the measurement, docs/browser-detection.md:386). Measured on
// 10 December 2026 in Chrome 159 (Chromium) on the i5-1130G7, ONNX Runtime Web 1.31.1,
// WebAssembly, 4 threads, the same 30 texts, 5 warm-up calls, 300 timed calls each.
//   results/browser/browser-latency-i5-1130G7-web-student-2.json:1, served web student
//     (model.onnx 45936eba...), "p95_ms":587.375999999966
//   results/browser/browser-latency-i5-1130G7-teacher-fp32.json:1, the 32-bit teacher exported
//     to ONNX, "p95_ms":1535.9377499998313
// Limit 2/3 x 1,535.94 = 1,023.96 ms. Ratio 587.38 / 1,535.94 = 0.38: passed. This does not
// change the official O3 verdict, which is the PyTorch timing above (REFERENCE).
export const WEB_REFERENCE = {
  browser: 'Chrome 159',
  engine: 'ONNX Runtime Web 1.31.1',
  studentP95: 587.38, // browser-latency-i5-1130G7-web-student-2.json:1
  teacherP95: 1535.94, // browser-latency-i5-1130G7-teacher-fp32.json:1
  limit: 1023.96, // 2/3 of the teacher's p95
  ratio: '0.38',
  pass: true, // docs/browser-detection.md:434 "PASS"
}
