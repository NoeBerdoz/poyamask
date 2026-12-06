// Latency (goal O3), for the goals slide and the appendix. p95 = 95 of 100 calls are faster than this time.
// Frozen protocol: 30 T2-dev texts, 10 timed runs each, so 300 calls per model, batch 1,
// 4 threads (docs/benchmark-protocol.md; docs/final-results.md:65).
//
// The official O3 verdict uses the reference laptop, an Intel Core i5-1130G7
// (docs/benchmark-protocol.md:9, docs/smart-goals.md:69). No reference-laptop timing of the
// student is in the repository yet, so REFERENCE_P95 stays null and the slide shows a chip.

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

// The Mac of docs/distillation.md, QNNPACK for int8: the int8 student was slower than the 32-bit teacher here.
// docs/distillation.md:492-493 and table lines 498 and 501 (columns "Apple p50/p95 (ms)").
export const MAC = {
  teacherP95: 109.54, // docs/distillation.md:498
  studentP95: 148.78, // docs/distillation.md:501
}

// The O3 speed rule: student p95 at most two thirds of the 32-bit teacher's p95, so at least
// 1.5 times faster. params.yaml:187 max_p95_ratio "2/3"; docs/smart-goals.md:70.
export const O3_MAX_P95_RATIO = 2 / 3
export const O3_SPEEDUP_GOAL = '1.5'

// The reference laptop: to measure (docs/final-results.md:67, docs/distillation.md:798-859).
export const REFERENCE_CPU = 'Intel Core i5-1130G7'
export const REFERENCE_P95: { teacher: number; student: number } | null = null
