// The distillation and quantization scenes (pages/05a, 05b), the lessons and the appendix: distillation against the gold-label control, at the same size and budget.
// Both students have 6 layers, the same data, the same steps; the control learns from the
// gold labels only (alpha = 0, params.yaml:129). T2-dev, model alone.
// Source: docs/distillation.md, "Development recall and precision", lines 449 to 453.
import type { Count } from './util'

export type StudentPoint = { recall: Count; charPrecision: Count; cutoff: number; bytes?: number }

export const DISTILLED = {
  // docs/distillation.md:449 "Distilled fp32 | 0.40 | ... | 954/1,080 (88.3%) | 12,040/12,719 (94.7%)"
  fp32: { recall: { n: 954, of: 1080 }, charPrecision: { n: 12040, of: 12719 }, cutoff: 0.4 } as StudentPoint,
  // docs/distillation.md:450 "Distilled PTQ int8 | 0.40 | ... | 954/1,080 (88.3%) | 12,052/12,724 (94.7%)"
  // bytes: docs/distillation.md:435
  int8: { recall: { n: 954, of: 1080 }, charPrecision: { n: 12052, of: 12724 }, cutoff: 0.4, bytes: 154_172_538 } as StudentPoint,
}

export const CONTROL = {
  // docs/distillation.md:451 "Control fp32 | 0.30 | ... | 992/1,080 (91.9%) | 12,355/13,438 (91.9%)"
  fp32: { recall: { n: 992, of: 1080 }, charPrecision: { n: 12355, of: 13438 }, cutoff: 0.3 } as StudentPoint,
  // docs/distillation.md:452 "Control PTQ int8 | 0.65 | ... | 895/1,080 (82.9%) | 11,518/11,990 (96.1%)"
  // bytes: docs/distillation.md:436
  int8: { recall: { n: 895, of: 1080 }, charPrecision: { n: 11518, of: 11990 }, cutoff: 0.65, bytes: 154_172_536 } as StudentPoint,
}

// The character-precision floor on T2-dev (O2, recorded before any tuning): GLiNER2-PII as
// published. docs/smart-goals.md:143 "92.29 % (12,064 of 13,072 masked characters)";
// docs/distillation.md:466-468 "The fp32 control missed the floor on the exact counts."
export const PRECISION_FLOOR: Count = { n: 12064, of: 13072 }

// Quantization-aware training of the distilled student, for the appendix and Q&A.
// docs/distillation.md:453 "Distilled QAT int8 | 0.50 | ... | 936/1,080 (86.7%) | 11,923/12,522 (95.2%)"
export const QAT_INT8: StudentPoint = { recall: { n: 936, of: 1080 }, charPrecision: { n: 11923, of: 12522 }, cutoff: 0.5 }
