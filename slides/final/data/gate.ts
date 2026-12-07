// The MLOps workflow slide and the appendix: the quality gate in the demonstration (goal O5), rehearsed on 5 and 6 December.
// Source: the public evidence comment on issue #67, "Rehearsal with the students, 5 and
// 6 December" (github.com/NoeBerdoz/tsm-machledata-anonymizer/issues/67#issuecomment-7461271732),
// table rows 1 to 4 and its last two paragraphs. Each run is a public GitHub Actions run.
// The same numbers: docs/demonstration.md lines 3, 69, 131 and 185.
import type { Count } from './util'

// The frozen demonstration floor: params.yaml:190 min_recall "837/1080" (77.50 %,
// docs/demonstration.md:3). A model passes when its exact T2-dev recall is at least this.
export const DEMO_FLOOR: Count = { n: 837, of: 1080 }

export type GateCase = {
  id: string
  model: string // the model, in plain words
  result: 'refused' | 'passed'
  recall: Count | null // null: the model came without results
  why: string // the gate's reason, in plain words
  run: string // GitHub Actions run id (public)
}

export const GATE_CASES: GateCase[] = [
  // Scenario 1, run 47454047655: "teacher v1 epoch 1, demonstration recall: FAIL - 806/1080,
  // publication skipped". docs/demonstration.md:69.
  { id: 'degraded', model: 'Weaker model (teacher, after 1 epoch)', result: 'refused', recall: { n: 806, of: 1080 }, why: 'recall under the floor', run: '47454047655' },
  // Scenario 2, run 47456065842: "T2-dev evaluation: FAIL - no T2-dev evaluation results for
  // checkpoint in this job, publication skipped".
  { id: 'no-results', model: 'Model without test results', result: 'refused', recall: null, why: 'no results, no release', run: '47456065842' },
  // Scenario 3, run 47454069327: "delivered student (a450a8ca...), PASS - 954/1080, approved,
  // published as pii-student-demo v1. The app installed it and masks with it."
  { id: 'student', model: 'Our int8 student', result: 'passed', recall: { n: 954, of: 1080 }, why: 'approved, published, installed', run: '47454069327' },
]

// Scenario 4, run 47675775444: the gold-label control passed (890/1080 on the hosted runner)
// and was published as v2, but its download failed on purpose; the app kept v1.
export const DOWNLOAD_FAIL = { model: 'Control student', recall: { n: 890, of: 1080 } as Count, kept: 'pii-student-demo v1', run: '47675775444' }

// Scenario 5, the Sentry alert: "to do, waits for the Sentry alert of #65".
export const ALERT_DONE = false

// "Installed versions without a passing gate: 0 of 2." (same comment, paragraph after the table)
export const INSTALLS_WITHOUT_PASS: Count = { n: 0, of: 2 }
