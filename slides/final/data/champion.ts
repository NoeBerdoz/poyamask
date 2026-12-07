// The champion rule for app releases (goal O5 amendments of 4, 5 and 6 December).
// A new model ships only if its exact T2-dev recall and, separately, its exact character
// precision are each at least the champion's, measured in the same release job, on the same
// runner and runtime. Equality passes. The other release checks keep their thresholds.
// Sources: docs/distillation.md:147-243 ("Inputs and failures", entries of 4, 5 and 6 December),
// docs/smart-goals.md:97-114, params.yaml:163-187 (quality_gate.release), PR #154 (adc1887).
import type { Count } from './util'

// The champion: the locked int8 student, the model the app installs today. Its pins
// (archive, file inventory, export digest and size, selection report, POLICY31, cutoff 0.40)
// are in params.yaml quality_gate.release; the release job verifies them before loading it.
export const CHAMPION = { name: 'Our int8 student' }

// Paired scoring: the release job scores the locked champion in the same job and runtime as
// the candidate (docs/distillation.md:218-234). Merged on main in adc1887 (PR #154).
export const PAIRED_SCORING_MERGED = true

// The first release run under the paired rule PASSED: Actions run 47696280393 on main adc1887,
// MLflow run af020f9256f14cde920abe203905f92a, AMD EPYC 9V45, oneDNN reduced range. The
// champion and the candidate (the same locked file) both scored 956/1080 recall and 12072/12712
// character precision in the same job: a tie, which passes. It proves the paired job runs and
// the champion ties itself on one machine. No challenger has been tested under this rule.
export const PAIRED_PASS_CONFIRMED = true
export const PAIRED_PASS_RUN: string | null = '47696280393'
export const PAIRED_PASS = { recall: { n: 956, of: 1080 } as Count, charPrecision: { n: 12072, of: 12712 } as Count }

// History only. The founding static floors were the champion's counts in the CI release job
// (Actions run 47450043902, MLflow 8aee0a76d980459f84ec246e0f0f0986). Since 6 December they
// are no longer used: params.yaml:170-171 ("History" comment in quality_gate.release),
// docs/smart-goals.md:110-111.
export const FOUNDING_CI = {
  recall: { n: 951, of: 1080 } as Count,
  charPrecision: { n: 12032, of: 12683 } as Count,
  run: '47450043902',
}

// The same locked file on an Apple silicon laptop (QNNPACK; docs/distillation.md names its processor) in W5: 954/1,080 and 12,052/12,724.
// docs/distillation.md:173-176, docs/final-results.md:7-9.
export const CHAMPION_ON_MAC = { recall: { n: 954, of: 1080 } as Count, charPrecision: { n: 12052, of: 12724 } as Count }

// The champion on cloud CPUs with oneDNN forced to reduced range (docs/distillation.md:203-216):
//   958/1080, 12083/12735 on Xeon 6975P-C (runs 47679087504 and 47682085708, identical)
//   957/1080, 12082/12818 on Xeon Platinum 8573C (run 47680488755)
//   956/1080, 12063/12754 earlier, CPUs not logged
//   956/1080, 12072/12712 on AMD EPYC 9V45 (run 47696280393, the first paired release run)
// With the founding CI count of 951 (run 47450043902, engine not recorded): 951 to 958 across
// runs. With the runtime fixed: one CPU 958 twice, another 957, a third 956.
export const CLOUD_RANGE = { low: 951, high: 958, of: 1080 }

// The old fixed floor: GLiNER2-PII as published on T2-dev, 959/1,080 (docs/distillation.md:427).
// It refused our student: 954 on an Apple silicon laptop, five short (docs/distillation.md:149-151), and 951 in
// CI, eight short (docs/final-results.md:14-20, docs/distillation.md:175-178). Both
// measurements and the FAIL verdict stand. The slides quote the Apple silicon count (954 of 959), as
// O1 does.
export const OLD_FLOOR: Count = { n: 959, of: 1080 }
export const OLD_FLOOR_SHORT_CI = 8
export const OLD_FLOOR_SHORT_MAC = 5

// The next model: not trained yet. A slide shows the rule, never an invented count.
export const NEXT_MODEL = { name: 'Next model' }

// The other release checks every candidate must also clear (params.yaml:183-187):
// teacher retention 95/100, pooled Swiss recall 99/100, size at most 1/8, p95 ratio at most 2/3.
