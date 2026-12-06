// The quantization slide and the appendix: the size path from the fine-tuned teacher to the int8 student, with what each
// step kept on T2-dev (our development set, 1,080 personal values, model alone).
// Source: docs/distillation.md, "O3 development timings", table lines 498 to 501.
// The student is built from this teacher (teacher v2 run 2): docs/distillation.md line 3.
import type { Count } from './util'

export type SizeStep = {
  id: string
  label: string // what the step is, in plain words
  detail: string // what changes in this step
  layers: number
  bytes: number // every file of the folder, exact bytes
  t2dev: Count // strict recall on T2-dev, model alone
}

export const SIZE_PATH: SizeStep[] = [
  // docs/distillation.md:498 "Teacher v2 fp32 | 1,244,445,146 | ... | 991/1,080 (91.8%)"
  { id: 'teacher', label: 'Teacher', detail: 'fine-tuned, 32-bit floats', layers: 12, bytes: 1_244_445_146, t2dev: { n: 991, of: 1080 } },
  // docs/distillation.md:499 "Teacher v2 pruned fp32 | 719,813,224 | ... | 990/1,080 (91.7%)"
  { id: 'pruned', label: 'Smaller dictionary', detail: 'the tokens of our training texts', layers: 12, bytes: 719_813_224, t2dev: { n: 990, of: 1080 } },
  // docs/distillation.md:500 "Teacher v2 pruned int8 | 196,946,892 | ... | 964/1,080 (89.3%)"
  { id: 'int8', label: 'int8 weights', detail: 'most weights use 1 byte', layers: 12, bytes: 196_946_892, t2dev: { n: 964, of: 1080 } },
  // docs/distillation.md:501 "Distilled PTQ int8 | 154,172,538 | ... | 954/1,080 (88.3%)"
  // = params.yaml:153 delivery.artifact_bytes 154172538
  { id: 'student', label: 'Student', detail: '6 layers instead of 12, int8', layers: 6, bytes: 154_172_538, t2dev: { n: 954, of: 1080 } },
]

// The O3 size limit: one eighth of the published teacher's exact bytes.
// params.yaml:185 teacher_size_bytes 1244444426, params.yaml:186 max_size_ratio "1/8";
// docs/final-results.md:41 "O3 limit | | 155,555,553 | 8 times".
export const O3_TEACHER_BYTES = 1_244_444_426
export const O3_LIMIT_BYTES = 155_555_553

// 8.07 times smaller: 1,244,444,426 / 154,172,538 = 8.0717 (O3's reference teacher), and
// 1,244,445,146 / 154,172,538 = 8.0718 (the fine-tuned teacher above). Both print 8.07.
// docs/distillation.md:29 also writes "8.07 times" for the same vocabulary.
export const STUDENT_TIMES_SMALLER = '8.07'
