// The two lesson slides: what we learned about building the model, and about running it.
// Every number comes from the public files named in each comment. Shares hidden are
// percentages of the 1,080 T2-dev values, computed from the counts (one decimal); the counts
// stay in the comments, the speaker notes and the appendix.
// Each lesson: the number that carries it (main) against what it is compared with (versus),
// a reference that says what both numbers are (ref), a short lead, one plain sentence and a
// small picture (pic, components/LessonPicture.vue).
import { DISTILLED, CONTROL, QAT_INT8 } from './distillation'
import { PUBLISHED, TEACHER_V1, TEACHER_V2 } from './build'
import { GPU_TIME } from './cloud'
import { pct } from './util'

export type LessonPic = 'teacher' | 'pair' | 'student' | 'alp' | 'gate' | 'village' | 'two'
export type Lesson = { lead: string; main: string; versus?: string; ref: string; text: string; pic: LessonPic; source: string; alert?: boolean }

export const MODEL_LESSONS: Lesson[] = [
  // In the order of the three build steps. Each lesson is said on its build slide first, so the
  // sentences stay short here.
  {
    // docs/teacher.md:241: teacher v1 865/1,080 on T2-dev after 2 epochs on public rows.
    // docs/teacher.md:5-9 and 52: teacher v2 added 3,000 tables, 1,500 extracts and 500 short
    // prose rows, trained one epoch, and reached 991/1,080 on T2-dev. V2 also changed its
    // supervision, learning-rate schedule and operating point (docs/teacher.md, "Operating
    // point"), so the lesson states the observed comparison, not a cause.
    lead: 'Teacher v2 hid more in one epoch',
    main: pct(TEACHER_V2.t2dev), // 991/1,080 = 91.8 %
    versus: pct(TEACHER_V1.t2dev), // 865/1,080 = 80.1 %
    ref: 'values hidden, teacher v2 vs v1',
    text: 'The one-epoch v2 recipe, with tables and document extracts, hid more than the two-epoch v1 recipe.',
    pic: 'teacher',
    source: 'docs/teacher.md',
  },
  {
    // docs/distillation.md:430-433: fp32 control 992 vs distilled 954, but the control's precision
    // fails the floor (docs/distillation.md:447-449); after int8 the distilled student keeps 954,
    // the control falls to 895.
    lead: 'The teacher helped most after int8',
    main: pct(DISTILLED.int8.recall), // 954/1,080 = 88.3 %
    versus: pct(CONTROL.int8.recall), // 895/1,080 = 82.9 %
    ref: 'values hidden after int8, student vs control',
    text: 'Rounded to int8, our student lost nothing. The control, trained without the teacher, lost much more.',
    pic: 'pair',
    source: 'docs/distillation.md',
  },
  {
    // docs/distillation.md:431 and 434: PTQ int8 954/1,080, QAT int8 936/1,080 on T2-dev.
    lead: 'Simple rounding won',
    main: pct(DISTILLED.int8.recall), // 954/1,080 = 88.3 %
    versus: pct(QAT_INT8.recall), // 936/1,080 = 86.7 %
    ref: 'values hidden, rounding after vs during training',
    text: 'Rounding once after training kept more than training with the rounding.',
    pic: 'student',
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
    main: `${GPU_TIME.waitH} h`,
    versus: `${GPU_TIME.computeH} h`,
    ref: 'waiting for a cloud GPU vs computing',
    text: 'We waited longer for a GPU than we computed. Cheaper Spot GPUs in another region ran our jobs.',
    pic: 'alp',
    source: 'docs/distillation.md',
  },
  {
    // docs/smart-goals.md:97-114, docs/distillation.md:147-154: 954 hidden, target 959 (the
    // published model); O1 stays frozen and reports the miss; the release rule changed by a
    // dated amendment.
    lead: 'A miss stays a miss',
    main: pct(DISTILLED.int8.recall), // 954/1,080 = 88.3 %
    versus: pct(PUBLISHED.t2dev), // 959/1,080 = 88.8 %, the frozen O1 floor
    ref: 'student vs published model, our frozen target',
    text: 'We changed the release rule, but the miss stays in our report.',
    pic: 'gate',
    source: 'docs/smart-goals.md',
    alert: true,
  },
  {
    // NoeBerdoz/tsm-machledata-anonymizer#67, comment of 6 December: installed versions without a
    // passing gate 0 of 2; every gate run and approval is a public GitHub Actions run.
    lead: 'Automation leaves a record',
    main: '0 of 2',
    ref: 'installs without a passing gate',
    text: 'Gate and approval run in GitHub Actions, so every install leaves a public record.',
    pic: 'two',
    source: 'NoeBerdoz/tsm-machledata-anonymizer#67',
  },
]

// History: the lesson "Same file, different CPU" (951 to 958 on different cloud CPUs, so the gate
// compares two models in the same run) moved to the quantization scene's notes (pages/05b-quantize-scene.md,
// data/champion.ts CLOUD_RANGE).
