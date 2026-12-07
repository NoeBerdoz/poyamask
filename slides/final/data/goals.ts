// The goals slide (pages/11-goals.md): the five SMART goals, met or not, on 7 December 2026,
// after the one run on T2-final (the final test set, read once at the end).
//   'met'      the cow earns her crown, her bell and the feast
//   'missed'   the storm: rain, a red bolt under the cloud, she hangs her head
//   'pending'  she waits, a thought bubble with three dots: the verdict needs something we do
//              not have yet
// Sources: docs/smart-goals.md (the frozen rules) and docs/final-results.md (the T2-final
// section, commit 6f0e37f on branch 78-t2final); the T2-final report
// results/t2-final/final-evaluation.json (same commit, line numbers below are in that file);
// results/o4.md (merged with #157); the demonstration evidence, the public comment on issue
// #67 (issuecomment-7461271732).
//
// On the slide, `done` lines get a tick, `missed` lines a red cross and `todo` lines an empty
// box: keep each one short and give its number. The reader appendix prints `note` and `done`.
//
// Not on the slide: the O2 paired app run with the student (20 prompts) has no committed result
// yet (results/o2/ holds only the baseline). Add it here once its file is committed.
import { pct, type Count } from './util'

export type GoalStatus = 'met' | 'missed' | 'pending'

export type Goal = {
  id: 'O1' | 'O2' | 'O3' | 'O4' | 'O5'
  name: string // two or three plain words
  rule: string // the rule in one short line
  status: GoalStatus
  note: string // why this status, one short line (the appendix prints it)
  done?: string | string[] // parts that passed, one line each
  missed?: string | string[] // parts that failed, one line each
  todo?: string | string[] // parts still to measure, one line each
}

// T2-final, 1,121 values in 100 texts, models alone, same run (results/t2-final/final-evaluation.json)
const T2F = {
  // :309-310 "strict_recall": "905/1121", "char_precision": "11723/12898" (the delivered student, int8)
  student: { hidden: { n: 905, of: 1121 } as Count, precision: { n: 11723, of: 12898 } as Count },
  // :998-999 "strict_recall": "951/1121", "char_precision": "12051/13120" (GLiNER2-PII as published)
  published: { hidden: { n: 951, of: 1121 } as Count, precision: { n: 12051, of: 13120 } as Count },
}

export const GOALS: Goal[] = [
  {
    // docs/smart-goals.md, O1: judged on T1 and T2-final, models alone, plus the Swiss line with
    // the regex. Verdicts in the report, :1178-1225: T1 teacher retention 7158/7211 PASS, T1
    // published floor 7158 vs 5867 PASS, T2-final teacher retention 905/820 PASS, T2-final
    // published floor 905/1121 against 951/1121 FAIL (:1199-1204), Swiss 266/266 PASS.
    // docs/final-results.md:5 "O1 missed the T2-final published recall floor."
    id: 'O1',
    name: 'Protection',
    rule: 'Student keeps 95 % of the teacher, never below the published model',
    status: 'missed',
    note: 'T2-final: 905 of 1,121 values hidden, the published model 951 in the same run. T1, the teacher ratio and the Swiss check passed.',
    missed: `${pct(T2F.student.hidden)} hidden, below the public model's ${pct(T2F.published.hidden)}`,
  },
  {
    // docs/smart-goals.md, O2: character precision on T2-final at least GLiNER2-PII's, and the
    // 20-prompt paired run. The report, :1227-1232: 11723/12898 against 12051/13120, FAIL
    // (docs/final-results.md:40). One failed rule is enough for a miss.
    id: 'O2',
    name: 'Utility',
    rule: "At least 90 % of answers still right, precision at least the published model's",
    status: 'missed',
    note: 'T2-final character precision: 11,723 of 12,898, below the published model (12,051 of 13,120).',
    missed: `Precision ${pct(T2F.student.precision)}, below the public model's ${pct(T2F.published.precision)}`,
  },
  {
    // docs/smart-goals.md, O3: at least 8 times smaller AND 1.5 times faster on the reference
    // laptop. Size: 8.07 times (data/size.ts). Speed: on the reference laptop, an Intel Core
    // i5-1130G7, the int8 student's p95 is 303.84 ms against 518.62 ms for the 32-bit teacher
    // (results/o3/o3-reference-timing.json:100 and 256, o3_speed "pass": true at line 262;
    // data/latency.ts REFERENCE). Limit 2/3 x 518.62 = 345.75 ms. 518.62 / 303.84 = 1.71, printed
    // 1.7. Both parts passed, so O3 is met.
    // Earlier, non-reference CPU, kept off the slide: 2.2 times faster at p95 on an Intel Core
    // i7-1355U (docs/distillation.md:498-504, data/latency.ts INTEL_SPEEDUP).
    id: 'O3',
    name: 'Compression',
    rule: '8 times smaller and 1.5 times faster than the teacher',
    status: 'met',
    note: 'Both parts passed on the reference laptop.',
    done: ['8.07 times smaller', '1.7 times faster'],
  },
  {
    // docs/smart-goals.md, O4: the app adds 0 leaks and restores 100 % of the intact placeholders.
    // results/o4.md:12 (merged with #157, run of 7 December 2026, --monitoring, so the backend,
    // LLM and Sentry captures): delivered student + app rules, 100/100 planted IDs detected, 0 app
    // leaks, 111/111 restored (100 %); :14 "Both targets pass for both detectors". GLiNER2-PII:
    // 112/112 (:11). docs/final-results.md: 9/9 corruptions flagged, 0 backend calls in 6 failures.
    id: 'O4',
    name: 'No app leak',
    rule: '0 leaks added by the app, exact restoration, no silent failure',
    status: 'met',
    note: 'Four generated requests with 100 planted values, our student in the app: 111 of 111 values restored.',
    done: ['0 leaks by the app', 'Every value put back'],
  },
  {
    // docs/smart-goals.md, O5: 0 installs without a passing gate, five scenarios by 7 December.
    // Issue #67 comment: scenarios 1 to 4 passed, 0 of 2 installs without a pass (so both
    // installs had a passing gate); scenario 5 (the Sentry alert, #65) not done on 7 December,
    // so the verdict waits.
    id: 'O5',
    name: 'MLOps pipeline',
    rule: 'Only gated models installed, five demo scenarios',
    status: 'pending',
    note: 'Scenarios 1 to 4 passed. The alert scenario is not done yet.',
    done: 'Each installed model passed the gate',
    todo: 'Alert test not done yet',
  },
]
