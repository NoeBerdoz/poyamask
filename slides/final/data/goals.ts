// Slide 11: the five SMART goals, met or not, on 6 December 2026.
//   'met'      ink check
//   'missed'   red
//   'pending'  grey: the verdict needs a measurement we do not have yet
// Rule of the deck: anything that depends on T2-final (the final test set, read once at the
// end) is pending. Sources: docs/smart-goals.md (the frozen rules, lines 39 to 115) and
// docs/final-results.md; the demonstration evidence is the public comment on issue #67
// (issuecomment-7461271732).

export type GoalStatus = 'met' | 'missed' | 'pending'

export type Goal = {
  id: 'O1' | 'O2' | 'O3' | 'O4' | 'O5'
  name: string // two or three plain words
  rule: string // the rule in one short line
  status: GoalStatus
  note: string // why this status, one short line
  done?: string // a part already measured, if any
}

export const GOALS: Goal[] = [
  {
    // docs/smart-goals.md:43-46: judged on T1 and T2-final. T1 passes (7,158/7,211 = 99.3 % of
    // the teacher, docs/distillation.md:372-373). The T2-dev development check missed by five
    // entities, 954 of 959 (docs/final-results.md:9, docs/distillation.md:376-377); docs/smart-goals.md:100-103
    // keeps that miss on record and judges the final result on T2-final.
    id: 'O1',
    name: 'Protection',
    rule: 'Student keeps 95 % of the teacher, never below the published model',
    status: 'pending',
    note: 'Development check missed by 5 (954 of 959). Final verdict on T2-final.',
    done: 'T1 passed: 99.3 % of the teacher',
  },
  {
    // docs/smart-goals.md:57-58: 20 prompts through the app plus character precision on T2-final.
    // Only the baseline without pseudonymization exists (results/o2/baseline-*.json).
    id: 'O2',
    name: 'Utility',
    rule: 'At least 90 % of answers still right with placeholders',
    status: 'pending',
    note: 'Paired run with the student and T2-final precision to come.',
  },
  {
    // docs/smart-goals.md:67-70: at least 8 times smaller AND 1.5 times faster on the reference
    // laptop. Size: 8.07 times (data/size.ts). Speed: reference laptop not measured
    // (data/latency.ts); 2.2 times on an Intel Core i7-1355U, a non-reference CPU.
    id: 'O3',
    name: 'Compression',
    rule: '8 times smaller and 1.5 times faster than the teacher',
    status: 'pending',
    note: 'Speed on the reference laptop to measure.',
    done: 'Size passed: 8.07 times smaller',
  },
  {
    // docs/smart-goals.md:79-82; results/o4.md:7-11: 0 app leaks and 112/112 restored with
    // GLiNER2-PII; "The delivered student, Sentry events and the OpenAI payload are pending."
    // docs/final-results.md:101-108: 9/9 corruptions flagged, 0 backend calls in 6 failures.
    id: 'O4',
    name: 'App adds no leak',
    rule: '0 leaks added by the app, exact restoration, no silent failure',
    status: 'pending',
    note: 'Passed with the published model. Run with the student to come.',
  },
  {
    // docs/smart-goals.md:105-115: 0 installs without a passing gate, five scenarios by 7 Dec.
    // Issue #67 comment: scenarios 1 to 4 passed, 0 of 2 installs without a pass; scenario 5
    // (the Sentry alert, #65) "to do".
    id: 'O5',
    name: 'MLOps pipeline',
    rule: 'Only gated models installed, five demo scenarios',
    status: 'pending',
    note: 'Scenarios 1 to 4 passed. The alert scenario is still to do.',
    done: '0 of 2 installs without a passing gate',
  },
]
