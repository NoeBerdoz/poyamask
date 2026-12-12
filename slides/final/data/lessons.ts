// The lesson slide: what we learned, one lesson about the model, one about the cloud and one
// about the browser. Rewritten on 13 December (see the note at the end of this file).
// Every number comes from the public files named in each comment. Shares hidden are
// percentages of the 1,080 T2-dev values, computed from the counts (one decimal); the counts
// stay in the comments and the speaker notes.
// Each lesson: a short lead (a finding a teammate can read aloud), one plain sentence, the
// number that carries it (main) against what it is compared with (versus, optional), a
// reference that says what the number is (ref) and a small picture (pic,
// components/LessonPicture.vue).
import { DISTILL, PUBLISHED } from './build'
import { GPU_TIME } from './cloud'
import { WEB_DUEL } from './gate'
import { TEACHER_ONNX_T2DEV, WEB_STUDENT_ONNX_BYTES, WEB_TEACHER_ONNX_BYTES } from './web'
import { fmtCount, pct } from './util'

export type LessonPic = 'teacher' | 'pair' | 'student' | 'alp' | 'gate' | 'village' | 'two' | 'home'
export type Lesson = { lead: string; main: string; versus?: string; ref: string; text: string; pic: LessonPic; source: string }

// whole megabytes with a thousands separator, as said aloud: 1,226 and 150
const MB = (bytes: number) => Math.round(bytes / 1e6).toLocaleString('en-US')
// how many times smaller the web student's file is than the teacher's: 8.2, said as 8
const SHRINK = Math.round(WEB_TEACHER_ONNX_BYTES / WEB_STUDENT_ONNX_BYTES)

export const LESSONS: Lesson[] = [
  {
    // From the teacher to the web student. Layers: the teacher is GLiNER2-PII fine-tuned, 12
    // encoder layers (data/build.ts PUBLISHED); the student keeps 6 of them (docs/distillation.md:9,
    // data/build.ts DISTILL). 8 bits: the web export stores its weights as int8
    // (scripts/onnx/quantize_student.py, data/build.ts INT8_EXAMPLE). Files: the teacher's ONNX
    // file timed in Chrome, 1,226,257,136 bytes, and the served model.onnx, 149,531,376 bytes
    // (data/web.ts WEB_TEACHER_ONNX_BYTES and WEB_STUDENT_ONNX_BYTES): 8.2 times smaller.
    // Quality, both in native ONNX Runtime 1.32.0 on T2-dev: the web student 952/1,080 = 88.1 %
    // (data/gate.ts WEB_DUEL, web-gate-evidence/web-gate.json), the teacher 991/1,080 = 91.8 %
    // (data/web.ts TEACHER_ONNX_T2DEV, results/browser/teacher-onnx-t2dev.json). T2-dev, not
    // T2-final: on T2-final the PyTorch student hid 80.7 %, below the public model (goals slide).
    lead: `A big model can shrink ${SHRINK} times and stay useful`,
    text: `We kept ${DISTILL.layers} of the teacher's ${PUBLISHED.layers} layers and stored the weights in 8 bits: ${MB(WEB_TEACHER_ONNX_BYTES)} MB became ${MB(WEB_STUDENT_ONNX_BYTES)} MB.`,
    main: pct(WEB_DUEL.challenger), // 952/1,080 = 88.1 %
    versus: pct(TEACHER_ONNX_T2DEV.recall), // 991/1,080 = 91.8 %
    ref: 'values hidden in our test texts (T2-dev), student vs teacher',
    pic: 'pair',
    source: 'data/web.ts, data/gate.ts',
  },
  {
    // docs/distillation.md:538-541 (data/cloud.ts GPU_TIME): from 23 November to 3 December the
    // Vertex GPU wait log recorded 35.9 h of waiting and 22.2 h of computing, said as about 36
    // and 22. One screen needed six placements, the sixth on Spot in us-central1
    // (docs/distillation.md:388); both full student runs completed on their first L4 Spot
    // placement in us-central1 (docs/distillation.md:399-400).
    lead: 'Getting a GPU took longer than using it',
    text: 'From 23 November to 3 December, our training jobs spent more time waiting for a free cloud GPU than training.',
    main: `${Math.round(GPU_TIME.waitH)} h`,
    versus: `${Math.round(GPU_TIME.computeH)} h`,
    ref: 'waiting for a GPU vs training, all jobs together',
    pic: 'alp',
    source: 'docs/distillation.md',
  },
  {
    // The teacher in ONNX: 991/1,080 on T2-dev with native ONNX Runtime 1.32.0, the same count
    // as in PyTorch (data/web.ts TEACHER_ONNX_T2DEV, results/browser/teacher-onnx-t2dev.json;
    // data/build.ts TEACHER_V2.t2dev, docs/teacher.md:52). The student in the browser: Chrome
    // (ONNX Runtime Web 1.31.1) and native ONNX Runtime 1.32.0 gave the same labelled spans on
    // 105/105 texts, 100 of T2-dev and 5 made up (data/gate.ts WEB_DUEL.parity, data/web.ts
    // ENGINE). Agreement can include values both miss, so the slide says "the same values",
    // never "right". The row shows one number (105/105); the teacher's 991 of 1,080 is in the
    // speaker notes, so the two counts do not compete on the slide.
    lead: 'ONNX lets the same model run in the browser',
    text: 'ONNX is a common file format for models. Our teacher scored the same in ONNX as in PyTorch, and our student runs in Chrome.',
    main: fmtCount(WEB_DUEL.parity), // 105/105
    ref: 'test texts where Chrome finds the same values as outside the browser',
    pic: 'home',
    source: 'data/gate.ts, data/web.ts',
  },
]

// History. Until 12 December the three lessons were "Data like our texts mattered" (teacher v2
// 991/1,080 against v1 865/1,080 on T2-dev, data/build.ts), "GPUs were the bottleneck" (the same
// GPU wait as above) and "A miss stays a miss" (student 905/1,121 against the public model's
// 951/1,121 on T2-final, data/t2final.ts, said on the goals slide). The speaker notes keep them
// under "If asked". The lesson "Same file, different CPU" moved to the quantization scene's notes
// (pages/05b-quantize-scene.md, data/champion.ts CLOUD_RANGE). Cut on 7 December to keep the
// talk under 8 minutes: "Distillation paid off on new texts" (80.7 vs 75.3, said on the T2-final
// slide), "Simple rounding won" (88.3 vs 86.7, said on the quantization slide) and "Automation
// leaves a record" (0 of 2 installs without a passing gate, NoeBerdoz/poyamask#67, covered by goal O5).
