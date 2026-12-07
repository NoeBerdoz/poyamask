// The lesson slide: what we learned, one lesson about the model and two about running it.
// Merged from two slides on 7 December (see the note at the end of this file).
// Every number comes from the public files named in each comment. Shares hidden are
// percentages of the 1,080 T2-dev values or of the 1,121 T2-final values (the ref says which),
// computed from the counts (one decimal); the counts stay in the comments, the speaker notes
// and the appendix.
// Each lesson: the number that carries it (main) against what it is compared with (versus),
// a reference that says what both numbers are (ref), a short lead, one plain sentence and a
// small picture (pic, components/LessonPicture.vue).
import { TEACHER_V1, TEACHER_V2 } from './build'
import { T2F } from './t2final'
import { GPU_TIME } from './cloud'
import { pct } from './util'

export type LessonPic = 'teacher' | 'pair' | 'student' | 'alp' | 'gate' | 'village' | 'two'
export type Lesson = { lead: string; main: string; versus?: string; ref: string; text: string; pic: LessonPic; source: string; alert?: boolean }

export const LESSONS: Lesson[] = [
  {
    // docs/teacher.md:241: teacher v1 865/1,080 on T2-dev after 2 epochs on public rows.
    // docs/teacher.md:5-9 and 52: teacher v2 added 3,000 tables, 1,500 extracts and 500 short
    // prose rows, trained one epoch, and reached 991/1,080 on T2-dev. V2 also changed its
    // supervision, learning-rate schedule and operating point (docs/teacher.md, "Operating
    // point"), so the lesson states the observed comparison, not a cause.
    lead: 'Data like our texts mattered',
    main: pct(TEACHER_V2.t2dev), // 991/1,080 = 91.8 %
    versus: pct(TEACHER_V1.t2dev), // 865/1,080 = 80.1 %
    ref: 'values hidden on T2-dev, teacher v2 vs v1',
    text: 'With tables and document extracts like our texts, v2 hid more in one epoch than v1 in two.',
    pic: 'teacher',
    source: 'docs/teacher.md',
  },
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
]

// History: the lesson "Same file, different CPU" (951 to 958 on different cloud CPUs, so the gate
// compares two models in the same run) moved to the quantization scene's notes (pages/05b-quantize-scene.md,
// data/champion.ts CLOUD_RANGE).
// Cut on 7 December to keep the talk under 8 minutes: "Distillation paid off on new texts"
// (80.7 vs 75.3, said on the T2-final slide), "Simple rounding won" (88.3 vs 86.7, said on the
// quantization slide) and "Automation leaves a record" (0 of 2 installs without a passing gate,
// NoeBerdoz/tsm-machledata-anonymizer#67, covered by goal O5).
