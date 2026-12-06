// The two lesson slides: what we learned about building the model, and about running it.
// Chosen from .review/lessons-merged.md and .review/lessons-neon.md (review notes, not
// shipped); every number comes from the public files named in each comment.

export type Lesson = { lead: string; number: string; text: string; source: string; alert?: boolean }

export const MODEL_LESSONS: Lesson[] = [
  {
    // docs/distillation.md:430-433: fp32 control 992 vs distilled 954, but the control's precision
    // fails the floor (docs/distillation.md:447-449); after int8 the distilled student keeps 954,
    // the control falls to 895.
    lead: 'Distillation paid off after int8',
    number: '954 / 895',
    text: 'Before int8 the control found more. After int8 our student hid more.',
    source: 'docs/distillation.md',
  },
  {
    // docs/teacher.md:238-241: teacher v1 recall 99.12 % (7,211/7,275) on T1 but 865/1,080 on
    // T2-dev. docs/teacher.md:5-9 and 52: teacher v2 added 3,000 tables, 1,500 extracts and 500
    // short prose rows, trained one epoch, and reached 991/1,080 on T2-dev.
    lead: 'Real formats beat more training',
    number: '865 / 991',
    text: 'Two epochs on synthetic rows gave 865. Real formats and better labels gave 991, in one epoch.',
    source: 'docs/teacher.md',
  },
  {
    // docs/distillation.md:431 and 434: PTQ int8 954/1,080, QAT int8 936/1,080 on T2-dev.
    lead: 'Simple rounding won',
    number: '954 / 936',
    text: 'Rounding the trained model kept more than training with the rounding.',
    source: 'docs/distillation.md',
  },
]

export const MLOPS_LESSONS: Lesson[] = [
  {
    // Across cloud runs, the same locked int8 file found 951 to 958 values (data/champion.ts
    // CLOUD_RANGE). With the runtime fixed (oneDNN reduced range): 958 twice on Xeon 6975P-C
    // (runs 47679087504, 47682085708), 957 on Xeon Platinum 8573C (run 47680488755), 956 on AMD
    // EPYC 9V45 (run 47696280393). docs/distillation.md:203-216; 951 in run 47450043902 (engine
    // not recorded, docs/final-results.md:16-19). Paired scoring since
    // NoeBerdoz/tsm-machledata-anonymizer#154 (docs/distillation.md:218-234).
    lead: 'Same file, different CPU',
    number: '951 to 958',
    text: 'The same int8 file found a different count on different CPUs. So the gate compares two models in the same run.',
    source: 'docs/distillation.md',
  },
  {
    // docs/smart-goals.md:97-114, docs/distillation.md:147-154: 954 hidden, target 959 (the
    // published model); O1 stays frozen and reports the miss; the release rule changed by a
    // dated amendment.
    lead: 'A miss stays a miss',
    number: '954 / 959',
    text: '954 hidden, target 959. We changed the release rule, but the miss stays in our report.',
    source: 'docs/smart-goals.md',
    alert: true,
  },
  {
    // NoeBerdoz/tsm-machledata-anonymizer#67, comment of 6 December: installed versions without a
    // passing gate 0 of 2; every gate run and approval is a public GitHub Actions run.
    lead: 'Automation made evidence',
    number: '0 of 2',
    text: 'Gate and approval run in GitHub Actions, so every install has a passing gate on record.',
    source: 'NoeBerdoz/tsm-machledata-anonymizer#67',
  },
]
