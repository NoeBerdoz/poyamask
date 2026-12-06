// The two lesson slides: what we learned about building the model, and about running it.
// Every number comes from the public files named in each comment.

export type Lesson = { lead: string; number: string; text: string; source: string; alert?: boolean }

export const MODEL_LESSONS: Lesson[] = [
  // In the order of the three build steps. Each lesson is said on its build slide first, so the
  // sentences stay short here.
  {
    // docs/teacher.md:241: teacher v1 865/1,080 on T2-dev after 2 epochs on public rows.
    // docs/teacher.md:5-9 and 52: teacher v2 added 3,000 tables, 1,500 extracts and 500 short
    // prose rows, trained one epoch, and reached 991/1,080 on T2-dev.
    lead: 'Real formats beat more training',
    number: '865 / 991',
    text: 'Tables and document extracts helped more than a second epoch.',
    source: 'docs/teacher.md',
  },
  {
    // docs/distillation.md:430-433: fp32 control 992 vs distilled 954, but the control's precision
    // fails the floor (docs/distillation.md:447-449); after int8 the distilled student keeps 954,
    // the control falls to 895.
    lead: 'The teacher helped most after int8',
    number: '954 / 895',
    text: 'After int8, our student kept 954. The control fell to 895.',
    source: 'docs/distillation.md',
  },
  {
    // docs/distillation.md:431 and 434: PTQ int8 954/1,080, QAT int8 936/1,080 on T2-dev.
    lead: 'Simple rounding won',
    number: '954 / 936',
    text: 'Rounding after training kept more than training with rounding.',
    source: 'docs/distillation.md',
  },
]

export const MLOPS_LESSONS: Lesson[] = [
  {
    // docs/distillation.md:538-541 (data/cloud.ts GPU_TIME): from 23 November to 3 December the
    // Vertex GPU wait log recorded 35.9 h of waiting and 22.2 h of computing. One screen needed six
    // placements, the sixth on Spot in us-central1 (docs/distillation.md:388); both full student
    // runs completed on their first L4 Spot placement in us-central1 (docs/distillation.md:399-400).
    lead: 'GPUs were the bottleneck',
    number: '35.9 h / 22.2 h',
    text: 'We waited longer for a cloud GPU than we computed. Spot GPUs in another region ran our jobs.',
    source: 'docs/distillation.md',
  },
  {
    // docs/smart-goals.md:97-114, docs/distillation.md:147-154: 954 hidden, target 959 (the
    // published model); O1 stays frozen and reports the miss; the release rule changed by a
    // dated amendment.
    lead: 'A miss stays a miss',
    number: '954 / 959',
    text: 'We changed the release rule, but the miss stays in our report.',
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

// History: the lesson "Same file, different CPU" (951 to 958 on different cloud CPUs, so the gate
// compares two models in the same run) moved to the quantization slide (pages/04c-quantize.md,
// data/champion.ts CLOUD_RANGE).
