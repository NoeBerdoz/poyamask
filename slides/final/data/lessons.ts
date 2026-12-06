// Slide 12: what we learned. Three lessons, one plain sentence each, with its number.
// Chosen in .review/lessons-merged.md (not shipped); the numbers come from the files below.

export type Lesson = { lead: string; number: string; text: string; source: string; alert?: boolean }

export const LESSONS: Lesson[] = [
  {
    // docs/final-results.md:7-9 and 16-19: 954/1,080 on the Mac (Apple M5 Max), 951/1,080 on
    // the hosted CI runner, same locked file. Issue #67 comment (issuecomment-7461271732),
    // last paragraph: the control gave 895 on the Mac, 889 and 890 on two runners.
    lead: 'Same model, different CPU',
    number: '954 / 951',
    text: 'The same int8 file found 954 values on a Mac and 951 on a cloud runner. A fair gate compares models on one machine.',
    source: 'docs/final-results.md',
  },
  {
    // docs/smart-goals.md:97-103, docs/distillation.md:147-154: the student missed the frozen
    // floor by five (954 of 959). The miss stays reported; the release rule changed by a dated
    // amendment, for a reason that does not depend on which model wins.
    lead: 'A miss stays a miss',
    number: '954 of 959',
    text: 'We missed our own floor by 5 values. We changed the release rule, but the miss stays in the report.',
    source: 'docs/smart-goals.md',
    alert: true,
  },
  {
    // docs/distillation.md:365-368: fp32 control 992 vs distilled 954, but control precision
    // 91.9 % fails; after int8 the distilled student keeps 954, the control falls to 895.
    lead: 'Distillation pays later',
    number: '954 vs 895',
    text: 'Before int8, the control student found more. After int8, the student taught by the teacher kept 954, the control fell to 895.',
    source: 'docs/distillation.md',
  },
]
