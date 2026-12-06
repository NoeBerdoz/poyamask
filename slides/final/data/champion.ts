// Slide 8: the champion rule for app releases (goal O5 amendment of 4 and 5 December).
// A new model ships only if its exact T2-dev recall and character precision are each at
// least the champion's. Equality passes. Sources: docs/smart-goals.md:97-103,
// docs/distillation.md:147-198, params.yaml:163-177, docs/final-results.md:14-24.
import type { Count } from './util'

// The founding champion: the locked int8 student (params.yaml:170 champion_artifact_sha256).
// Its counts in the CI release job (Actions run 47450043902, hosted x86_64) set the floors:
// params.yaml:172 min_champion_recall "951/1080", params.yaml:173 min_char_precision "12032/12683".
export const CHAMPION = {
  name: 'Our int8 student',
  recall: { n: 951, of: 1080 } as Count,
  charPrecision: { n: 12032, of: 12683 } as Count,
  run: '47450043902',
}

// The same artifact on the Mac (Apple M5 Max, QNNPACK) in W5: 954/1,080 and 12,052/12,724.
// docs/distillation.md:173-176, docs/final-results.md:7-9.
export const CHAMPION_ON_MAC = { recall: { n: 954, of: 1080 } as Count, charPrecision: { n: 12052, of: 12724 } as Count }

// The old fixed floor: GLiNER2-PII as published on T2-dev, 959/1,080 (docs/distillation.md:362).
// In CI it refused our student: 951 measured, 959 needed, eight short (docs/final-results.md:18-20,
// docs/distillation.md:175-178). On the Mac it was five short, 954 of 959
// (docs/distillation.md:149-151). Both measurements and the FAIL verdict stand.
export const OLD_FLOOR: Count = { n: 959, of: 1080 }
export const OLD_FLOOR_SHORT_CI = 8
export const OLD_FLOOR_SHORT_MAC = 5

// The next model: no challenger has been scored under the champion rule. A slide shows the
// rule with "must match" placeholders taken from CHAMPION, never an invented count.
export const NEXT_MODEL = { name: 'Next model', mustMatchRecall: CHAMPION.recall, mustMatchPrecision: CHAMPION.charPrecision }

// The other release checks every candidate must also clear (params.yaml:171-177):
// teacher retention 95/100, pooled Swiss recall 99/100, size at most 1/8, p95 ratio at most 2/3.

// Same machine, same run: the CI job scores the candidate against the champion's floors on
// frozen T2-dev (docs/distillation.md:170-172). Scoring the champion and the candidate side by
// side in the same job (paired scoring) is proposed, not merged on main (7210c89).
export const PAIRED_SCORING_MERGED = false
