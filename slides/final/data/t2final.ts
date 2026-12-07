// T2-final, the test set we read once at the end: 100 texts with 1,121 personal values, kept out
// of training, tuning and model selection. It ran once, on 7 December 2026, with the evaluator
// at commit ebe1d47 (branch 78-t2final), on an Apple silicon laptop, PyTorch 2.15.0, int8 with
// QNNPACK. Report: results/t2-final/final-evaluation.json (line numbers below are in that file).
// Counts are exact strict recall (a value counts as hidden only when it is fully masked) and
// character precision, model alone unless the name says regex. Percentages are for display
// only: every verdict uses the counts.
import type { Count } from './util'

export const T2_FINAL = {
  // results/t2-final/final-evaluation.json:202-203 "n_texts": 100, "n_entities": 1121 (the student's row)
  texts: 100,
  values: 1121,
  date: 'December 7th, 2026',
  report: 'results/t2-final/final-evaluation.json',
}

// Strict recall (hidden) and character precision on T2-final, each model in the same run.
export const T2F = {
  // :204-206 and :309-310 "strict_recall": "905/1121", "char_precision": "11723/12898"
  student: { hidden: { n: 905, of: 1121 } as Count, precision: { n: 11723, of: 12898 } as Count },
  // :998-999 "strict_recall": "951/1121", "char_precision": "12051/13120" (GLiNER2-PII as
  // published, fastino/gliner2-privacy-filter-PII-multi at 1cb4166)
  published: { hidden: { n: 951, of: 1121 } as Count, precision: { n: 12051, of: 13120 } as Count },
  // :631-633 "n_protected": 820, "predicted_chars": 11952, "correct_chars": 11062; :736 "820/1121"
  teacherV1: { hidden: { n: 820, of: 1121 } as Count, precision: { n: 11062, of: 11952 } as Count },
  // :1057-1059 "n_protected": 844, "predicted_chars": 11937, "correct_chars": 10953; :1162
  // "844/1121". The control: same size and data, trained on the labels only, int8.
  control: { hidden: { n: 844, of: 1121 } as Count, precision: { n: 10953, of: 11937 } as Count },
  // :372-374 "n_protected": 926, "predicted_chars": 13207, "correct_chars": 12032; :477 "strict_recall": "926/1121"
  // (the app's regex rules for AVS, IBAN and phone, plus our student)
  regexStudent: { hidden: { n: 926, of: 1121 } as Count, precision: { n: 12032, of: 13207 } as Count },
  // :311-313 the student alone on the Swiss identifiers: 245 of 266
  studentSwiss: { n: 245, of: 266 } as Count,
  // :479-483 and :1208-1225 regex + student, Swiss AVS, IBAN and phone pooled: 266/266
  // (AVS 85/85, IBAN 74/74, PHONE 107/107), minimum 99/100, "passed": true
  swiss: { n: 266, of: 266 } as Count,
  swissPerType: { avs: { n: 85, of: 85 } as Count, iban: { n: 74, of: 74 } as Count, phone: { n: 107, of: 107 } as Count },
}

// The slide's frame, computed from the counts above (display only, no verdict uses them):
//   the student's share of the public model's result: 905 / 951 = 0.9516, printed 95 %;
//   what learning from the teacher added over the control: (905 - 844) / 1121 = 5.4 points
//   (80.7 % against 75.3 %).
// The control student is "the same small student trained without the teacher, only on the right
// answers": same size, data and steps, distillation weight alpha 0 (data/build.ts DISTILL_RECIPE
// controlAlpha, docs/distillation.md:96-98), int8.
// Size and speed on the slide come from data/size.ts (STUDENT_TIMES_SMALLER 8.07, against the
// published teacher's bytes) and data/latency.ts (REFERENCE_SPEEDUP 1.7, p95 against the 32-bit
// teacher on the reference laptop, results/o3/o3-reference-timing.json).
export const T2F_FRAME = {
  studentOfPublished: { n: 905, of: 951 } as Count,
  gainOverControl: { n: 905 - 844, of: 1121 } as Count,
}

// T1 OpenPII-1M (1,000 public texts, 7,275 values), same run.
// :117 student 7158; :544 teacher v1 7211 (:625 "7211/7275"); :806 published 5867 (:887).
export const T1_FINAL = {
  student: { n: 7158, of: 7275 } as Count,
  teacherV1: { n: 7211, of: 7275 } as Count,
  published: { n: 5867, of: 7275 } as Count,
}

// The SMART verdicts of the run, :1176-1234. Overall "verdict": "FAIL" (:1234).
export const T2F_VERDICTS = [
  // :1180-1185 actual 7158/7211, minimum 19/20
  { goal: 'O1', rule: 'T1: student keeps 95 % of teacher v1', actual: '7’158/7’211', verdict: 'PASS' },
  // :1186-1191 student 7158 vs published 5867
  { goal: 'O1', rule: 'T1: student at least the published model', actual: '7’158 vs 5’867', verdict: 'PASS' },
  // :1194-1198 905/820 against 19/20
  { goal: 'O1', rule: 'T2-final: student keeps 95 % of teacher v1', actual: '905 vs 820', verdict: 'PASS' },
  // :1199-1204 actual 905/1121, minimum 951/1121
  { goal: 'O1', rule: 'T2-final: student at least the published model', actual: '905 vs 951', verdict: 'FAIL' },
  // :1206-1213 266/266, minimum 99/100
  { goal: 'O1', rule: 'Swiss AVS, IBAN, phone with regex at least 99 %', actual: '266/266', verdict: 'PASS' },
  // :1227-1232 actual 11723/12898, minimum 12051/13120
  { goal: 'O2', rule: 'T2-final: character precision at least the published model', actual: '11’723/12’898 vs 12’051/13’120', verdict: 'FAIL' },
]

// Context, measured, no causal claim. T2-dev (our development set, 1,080 values): student int8
// 954, published 959 (data/distillation.ts DISTILLED.int8, data/build.ts PUBLISHED), a gap of
// 0.5 points; on T2-final the gap is 84.8 - 80.7 = 4.1 points. The rules were frozen before
// the run (docs/smart-goals.md, the SMART goals of 16 November and their dated amendments) and
// nothing changed after it.
