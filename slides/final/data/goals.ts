// The goals slide (pages/11-goals.md): the five SMART goals, met or not, on 7 December 2026,
// after the one run on T2-final (the final test set, read once at the end), the paired O2
// utility run and the last O5 scenario.
//   'met'      the cow earns her crown, her bell and the feast
//   'missed'   the storm: rain, a red bolt under the cloud, she hangs her head
//   'pending'  she waits, a thought bubble with three dots: the verdict needs something we do
//              not have yet
// Sources: docs/smart-goals.md (the frozen rules) and docs/final-results.md (its T2-final and O2
// utility sections, on main); the T2-final report results/t2-final/final-evaluation.json (line
// numbers in data/t2final.ts and below); results/o2/ (#162); results/o4.md (#157);
// results/o5/README.md (#163); the demonstration evidence, the public comments on issue #67
// (issuecomment-7461271732, scenarios 1 to 4, and issuecomment-7479503077, all five).
//
// On the slide, `done` lines get a tick, `missed` lines a red cross and `todo` lines an empty
// box: keep each one short and give its number. The reader appendix prints `note` only, so
// each note stands on its own.
import { pct, type Count } from './util'
// T2-final counts, models alone, same run, each with its line in the report:
// student 905/1,121 hidden and 11,723/12,898 precision, published 951/1,121 and 12,051/13,120
import { T2F } from './t2final'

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

// O2 paired utility, test prompts: results/o2/pseudonymized-fb867e9755cc44b6aecf731d0ed08f2a.json
// :574-579 "total": 20, "solved_without": 20, "solved_with": 17, "solved_in_both": 17,
// "utility": 0.85 (docs/final-results.md, O2 utility: FAIL, below the frozen 90 %)
const O2_UTILITY = { n: 17, of: 20 } as Count
const O2_FLOOR = { n: 90, of: 100 } as Count
// O1 on the slide: the gap to the published model (GLiNER2-PII) on T2-final, in percentage points,
// rounded to a whole point: 951 - 905 = 46 of 1,121 values, 4.1 points.
const GAP_POINTS = Math.round((100 * (T2F.published.hidden.n - T2F.student.hidden.n)) / T2F.student.hidden.of)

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
    missed: `${pct(T2F.student.hidden)} hidden, ${GAP_POINTS} points below GLiNER2-PII`,
  },
  {
    // docs/smart-goals.md, O2: the 20-prompt paired run (utility at least 90 %) and character
    // precision on T2-final at least GLiNER2-PII's. Both failed: utility 17 of 20 = 85 % (above,
    // O2_UTILITY), precision 11723/12898 against 12051/13120 (the T2-final report :1227-1232).
    id: 'O2',
    name: 'Utility',
    rule: "At least 90 % of answers still right, precision at least the published model's",
    status: 'missed',
    note: 'Paired run: 17 of 20 test prompts solved with placeholders, 20 of 20 without. T2-final character precision: 11,723 of 12,898, below the published model (12,051 of 13,120).',
    missed: `${pct(O2_UTILITY, 0)} of answers still right, below the ${pct(O2_FLOOR, 0)} target`,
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
    // The speed is the PyTorch student's on that laptop: since 9 December the talk presents the
    // web app, so the slide names PyTorch. The web file passed the same speed rule in
    // Chrome on that laptop (data/latency.ts WEB_REFERENCE): it is in the notes, not on the slide,
    // and it does not change this verdict.
    id: 'O3',
    name: 'Compression',
    rule: '8 times smaller and 1.5 times faster than the teacher',
    status: 'met',
    note: '8.07 times smaller than the teacher. In PyTorch on our reference laptop, 1.7 times faster at p95.',
    done: ['8.07 times smaller', '1.7 times faster in PyTorch'],
  },
  {
    // docs/smart-goals.md, O4: the app adds 0 leaks and restores 100 % of the intact placeholders.
    // results/o4.md:12 (merged with #157, run of 7 December 2026, --monitoring, so the backend,
    // LLM and Sentry captures): delivered student + app rules, 100/100 planted IDs detected, 0 app
    // leaks, 111/111 restored (100 %); :14 "Both targets pass for both detectors". GLiNER2-PII:
    // 112/112 (:11). docs/final-results.md: 9/9 corruptions flagged, 0 backend calls in 6 failures.
    // The test ran our laptop app's Python code (results/o4.md:3), not the web page. The slide line
    // says what O4 measures (the app adds no leak); the speaker notes name the laptop app.
    id: 'O4',
    name: 'No app leak',
    rule: '0 leaks added by the app, exact restoration, no silent failure',
    status: 'met',
    note: 'Four test requests with our student, in our laptop app only: zero leaks added, all 111 placeholders put back.',
    done: 'Our app adds no leak',
  },
  {
    // docs/smart-goals.md, O5: 0 installs without a passing gate, five scenarios by 7 December.
    // NoeBerdoz/poyamask#67: issuecomment-7461271732 (6 December) records two student installs.
    // The 4 December comment records four teacher installs. The 7 December comment confirms
    // all five scenarios and 0 of 6 installs without a passing gate. results/o5/README.md
    // (NoeBerdoz/poyamask#163): scenario 5, the Sentry monitor on the
    // p95 of pseudonymization_time over 10 minutes, critical above 10,000 ms, opened issue
    // PYTHON-3 at 11:27 CET with an evaluated p95 of 12,201.227 ms; the e-mail alert arrived.
    id: 'O5',
    name: 'MLOps pipeline',
    rule: 'Only gated models installed, five demo scenarios',
    status: 'met',
    note: '5 of 5 scenarios passed. All 6 installs passed the gate (4 teacher, 2 student). Dec 7 alert: p95 12,201 ms, above 10,000 ms.',
    done: ['Quality gate stops bad models', 'Slowdown alert works'],
  },
]
