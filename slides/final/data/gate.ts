// The MLOps workflow slide and the appendix: the quality gate in the demonstration (goal O5).
// Two rules, one after the other:
//   - from 4 to 9 December, a fixed floor and a person's approval (rehearsed on 5 and 6
//     December; GATE_CASES, DOWNLOAD_FAIL and DEMO_FLOOR below are that history);
//   - since 9 December (NoeBerdoz/poyamask#184), the champion/challenger gate without approval
//     (CHAMPION_RUN and the duels at the end of this file).
// Source of the history: the public evidence comment on NoeBerdoz/poyamask#67, "Rehearsal with the students,
// 5 and 6 December" (github.com/NoeBerdoz/poyamask/issues/67#issuecomment-7461271732), table
// rows 1 to 4 and its last two paragraphs. Each run is a public GitHub Actions run.
import type { Count } from './util'

// The frozen demonstration floor: params.yaml:190 min_recall "837/1080" (77.50 %). Until
// 9 December a model passed when its exact T2-dev recall was at least this. It no longer decides
// a publication; it stays in params.yaml for the training pipeline's own check
// (docs/demonstration.md, "Why the floor was not enough").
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
  // publication skipped". The same 806/1080 in its other floor runs: 47412169102 (4 December),
  // 47699124064 (6 December) and 47905791906 (7 December), each gate.log "demonstration recall:
  // FAIL - 806/1080". Against the champion in one job: run 48320036911 (WEAKER_DUEL below).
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

// Scenario 5, the Sentry alert: "to do, waits for the Sentry alert of #65" (NoeBerdoz/poyamask#65).
export const ALERT_DONE = false

// "Installed versions without a passing gate: 0 of 2." (same comment, paragraph after the table)
export const INSTALLS_WITHOUT_PASS: Count = { n: 0, of: 2 }

// ---------- since 9 December 2026: the champion/challenger gate, without approval ----------
// docs/demonstration.md, "How a model reaches production (9 December 2026)": each channel
// scores the challenger and its own champion (the MLflow alias `champion`) in the same job and
// decides with exact fractions; equality passes; on PASS the publish job registers the
// challenger and sets the alias on it, without approval. A person merges each code change and
// can roll a channel back (.github/workflows/rollback.yml).

// The first publication without approval: Actions run 48298624542, 9 December 2026, on main
// 116e95d (NoeBerdoz/poyamask#184), scenario publish-delivered-student. Evidence: the run's
// artifacts demo-gate-evidence, web-gate-evidence and web-deploy-evidence.
export const CHAMPION_RUN = '48298624542'

// Desktop channel (pii-student-demo), demo-gate-evidence/gate.log of that run:
//   "champion recall: PASS - challenger 956/1080 >= champion 956/1080"
//   "champion character precision: PASS - challenger 12063/12754 >= champion 12063/12754"
// on an AMD EPYC 7763 runner (onednn, reduced range; runtime.json). The challenger was the
// delivered student published again, the very archive of the champion (a450a8ca...), so the
// same-job counts are equal. Champion: version 4 (bootstrap, champion.json); the publish job
// logged "pii-student-demo@champion -> 5". The same file finds 954/1,080 on an Apple silicon
// laptop (data/champion.ts CHAMPION_ON_MAC): int8 counts move with the CPU, so both are scored
// in one job.
export const DESKTOP_DUEL = {
  challenger: { n: 956, of: 1080 } as Count,
  champion: { n: 956, of: 1080 } as Count,
  charPrecision: { n: 12063, of: 12754 } as Count,
  model: 'pii-student-demo',
  from: 4,
  to: 5,
}

// Web channel (pii-student-web), web-gate-evidence/web-gate.json of that run: the ONNX archive
// exported in CI and the web champion (version 1, bootstrap, de0e0f83...) scored in the same job
// with native ONNX Runtime 1.32.0 (basic): "challenger 952/1080 >= champion 952/1080",
// "challenger 12019/12688 >= champion 12019/12688", "154729303 bytes <= 155555553 bytes",
// "105/105 texts with equal labelled spans, ORT Web 1.31.1 vs native 1.32.0 at basic". Published
// as models:/pii-student-web/2; web-deploy-evidence/served.json: the live site serves its four
// model files with the recorded SHA-256. Never compared with the PyTorch champion.
export const WEB_DUEL = {
  challenger: { n: 952, of: 1080 } as Count,
  champion: { n: 952, of: 1080 } as Count,
  charPrecision: { n: 12019, of: 12688 } as Count,
  parity: { n: 105, of: 105 } as Count,
  sizeBytes: 154729303,
  maxSizeBytes: 155555553,
  model: 'pii-student-web',
  from: 1,
  to: 2,
}

// The browser port against PyTorch on one machine: docs/browser-detection.md, "Step 8" and "The
// browser-port amendment, 7 December 2026". Scored in one run on an Apple M5 Max laptop
// (results/browser/onnx-gate-t2dev-2.json): the ONNX archive of the variant the site serves
// (weight-only per-channel int8, 154,729,299 bytes) protected 952/1080 (characters 12019/12705)
// and the PyTorch int8 champion (a450a8ca..., QNNPACK) 954/1080 (12052/12724). The same PyTorch
// file finds 951 to 958 of 1,080 on other machines (same doc, the band table), so the 2 values
// are within what the CPU alone moves.
export const PORT_ON_MAC = {
  onnx: { n: 952, of: 1080 } as Count,
  pytorch: { n: 954, of: 1080 } as Count,
  onnxChars: { n: 12019, of: 12705 } as Count,
  pytorchChars: { n: 12052, of: 12724 } as Count,
}

// What the site serves now: the site was published again on 10 December 2026 by Actions run
// 48651436770 (main 82c0c8e), to ship a fix of the masking of earlier chat turns
// (NoeBerdoz/poyamask#197). Hosting release message "pii-student-web v5", archive SHA-256
// 4628a111a99a4adc288f43f7f869b73a57e7dddc1879bc449c0341abaa177cae, with the same model.onnx
// (45936eba..., 149,531,376 bytes) as before. The web gate of that run scored the new archive and
// the previous one in the same job: 952/1080 each (12019/12688 characters), and Chrome agreed
// with native ONNX Runtime on 105/105 texts. So WEB_DUEL's counts still hold for the served file.
// https://poyamask.web.app/src/approved.js, read on 10 December 2026, names this archive. The
// three archive file sizes in data/web.ts (model.onnx, tokenizer.json, labels.json) match
// this release; the site also serves a separately pinned tokenizer_config.json.
export const WEB_RELEASE = { run: '48651436770', version: 5, archive: '4628a111' }

// The weaker model (teacher v1 after one epoch) against the champion in the same job: Actions
// run 48320036911, 9 December 2026, on main 4e68d25, scenario degraded-epoch-1, MLflow run
// ab4dbbc8dcfb4b81a2faf782f45f259f. demo-gate-evidence/gate.log of that run:
//   "champion recall: FAIL - challenger 806/1080 < champion 956/1080"
//   "champion character precision: PASS - challenger 10301/10785 >= champion 12072/12712"
//   "teacher recall: FAIL - 806/865 of teacher v1 < 95/100"
//   "Swiss recall: PASS - 260/260 >= 99/100"
//   "model size: FAIL - 1244445146 bytes > 155555553 bytes" (the full-size fp32 checkpoint)
//   "p95 latency: FAIL - 793.06 ms > 2/3 of teacher v1's 799.55 ms"
//   "FAIL (champion/challenger, desktop)": nothing published.
// The champion was version 5, the one run 48298624542 promoted (gate.json: source alias), on an
// AMD EPYC 9V74 runner. Its precision passes, but recall and precision must each be at least the
// champion's, so recall alone refuses it.
export const WEAKER_DUEL = {
  run: '48320036911',
  challenger: { n: 806, of: 1080 } as Count,
  champion: { n: 956, of: 1080 } as Count,
  charPrecision: { challenger: { n: 10301, of: 10785 } as Count, champion: { n: 12072, of: 12712 } as Count },
  championVersion: 5,
}

// A later run of the web channel against the web champion (v2): Actions run 48360099580,
// 9 December 2026, scenario publish-control-student with web on, DEMO_REV e8cb75b. The challenger
// is the control student (student-control-int8) exported to ONNX and judged at the page's fixed
// cutoff 0.40 (docs/browser-detection.md, "The control student on the web, 9 December 2026"); the
// champion is pii-student-web v2 (champion.json: source alias). web-gate-evidence/web-gate.json:
//   "web champion recall: challenger 973/1080 >= champion 952/1080" (PASS)
//   "web champion character precision: challenger 12173/12965 < champion 12019/12688" (FAIL,
//    93.9 % against 94.7 %)
//   "model size: 154729303 bytes <= 155555553 bytes" (PASS)
//   "browser parity: 105/105 texts with equal labelled spans" (PASS)
//   verdict FAIL, expected FAIL, MLflow run 299ea2ae8a5c45af89b511f279b8d749: nothing published.
// In the same run the desktop gate refused the same control on recall: demo-gate-evidence/gate.log
// "champion recall: FAIL - challenger 891/1080 < champion 958/1080" (CONTROL_DESKTOP below).
export type WebRefusal = {
  run: string
  challenger: Count
  champion: Count
  charPrecision: { challenger: Count; champion: Count }
  verdict: 'FAIL' | 'PASS'
}
export const WEB_REFUSAL: WebRefusal | null = {
  run: '48360099580',
  challenger: { n: 973, of: 1080 },
  champion: { n: 952, of: 1080 },
  charPrecision: { challenger: { n: 12173, of: 12965 }, champion: { n: 12019, of: 12688 } },
  verdict: 'FAIL',
}
// The same control student on the desktop channel, same run 48360099580: recall 891/1080 against
// the desktop champion's 958/1080 (FAIL); character precision 11460/11918 against 12083/12735.
export const CONTROL_DESKTOP = { challenger: { n: 891, of: 1080 } as Count, champion: { n: 958, of: 1080 } as Count }

// The control student under the new rule: not run yet. docs/demonstration.md, scenario 4: on
// the laptop it finds 895/1,080 against the champion's 954/1,080, so it would be refused. On
// 7 December it passed the 837 floor and was published.
export const CONTROL_ON_MAC = { control: { n: 895, of: 1080 } as Count, champion: { n: 954, of: 1080 } as Count }
