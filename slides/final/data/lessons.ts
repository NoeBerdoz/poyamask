// The two lesson slides: what we learned about building the model, and about running it.
// Every number comes from the public files named in each comment. Shares hidden are
// percentages of the 1,080 T2-dev values or of the 1,121 T2-final values (the ref says which),
// computed from the counts (one decimal); the counts stay in the comments, the speaker notes
// and the appendix.
// Each lesson: the number that carries it (main) against what it is compared with (versus),
// a reference that says what both numbers are (ref), a short lead, one plain sentence and a
// small picture (pic, components/LessonPicture.vue).
import { DISTILLED, QAT_INT8 } from './distillation'
import { TEACHER_V1, TEACHER_V2 } from './build'
import { T2F } from './t2final'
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
    ref: 'values hidden on T2-dev, teacher v2 vs v1',
    text: 'The one-epoch v2 recipe, with tables and document extracts, hid more than the two-epoch v1 recipe.',
    pic: 'teacher',
    source: 'docs/teacher.md',
  },
  {
    // T2-final, read once on 7 December 2026 (data/t2final.ts, results/t2-final/final-evaluation.json
    // :204 and :1057): distilled student int8 905/1,121, control student int8 (same size and data,
    // gold labels only) 844/1,121. On T2-dev the same pair after int8 was 954 vs 895/1,080
    // (docs/distillation.md:430-433), and in fp32 the control led on recall but failed the
    // precision floor (docs/distillation.md:447-449): the distillation scene tells that part.
    lead: 'Distillation paid off on new texts',
    main: pct(T2F.student.hidden), // 905/1,121 = 80.7 %
    versus: pct(T2F.control.hidden), // 844/1,121 = 75.3 %
    ref: 'values hidden on T2-final, student vs control',
    text: 'On T2-final, texts never used before, our int8 student hid more than the control trained on gold labels only.',
    pic: 'pair',
    source: 'results/t2-final/final-evaluation.json',
  },
  {
    // docs/distillation.md:431 and 434: PTQ int8 954/1,080, QAT int8 936/1,080 on T2-dev.
    lead: 'Simple rounding won',
    main: pct(DISTILLED.int8.recall), // 954/1,080 = 88.3 %
    versus: pct(QAT_INT8.recall), // 936/1,080 = 86.7 %
    ref: 'on T2-dev, rounding after vs during training',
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
    // T2-final (data/t2final.ts, results/t2-final/final-evaluation.json:1199-1204): student
    // 905/1,121 against the published model's 951/1,121 in the same run, verdict FAIL. The SMART
    // rules were frozen at the seminar talk with dated amendments before the run
    // (docs/smart-goals.md:97-114) and nothing changed after it. The release rule (champion)
    // changed by a dated amendment; O1 kept the frozen rule (docs/distillation.md:147-154).
    lead: 'A miss stays a miss',
    main: pct(T2F.student.hidden), // 905/1,121 = 80.7 %
    versus: pct(T2F.published.hidden), // 951/1,121 = 84.8 %, the frozen O1 floor on T2-final
    ref: 'on T2-final, student vs public model',
    text: 'We froze our goals before T2-final and kept the frozen scoring rules. The miss stays in our report.',
    pic: 'gate',
    source: 'docs/smart-goals.md',
    alert: true,
  },
  {
    // NoeBerdoz/tsm-machledata-anonymizer#67, comment of 6 December: installed versions without a
    // passing gate 0 of 2; every gate run and approval is a public GitHub Actions run. The install
    // history itself is local (SQLite), linked to the public run by its gate run ID and archive
    // hash (docs/model-registry.md:144-148, 161-164; docs/demonstration.md:181).
    lead: 'Automation leaves a record',
    main: '0 of 2',
    ref: 'installs without a passing gate',
    text: 'The gate and approval have public Actions records. Both observed installs matched a passing gate.',
    pic: 'two',
    source: 'NoeBerdoz/tsm-machledata-anonymizer#67',
  },
]

// History: the lesson "Same file, different CPU" (951 to 958 on different cloud CPUs, so the gate
// compares two models in the same run) moved to the quantization scene's notes (pages/05b-quantize-scene.md,
// data/champion.ts CLOUD_RANGE).
