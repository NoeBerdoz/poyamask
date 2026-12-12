<script setup lang="ts">
// The model's road, from the published model to your browser, as one long paper cut that
// the camera follows. A herder marks each step a person starts; from the publish workflow
// on, the model goes on alone. One idea per click:
//   0  the published model (almost all black, no bell) waits by the granary, where DVC keeps
//      every version of each data file: the granary's doors open on its bales, and a bale
//      waits on the hay cable that runs to the graphics card
//   1  a herder comes to the card and starts the job: a bale of data rides the cable into the
//      card, the cow walks behind the card (Vertex AI), the fans turn and it comes out
//      fine-tuned, with its patches and its bell: our teacher; the ledger (MLflow) writes the
//      run; the cost of the project on Google Cloud hangs over the card
//   2  a second job: another bale, the fans turn again, the student calf steps out of the
//      card, and the teacher turns to it and sends it hearts (distillation)
//   3  the camera moves on: a second herder starts the publish workflow (GitHub Actions); the
//      calf stands in the workshop's doorway and becomes the int8 student
//   4  the calf queues at the gate; another student waits there, sent to test the gate (the
//      control student, an int8 file too); the card of the four checks comes in
//   5  the checks fill for that student: one red cross, refused; it turns red and turns back
//      (the web gate's real refusal, run 48360099580: data/gate.ts WEB_REFUSAL)
//   6  our student steps up: four ticks, the gate swings open, it walks through, and MLflow
//      registers a new version (run 48298624542: WEB_DUEL)
//   7  the village: the calf goes into the site (Firebase), you click Install, the model's
//      files travel by cable to your browser, each file is checked, the model is ready
// Words and numbers come in as props from the page. The one red is the refusal (click 5).
import { computed, useId } from 'vue'
import PaperCow from '../../art/PaperCow.vue'
import PoyaIcon from '../../art/PoyaIcon.vue'
import { PATCHES, heart, type CowLook } from '../../art/cow-shape'
import { meadow, pickSymbols } from '../../art/scene-bits'
import { useBeats, inOutCubic, linear, outCubic, type Channels, type Seg } from '../../lib/beats'
import { BASE_LOOK, FAN, GATE_HINGE, GPU, GRANARY, GRANARY_INSIDE, LEDGER, SHOP, SHOP_INSIDE, TROLLEY, alps, browserFrame, cogPath, fence, gateLeafShapes, leafShapes, pulley, rrect, swing } from './poya-kit'

// Pans and walks: in-out, with a little speed from the first frame, so a click shows at once.
const glide = (t: number) => 0.2 * t + 0.8 * inOutCubic(t)

type Label = { eyebrow: string; text: string }
const props = defineProps<{
  captions: string[] // one line per click, 0 to 7, under the headline
  stations: { data: Label; training: Label; mlflow: Label; release: Label; gate: Label; site: Label; browser: Label }
  who: { published: Label; teacher: Label; student: Label; int8: Label; other: Label; refused: Label; shop: string }
  person: { train: string; train2: string; release: string }
  cost: { title: string; total: string; parts: string }
  checks: { title: string; chip: string; rows: string[]; refused: string; passed: string; registry: string; nothing: string }
  app: { host: string; eyebrow: string; install: string; download: string; size: string; verify: string; ready: string }
}>()

// ---------- the world: one long paper cut, the camera moves along it ----------
const GY = 590 // the ground line, in slide px
const WORLD_W = 4500
const K = 2.2 // the cows and the herders, px per drawing unit
const CALF_W = 300 // PoyaIcon box for the calves: 3 px per square of the int8 calf
const X = {
  granary: 50, // left edge
  herderA: 690,
  gpu: 760, // left edge (500 wide)
  ledger: 1730,
  herderB: 2402,
  shop: 2030, // left edge (340 wide)
  gate: 2950, // middle
  chalet: 3780, // middle
  browser: 4040, // left edge
}
const DOOR = X.shop + (SHOP.DOOR.x0 + SHOP.DOOR.x1) / 2
const AT = { base: 520, teacher: 1610, calfOut: 1330, queue: 2520, other: 2720, otherBack: 2720, gateStop: 2790, through: 3230, inSite: 3780 }
const GATE_S = 1.35 // the band's gate, px per band unit
const CHALET_S = 2.1
const SYMBOLS = pickSymbols(['manStop', 'manStand', 'manLead', 'manDrive', 'firA', 'firB', 'firC', 'firD', 'firE', 'firF', 'gate', 'gh0', 'treeL', 'chalet', 'houseA'], 'm3')
const GROUND = meadow(-100, WORLD_W + 100, GY, 31)
const FIRS = [
  { n: 'firF', x: 6, k: 1.25 }, { n: 'firE', x: 30, k: 1.1 },
  { n: 'firA', x: 2398, k: 1.3 }, { n: 'firC', x: 2420, k: 1 },
  { n: 'firF', x: 3360, k: 1.2 }, { n: 'firE', x: 3384, k: 1.0 }, { n: 'firC', x: 3402, k: 0.9 },
  { n: 'firD', x: 3990, k: 1.0 }, { n: 'firE', x: 4006, k: 0.8 },
  { n: 'firD', x: 4482, k: 1.15 }, { n: 'firE', x: 4462, k: 0.9 },
]
const FENCES = [{ x0: 2436, x1: 2806 }]
// far away on the hill: small houses and firs, cut small, so the village has depth
const BACK = pickSymbols(['houseA', 'houseB', 'firB', 'firE'], 'm3b')
const HILL = (() => {
  let d = `M${3120} ${GY}`
  for (let x = 3120; x <= WORLD_W + 40; x += 20) d += `L${x} ${(GY - 52 - 18 * Math.sin((x - 3120) / 260) - 6 * Math.sin(x / 47)).toFixed(1)}`
  return d + `L${WORLD_W + 40} ${GY}Z`
})()
const hillY = (x: number) => GY - 52 - 18 * Math.sin((x - 3120) / 260) - 6 * Math.sin(x / 47)

// the Alps behind it all, drifting slower than the camera
const PARA = 0.3
const ALPS_W = (WORLD_W - 1280) * PARA + 1400
const ALPS = alps(-120, ALPS_W, [150, 480, 820, 1180, 1520, 1900], 29)

// the granary's door leaves and the gate's leaf, swung in perspective
const GRAN_LEAF = leafShapes(47, GRANARY.DOOR.y1, GRANARY.DOOR.y0)
const GATE_LEAF = gateLeafShapes()
const WHEEL = cogPath(30)
const FRAME = browserFrame(420, 336)
const PULLEY = pulley(12)
// the cable: from the round window of the chalet to the pulley over the browser's frame
const MAST = { x: 30, h: 34 } // the mast on the browser's frame that holds the cable's end
const CABLE = { a: [X.chalet, GY - 87.5 * CHALET_S] as [number, number], b: [X.browser + MAST.x, GY - FRAME.H - MAST.h] as [number, number], sag: 40 }
const cableAt = (t: number): [number, number] => {
  const [ax, ay] = CABLE.a, [bx, by] = CABLE.b
  return [ax + (bx - ax) * t, ay + (by - ay) * t + CABLE.sag * 4 * t * (1 - t)]
}
const CABLE_D = (() => {
  let d = ''
  for (let i = 0; i <= 24; i++) {
    const [x, y] = cableAt(i / 24)
    d += `${i ? 'L' : 'M'}${x.toFixed(1)} ${y.toFixed(1)}`
  }
  return d
})()

// The hay cable: from the granary's gable to the bracket of the graphics card; a bale of data
// rides it into each training job (bale: 0 waiting at the granary, 1 after the first job, 2
// after the second).
const HAY = { a: [X.granary + 166, GY - 294] as [number, number], b: [X.gpu - 4, GY - 256] as [number, number], sag: 10 }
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
  let ink = circle2(-6, -2, 4) + circle2(6, -2, 4) + 'M-1 1h2v12h-2Z' + rrect(-17, 12, 34, 24, 5)
  let holes = 'M-9 17h8v1.2h-8ZM2 22h9v1.2h-9ZM-11 28h8v1.2h-8ZM4 30h7v1.2h-7Z' + 'M-1.1 12h2.2v24h-2.2Z'
  return { ink, holes }
})()
function circle2(x: number, y: number, r: number) {
  return `M${x - r} ${y}a${r} ${r} 0 1 1 ${2 * r} 0a${r} ${r} 0 1 1 ${-2 * r} 0Z`
}

// ---------- states ----------
const CAM = [0, 640, 640, 1300, 2405, 2405, 2405, 3220]
function target(n: number): Channels {
  const c: Channels = {
    cam: CAM[n], hay: 1,
    cx: AT.base, head: 0, ring: 0, face: 1, fan: 0, heat: 0, hA: 0, hAo: 0, book: 0, cost: 0, bale: 0,
    so: 0, sx: X.gpu + 250, ph: 0, love: 0,
    hB: 0, hBo: 1, shop: 0,
    card: 0, judge: 0, r0: 0, r1: 0, r2: 0, r3: 0, no: 0, yes: 0, gate: 0, reg: 0,
    xo: 0, xx: AT.other, xred: 0, xface: 1,
    site: 0, curs: 0, cab: 0, prog: 0, check: 0, ready: 0,
  }
  if (n >= 1) Object.assign(c, { cx: AT.teacher, ring: 1, fan: 2, hA: 1, hAo: 1, book: 1, cost: 1, bale: 1 })
  if (n >= 2) Object.assign(c, { fan: 4, so: 1, sx: AT.calfOut, face: -1, love: 1, book: 2, head: 6, bale: 2 })
  if (n >= 3) Object.assign(c, { hA: 0, sx: DOOR, ph: 1, shop: 2, hB: 1, love: 0, head: 0 })
  if (n >= 4) Object.assign(c, { sx: AT.queue, card: 1, hB: 0, hBo: 0, xo: 1 })
  if (n >= 5) Object.assign(c, { judge: 1, r0: 1, r1: 1, r2: 1, r3: 1, no: 1, xred: 1, xface: -1, xx: AT.otherBack })
  if (n >= 6) Object.assign(c, { judge: 2, no: 0, yes: 1, gate: 1, sx: AT.through, reg: 1, xo: 0, xx: 2520 })
  if (n >= 7) Object.assign(c, { sx: AT.inSite, so: 0, card: 0, site: 1, curs: 1, cab: 1, prog: 1, check: 1, ready: 1 })
  return c
}
const tickRows = (at: number, step: number): Seg[] => ['r0', 'r1', 'r2', 'r3'].map((k, i) => ({ k, to: 1, at: at + i * step, dur: step, ease: linear }))
const beats: Record<number, Seg[]> = {
  1: [
    { k: 'hA', to: 1, at: 0, dur: 120, ease: linear },
    { k: 'hAo', to: 1, at: 0, dur: 260, ease: linear },
    { k: 'bale', to: 1, at: 0, dur: 1100, ease: inOutCubic },
    { k: 'cam', to: CAM[1], at: 0, dur: 2000, ease: glide },
    { k: 'cx', to: AT.teacher, at: 60, dur: 2380, ease: glide },
    { k: 'fan', to: 2, at: 0, dur: 2450, ease: linear },
    { k: 'heat', to: 1, at: 200, dur: 2200, ease: linear },
    { k: 'book', to: 1, at: 1700, dur: 700, ease: inOutCubic },
    { k: 'ring', to: 1, at: 2000, dur: 600, ease: linear },
    { k: 'cost', to: 1, at: 1900, dur: 500, ease: outCubic },
  ],
  2: [
    { k: 'cam', to: CAM[2], at: 0, dur: 900, ease: glide },
    { k: 'bale', to: 2, at: 0, dur: 1000, ease: inOutCubic },
    { k: 'face', to: -1, at: 0, dur: 500, ease: inOutCubic },
    { k: 'fan', to: 4, at: 0, dur: 1900, ease: linear },
    { k: 'heat', to: 0, at: 0, dur: 1, ease: linear },
    { k: 'heat', to: 1, at: 1, dur: 1800, ease: linear },
    { k: 'so', to: 1, at: 0, dur: 1, ease: linear },
    { k: 'sx', to: AT.calfOut, at: 300, dur: 1300, ease: glide },
    { k: 'head', to: 6, at: 900, dur: 600, ease: inOutCubic },
    { k: 'love', to: 1, at: 1100, dur: 1300, ease: linear },
    { k: 'book', to: 2, at: 1500, dur: 700, ease: inOutCubic },
  ],
  3: [
    { k: 'cam', to: CAM[3], at: 0, dur: 1300, ease: glide },
    { k: 'hA', to: 0, at: 0, dur: 1, ease: linear },
    { k: 'love', to: 0, at: 0, dur: 300, ease: linear },
    { k: 'head', to: 0, at: 0, dur: 500, ease: inOutCubic },
    { k: 'sx', to: DOOR, at: 80, dur: 1500, ease: glide },
    { k: 'hB', to: 1, at: 900, dur: 150, ease: linear },
    { k: 'shop', to: 2, at: 900, dur: 1600, ease: linear },
    { k: 'ph', to: 1, at: 1450, dur: 1050, ease: linear },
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
    { k: 'xx', to: 2520, at: 0, dur: 700, ease: glide },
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
    { k: 'so', to: 0, at: 650, dur: 300, ease: linear },
    { k: 'site', to: 1, at: 600, dur: 700, ease: linear },
    { k: 'curs', to: 1, at: 750, dur: 400, ease: linear },
    { k: 'cab', to: 1, at: 1050, dur: 1000, ease: inOutCubic },
    { k: 'prog', to: 1, at: 1100, dur: 1000, ease: inOutCubic },
    { k: 'check', to: 1, at: 2050, dur: 300, ease: outCubic },
    { k: 'ready', to: 1, at: 2120, dur: 350, ease: outCubic },
  ],
}
const { ch, fade, clicks } = useBeats({
  target,
  beats,
  entry: {
    from: { cx: 330, hay: 0 },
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
// a plaque fades as the camera's edge reaches it, so no text is ever cut in half
const onStage = (mid: number, half = 140) => {
  const room = Math.min(mid - half - ch.cam, ch.cam + 1280 - (mid + half))
  return clamp01((room + 30) / 50)
}
const plaque = (mid: number, show = 1, half = 140) => ({ left: mid - 150 + 'px', ...vis(show * onStage(mid, half)) })

// ---------- the herders ----------
function herder(x: number, signal: number) {
  const n = signal > 0.5 ? 'manStop' : 'manStand'
  return { href: `#m3-${n}`, t: `translate(${f1(x)} ${GY}) scale(${K})` }
}
const herderA = computed(() => ({ ...herder(X.herderA, ch.hA), o: ch.hAo }))
const herderB = computed(() => ({ ...herder(X.herderB, ch.hB), o: ch.hBo }))
const sayA = computed(() => ({ text: clicks.value >= 2 ? props.person.train2 : props.person.train, style: { left: X.herderA - 40 + 'px', top: GY - 88 * K - 52 + 'px', ...vis(ch.hA * ch.hAo * onStage(X.herderA + 40, 30)) } }))
const sayB = computed(() => ({ text: props.person.release, style: { left: X.herderB - 40 + 'px', top: GY - 88 * K - 52 + 'px', ...vis(ch.hB * onStage(X.herderB + 40, 80)) } }))

// ---------- the granary ----------
const granLeaves = computed(() => {
  const a = 2.75 * ch.hay
  return [swing(GRAN_LEAF, GRANARY.DOOR.x0, a, 1, 900, -126), swing(GRAN_LEAF, GRANARY.DOOR.x1, a, -1, 900, -126)]
})

// ---------- the cow: the published model, then our teacher ----------
const LOOKS: Record<string, CowLook> = {}
function lookOf(teacher: boolean, stance: number): CowLook {
  const key = `${teacher}-${stance}`
  if (!LOOKS[key]) LOOKS[key] = teacher ? { stance, patches: PATCHES[0], bell: 1.8 } : { ...BASE_LOOK, stance }
  return LOOKS[key]
}
const GPU_MID = X.gpu + 250
const cow = computed(() => {
  const moving = Math.abs(ch.cx - end.value.cx) > 0.5
  const look = lookOf(ch.cx > GPU_MID, moving ? Math.floor(ch.cx / 17) % 4 : 4)
  const face = Math.abs(ch.face) < 0.05 ? 0.05 * Math.sign(ch.face || 1) : ch.face
  return { look, t: `translate(${f1(ch.cx)} 0) scale(${face.toFixed(3)} 1) translate(${f1(-ch.cx)} 0)` }
})
const cowLabel = computed(() => {
  const teacher = ch.cx > GPU_MID
  // hidden while the cow walks behind the card, and as soon as it starts walking to it
  const behind = (ch.cx > X.gpu - 130 && ch.cx < X.gpu + 640) || (clicks.value >= 1 && !teacher)
  return { l: teacher ? props.who.teacher : props.who.published, style: { left: f1(ch.cx - 150) + 'px', top: GY - 76 * K - 62 + 'px', ...vis(behind ? 0 : 1) } }
})

// ---------- the student calf: smooth, then int8 ----------
const CS = CALF_W / 160
const calf = computed(() => {
  const moving = Math.abs(ch.sx - end.value.sx) > 0.5
  const bob = moving ? -Math.abs(Math.sin(ch.sx / 11)) * 4 : 0
  return { t: `translate(${Math.round(ch.sx - 80 * CS)} ${Math.round(GY - 120 * CS + bob)})` }
})
const calfLabel = computed(() => {
  const n = clicks.value
  // on click 2 only once the calf has stepped out of the card
  const out = n !== 2 || ch.sx > X.gpu + 520
  const show = (n === 2 || n === 4 || n === 5) && ch.so > 0.5 && out
  const l = n >= 4 ? props.who.int8 : props.who.student
  return { l, style: { left: f1(ch.sx - 150 + 10) + 'px', top: GY - 128 * CS - 8 + 'px', ...vis(show ? 1 : 0) } }
})
// in the workshop the label stands beside the doorway, as the calf becomes int8
const shopLabel = computed(() => ({ left: X.shop - 168 + 'px', top: GY - 250 + 'px', ...vis(clicks.value === 3 ? part(ch.ph, 0.6, 1) : 0) }))
// the hearts the teacher sends to the calf: they leave her muzzle and settle in an arc
const HEARTS = 5
const hearts = computed(() => {
  const out: { t: string; o: number }[] = []
  const a: [number, number] = [AT.teacher - 0.98 * 52 * K, GY - 38 * K]
  const b: [number, number] = [AT.calfOut + 92, GY - 92]
  for (let i = 0; i < HEARTS; i++) {
    const start = i * 0.12
    const p = clamp01((ch.love - start) / 0.52)
    if (p <= 0) continue
    const rest = (i + 0.5) / HEARTS
    const t = rest * outCubic(p)
    const x = a[0] + (b[0] - a[0]) * t
    const y = a[1] + (b[1] - a[1]) * t - 86 * Math.sin(Math.PI * t)
    const s = 0.7 + 0.5 * Math.sin(Math.PI * rest)
    out.push({ t: `translate(${f1(x)} ${f1(y)}) scale(${s.toFixed(3)}) rotate(${(-14 + 28 * rest).toFixed(1)})`, o: Math.min(1, p * 3) })
  }
  return out
})
const HEART_D = heart(0, 0, 9)

// ---------- the other student, refused ----------
// It is an int8 student too (the control, exported the same way), so it is drawn as the int8
// calf; it turns red when refused, through a colour matrix that maps its black to the red.
const uid = useId()
const RED_FILTER = `<filter id="${uid}-red" color-interpolation-filters="sRGB"><feColorMatrix type="matrix" values="0.145 0 0 0 0.855 0 0.839 0 0 0.161 0 0 0.89 0 0.11 0 0 0 1 0"/></filter>`
const other = computed(() => {
  const moving = Math.abs(ch.xx - end.value.xx) > 0.5
  const bob = moving ? -Math.abs(Math.sin(ch.xx / 11)) * 4 : 0
  const face = Math.abs(ch.xface) < 0.05 ? 0.05 * Math.sign(ch.xface || 1) : ch.xface
  return {
    flip: `translate(${f1(ch.xx)} 0) scale(${face.toFixed(3)} 1) translate(${f1(-ch.xx)} 0)`,
    t: `translate(${Math.round(ch.xx - 80 * CS)} ${Math.round(GY - 120 * CS + bob)})`,
  }
})
const otherLabel = computed(() => ({
  l: ch.xred > 0.5 ? props.who.refused : props.who.other,
  style: { left: f1(ch.xx - 100) + 'px', top: GY - 128 * CS - 8 + 'px', ...vis(ch.xo * (clicks.value >= 4 && clicks.value <= 5 ? 1 : 0)) },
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

// ---------- the village: the parcel rides the cable to the browser ----------
const bale = computed(() => {
  const v = ch.bale
  const p = v - Math.floor(v)
  // waiting at the granary before the first job; riding during a job; gone into the card after
  const show = v < 0.001 || (p > 0.001 && p < 0.97)
  const [x, y] = hayAt(0.1 + 0.86 * (v < 0.001 ? 0 : p))
  return { t: `translate(${f1(x)} ${f1(y)})`, o: show ? 1 : 0 }
})
const trolley = computed(() => {
  const t = ch.cab
  const [x, y] = cableAt(0.05 + 0.67 * t)
  return { t: `translate(${f1(x)} ${f1(y)})`, o: t > 0 ? 1 : 0 }
})
</script>

<template>
  <div class="model-road" :style="{ opacity: fade }">
    <Transition name="cap" mode="out-in">
      <p :key="clicks" class="cap">{{ captions[Math.min(clicks, captions.length - 1)] }}</p>
    </Transition>

    <!-- the Alps, far behind, drifting slower than the road -->
    <svg class="alps" :width="ALPS_W" height="720" :style="{ transform: backdrop }" aria-hidden="true">
      <g :transform="`translate(0 ${GY})`">
        <path :d="ALPS.far" fill="#e9e8e2" />
        <path :d="ALPS.near" fill="#dcdad3" />
        <path :d="ALPS.snow" fill="var(--paper)" />
        <path :d="ALPS.ridges" fill="var(--paper)" />
      </g>
    </svg>

    <div class="world" :style="{ width: WORLD_W + 'px', transform: `translateX(${f1(-ch.cam)}px)` }">
      <svg class="art" :width="WORLD_W" height="720" :viewBox="`0 0 ${WORLD_W} 720`" role="img" aria-label="A paper cut: the published model walks behind a big graphics card and comes out as our teacher; the teacher sends hearts to a calf, the student; the calf becomes int8 in a workshop, passes a gate where another calf is refused, and travels by cable from the site to your browser">
        <defs v-html="SYMBOLS + BACK + RED_FILTER" />
        <!-- far hill of the village -->
        <path :d="HILL" fill="#dcdad3" />
        <use v-for="(h, i) in [3440, 3560, 3960]" :key="'bh' + i" :href="i === 1 ? '#m3b-houseB' : '#m3b-houseA'" :transform="`translate(${h} ${f1(hillY(h) + 4)}) scale(1.1)`" />
        <use v-for="(fx, i) in [3336, 3358, 3610, 3632, 4000]" :key="'bf' + i" href="#m3b-firE" :transform="`translate(${fx} ${f1(hillY(fx) + 3)}) scale(1.2)`" />

        <use v-for="(f, i) in FIRS" :key="'f' + i" :href="`#m3-${f.n}`" :transform="`translate(${f.x} ${GY}) scale(${f.k})`" />
        <g v-for="(fe, i) in FENCES" :key="'fe' + i" :transform="`translate(0 ${GY})`"><path :d="fence(fe.x0, fe.x1)" class="ink" /></g>
        <path :d="GROUND" class="ink" />

        <!-- the granary: DVC's versions of the data -->
        <g :transform="`translate(${X.granary} ${GY})`">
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
        <g :transform="`translate(${HAY.a[0]} ${HAY.a[1]})`"><path :d="PULLEY.ink" class="ink" /><path :d="PULLEY.holes" class="hole" /></g>
        <g :transform="bale.t" :style="{ opacity: bale.o }"><path :d="BALE.ink" class="ink" /><path :d="BALE.holes" class="hole" /></g>

        <!-- the ledger: MLflow -->
        <g :transform="`translate(${X.ledger} ${GY})`">
          <path :d="LEDGER.ink" class="ink" />
          <path :d="LEDGER.holes" class="hole" />
          <path :d="LEDGER.lines" class="ink" />
          <path :d="LEDGER.chart" class="ink" />
          <path v-for="i in 2" :key="'ln' + i" :d="`M${LEDGER.LINE.a[0]} ${LEDGER.LINE.a[1] + (i - 1) * 7}L${LEDGER.LINE.b[0]} ${LEDGER.LINE.b[1] + (i - 1) * 7}`" class="pen" pathLength="1" :style="{ strokeDashoffset: 1 - clamp01(ch.book - (i - 1)) }" />
        </g>

        <!-- the workshop of the publish workflow, its wheel turning in the gable -->
        <g :transform="`translate(${X.shop} ${GY})`">
          <path :d="SHOP.ink" class="ink" />
          <path :d="SHOP.holes" class="hole" />
          <path :d="SHOP_INSIDE.room" class="room" />
          <path :d="SHOP_INSIDE.planks" class="plank" />
          <path :d="SHOP_INSIDE.ink" class="ink" />
          <path :d="SHOP_INSIDE.holes" class="hole" />
          <path :d="SHOP.over" class="ink" />
          <g :transform="`translate(${SHOP.WINDOW.x} ${SHOP.WINDOW.y}) rotate(${f1(ch.shop * 180)})`">
            <path :d="WHEEL.ink" class="ink" /><path :d="WHEEL.holes" class="hole" />
          </g>
        </g>

        <!-- the workshop label's leader, to the calf in the doorway -->
        <g :style="vis(clicks === 3 ? part(ch.ph, 0.6, 1) : 0)">
          <path :d="`M${X.shop - 12} ${GY - 214}C${X.shop + 30} ${GY - 214} ${X.shop + 60} ${GY - 196} ${X.shop + 96} ${GY - 166}`" class="leader-halo" />
          <path :d="`M${X.shop - 12} ${GY - 214}C${X.shop + 30} ${GY - 214} ${X.shop + 60} ${GY - 196} ${X.shop + 96} ${GY - 166}`" class="leader" />
          <circle :cx="X.shop + 96" :cy="GY - 166" r="3.5" class="ink" />
        </g>

        <!-- the herders: a person starts the training jobs, another the publish workflow -->
        <g :style="vis(herderA.o)">
          <use :href="herderA.href" :transform="herderA.t" class="cut" :stroke-width="(2.6 / K).toFixed(2)" />
          <use :href="herderA.href" :transform="herderA.t" />
        </g>
        <g :style="vis(herderB.o)">
          <use :href="herderB.href" :transform="herderB.t" class="cut" :stroke-width="(2.6 / K).toFixed(2)" />
          <use :href="herderB.href" :transform="herderB.t" />
        </g>

        <!-- the gate's leaf (behind the calves), then the calves, then the gate's posts -->
        <g :transform="`translate(${X.gate} ${GY}) scale(${GATE_S})`">
          <path :d="gateLeaf.ink" class="ink" /><path :d="gateLeaf.holes" class="hole" />
        </g>
        <g :style="vis(ch.xo)" :filter="ch.xred > 0.5 ? `url(#${uid}-red)` : undefined">
          <g :transform="other.flip"><g :transform="other.t"><PoyaIcon kind="int8" :width="CALF_W" /></g></g>
        </g>
        <g :transform="calf.t" :style="vis(ch.so)">
          <PoyaIcon kind="int8" :width="CALF_W" :phase="ch.ph" />
        </g>
        <g :transform="cow.t"><PaperCow :look="cow.look" :x="ch.cx" :y="GY" :k="K" :head="ch.head" :ring="ch.ring" /></g>
        <use href="#m3-gate" :transform="`translate(${X.gate} ${GY}) scale(${GATE_S})`" />

        <!-- the hearts of the teacher for the student -->
        <path v-for="(h, i) in hearts" :key="'h' + i" :d="HEART_D" :transform="h.t" class="ink" :opacity="h.o" />

        <!-- the graphics card, over the cow that walks behind it -->
        <g :transform="`translate(${X.gpu} ${GY})`">
          <path :d="GPU.ink" class="ink" />
          <path :d="GPU.holes" class="hole" />
          <g v-for="(fp, i) in GPU.FANS" :key="'fan' + i" :transform="`translate(${fp[0]} ${fp[1]}) rotate(${f1((ch.fan * 360 + i * 40) % 360)})`">
            <path :d="FAN.disc" class="ink" />
            <path :d="FAN.holes" class="hole" />
            <path :d="FAN.ink" class="ink" />
            <path :d="FAN.hub" class="hole" />
          </g>
          <!-- warm air over the fins while a job runs -->
          <g :style="vis(Math.sin(Math.PI * ch.heat))">
            <path v-for="(hx, i) in [120, 250, 380]" :key="'ht' + i" :d="`M${hx} -282c-10 -12 10 -20 0 -32c-10 -12 10 -20 0 -32`" class="steam" :transform="`translate(0 ${f1(-10 * ch.heat)})`" />
          </g>
        </g>

        <!-- the village: the site, the cable, the browser -->
        <g :transform="`translate(${X.chalet} ${GY}) scale(${CHALET_S})`"><use href="#m3-gh0" /></g>
        <path :d="CABLE_D" class="cable" />
        <g :transform="`translate(${CABLE.a[0]} ${CABLE.a[1]}) rotate(${f1(ch.cab * 720)})`"><path :d="PULLEY.ink" class="ink" /><path :d="PULLEY.holes" class="hole" /></g>
        <g :transform="`translate(${X.browser} ${GY})`">
          <path :d="FRAME.ink" class="ink" />
          <path :d="FRAME.holes" class="hole" />
          <path :d="`M${MAST.x - 3} ${-FRAME.H + 4}h6v${-MAST.h - 4}h-6Z`" class="ink" />
          <g :transform="`translate(${MAST.x} ${-FRAME.H - MAST.h}) rotate(${f1(ch.cab * 720)})`"><path :d="PULLEY.ink" class="ink" /><path :d="PULLEY.holes" class="hole" /></g>
        </g>
        <g :transform="trolley.t" :style="{ opacity: trolley.o }"><path :d="TROLLEY.ink" class="ink" /><path :d="TROLLEY.holes" class="hole" /></g>
      </svg>

      <!-- the stations, named under the ground -->
      <div class="station" :style="plaque(X.granary + 150)"><span class="eyebrow">{{ stations.data.eyebrow }}</span><span>{{ stations.data.text }}</span></div>
      <div class="station" :style="plaque(GPU_MID)"><span class="eyebrow">{{ stations.training.eyebrow }}</span><span>{{ stations.training.text }}</span></div>
      <div class="station" :style="plaque(X.ledger + 75, clicks >= 1 ? 1 : 0, 80)"><span class="eyebrow">{{ stations.mlflow.eyebrow }}</span><span>{{ stations.mlflow.text }}</span></div>
      <div class="station" :style="plaque(DOOR)"><span class="eyebrow">{{ stations.release.eyebrow }}</span><span>{{ stations.release.text }}</span></div>
      <div class="station" :style="plaque(X.gate)"><span class="eyebrow">{{ stations.gate.eyebrow }}</span><span>{{ stations.gate.text }}</span></div>
      <div class="station" :style="plaque(X.chalet)"><span class="eyebrow">{{ stations.site.eyebrow }}</span><span>{{ stations.site.text }}</span></div>
      <div class="station" :style="plaque(X.browser + 210)"><span class="eyebrow">{{ stations.browser.eyebrow }}</span><span>{{ stations.browser.text }}</span></div>

      <!-- who is who -->
      <div class="who" :style="cowLabel.style"><b>{{ cowLabel.l.eyebrow }}</b><span>{{ cowLabel.l.text }}</span></div>
      <div class="who" :style="calfLabel.style"><b>{{ calfLabel.l.eyebrow }}</b><span>{{ calfLabel.l.text }}</span></div>
      <div class="who side" :style="shopLabel"><b>{{ who.int8.eyebrow }}</b><span>{{ who.shop }}</span></div>
      <div class="who narrow" :class="{ red: ch.xred > 0.5 }" :style="otherLabel.style"><b>{{ otherLabel.l.eyebrow }}</b><span>{{ otherLabel.l.text }}</span></div>
      <div class="say" :style="sayA.style">{{ sayA.text }}</div>
      <div class="say" :style="sayB.style">{{ sayB.text }}</div>

      <!-- what Google Cloud cost us, on a tag over the card -->
      <div class="cost" :style="{ left: GPU_MID - 240 + 'px', top: 204 + 'px', ...vis(ch.cost), transform: `translateY(${f1((1 - ch.cost) * 8)}px)` }">
        <span class="eyebrow">{{ cost.title }}</span>
        <span class="total figure-num">{{ cost.total }}</span>
        <span class="parts">{{ cost.parts }}</span>
      </div>

      <!-- the four checks, over the queue at the gate -->
      <div class="checks" :style="{ left: X.gate + 168 + 'px', ...vis(ch.card), transform: `translateY(${f1((1 - ch.card) * 10)}px)` }">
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
          <span :style="vis(ch.yes)">{{ checks.passed }}</span>
        </div>
        <div v-if="ch.judge > 0.5" class="after">
          <span class="nothing" :style="vis(ch.no)">{{ checks.nothing }}</span>
          <span class="reg" :style="{ ...vis(ch.reg), transform: `translateY(${f1((1 - ch.reg) * 6)}px)` }"><PoyaIcon kind="book" :width="46" :phase="ch.reg" />{{ checks.registry }}</span>
        </div>
      </div>

      <!-- the app in the browser: you click Install, the files come down and are checked -->
      <div class="page" :style="{ left: X.browser + FRAME.PAGE.x + 'px', top: GY + FRAME.PAGE.y + 'px', width: FRAME.PAGE.w + 'px', height: FRAME.PAGE.h + 'px' }">
        <div class="eyebrow">{{ app.eyebrow }}</div>
        <div class="btn" :class="{ pressed: ch.curs > 0.45 && ch.curs < 0.85, done: ch.prog > 0.12 }">{{ app.install }}</div>
        <svg class="cursor" width="22" height="28" viewBox="0 0 22 28" :style="{ ...vis(ch.curs > 0 ? 1 : 0), transform: `translate(${f1(320 - 60 * outCubic(part(ch.curs, 0, 0.5)))}px, ${f1(120 - 62 * outCubic(part(ch.curs, 0, 0.5)))}px)` }">
          <path d="M2 2 L2 22 L7.5 17 L11 25 L14.5 23.5 L11 15.6 L18.5 15.6 Z" />
        </svg>
        <div class="dl" :style="vis(part(ch.prog, 0.05, 0.2))">
          <div class="dl-line"><span>{{ app.download }}</span><span class="figure-num">{{ app.size }}</span></div>
          <div class="track"><div class="fill" :style="{ width: (ch.prog * 100).toFixed(1) + '%' }" /></div>
          <div class="dl-line check" :style="vis(ch.check)">
            <svg width="22" height="22" viewBox="-11 -11 22 22"><circle r="10" /><path d="M-5 0.3 L-1.6 3.7 L5.2 -3.9" pathLength="1" :style="{ strokeDashoffset: 1 - ch.check }" /></svg>
            <span>{{ app.verify }}</span>
          </div>
        </div>
        <div class="ready" :style="{ ...vis(ch.ready), transform: `translateY(${f1((1 - ch.ready) * 8)}px)` }">
          <PoyaIcon kind="int8" :width="200" />
          <span><i class="dot" />{{ app.ready }}</span>
        </div>
      </div>
      <div class="host" :style="{ left: X.browser + FRAME.BAR.x + 'px', top: GY + FRAME.BAR.y + 'px', width: FRAME.BAR.w + 'px', height: FRAME.BAR.h + 'px' }">{{ app.host }}</div>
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
}
.cap {
  position: absolute;
  left: var(--margin);
  top: 152px;
  width: 1136px;
  margin: 0;
  font-size: var(--fs-lede);
  line-height: 1.34;
  color: var(--muted);
  z-index: 2;
}
.cap-enter-active {
  transition: opacity 160ms var(--ease), transform 220ms var(--ease-out);
}
.cap-leave-active {
  transition: opacity 70ms linear;
}
.cap-enter-from {
  opacity: 0;
  transform: translateY(5px);
}
.cap-leave-to {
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
.bracket {
  fill: none;
  stroke: var(--ink);
  stroke-width: 5;
  stroke-linejoin: round;
}
.cut {
  stroke: var(--paper);
  stroke-linejoin: round;
}
.pen {
  fill: none;
  stroke: var(--ink);
  stroke-width: 1.8;
  stroke-linecap: round;
  stroke-dasharray: 1;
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
  stroke-width: 2.4;
}
.other.refused {
  --pa-ink: var(--red);
}
.station {
  position: absolute;
  top: 600px;
  width: 300px;
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  font-size: 20px;
  line-height: 1.28;
  color: var(--muted);
}
.station .eyebrow {
  font-size: 14px;
  letter-spacing: 0.12em;
  color: var(--ink);
  margin-bottom: 3px;
}
.who {
  position: absolute;
  width: 300px;
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  line-height: 1.25;
}
.who b {
  font-weight: 500;
  font-size: 21px;
}
.who span {
  font-size: 19px;
  color: var(--muted);
}
.who.narrow {
  width: 200px;
}
.who.side {
  width: 150px;
  align-items: flex-end;
  text-align: right;
}
.leader {
  fill: none;
  stroke: var(--ink);
  stroke-width: 1.6;
}
.leader-halo {
  fill: none;
  stroke: var(--paper);
  stroke-width: 5;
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
  width: 480px;
  display: grid;
  grid-template-columns: auto 1fr;
  column-gap: 16px;
  align-items: center;
  padding: 10px 18px 12px;
  background: var(--card);
  border: 1px solid var(--hair);
  border-radius: 10px;
  box-shadow: 0 1px 0 rgba(22, 22, 22, 0.04), 0 18px 36px -24px rgba(22, 22, 22, 0.4);
}
.cost .eyebrow {
  grid-column: 1 / -1;
}
.cost .eyebrow {
  color: var(--ink);
}
.cost .total {
  font-size: 40px;
  line-height: 1.05;
}
.cost .parts {
  font-size: 19px;
  line-height: 1.3;
  color: var(--muted);
}
.checks {
  position: absolute;
  top: 212px;
  width: 520px;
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
.against {
  font-size: 19px;
  color: var(--muted);
  margin: 1px 0 2px;
}
.chip {
  font-size: 18px;
  border: 1px solid var(--ink);
  border-radius: 5px;
  padding: 0 8px;
}
.row {
  display: flex;
  align-items: center;
  gap: 12px;
  font-size: 20px;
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
.verdict {
  display: grid;
  margin-top: 4px;
  padding-top: 5px;
  border-top: 1px solid var(--hair);
  font-size: 21px;
  font-weight: 500;
}
.verdict > span {
  grid-area: 1 / 1;
}
.after {
  display: grid;
  margin-top: 2px;
  font-size: 20px;
  line-height: 1.25;
  color: var(--muted);
}
.after > span {
  grid-area: 1 / 1;
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 34px;
}
.reg :deep(.poya-icon) {
  flex: none;
}
.page {
  position: absolute;
  padding: 12px 16px;
  background: var(--card);
  border-radius: 6px;
  overflow: hidden;
}
.host {
  position: absolute;
  display: flex;
  align-items: center;
  padding: 0 14px;
  font-size: 17px;
  color: var(--ink);
}
.btn {
  position: absolute;
  left: 16px;
  right: 16px;
  top: 38px;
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
  transform: scale(0.96);
}
.btn.done {
  background: var(--ink);
}
.cursor {
  position: absolute;
  left: 0;
  top: 0;
  fill: var(--card);
  stroke: var(--ink);
  stroke-width: 1.6;
  stroke-linejoin: round;
}
.dl {
  position: absolute;
  left: 16px;
  right: 16px;
  top: 82px;
}
.dl-line {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 19px;
}
.dl-line.check {
  justify-content: flex-start;
  margin-top: 6px;
}
.dl-line.check svg {
  flex: none;
}
.dl-line.check circle {
  fill: var(--ink);
}
.dl-line.check path {
  fill: none;
  stroke: var(--paper);
  stroke-width: 2.4;
  stroke-linecap: round;
  stroke-linejoin: round;
  stroke-dasharray: 1;
}
.track {
  height: 8px;
  margin-top: 6px;
  border-radius: 4px;
  background: var(--wash);
  overflow: hidden;
}
.fill {
  height: 100%;
  background: var(--ink);
}
.ready {
  position: absolute;
  left: 16px;
  right: 16px;
  bottom: 2px;
  display: flex;
  align-items: flex-end;
  gap: 4px;
  font-size: 21px;
  font-weight: 500;
}
.ready :deep(.poya-icon) {
  flex: none;
  margin: 0 0 -4px -24px;
}
.ready > span {
  padding-bottom: 16px;
  white-space: nowrap;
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
