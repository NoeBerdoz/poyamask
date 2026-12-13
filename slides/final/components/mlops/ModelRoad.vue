<script setup lang="ts">
// The model's road, from the published model to your browser, as one long paper cut that the
// camera follows. The tools are named large, each with its role in a few words; the drawings
// stay small. A herder marks each step a person starts; from the release workflow on, the model
// goes on alone. One idea per click:
//   0  the published model (almost all black, no bell) waits by the granary, where DVC keeps
//      every version of each data file; a bale of data waits on the cable to the graphics card
//   1  a herder starts the job: a bale rides into the card, the cow walks behind the card
//      (Vertex AI) and comes out as our teacher, facing on; the run is logged in MLflow; the
//      cost of the project on Google Cloud hangs over the card
//   2  a second job: another bale, the fans turn, the student calf comes out of the card, walks
//      in front of the teacher to its right and turns to face it; the teacher nods, the calf
//      hops (distillation); the student's run is logged in MLflow too
//   3  the camera moves on: a second herder starts the release workflow (GitHub Actions); its
//      steps tick, the calf becomes the int8 student as "Quantize to int8" ticks
//   4  the calf queues at the gate; another student waits there, sent to test the gate (the
//      control student, an int8 file too); the card of the four checks comes in
//   5  the checks fill for that student: one red cross, refused; it turns red and turns back
//      (the web gate's real refusal, run 48360099580: data/gate.ts WEB_REFUSAL)
//   6  our student steps up: four ticks, the verdict in green, the gate swings open, it walks
//      through, and MLflow registers it as the new champion (run 48298624542: WEB_DUEL)
//   7  the release publishes the model files to Firebase Hosting; you click Install in your
//      browser, the files come down, each file's hash is checked, the model is ready
//   8  in use: Sentry gets the masking time of each message, never the text, and e-mails us
//      when the 95th percentile over 10 minutes is above 10 s (tested on the laptop app)
//   9  in the app, thumbs down flags a bad answer: a reason, a comment masked on the device,
//      then sent to the team's feedback bucket (web/live/feedback.js, NoeBerdoz/poyamask#223)
// Words and numbers come in as props from the page. Red is the refusal (click 5); the pass of
// click 6 is the one green, for the verdict only.
import { computed, useId } from 'vue'
import AppBrowser from '../app/AppBrowser.vue'
import BaseCow from '../art/BaseCow.vue'
import GpuCard from '../art/GpuCard.vue'
import PoyaIcon from '../art/PoyaIcon.vue'
import { meadow, pickSymbols } from '../art/scene-bits'
import { useBeats, inOutCubic, linear, outCubic, type Channels, type Seg } from '../lib/beats'
import { GATE_HINGE, GRANARY, GRANARY_INSIDE, alps, fence, gateLeafShapes, leafShapes, pulley, rrect, swing } from './poya-kit'

// Pans and walks: in-out, with a little speed from the first frame, so a click shows at once.
const glide = (t: number) => 0.2 * t + 0.8 * inOutCubic(t)

type Tool = { name: string; role: string }
type Label = { eyebrow: string; text: string }
const props = defineProps<{
  headings: string[] // the slide's one heading at each click, 0 to 9
  stations: { training: Tool; gate: Tool; browser: Tool }
  dvc: Tool & { holds: string }
  mlflow: Tool & { experiment: string; runs: string[]; logged: string }
  actions: Tool & { workflow: string; steps: string[]; waiting: string }
  hosting: Tool & { from: string; files: { name: string; size: string }[] }
  who: { published: Label; teacher: Label; student: Label; int8: Label; other: Label; refused: Label }
  person: { train: string; train2: string; release: string }
  cost: { title: string; total: string; parts: string }
  checks: { title: string; chip: string; rows: string[]; refused: string; passed: string; registry: string; nothing: string }
  app: { host: string; eyebrow: string; install: string; download: string; size: string; verify: string; ready: string }
  sentry: Tool & { gets: string; rule: string; test: string }
  feedback: { answer: { t: string; red?: boolean }[]; question: string; reasons: string[]; picked: number; comment: { t: string; chip?: boolean }[]; privacy: string }
}>()

// ---------- the world: one long paper cut, the camera moves along it ----------
const GY = 560 // the ground line, in slide px
const WORLD_W = 4800
const K = 1.6 // the cows and the herders, px per drawing unit
const CALF_W = 200 // PoyaIcon box for the calves: 2 px per square of the int8 calf
const GRS = 0.62 // the granary
const GS = 0.7 // the graphics card
const GATE_S = 1 // the band's gate, px per band unit
const X = {
  granary: 60, // left edge (300 x GRS wide)
  herderA: 520,
  gpu: 590, // left edge (about 494 x GS wide)
  mlflow: 1330, // left edge of the MLflow panel
  herderB: 1790,
  actions: 2110, // left edge of the GitHub Actions panel
  gate: 2770, // middle
  hosting: 3230, // left edge of the Firebase Hosting panel
  browser: 3690, // left edge of the browser window
  sentry: 4290, // left edge of the Sentry panel
}
const GPU_W = 494 * GS
const GPU_MID = X.gpu + GPU_W / 2
const AT = { base: 400, teacher: 1060, calfOut: 1300, shop: 2330, queue: 2400, other: 2575, otherGone: 2400, gateStop: 2690, through: 2960, inSite: 3170 }
const SYMBOLS = pickSymbols(['manStop', 'manStand', 'firA', 'firC', 'firE', 'firF', 'gate'], 'm3')
const GROUND = meadow(-100, WORLD_W + 100, GY, 31)
const FIRS = [
  { n: 'firF', x: 8, k: 0.95 }, { n: 'firE', x: 30, k: 0.8 },
  { n: 'firA', x: 1640, k: 0.95 }, { n: 'firC', x: 1662, k: 0.75 },
  { n: 'firF', x: 3080, k: 0.9 }, { n: 'firE', x: 3100, k: 0.75 },
]
const FENCES = [{ x0: 2330, x1: 2700 }]

// the Alps behind it all, drifting slower than the camera
const PARA = 0.3
const ALPS_W = (WORLD_W - 1280) * PARA + 1400
const ALPS = alps(-120, ALPS_W, [150, 480, 820, 1180, 1520, 1900], 29)

// the granary's door leaves and the gate's leaf, swung in perspective
const GRAN_LEAF = leafShapes(47, GRANARY.DOOR.y1, GRANARY.DOOR.y0)
const GATE_LEAF = gateLeafShapes()
const PULLEY = pulley(12)

// The hay cable: from the granary's gable to the bracket of the graphics card; a bale of data
// rides it into each training job (bale: 0 waiting at the granary, 1 after the first job, 2
// after the second).
const HAY = { a: [X.granary + 166 * GRS, GY - 294 * GRS] as [number, number], b: [X.gpu - 3, GY - 256 * GS] as [number, number], sag: 8 }
const hayAt = (t: number): [number, number] => {
  const [ax, ay] = HAY.a, [bx, by] = HAY.b
  return [ax + (bx - ax) * t, ay + (by - ay) * t + HAY.sag * 4 * t * (1 - t)]
}
const HAY_D = (() => {
  let d = ''
  for (let i = 0; i <= 20; i++) {
    const [x, y] = hayAt(i / 20)
    d += `${i ? 'L' : 'M'}${x.toFixed(1)} ${y.toFixed(1)}`
  }
  return d
})()
const BALE = (() => {
  const ink = circle2(-6, -2, 4) + circle2(6, -2, 4) + 'M-1 1h2v12h-2Z' + rrect(-17, 12, 34, 24, 5)
  const holes = 'M-9 17h8v1.2h-8ZM2 22h9v1.2h-9ZM-11 28h8v1.2h-8ZM4 30h7v1.2h-7Z' + 'M-1.1 12h2.2v24h-2.2Z'
  return { ink, holes }
})()
function circle2(x: number, y: number, r: number) {
  return `M${x - r} ${y}a${r} ${r} 0 1 1 ${2 * r} 0a${r} ${r} 0 1 1 ${-2 * r} 0Z`
}

// ---------- states ----------
const CAM = [0, 480, 480, 1640, 2260, 2260, 2260, 3110, 3560, 3560]
function target(n: number): Channels {
  const c: Channels = {
    cam: CAM[n], hay: 1,
    cx: AT.base, nod: 0, ring: 0, fan: 0, heat: 0, hA: 0, hAo: 0, cost: 0, bale: 0, mlf: 0, log1: 0, log2: 0,
    so: 0, sx: X.gpu + GPU_W / 2, sface: 1, hop: 0, ph: 0,
    hB: 0, hBo: 1, act: 0, a0: 0, a1: 0,
    card: 0, judge: 0, r0: 0, r1: 0, r2: 0, r3: 0, no: 0, yes: 0, gate: 0, reg: 0,
    xo: 0, xx: AT.other, xred: 0, xface: 1,
    host: 0, files: 0, curs: 0, prog: 0, check: 0, ready: 0,
    sen: 0, times: 0, fb: 0, pick: 0, typed: 0,
  }
  if (n >= 1) Object.assign(c, { cx: AT.teacher, ring: 1, fan: 2, hA: 1, hAo: 1, cost: 1, bale: 1, mlf: 1, log1: 1 })
  if (n >= 2) Object.assign(c, { fan: 4, so: 1, sx: AT.calfOut, sface: -1, bale: 2, log2: 1, nod: 1, hop: 1 })
  if (n >= 3) Object.assign(c, { hA: 0, sx: AT.shop, sface: 1, ph: 1, hB: 1, act: 1, a0: 1, a1: 1 })
  if (n >= 4) Object.assign(c, { sx: AT.queue, card: 1, hB: 0, hBo: 0, xo: 1 })
  if (n >= 5) Object.assign(c, { judge: 1, r0: 1, r1: 1, r2: 1, r3: 1, no: 1, xred: 1, xface: -1 })
  if (n >= 6) Object.assign(c, { judge: 2, no: 0, yes: 1, gate: 1, sx: AT.through, reg: 1, xo: 0, xx: AT.otherGone })
  if (n >= 7) Object.assign(c, { sx: AT.inSite, so: 0, card: 0, host: 1, files: 1, curs: 1, prog: 1, check: 1, ready: 1 })
  if (n >= 8) Object.assign(c, { sen: 1, times: 1 })
  if (n >= 9) Object.assign(c, { fb: 1, pick: 1, typed: 1 })
  return c
}
const tickRows = (at: number, step: number): Seg[] => ['r0', 'r1', 'r2', 'r3'].map((k, i) => ({ k, to: 1, at: at + i * step, dur: step, ease: linear }))
const beats: Record<number, Seg[]> = {
  1: [
    { k: 'hA', to: 1, at: 0, dur: 120, ease: linear },
    { k: 'hAo', to: 1, at: 0, dur: 260, ease: linear },
    { k: 'bale', to: 1, at: 0, dur: 1100, ease: inOutCubic },
    { k: 'cam', to: CAM[1], at: 0, dur: 1600, ease: glide },
    { k: 'cx', to: AT.teacher, at: 60, dur: 2100, ease: glide },
    { k: 'fan', to: 2, at: 0, dur: 2200, ease: linear },
    { k: 'heat', to: 1, at: 200, dur: 1900, ease: linear },
    { k: 'ring', to: 1, at: 1800, dur: 600, ease: linear },
    { k: 'cost', to: 1, at: 1700, dur: 500, ease: outCubic },
    { k: 'mlf', to: 1, at: 1500, dur: 400, ease: linear },
    { k: 'log1', to: 1, at: 1900, dur: 900, ease: linear },
  ],
  2: [
    { k: 'bale', to: 2, at: 0, dur: 1000, ease: inOutCubic },
    { k: 'fan', to: 4, at: 0, dur: 1700, ease: linear },
    { k: 'heat', to: 0, at: 0, dur: 1, ease: linear },
    { k: 'heat', to: 1, at: 1, dur: 1600, ease: linear },
    { k: 'so', to: 1, at: 0, dur: 1, ease: linear },
    { k: 'sx', to: AT.calfOut, at: 250, dur: 1350, ease: glide },
    { k: 'log2', to: 1, at: 1300, dur: 900, ease: linear },
    { k: 'sface', to: -1, at: 1650, dur: 350, ease: inOutCubic },
    { k: 'nod', to: 1, at: 2000, dur: 1100, ease: linear },
    { k: 'hop', to: 1, at: 2150, dur: 900, ease: linear },
  ],
  3: [
    { k: 'cam', to: CAM[3], at: 0, dur: 1300, ease: glide },
    { k: 'hA', to: 0, at: 0, dur: 1, ease: linear },
    { k: 'sface', to: 1, at: 0, dur: 300, ease: inOutCubic },
    { k: 'sx', to: AT.shop, at: 200, dur: 1500, ease: glide },
    { k: 'hB', to: 1, at: 700, dur: 150, ease: linear },
    { k: 'act', to: 1, at: 500, dur: 400, ease: linear },
    { k: 'a0', to: 1, at: 1300, dur: 250, ease: outCubic },
    { k: 'ph', to: 1, at: 1600, dur: 1000, ease: linear },
    { k: 'a1', to: 1, at: 2350, dur: 250, ease: outCubic },
  ],
  4: [
    { k: 'cam', to: CAM[4], at: 0, dur: 1300, ease: glide },
    { k: 'hB', to: 0, at: 0, dur: 1, ease: linear },
    { k: 'hBo', to: 0, at: 0, dur: 300, ease: linear },
    { k: 'sx', to: AT.queue, at: 100, dur: 1500, ease: glide },
    { k: 'xo', to: 1, at: 300, dur: 500, ease: linear },
    { k: 'card', to: 1, at: 900, dur: 600, ease: outCubic },
  ],
  5: [
    { k: 'judge', to: 1, at: 0, dur: 1, ease: linear },
    ...tickRows(0, 250),
    { k: 'xred', to: 1, at: 450, dur: 250, ease: linear },
    { k: 'no', to: 1, at: 1000, dur: 300, ease: outCubic },
    { k: 'xface', to: -1, at: 1200, dur: 400, ease: inOutCubic },
  ],
  6: [
    { k: 'judge', to: 2, at: 0, dur: 1, ease: linear },
    { k: 'no', to: 0, at: 0, dur: 1, ease: linear },
    ...['r0', 'r1', 'r2', 'r3'].map((k) => ({ k, to: 0, at: 0, dur: 1, ease: linear })),
    { k: 'xo', to: 0, at: 0, dur: 400, ease: linear },
    { k: 'xx', to: AT.otherGone, at: 0, dur: 700, ease: glide },
    { k: 'sx', to: AT.gateStop, at: 0, dur: 650, ease: glide },
    ...tickRows(350, 200),
    { k: 'yes', to: 1, at: 1150, dur: 300, ease: outCubic },
    { k: 'gate', to: 1, at: 1200, dur: 650, ease: inOutCubic },
    { k: 'sx', to: AT.through, at: 1450, dur: 1050, ease: glide },
    { k: 'reg', to: 1, at: 2050, dur: 450, ease: outCubic },
  ],
  7: [
    { k: 'cam', to: CAM[7], at: 0, dur: 1000, ease: glide },
    { k: 'card', to: 0, at: 0, dur: 300, ease: linear },
    { k: 'sx', to: AT.inSite, at: 0, dur: 900, ease: glide },
    { k: 'host', to: 1, at: 250, dur: 400, ease: linear },
    { k: 'so', to: 0, at: 800, dur: 300, ease: linear },
    { k: 'files', to: 1, at: 800, dur: 700, ease: linear },
    { k: 'curs', to: 1, at: 1450, dur: 400, ease: linear },
    { k: 'prog', to: 1, at: 1750, dur: 1000, ease: inOutCubic },
    { k: 'check', to: 1, at: 1950, dur: 900, ease: linear },
    { k: 'ready', to: 1, at: 2800, dur: 350, ease: outCubic },
  ],
  8: [
    { k: 'cam', to: CAM[8], at: 0, dur: 1000, ease: glide },
    { k: 'sen', to: 1, at: 300, dur: 400, ease: linear },
    { k: 'times', to: 1, at: 500, dur: 1800, ease: linear },
  ],
  9: [
    { k: 'fb', to: 1, at: 0, dur: 350, ease: linear },
    { k: 'pick', to: 1, at: 500, dur: 250, ease: linear },
    { k: 'typed', to: 1, at: 800, dur: 900, ease: linear },
  ],
}
const { ch, fade, clicks } = useBeats({
  target,
  beats,
  entry: {
    from: { cx: 250, hay: 0 },
    segs: [
      { k: 'cx', to: AT.base, at: 150, dur: 1400, ease: glide },
      { k: 'hay', to: 1, at: 450, dur: 900, ease: inOutCubic },
    ],
  },
})
const end = computed(() => target(clicks.value))

// ---------- helpers ----------
const clamp01 = (v: number) => Math.max(0, Math.min(1, v))
const part = (v: number, a: number, b: number) => clamp01((v - a) / (b - a))
const vis = (v: number) => ({ opacity: v, visibility: v > 0.001 ? ('visible' as const) : ('hidden' as const) })
const f1 = (v: number) => v.toFixed(1)
const backdrop = computed(() => `translateX(${f1(-ch.cam * PARA)}px)`)
// a label or a panel fades as the camera's edge reaches it, so no text is ever cut in half
const onStage = (mid: number, half = 140) => {
  const room = Math.min(mid - half - ch.cam, ch.cam + 1280 - (mid + half))
  return clamp01((room + 30) / 50)
}
const plaque = (mid: number, show = 1, half = 140) => ({ left: mid - 150 + 'px', ...vis(show * onStage(mid, half)) })
const panel = (left: number, width: number, show: number, top: number) => ({
  left: left + 'px', top: top + 'px', width: width + 'px',
  ...vis(show * onStage(left + width / 2, width / 2 - 20)),
  transform: `translateY(${f1((1 - clamp01(show)) * 8)}px)`,
})

// ---------- the herders ----------
function herder(x: number, signal: number) {
  const n = signal > 0.5 ? 'manStop' : 'manStand'
  return { href: `#m3-${n}`, t: `translate(${f1(x)} ${GY}) scale(${K})` }
}
const herderA = computed(() => ({ ...herder(X.herderA, ch.hA), o: ch.hAo }))
const herderB = computed(() => ({ ...herder(X.herderB, ch.hB), o: ch.hBo }))
const sayA = computed(() => ({ text: clicks.value >= 2 ? props.person.train2 : props.person.train, style: { left: X.herderA - 40 + 'px', top: GY - 88 * K - 50 + 'px', ...vis(ch.hA * ch.hAo * onStage(X.herderA + 40, 30)) } }))
const sayB = computed(() => ({ text: props.person.release, style: { left: X.herderB - 40 + 'px', top: GY - 88 * K - 50 + 'px', ...vis(ch.hB * onStage(X.herderB + 60, 60)) } }))

// ---------- the granary ----------
const granLeaves = computed(() => {
  const a = 2.75 * ch.hay
  return [swing(GRAN_LEAF, GRANARY.DOOR.x0, a, 1, 900, -126), swing(GRAN_LEAF, GRANARY.DOOR.x1, a, -1, 900, -126)]
})

// ---------- the cow: the published model, then our teacher, who stays facing on ----------
const cow = computed(() => {
  const moving = Math.abs(ch.cx - end.value.cx) > 0.5
  return { stance: moving ? Math.floor(ch.cx / 12) % 4 : 4 }
})
// two nods while the student hops: the head goes down and up twice
const cowHead = computed(() => -3 + (ch.nod > 0 && ch.nod < 1 ? 8 * Math.abs(Math.sin(2 * Math.PI * ch.nod)) : 0))
const cowLabel = computed(() => {
  const teacher = ch.cx > GPU_MID
  // hidden while the cow walks behind the card, and as soon as it starts walking to it
  const behind = (ch.cx > X.gpu - 90 && ch.cx < X.gpu + GPU_W + 100) || (clicks.value >= 1 && !teacher)
  return { l: teacher ? props.who.teacher : props.who.published, style: { left: f1(ch.cx - 120) + 'px', top: GY - 76 * K - 44 + 'px', ...vis(behind ? 0 : onStage(ch.cx, 110)) } }
})

// ---------- the student calf: smooth, then int8 ----------
const CS = CALF_W / 160
// PoyaIcon draws the hooves on y = 112 of its 160 x 120 box: this puts them on the ground line
const CALF_Y = GY - 112 * CS
const calf = computed(() => {
  const moving = Math.abs(ch.sx - end.value.sx) > 0.5
  const bob = moving ? -Math.abs(Math.sin(ch.sx / 9)) * 3 : 0
  // two small hops while the teacher nods
  const hop = ch.hop > 0 && ch.hop < 1 ? -12 * Math.abs(Math.sin(2 * Math.PI * ch.hop)) : 0
  const face = Math.abs(ch.sface) < 0.05 ? 0.05 * Math.sign(ch.sface || 1) : ch.sface
  return {
    flip: `translate(${f1(ch.sx)} 0) scale(${face.toFixed(3)} 1) translate(${f1(-ch.sx)} 0)`,
    t: `translate(${Math.round(ch.sx - 80 * CS)} ${Math.round(CALF_Y + bob + hop)})`,
  }
})
const calfLabel = computed(() => {
  const n = clicks.value
  // on click 2 only once the calf has stepped out of the card
  const out = n !== 2 || ch.sx > X.gpu + GPU_W + 40
  const show = (n === 2 || n === 4 || n === 5) && ch.so > 0.5 && out
  const l = n >= 4 ? props.who.int8 : props.who.student
  const w = n >= 4 ? 180 : 240
  return { l, style: { left: f1(ch.sx - w / 2) + 'px', width: w + 'px', top: GY - 128 * CS - 6 + 'px', ...vis(show ? 1 : 0) } }
})

// ---------- the other student, refused ----------
// It is an int8 student too (the control, exported the same way), so it is drawn as the int8
// calf; it turns red when refused, through a colour matrix that maps its black to the red.
const uid = useId()
const RED_FILTER = `<filter id="${uid}-red" color-interpolation-filters="sRGB"><feColorMatrix type="matrix" values="0.145 0 0 0 0.855 0 0.839 0 0 0.161 0 0 0.89 0 0.11 0 0 0 1 0"/></filter>`
const other = computed(() => {
  const moving = Math.abs(ch.xx - end.value.xx) > 0.5
  const bob = moving ? -Math.abs(Math.sin(ch.xx / 9)) * 3 : 0
  const face = Math.abs(ch.xface) < 0.05 ? 0.05 * Math.sign(ch.xface || 1) : ch.xface
  return {
    flip: `translate(${f1(ch.xx)} 0) scale(${face.toFixed(3)} 1) translate(${f1(-ch.xx)} 0)`,
    t: `translate(${Math.round(ch.xx - 80 * CS)} ${Math.round(CALF_Y + bob)})`,
  }
})
const otherLabel = computed(() => ({
  l: ch.xred > 0.5 ? props.who.refused : props.who.other,
  style: { left: f1(ch.xx - 90) + 'px', top: GY - 128 * CS - 6 + 'px', ...vis(ch.xo * (clicks.value >= 4 && clicks.value <= 5 ? 1 : 0)) },
}))

// ---------- the gate ----------
const gateLeaf = computed(() => swing(GATE_LEAF, GATE_HINGE, -2.15 * ch.gate, -1, 520, -48))
const marks = computed(() => {
  const r = [ch.r0, ch.r1, ch.r2, ch.r3]
  return props.checks.rows.map((text, i) => {
    const v = r[i]
    const fail = ch.judge === 1 && i === 1
    return { text, v, fail, pop: v > 0 && v < 1 ? 1 + 0.25 * Math.sin(Math.PI * v) : 1, draw: outCubic(part(v, 0.2, 1)) }
  })
})

// ---------- the bale of data on its cable ----------
const bale = computed(() => {
  const v = ch.bale
  const p = v - Math.floor(v)
  // waiting at the granary before the first job; riding during a job; gone into the card after
  const show = v < 0.001 || (p > 0.001 && p < 0.97)
  const [x, y] = hayAt(0.1 + 0.86 * (v < 0.001 ? 0 : p))
  return { t: `translate(${f1(x)} ${f1(y)}) scale(0.8)`, o: show ? 1 : 0 }
})

// ---------- MLflow: each training run is logged as it ends ----------
// A run's dot flies from the top of the card to its row in the panel, then the row shows.
const MLF_TOP = 206
const LOG_FROM: [number, number] = [X.gpu + GPU_W - 30, GY - 276 * GS + 6]
const logDot = (v: number, row: number) => {
  const t = outCubic(part(v, 0, 0.65))
  const to: [number, number] = [X.mlflow + 26, MLF_TOP + 122 + row * 30]
  const lift = 70
  const x = LOG_FROM[0] + (to[0] - LOG_FROM[0]) * t
  const y = LOG_FROM[1] + (to[1] - LOG_FROM[1]) * t - lift * 4 * t * (1 - t)
  return { cx: f1(x), cy: f1(y), o: v > 0 && v < 0.7 ? 1 : 0 }
}
const runRow = (v: number) => ({ ...vis(part(v, 0.6, 1)), transform: `translateX(${f1((1 - part(v, 0.6, 1)) * -8)}px)` })

// ---------- GitHub Actions: the release workflow's steps ----------
const stepState = computed(() => [ch.a0, ch.a1, 0, 0])

// ---------- Firebase Hosting and the browser ----------
const fileRow = (i: number, v: number, n: number) => {
  const p = part(v, i / n, (i + 0.8) / n)
  return { ...vis(p), transform: `translateY(${f1((1 - p) * 6)}px)` }
}
const BROWSER = { w: 500, h: 304 }
// the files travel down the dashed line from the site to the browser while the bar fills
const LINE = { x0: X.hosting + 360, x1: X.browser - 4, y: 352 }
// the masking times travel from the browser to Sentry, one per message, no text
const TLINE = { x0: X.browser + BROWSER.w + 8, x1: X.sentry - 6, y: 300 }
const timeChips = computed(() => [0, 1, 2, 3].map((i) => {
  const t = part(ch.times, i * 0.2, 0.4 + i * 0.2)
  return { x: f1(TLINE.x0 + (TLINE.x1 - TLINE.x0) * t), o: t > 0 && t < 1 ? 1 : 0 }
}))
const typedComment = computed(() => {
  // the comment appears word by word, its masked value as one chip
  const parts = props.feedback.comment
  const n = Math.round(ch.typed * parts.length)
  return parts.slice(0, n)
})
const chips = computed(() => [0, 1, 2].map((i) => {
  const t = part(ch.prog, i * 0.18, 0.64 + i * 0.18)
  return { x: f1(LINE.x0 + (LINE.x1 - LINE.x0) * t - 10), o: t > 0 && t < 1 ? 1 : 0 }
}))
</script>

<template>
  <div class="model-road" :style="{ opacity: fade }">
    <Transition name="road-head" mode="out-in">
      <h1 :key="clicks" class="road-head">{{ headings[Math.min(clicks, headings.length - 1)] }}</h1>
    </Transition>

    <!-- the Alps, far behind, drifting slower than the road -->
    <svg class="alps" :width="ALPS_W" height="720" :style="{ transform: backdrop }" aria-hidden="true">
      <g :transform="`translate(0 ${GY})`">
        <path :d="ALPS.far" fill="#ecebe5" />
        <path :d="ALPS.near" fill="#e2e0d9" />
        <path :d="ALPS.snow" fill="var(--paper)" />
        <path :d="ALPS.ridges" fill="var(--paper)" />
      </g>
    </svg>

    <div class="world" :style="{ width: WORLD_W + 'px', transform: `translateX(${f1(-ch.cam)}px)` }">
      <svg class="art" :width="WORLD_W" height="720" :viewBox="`0 0 ${WORLD_W} 720`" role="img" aria-label="A paper cut: the published model walks behind a graphics card and comes out as our teacher; a calf, the student, comes out after it and learns from the teacher; the release workflow turns the calf into int8, the gate refuses another calf and lets ours through, and the model files go to the site and down to your browser">
        <defs v-html="SYMBOLS + RED_FILTER" />
        <use v-for="(f, i) in FIRS" :key="'f' + i" :href="`#m3-${f.n}`" :transform="`translate(${f.x} ${GY}) scale(${f.k})`" />
        <g v-for="(fe, i) in FENCES" :key="'fe' + i" :transform="`translate(0 ${GY}) scale(1 0.75)`"><path :d="fence(fe.x0, fe.x1)" class="ink" /></g>
        <path :d="GROUND" class="ink" />

        <!-- the granary: DVC's versions of the data -->
        <g :transform="`translate(${X.granary} ${GY}) scale(${GRS})`">
          <path :d="GRANARY.ink" class="ink" />
          <path :d="GRANARY.holes" class="hole" />
          <path :d="GRANARY_INSIDE.room" class="room" />
          <path :d="GRANARY_INSIDE.planks" class="plank" />
          <path :d="GRANARY_INSIDE.ink" class="ink" />
          <path :d="GRANARY_INSIDE.holes" class="hole" />
          <g v-for="(l, i) in granLeaves" :key="'gl' + i"><path :d="l.ink" class="ink" /><path :d="l.holes" class="hole" /></g>
        </g>

        <!-- the hay cable from the granary to the card, and a bale riding it -->
        <path :d="HAY_D" class="cable" />
        <g :transform="`translate(${HAY.a[0]} ${HAY.a[1]}) scale(0.8)`"><path :d="PULLEY.ink" class="ink" /><path :d="PULLEY.holes" class="hole" /></g>
        <g :transform="bale.t" :style="{ opacity: bale.o }"><path :d="BALE.ink" class="ink" /><path :d="BALE.holes" class="hole" /></g>

        <!-- the herders: a person starts the training jobs, another the release workflow -->
        <g :style="vis(herderA.o)">
          <use :href="herderA.href" :transform="herderA.t" class="cut" :stroke-width="(2.6 / K).toFixed(2)" />
          <use :href="herderA.href" :transform="herderA.t" />
        </g>
        <g :style="vis(herderB.o)">
          <use :href="herderB.href" :transform="herderB.t" class="cut" :stroke-width="(2.6 / K).toFixed(2)" />
          <use :href="herderB.href" :transform="herderB.t" />
        </g>

        <!-- the gate's leaf (behind the calves), then the cow, the calves, the gate's posts -->
        <g :transform="`translate(${X.gate} ${GY}) scale(${GATE_S})`">
          <path :d="gateLeaf.ink" class="ink" /><path :d="gateLeaf.holes" class="hole" />
        </g>
        <BaseCow :progress="ch.cx > GPU_MID ? 1 : 0" :stance="cow.stance" :x="ch.cx" :y="GY" :k="K" :head="cowHead" :ring="ch.ring" />
        <g :style="vis(ch.xo)" :filter="ch.xred > 0.5 ? `url(#${uid}-red)` : undefined">
          <g :transform="other.flip"><g :transform="other.t"><PoyaIcon kind="int8" :width="CALF_W" /></g></g>
        </g>
        <g :style="vis(ch.so)">
          <g :transform="calf.flip"><g :transform="calf.t"><PoyaIcon kind="int8" :width="CALF_W" :phase="ch.ph" /></g></g>
        </g>
        <use href="#m3-gate" :transform="`translate(${X.gate} ${GY}) scale(${GATE_S})`" />

        <!-- the graphics card, over the cow and the calf that walk behind it -->
        <g :transform="`translate(${X.gpu} ${GY}) scale(${GS})`">
          <GpuCard :turns="ch.fan" />
          <!-- warm air over the fins while a job runs -->
          <g :style="vis(Math.sin(Math.PI * ch.heat))">
            <path v-for="(hx, i) in [120, 250, 380]" :key="'ht' + i" :d="`M${hx} -282c-10 -12 10 -20 0 -32c-10 -12 10 -20 0 -32`" class="steam" :transform="`translate(0 ${f1(-10 * ch.heat)})`" />
          </g>
        </g>

        <!-- a finished run flies to MLflow -->
        <circle v-for="(d, i) in [logDot(ch.log1, 0), logDot(ch.log2, 1)]" :key="'ld' + i" :cx="d.cx" :cy="d.cy" r="7" class="log-dot" :style="{ opacity: d.o }" />

        <!-- the files travel from the site to the browser -->
        <g :style="vis(ch.host * onStage(X.hosting + 180, 160))">
          <path :d="`M${LINE.x0} ${LINE.y}H${LINE.x1}`" class="wire" />
          <path :d="`M${LINE.x1 - 9} ${LINE.y - 6}L${LINE.x1} ${LINE.y}L${LINE.x1 - 9} ${LINE.y + 6}`" class="wire solid" />
          <g v-for="(c, i) in chips" :key="'ch' + i" :transform="`translate(${c.x} ${LINE.y - 12})`" :style="{ opacity: c.o }">
            <path d="M0 0h14l6 6v18h-20Z" class="chip-file" /><path d="M14 0v6h6" class="chip-fold" />
          </g>
        </g>
      </svg>

      <!-- the tools, named under the ground, each with its role -->
      <div class="station" :style="plaque(GPU_MID)"><b>{{ stations.training.name }}</b><span>{{ stations.training.role }}</span></div>
      <div class="station" :style="plaque(X.gate, clicks >= 4 ? 1 : 0)"><b>{{ stations.gate.name }}</b><span>{{ stations.gate.role }}</span></div>
      <div class="station" :style="plaque(X.browser + BROWSER.w / 2, ch.host)"><b>{{ stations.browser.name }}</b><span>{{ stations.browser.role }}</span></div>

      <!-- who is who -->
      <div class="who" :style="cowLabel.style"><b>{{ cowLabel.l.eyebrow }}</b><span>{{ cowLabel.l.text }}</span></div>
      <div class="who" :style="calfLabel.style"><b>{{ calfLabel.l.eyebrow }}</b><span>{{ calfLabel.l.text }}</span></div>
      <div class="who narrow" :class="{ red: ch.xred > 0.5 }" :style="otherLabel.style"><b>{{ otherLabel.l.eyebrow }}</b><span>{{ otherLabel.l.text }}</span></div>
      <div class="say" :style="sayA.style">{{ sayA.text }}</div>
      <div class="say" :style="sayB.style">{{ sayB.text }}</div>

      <!-- DVC: the data files it keeps a version of -->
      <div class="tool" :style="panel(X.granary - 20, 420, 1, 206)">
        <div class="tool-name">{{ dvc.name }}</div>
        <div class="tool-role">{{ dvc.role }}</div>
        <div class="tool-list"><div class="tool-row small">{{ dvc.holds }}</div></div>
      </div>

      <!-- what Google Cloud cost us, on a tag over the card -->
      <div class="cost" :style="{ left: GPU_MID - 225 + 'px', top: 204 + 'px', ...vis(ch.cost * onStage(GPU_MID, 200)), transform: `translateY(${f1((1 - ch.cost) * 8)}px)` }">
        <span class="eyebrow">{{ cost.title }}</span>
        <span class="total figure-num">{{ cost.total }}</span>
        <span class="parts">{{ cost.parts }}</span>
      </div>

      <!-- MLflow: the training runs it logs -->
      <div class="tool" :style="panel(X.mlflow, 340, ch.mlf, MLF_TOP)">
        <div class="tool-name">{{ mlflow.name }}</div>
        <div class="tool-role">{{ mlflow.role }}</div>
        <div class="tool-list">
          <div class="eyebrow">{{ mlflow.experiment }}</div>
          <div v-for="(run, i) in mlflow.runs" :key="run" class="tool-row" :style="runRow(i === 0 ? ch.log1 : ch.log2)">
            <i class="run-dot" /><span>{{ run }}</span><span class="state">{{ mlflow.logged }}</span>
          </div>
        </div>
      </div>

      <!-- GitHub Actions: the release workflow and its steps -->
      <div class="tool" :style="panel(X.actions, 440, ch.act, 204)">
        <div class="tool-name"><svg class="gha" width="24" height="24" viewBox="-12 -12 24 24" aria-hidden="true"><circle r="10.5" /><path d="M-3.5 -5.5 L5.5 0 L-3.5 5.5 Z" /></svg>{{ actions.name }}</div>
        <div class="tool-role">{{ actions.role }}</div>
        <div class="tool-list">
          <div class="eyebrow">{{ actions.workflow }}</div>
          <div v-for="(step, i) in actions.steps" :key="step" class="tool-row wf-step">
            <svg width="20" height="20" viewBox="-10 -10 20 20" aria-hidden="true">
              <circle r="8.5" :class="stepState[i] > 0.5 ? 'done' : 'todo'" />
              <path v-if="stepState[i] > 0" d="M-4 0.3 L-1.2 3.1 L4.3 -3" pathLength="1" class="step-tick" :style="{ strokeDashoffset: 1 - stepState[i] }" />
            </svg>
            <span>{{ step }}</span>
            <span v-if="stepState[i] < 0.5" class="state">{{ actions.waiting }}</span>
          </div>
        </div>
      </div>

      <!-- the four checks, over the queue at the gate -->
      <div class="checks" :style="{ left: X.gate + 170 + 'px', ...vis(ch.card), transform: `translateY(${f1((1 - ch.card) * 10)}px)` }">
        <div class="head"><span class="eyebrow ink">{{ checks.title }}</span><span class="chip figure-num">{{ checks.chip }}</span></div>
        <div v-for="(m, i) in marks" :key="i" class="row">
          <svg class="box" width="26" height="26" viewBox="-13 -13 26 26" :style="{ transform: `scale(${m.pop.toFixed(3)})` }">
            <rect x="-11" y="-11" width="22" height="22" rx="3" :class="{ fail: m.fail && m.v > 0 }" />
            <path v-if="!m.fail && m.v > 0" d="M-6 0.5 L-2 4.5 L6.2 -4.6" pathLength="1" class="tick" :style="{ strokeDashoffset: 1 - m.draw }" />
            <template v-if="m.fail && m.v > 0">
              <path d="M-5 -5 L5 5" pathLength="1" class="cross" :style="{ strokeDashoffset: 1 - part(m.draw, 0, 0.55) }" />
              <path d="M5 -5 L-5 5" pathLength="1" class="cross" :style="{ strokeDashoffset: 1 - part(m.draw, 0.45, 1) }" />
            </template>
          </svg>
          <span :class="{ red: m.fail && m.v > 0.5 }">{{ m.text }}</span>
        </div>
        <div v-if="ch.judge > 0.5" class="verdict">
          <span class="red" :style="vis(ch.no)">{{ checks.refused }}</span>
          <span class="green" :style="vis(ch.yes)">{{ checks.passed }}</span>
        </div>
        <div v-if="ch.judge > 0.5" class="after">
          <span class="nothing" :style="vis(ch.no)">{{ checks.nothing }}</span>
          <span class="reg" :style="{ ...vis(ch.reg), transform: `translateY(${f1((1 - ch.reg) * 6)}px)` }">{{ checks.registry }}</span>
        </div>
      </div>

      <!-- Firebase Hosting: the model files the release published -->
      <div class="tool" :style="panel(X.hosting, 360, ch.host, 226)">
        <div class="tool-name">{{ hosting.name }}</div>
        <div class="tool-role">{{ hosting.role }}</div>
        <div class="tool-list">
          <div class="eyebrow">{{ hosting.from }}</div>
          <div v-for="(file, i) in hosting.files" :key="file.name" class="tool-row file" :style="fileRow(i, ch.files, hosting.files.length)">
            <svg width="16" height="20" viewBox="0 0 16 20" aria-hidden="true"><path d="M1 1h9l5 5v13H1Z" class="file-ico" /><path d="M10 1v5h5" class="file-fold" /></svg>
            <span class="mono">{{ file.name }}</span><span class="state figure-num">{{ file.size }}</span>
          </div>
        </div>
      </div>

      <!-- Sentry: the masking times of the app in use, and the alert -->
      <div class="tool" :style="panel(X.sentry, 420, ch.sen, 206)">
        <div class="tool-name">{{ sentry.name }}</div>
        <div class="tool-role">{{ sentry.role }}</div>
        <div class="tool-list">
          <div class="eyebrow">{{ sentry.gets }}</div>
          <div class="tool-row alert">
            <svg width="20" height="20" viewBox="-10 -10 20 20" aria-hidden="true"><path d="M-6 4V-1a6 6 0 0 1 12 0V4L7.5 5.5H-7.5Z M-2 7a2 2 0 0 0 4 0Z" /></svg>
            <span>{{ sentry.rule }}</span>
          </div>
          <div class="tool-row small">{{ sentry.test }}</div>
        </div>
      </div>
      <svg class="times" :width="WORLD_W" height="720" aria-hidden="true" :style="vis(ch.sen)">
        <path :d="`M${TLINE.x0} ${TLINE.y}H${TLINE.x1}`" class="wire" />
        <g v-for="(c, i) in timeChips" :key="'tc' + i" :transform="`translate(${c.x} ${TLINE.y})`" :style="{ opacity: c.o }">
          <circle r="9" class="clock" /><path d="M0 -5V0L3.5 2" class="clock-hand" />
        </g>
      </svg>

      <!-- your browser: you click Install, the files come down and each one is checked -->
      <div class="browser" :style="{ left: X.browser + 'px', top: '204px', ...vis(ch.host * onStage(X.browser + BROWSER.w / 2, BROWSER.w / 2 - 20)) }">
        <AppBrowser :host="app.host" :w="BROWSER.w" :h="BROWSER.h">
          <div class="page" :style="vis(1 - ch.fb)">
            <div class="eyebrow">{{ app.eyebrow }}</div>
            <div class="btn" :class="{ pressed: ch.curs > 0.45 && ch.curs < 0.85 }">{{ app.install }}</div>
            <svg class="cursor" width="22" height="28" viewBox="0 0 22 28" :style="{ ...vis(ch.curs > 0 ? 1 : 0), transform: `translate(${f1(330 - 60 * outCubic(part(ch.curs, 0, 0.5)))}px, ${f1(110 - 56 * outCubic(part(ch.curs, 0, 0.5)))}px)` }">
              <path d="M2 2 L2 22 L7.5 17 L11 25 L14.5 23.5 L11 15.6 L18.5 15.6 Z" />
            </svg>
            <div class="dl" :style="vis(part(ch.prog, 0.02, 0.15))">
              <div class="dl-line"><span>{{ app.download }}</span><span class="figure-num">{{ app.size }}</span></div>
              <div class="track"><div class="fill" :style="{ width: (ch.prog * 100).toFixed(1) + '%' }" /></div>
              <div class="checked">
                <div v-for="(file, i) in hosting.files" :key="file.name" class="ck" :style="vis(part(ch.check, i / 4, (i + 0.6) / 4))">
                  <svg width="18" height="18" viewBox="-9 -9 18 18" aria-hidden="true"><circle r="8" /><path d="M-4 0.3 L-1.3 3 L4 -3" /></svg>
                  <span class="mono">{{ file.name }}</span>
                </div>
              </div>
              <div class="verify" :style="vis(part(ch.check, 0.8, 1))">{{ app.verify }}</div>
            </div>
            <div class="ready" :style="{ ...vis(ch.ready), transform: `translateY(${f1((1 - ch.ready) * 6)}px)` }">
              <PoyaIcon kind="int8" :width="100" />
              <span><i class="dot" />{{ app.ready }}</span>
            </div>
          </div>
          <!-- in use: thumbs down on an answer, with a reason and a comment masked here -->
          <div class="page fbpage" :style="vis(ch.fb)">
            <div class="answer"><span v-for="(p, i) in feedback.answer" :key="i" :class="{ red: p.red }">{{ p.t }}</span></div>
            <div class="thumbs">
              <svg width="20" height="20" viewBox="0 0 20 20" aria-hidden="true"><path d="M4 9h3v8H4ZM8 9l3-6c1.5 0 2.2 1 2 2.4L12.6 8H16a1.5 1.5 0 0 1 1.4 1.9l-1.6 6A1.6 1.6 0 0 1 14.2 17H8Z" class="th" /></svg>
              <svg width="20" height="20" viewBox="0 0 20 20" aria-hidden="true" class="down"><g transform="rotate(180 10 10)"><path d="M4 9h3v8H4ZM8 9l3-6c1.5 0 2.2 1 2 2.4L12.6 8H16a1.5 1.5 0 0 1 1.4 1.9l-1.6 6A1.6 1.6 0 0 1 14.2 17H8Z" class="th on" /></g></svg>
            </div>
            <div class="fbcard">
              <div class="fbq">{{ feedback.question }}</div>
              <div class="reasons">
                <span v-for="(r, i) in feedback.reasons" :key="r" class="reason" :class="{ on: i === feedback.picked && ch.pick > 0.5 }"><i />{{ r }}</span>
              </div>
              <div class="comment"><template v-for="(p, i) in typedComment" :key="i"><span v-if="p.chip" class="ph">{{ p.t }}</span><span v-else>{{ p.t }}</span></template></div>
              <div class="privacy" :style="vis(part(ch.typed, 0.7, 1))">{{ feedback.privacy }}</div>
            </div>
          </div>
        </AppBrowser>
      </div>
    </div>
  </div>
</template>

<style scoped>
.model-road {
  position: absolute;
  inset: 0;
  overflow: hidden;
  pointer-events: none;
  --pa-ink: var(--ink);
  --pa-hole: var(--paper);
  --pa-red: var(--ink);
  --pa-crown: var(--ink);
  /* the pass of the gate: a calm green, for the verdict only */
  --green: #2f7a4b;
}
/* One heading per click, in the headline's place. It is set a little smaller than the deck's
   44 px headline, so each step's sentence stays on one line. */
.road-head {
  position: absolute;
  left: var(--margin);
  top: 92px;
  width: 1136px;
  font-size: 40px;
  z-index: 2;
}
.road-head-enter-active {
  transition: opacity 160ms var(--ease), transform 220ms var(--ease-out);
}
.road-head-leave-active {
  transition: opacity 70ms linear;
}
.road-head-enter-from {
  opacity: 0;
  transform: translateY(5px);
}
.road-head-leave-to {
  opacity: 0;
}
.alps {
  position: absolute;
  left: 0;
  top: 0;
  will-change: transform;
}
.world {
  position: absolute;
  left: 0;
  top: 0;
  height: 720px;
  will-change: transform;
}
.art {
  position: absolute;
  left: 0;
  top: 0;
  overflow: visible;
  fill: var(--ink);
}
.ink {
  fill: var(--ink);
}
.hole {
  fill: var(--paper);
}
.room {
  fill: #e4e2dc;
}
.plank {
  fill: #d3d0c8;
}
.cut {
  stroke: var(--paper);
  stroke-linejoin: round;
}
.steam {
  fill: none;
  stroke: var(--ink);
  stroke-width: 3;
  stroke-linecap: round;
}
.cable {
  fill: none;
  stroke: var(--ink);
  stroke-width: 2;
}
.log-dot {
  fill: var(--ink);
  stroke: var(--paper);
  stroke-width: 2.5;
}
.wire {
  fill: none;
  stroke: var(--ink);
  stroke-width: 2;
  stroke-dasharray: 3 6;
  stroke-linecap: round;
}
.wire.solid {
  stroke-dasharray: none;
  stroke-linejoin: round;
}
.chip-file {
  fill: var(--card);
  stroke: var(--ink);
  stroke-width: 1.6;
  stroke-linejoin: round;
}
.chip-fold {
  fill: none;
  stroke: var(--ink);
  stroke-width: 1.4;
}

/* the tools under the ground: the name large, the role in a few words */
.station {
  position: absolute;
  top: 572px;
  width: 300px;
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  line-height: 1.25;
}
.station b {
  font-size: 25px;
  font-weight: 500;
  letter-spacing: -0.01em;
  color: var(--ink);
}
.station span {
  font-size: 18px;
  color: var(--muted);
}

/* a tool's panel: its name, its role, then what it holds */
.tool {
  position: absolute;
  padding: 12px 16px 12px;
  background: var(--card);
  border: 1px solid var(--hair);
  border-radius: 10px;
  box-shadow: 0 1px 0 rgba(22, 22, 22, 0.04), 0 18px 36px -24px rgba(22, 22, 22, 0.4);
}
.tool-name {
  display: flex;
  align-items: center;
  gap: 9px;
  font-size: 25px;
  font-weight: 500;
  line-height: 1.1;
  letter-spacing: -0.01em;
}
.tool-role {
  margin-top: 2px;
  font-size: 18px;
  line-height: 1.25;
  color: var(--muted);
}
.tool-list {
  margin-top: 9px;
  padding-top: 8px;
  border-top: 1px solid var(--hair);
}
.tool-list .eyebrow {
  font-size: 12px;
  margin-bottom: 4px;
}
.tool-row {
  display: flex;
  align-items: center;
  gap: 9px;
  font-size: 18px;
  line-height: 1.6;
}
.tool-row.small {
  font-size: 16px;
  line-height: 1.35;
  color: var(--muted);
}
.tool-row .state {
  margin-left: auto;
  font-size: 16px;
  color: var(--muted);
}
.run-dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: var(--ink);
  flex: none;
}
.gha circle {
  fill: var(--ink);
}
.gha path {
  fill: var(--paper);
}
.wf-step svg {
  flex: none;
}
.wf-step circle.todo {
  fill: none;
  stroke: var(--muted-2);
  stroke-width: 1.6;
  stroke-dasharray: 3 3;
}
.wf-step circle.done {
  fill: var(--ink);
}
.step-tick {
  fill: none;
  stroke: var(--paper);
  stroke-width: 2.2;
  stroke-linecap: round;
  stroke-linejoin: round;
  stroke-dasharray: 1;
}
.mono {
  font-family: var(--mono);
  font-size: 15px;
}
.file svg {
  flex: none;
}
.file-ico {
  fill: var(--card);
  stroke: var(--ink);
  stroke-width: 1.4;
  stroke-linejoin: round;
}
.file-fold {
  fill: none;
  stroke: var(--ink);
  stroke-width: 1.2;
}

.who {
  position: absolute;
  width: 240px;
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  line-height: 1.22;
}
.who b {
  font-weight: 500;
  font-size: 20px;
}
.who b,
.who span {
  text-shadow: 0 0 3px var(--paper), 0 0 3px var(--paper), 0 0 6px var(--paper);
}
.who span {
  font-size: 17px;
  color: var(--muted);
}
.who.narrow {
  width: 180px;
}
.who.red b,
.who.red span {
  color: var(--red);
}
.say {
  position: absolute;
  white-space: nowrap;
  font-size: 19px;
  line-height: 1.2;
  color: var(--ink);
  background: var(--card);
  border: 1.5px solid var(--ink);
  border-radius: 8px;
  padding: 5px 11px 6px;
}
.say::after {
  content: '';
  position: absolute;
  left: 34px;
  bottom: -7px;
  width: 11px;
  height: 11px;
  background: var(--card);
  border-right: 1.5px solid var(--ink);
  border-bottom: 1.5px solid var(--ink);
  transform: rotate(45deg);
}
.cost {
  position: absolute;
  width: 450px;
  display: grid;
  grid-template-columns: auto 1fr;
  column-gap: 14px;
  align-items: center;
  padding: 9px 16px 11px;
  background: var(--card);
  border: 1px solid var(--hair);
  border-radius: 10px;
  box-shadow: 0 1px 0 rgba(22, 22, 22, 0.04), 0 18px 36px -24px rgba(22, 22, 22, 0.4);
}
.cost .eyebrow {
  grid-column: 1 / -1;
  color: var(--ink);
  font-size: 12px;
}
.cost .total {
  font-size: 36px;
  line-height: 1.05;
}
.cost .parts {
  font-size: 17px;
  line-height: 1.28;
  color: var(--muted);
}
.checks {
  position: absolute;
  top: 206px;
  width: 470px;
  padding: 11px 18px 10px;
  background: var(--card);
  border: 1px solid var(--hair);
  border-radius: 10px;
  box-shadow: 0 1px 0 rgba(22, 22, 22, 0.04), 0 18px 36px -24px rgba(22, 22, 22, 0.4);
}
.checks .head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 3px;
}
.eyebrow.ink {
  color: var(--ink);
}
.chip {
  font-size: 17px;
  border: 1px solid var(--ink);
  border-radius: 5px;
  padding: 0 8px;
}
.row {
  display: flex;
  align-items: center;
  gap: 11px;
  font-size: 19px;
  line-height: 1.36;
}
.box {
  flex: none;
  overflow: visible;
}
.box rect {
  fill: var(--paper);
  stroke: var(--ink);
  stroke-width: 2;
}
.box rect.fail {
  stroke: var(--red);
}
.tick,
.cross {
  fill: none;
  stroke-width: 3;
  stroke-linecap: round;
  stroke-linejoin: round;
  stroke-dasharray: 1;
}
.tick {
  stroke: var(--ink);
}
.cross {
  stroke: var(--red);
}
.red {
  color: var(--red);
}
.green {
  color: var(--green);
}
.verdict {
  display: grid;
  margin-top: 4px;
  padding-top: 5px;
  border-top: 1px solid var(--hair);
  font-size: 21px;
  font-weight: 500;
}
.verdict > span,
.after > span {
  grid-area: 1 / 1;
}
.after {
  display: grid;
  margin-top: 2px;
  font-size: 19px;
  line-height: 1.3;
  color: var(--muted);
}

/* the browser window and its page */
.browser {
  position: absolute;
}
.page {
  position: absolute;
  inset: 0;
  padding: 14px 18px;
  background: var(--card);
}
.btn {
  position: absolute;
  left: 18px;
  right: 18px;
  top: 40px;
  padding: 8px 14px;
  white-space: nowrap;
  font-size: 17px;
  line-height: 1.25;
  font-weight: 500;
  color: var(--paper);
  background: var(--ink);
  border-radius: 8px;
  transition: transform 90ms;
}
.btn.pressed {
  transform: scale(0.97);
}
.cursor {
  position: absolute;
  left: 0;
  top: 0;
  z-index: 2;
  fill: var(--card);
  stroke: var(--ink);
  stroke-width: 1.6;
  stroke-linejoin: round;
}
.dl {
  position: absolute;
  left: 18px;
  right: 18px;
  top: 92px;
}
.dl-line {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 18px;
}
.track {
  height: 8px;
  margin-top: 5px;
  border-radius: 4px;
  background: var(--wash);
  overflow: hidden;
}
.fill {
  height: 100%;
  background: var(--ink);
}
.checked {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 2px 12px;
  margin-top: 9px;
}
.ck {
  display: flex;
  align-items: center;
  gap: 6px;
  white-space: nowrap;
}
.ck .mono {
  font-size: 14px;
}
.ck circle {
  fill: var(--ink);
}
.ck path {
  fill: none;
  stroke: var(--paper);
  stroke-width: 2;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.verify {
  margin-top: 6px;
  font-size: 16px;
  color: var(--muted);
}
.ready {
  position: absolute;
  left: 18px;
  bottom: 10px;
  display: flex;
  align-items: flex-end;
  gap: 10px;
  font-size: 21px;
  font-weight: 500;
}
.times {
  position: absolute;
  left: 0;
  top: 0;
  overflow: visible;
}
.clock {
  fill: var(--card);
  stroke: var(--ink);
  stroke-width: 1.6;
}
.clock-hand {
  fill: none;
  stroke: var(--ink);
  stroke-width: 1.6;
  stroke-linecap: round;
}
.alert {
  align-items: flex-start;
  line-height: 1.3;
  margin-top: 2px;
}
.alert svg {
  flex: none;
  margin-top: 3px;
  fill: var(--ink);
}
.fbpage {
  padding-top: 10px;
  font-size: 16px;
  line-height: 1.35;
}
.answer {
  padding: 8px 12px;
  background: var(--ui);
  border-radius: 10px;
  font-size: 16px;
}
.thumbs {
  display: flex;
  gap: 8px;
  margin: 4px 0 4px 4px;
}
.th {
  fill: none;
  stroke: var(--ink);
  stroke-width: 1.5;
  stroke-linejoin: round;
}
.th.on {
  fill: var(--ink);
}
.fbcard {
  padding: 8px 12px;
  border: 1px solid var(--hair);
  border-radius: 10px;
}
.fbq {
  font-weight: 500;
  margin-bottom: 4px;
}
.reasons {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 6px;
  font-size: 13.5px;
}
.reason {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 1px 8px;
  border: 1px solid var(--hair);
  border-radius: 12px;
}
.reason i {
  width: 9px;
  height: 9px;
  border: 1.4px solid var(--ink);
  border-radius: 2px;
}
.reason.on {
  border-color: var(--ink);
}
.reason.on i {
  background: var(--ink);
}
.comment {
  min-height: 26px;
  margin-top: 6px;
  padding: 2px 8px;
  border: 1px solid var(--hair);
  border-radius: 6px;
  font-size: 15px;
}
.ph {
  padding: 0 5px;
  font-family: var(--mono);
  font-size: 12.5px;
  color: var(--paper);
  background: var(--ink);
  border-radius: 4px;
}
.privacy {
  margin-top: 4px;
  font-size: 13.5px;
  line-height: 1.3;
  color: var(--muted);
}
.ready :deep(.poya-icon) {
  flex: none;
  margin-bottom: -6px;
}
.ready > span {
  padding-bottom: 6px;
}
.ready .dot {
  display: inline-block;
  width: 10px;
  height: 10px;
  margin-right: 8px;
  border-radius: 50%;
  background: var(--ink);
  vertical-align: 2px;
}
</style>
