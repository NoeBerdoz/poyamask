// Slide 12: what we learned. Three lessons, one plain sentence each, with its number.
// Chosen in .review/lessons-merged.md (not shipped); the numbers come from the files below.

export type Lesson = { lead: string; number: string; text: string; source: string; alert?: boolean }

export const LESSONS: Lesson[] = [
  {
    // docs/distillation.md:203-216 (6 December entry): the locked champion gave 958/1080 twice
    // on Xeon 6975P-C (runs 47679087504, 47682085708), 957/1080 on Xeon Platinum 8573C (run
    // 47680488755), 956/1080 earlier; 951/1080 in the founding CI run 47450043902
    // (docs/final-results.md:16-19). Same CPU model, same count. data/champion.ts CLOUD_RANGE.
    // AMD EPYC 9V45: 956/1080 in run 47696280393 (the first paired release run, data/champion.ts).
    // Paired scoring since NoeBerdoz/tsm-machledata-anonymizer#154 (docs/distillation.md:218-234).
    lead: 'Same file, different CPU',
    number: '951 to 958',
    text: 'Across cloud runs, one int8 file found a different count on different CPUs. So our gate now compares two models on one machine.',
    source: 'docs/distillation.md',
  },
  {
    // docs/smart-goals.md:97-103, docs/distillation.md:147-154: the student missed the frozen
    // floor by five (954 of 959). The miss stays reported; the release rule changed by a dated
    // amendment, for a reason that does not depend on which model wins.
    lead: 'A miss stays a miss',
    number: '954 / 959',
    text: '954 hidden, target 959. We changed the release rule, but the miss stays in our report.',
    source: 'docs/smart-goals.md',
    alert: true,
  },
  {
    // docs/distillation.md:430-433: fp32 control 992 vs distilled 954, but control precision
    // 91.9 % fails; after int8 the distilled student keeps 954, the control falls to 895.
    lead: 'Distillation paid off after int8',
    number: '954 / 895',
    text: 'Before int8 the control found more. After int8 our student hid more.',
    source: 'docs/distillation.md',
  },
]
