<script setup lang="ts">
// The code's road and what happens once the app is in use, as one long paper cut that the
// camera follows, in the look of the model's road (ModelRoad). A herder marks what a person does.
//   0  the checks run by themselves on the pull request (ci.yml): on entry, the three wheels
//      turn, then each shows a check; the change waits beside the main board
//   1  a person merges it: the branch's piece of code slides into the notch of the main board
//      and the seam closes; the checks run again on main
//   2  the camera moves on: the deploy board (deploy.yml) ticks its steps one by one, with
//      their real names and a plain line under each; the gate step is skipped, it only runs
//      for new in-browser code (the code that runs the model in the browser)
//   3  the gate, again: when a merge changes that code, the deploy first has the gate check
//      the model in use with the new code; the first real run, 12 December 2026, passed and
//      the site went live (data/release-roads.ts RUNTIME_GATE)
//   4  in use: each message in the app sends its masking time (no text) to Sentry, which draws
//      one bar per message under the 10 s line; the bars are drawn, not measured, no value
//   5  the alert, beside the web app's bars: the one test, on the laptop version of our app,
//      where slow messages crossed the line; the bell rings and an e-mail flies to a person,
//      who comes in. The slide does not claim the alert for the web app (data/alert.ts)
//   6  a person starts the rollback workflow: it checks an earlier version and puts the site
//      back on it; the app says so. Code goes back the same way, with Deploy code and an older
//      commit (deploy.yml, input commit)
// Words and numbers come in as props from the page. The one red is the alert (click 5).
import { computed } from 'vue'
import PoyaIcon from '../../art/PoyaIcon.vue'
import { BELL } from '../../art/cow-shape'
import { meadow, pickSymbols } from '../../art/scene-bits'
import { useBeats, inOutCubic, linear, outCubic, type Channels, type Seg } from '../../lib/beats'
import { CHECK_POST, GATE_HINGE, YOKE, alps, browserFrame, checkMark, cogPath, fence, gateLeafShapes, noticeBoard, swing } from './poya-kit'
import { ENVELOPE, bar } from './road-bits'

const glide = (t: number) => 0.2 * t + 0.8 * inOutCubic(t)

type Label = { eyebrow: string; text: string }
type Step = { name: string; gloss?: string }
const props = defineProps<{
  captions: string[] // one line per click, 0 to 6
  stations: { merge: Label; checks: Label; deploy: Label; regate: Label; sentry: Label; app: Label; rollback: Label }
  person: { merge: string; rollback: string; change: string }
  checks: { name: string; step: string }[] // three: the plain name, the step's real name
  deploy: { title: string; tag: string; steps: Step[]; gateStep: number; skipped: string } // gateStep: the step that only runs for new in-browser code
  regate: { title: string; rows: string[]; passed: string; after: string }
  app: { host: string; brand: string; ready: string; newCode: string; sameModel: string; earlier: string }
  sentry: { chart: string; limit: string; web: string; test: string; date: string }
  rollback: { title: string; rows: string[]; code: string }
}>()

// ---------- the world ----------
const GY = 590
const WORLD_W = 5400
const K = 2.2
const CALF_W = 300
const CS = CALF_W / 160
const X = {
  posts: [160, 330, 500],
  board: 640, // the code board's left edge (330 wide)
  herderC: 1010,
  deploy: 1260, // the deploy board's left edge (800 wide)
  gate: 2480,
  card: 2662, // the gate's card, left edge
  sentry: 3480, // the Sentry board's left edge (480 wide)
  yoke: 4040,
  browser: 4160, // left edge (420 wide)
  herderD: 4640,
}
const GATE_S = 1.35
const AT = { calfWait: 2330, calfThrough: 2740 }
const SYMBOLS = pickSymbols(['manStop', 'manStand', 'firA', 'firB', 'firC', 'firD', 'firE', 'firF', 'gate', 'treeL'], 'c3')
const GROUND = meadow(-200, WORLD_W + 100, GY, 47)
const FIRS = [
  { n: 'firF', x: -10, k: 1.2 }, { n: 'firE', x: 14, k: 1 }, { n: 'firC', x: 52, k: 0.8 },
  { n: 'firD', x: 1110, k: 1.1 }, { n: 'firE', x: 1132, k: 0.85 }, { n: 'firB', x: 1190, k: 1.15 },
  { n: 'firA', x: 2130, k: 1.2 }, { n: 'firE', x: 2154, k: 0.9 },
  { n: 'firD', x: 3290, k: 1.1 }, { n: 'firE', x: 3312, k: 0.9 },
  { n: 'firF', x: 5180, k: 1.2 }, { n: 'firE', x: 5204, k: 1 }, { n: 'firC', x: 5270, k: 0.9 },
]
const FENCES = [{ x0: 2186, x1: 2330 }]
const PARA = 0.3
const ALPS_W = (WORLD_W - 1280) * PARA + 1500
const ALPS = alps(-200, ALPS_W, [120, 460, 800, 1150, 1500, 1880], 53)

// ---------- the code board: main's code, with a notch the branch's piece fills ----------
const BOARD = noticeBoard(330, 170, 78)
const CW = 9 // px per character of the cut code
const ROWS: [number, number][] = [[0, 15], [1, 22], [2, 12], [2, 22], [3, 17], [2, 21], [1, 10], [0, 16], [0, 19]]
const LH = 17
const NX = 150 // the notch starts here, in the face
const NY0 = 14 + 3 * LH - 6, NY1 = 14 + 6 * LH - 7
const code = (() => {
  const F = BOARD.FACE
  let lines = ''
  ROWS.forEach(([ind, len], i) => {
    const x0 = F.x + 16 + ind * CW
    const y = F.y + 14 + i * LH
    const x1 = i >= 3 && i <= 5 ? F.x + NX - 10 : Math.min(F.x + F.w - 14, x0 + len * CW)
    if (x1 > x0 + 6) lines += bar(x0, y, x1 - x0, 5.6)
  })
  const notch = `M${F.x + NX} ${F.y + NY0}H${F.x + F.w}V${F.y + NY1}H${F.x + NX}Z`
  let piece = ''
  ;[12, 7, 13].forEach((len, i) => (piece += bar(F.x + NX + 10, F.y + 14 + (3 + i) * LH, len * CW, 5.6)))
  const pieceInk = `M${F.x + NX} ${F.y + NY0}H${F.x + F.w}V${F.y + NY1}H${F.x + NX}Z`
  return { lines, notch, piece, pieceInk }
})()

// ---------- the deploy board ----------
const DEPLOY = noticeBoard(800, 314, 14, 30)
const WHEEL = cogPath(28)
const CHECK = checkMark(30)

// ---------- the gate, again ----------
const GATE_LEAF = gateLeafShapes()

// ---------- production: the Sentry board, the bell, the app ----------
const SENTRY = noticeBoard(480, 220, 40)
const FRAME = browserFrame(420, 336)
const BELL_K = 7
// the chart: one bar per message under the line; the laptop test's bars over it
const CH = { x: X.sentry + SENTRY.FACE.x + 22, base: GY + SENTRY.FACE.y + SENTRY.FACE.h - 66, top: GY + SENTRY.FACE.y + 44, w: SENTRY.FACE.w - 44 }
const LIMIT_Y = CH.top + 34
const WEB_BARS = [0.42, 0.55, 0.36, 0.5, 0.44, 0.6, 0.38, 0.52].map((h, i) => ({ x: CH.x + 6 + i * 22, h: h * (CH.base - LIMIT_Y) }))
const TEST_X = CH.x + 6 + 8 * 22 + 30
const TEST_BARS = [1.22, 1.3, 1.18, 1.34, 1.26].map((h, i) => ({ x: TEST_X + 10 + i * 24, h: h * (CH.base - LIMIT_Y) }))

// ---------- states ----------
const CAM = [-60, -60, 1040, 2120, 3460, 3460, 3985]
const NSTEPS = props.deploy.steps.length
function target(n: number): Channels {
  const c: Channels = {
    cam: CAM[n], merge: 0, hC: 0, cO: 0,
    spin: 3, t0: 1, t1: 1, t2: 1,
    log: 0,
    calf: 0, cx: AT.calfWait, card: 0, g0: 0, g1: 0, pass: 0, gate: 0, live: 0,
    msgs: 0, alert: 0, ring: 0, mail: 0, mailO: 0,
    hD: 0, dO: 0, rb: 0, back: 0,
  }
  if (n >= 1) Object.assign(c, { merge: 1, hC: 1, cO: 1, spin: 4.5 })
  if (n >= 2) Object.assign(c, { log: NSTEPS, hC: 0, cO: 0 })
  if (n >= 3) Object.assign(c, { calf: 1, card: 1, g0: 1, g1: 1, pass: 1, gate: 1, cx: AT.calfThrough, live: 1 })
  if (n >= 4) Object.assign(c, { msgs: 4, card: 0 })
  if (n >= 5) Object.assign(c, { alert: 1, ring: 1, mail: 1, mailO: 1, dO: 1 })
  if (n >= 6) Object.assign(c, { hD: 1, rb: 4, back: 1, mailO: 0 })
  return c
}
const beats: Record<number, Seg[]> = {
  1: [
    { k: 'cO', to: 1, at: 0, dur: 250, ease: linear },
    { k: 'hC', to: 1, at: 0, dur: 150, ease: linear },
    { k: 'merge', to: 1, at: 150, dur: 1100, ease: inOutCubic },
    // on main, the same checks run again: the wheels turn once more and tick again
    { k: 't0', to: 0, at: 1250, dur: 120, ease: linear },
    { k: 't1', to: 0, at: 1250, dur: 120, ease: linear },
    { k: 't2', to: 0, at: 1250, dur: 120, ease: linear },
    { k: 'spin', to: 4.5, at: 1250, dur: 1150, ease: linear },
    { k: 't0', to: 1, at: 1650, dur: 260, ease: outCubic },
    { k: 't1', to: 1, at: 1900, dur: 260, ease: outCubic },
    { k: 't2', to: 1, at: 2150, dur: 260, ease: outCubic },
  ],
  2: [
    { k: 'cam', to: CAM[2], at: 0, dur: 1100, ease: glide },
    { k: 'hC', to: 0, at: 0, dur: 1, ease: linear },
    { k: 'cO', to: 0, at: 0, dur: 300, ease: linear },
    { k: 'log', to: NSTEPS, at: 500, dur: 1900, ease: linear },
  ],
  3: [
    { k: 'cam', to: CAM[3], at: 0, dur: 1100, ease: glide },
    { k: 'calf', to: 1, at: 300, dur: 400, ease: linear },
    { k: 'card', to: 1, at: 500, dur: 500, ease: outCubic },
    { k: 'g0', to: 1, at: 1000, dur: 300, ease: linear },
    { k: 'g1', to: 1, at: 1350, dur: 300, ease: linear },
    { k: 'pass', to: 1, at: 1700, dur: 300, ease: outCubic },
    { k: 'gate', to: 1, at: 1600, dur: 600, ease: inOutCubic },
    { k: 'cx', to: AT.calfThrough, at: 1700, dur: 750, ease: glide },
    { k: 'live', to: 1, at: 2000, dur: 400, ease: outCubic },
  ],
  4: [
    { k: 'cam', to: CAM[4], at: 0, dur: 1200, ease: glide },
    { k: 'card', to: 0, at: 0, dur: 300, ease: linear },
    { k: 'msgs', to: 4, at: 700, dur: 1800, ease: linear },
  ],
  5: [
    { k: 'cam', to: CAM[5], at: 0, dur: 600, ease: glide },
    { k: 'dO', to: 1, at: 0, dur: 300, ease: linear },
    { k: 'alert', to: 1, at: 0, dur: 700, ease: outCubic },
    { k: 'ring', to: 1, at: 500, dur: 1300, ease: linear },
    { k: 'mailO', to: 1, at: 900, dur: 1, ease: linear },
    { k: 'mail', to: 1, at: 900, dur: 1000, ease: inOutCubic },
  ],
  6: [
    { k: 'cam', to: CAM[6], at: 0, dur: 900, ease: glide },
    { k: 'hD', to: 1, at: 0, dur: 150, ease: linear },
    { k: 'mailO', to: 0, at: 0, dur: 250, ease: linear },
    { k: 'rb', to: 4, at: 500, dur: 1300, ease: linear },
    { k: 'back', to: 1, at: 1700, dur: 700, ease: inOutCubic },
  ],
}
const { ch, fade, clicks } = useBeats({
  target,
  beats,
  entry: {
    from: { spin: 0, t0: 0, t1: 0, t2: 0 },
    segs: [
      { k: 'spin', to: 3, at: 200, dur: 1900, ease: linear },
      { k: 't0', to: 1, at: 750, dur: 320, ease: outCubic },
      { k: 't1', to: 1, at: 1250, dur: 320, ease: outCubic },
      { k: 't2', to: 1, at: 1750, dur: 320, ease: outCubic },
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
const onStage = (mid: number, half = 140) => {
  const room = Math.min(mid - half - ch.cam, ch.cam + 1280 - (mid + half))
  return clamp01((room + 30) / 50)
}
const plaque = (mid: number, show = 1) => ({ left: mid - 150 + 'px', ...vis(show * onStage(mid)) })

// ---------- people ----------
const herder = (x: number, signal: number) => ({ href: `#c3-${signal > 0.5 ? 'manStop' : 'manStand'}`, t: `translate(${f1(x)} ${GY}) scale(${K})` })
const herderC = computed(() => ({ ...herder(X.herderC, ch.hC), o: ch.cO }))
const herderD = computed(() => ({ ...herder(X.herderD, ch.hD), o: ch.dO }))
const sayC = computed(() => ({ left: X.herderC - 40 + 'px', top: GY - 88 * K - 52 + 'px', ...vis(ch.hC * onStage(X.herderC + 40, 80)) }))
const sayD = computed(() => ({ left: X.herderD - 40 + 'px', top: GY - 88 * K - 52 + 'px', ...vis(ch.hD * onStage(X.herderD + 40, 80)) }))

// ---------- the merge ----------
const pieceT = computed(() => `translate(${f1(176 * (1 - ch.merge))} ${f1(-118 * (1 - ch.merge))})`)
// the tag on the waiting change: it says what the piece is, and goes once it is merged
const prTag = computed(() => ({ left: X.board + BOARD.FACE.x + NX + 176 + 'px', top: GY + BOARD.FACE.y + NY0 - 118 - 30 + 'px', ...vis(1 - part(ch.merge, 0, 0.3)) }))

// ---------- the checks ----------
const checksState = computed(() => [ch.t0, ch.t1, ch.t2].map((t, i) => ({ t, rot: (ch.spin * 360 + i * 25) * (1 - outCubic(t) * 0.0) })))

// ---------- the deploy log ----------
const logRows = computed(() =>
  props.deploy.steps.map((s, i) => {
    const gate = i === props.deploy.gateStep
    const v = clamp01(ch.log - i)
    return { ...s, gate, v, done: v > 0.5 && !gate, wait: gate && v > 0.5 }
  }),
)

// ---------- the gate, again ----------
const gateLeaf = computed(() => swing(GATE_LEAF, GATE_HINGE, -2.15 * ch.gate, -1, 520, -48))
const calf = computed(() => {
  const moving = Math.abs(ch.cx - end.value.cx) > 0.5
  const bob = moving ? -Math.abs(Math.sin(ch.cx / 11)) * 4 : 0
  return { t: `translate(${Math.round(ch.cx - 80 * CS)} ${Math.round(GY - 120 * CS + bob)})` }
})
const gateRows = computed(() => props.regate.rows.map((text, i) => ({ text, v: i === 0 ? ch.g0 : ch.g1 })))

// ---------- Sentry ----------
// each message sends a slip with its masking time from the app to the board
const slips = computed(() => {
  const out: { t: string; o: number }[] = []
  for (let i = 0; i < 4; i++) {
    const p = clamp01(ch.msgs - i)
    if (p <= 0 || p >= 1) continue
    const x0 = X.browser + 90, y0 = GY - 250, x1 = WEB_BARS[4 + i].x + 6, y1 = CH.base - 40
    const x = x0 + (x1 - x0) * outCubic(p), y = y0 + (y1 - y0) * p - 90 * Math.sin(Math.PI * p)
    out.push({ t: `translate(${f1(x)} ${f1(y)})`, o: Math.sin(Math.PI * p) * 1.4 })
  }
  return out
})
const webBars = computed(() => WEB_BARS.map((b, i) => ({ ...b, g: i < 4 ? 1 : clamp01((ch.msgs - (i - 4) - 0.6) / 0.4) })))
const testBars = computed(() => TEST_BARS.map((b, i) => ({ ...b, g: clamp01(ch.alert * 1.6 - i * 0.12) })))
const bellT = computed(() => {
  const a = ch.ring > 0 && ch.ring < 1 ? 9 * Math.sin(ch.ring * Math.PI * 5) * (1 - ch.ring) : 0
  return `translate(${X.yoke} ${GY + YOKE.HANG.y}) rotate(${f1(a)}) scale(${BELL_K})`
})
const SOUND = (() => {
  // two short arcs on each side of the bell, left there once it has rung
  const cx = X.yoke, cy = GY + YOKE.HANG.y + 8 * BELL_K
  let d = ''
  for (const r of [72, 92]) {
    for (const side of [-1, 1]) {
      const a0 = side > 0 ? -0.42 : Math.PI - 0.42
      const a1 = a0 + 0.84
      d += `M${f1(cx + Math.cos(a0) * r)} ${f1(cy + Math.sin(a0) * r)}A${r} ${r} 0 0 1 ${f1(cx + Math.cos(a1) * r)} ${f1(cy + Math.sin(a1) * r)}`
    }
  }
  return d
})()
const rings = computed(() => {
  const v = ch.ring
  if (v <= 0 || v >= 1) return []
  const out: { d: string; o: number }[] = []
  const cx = X.yoke, cy = GY + YOKE.HANG.y + 8 * BELL_K
  for (let i = 0; i < 3; i++) {
    const p = clamp01((v - i * 0.18) / 0.55)
    if (p <= 0 || p >= 1) continue
    const r = 70 + 50 * p
    for (const side of [-1, 1]) {
      const a0 = side > 0 ? -0.5 : Math.PI - 0.5
      const a1 = a0 + 1
      out.push({ d: `M${f1(cx + Math.cos(a0) * r)} ${f1(cy + Math.sin(a0) * r)}A${r} ${r} 0 0 1 ${f1(cx + Math.cos(a1) * r)} ${f1(cy + Math.sin(a1) * r)}`, o: 1 - p })
    }
  }
  return out
})
const mail = computed(() => {
  const p = ch.mail
  const x0 = X.yoke + 40, y0 = GY - 170, x1 = X.herderD - 6, y1 = GY - 88 * K - 30
  const x = x0 + (x1 - x0) * p, y = y0 + (y1 - y0) * p - 120 * Math.sin(Math.PI * p)
  return { t: `translate(${f1(x)} ${f1(y)}) scale(1.6) rotate(${f1(-12 * Math.sin(Math.PI * p))})`, o: p > 0 ? ch.mailO : 0 }
})
</script>

<template>
  <div class="code-road" :style="{ opacity: fade }">
    <Transition name="cap" mode="out-in">
      <p :key="clicks" class="cap">{{ captions[Math.min(clicks, captions.length - 1)] }}</p>
    </Transition>

    <svg class="alps" :width="ALPS_W" height="720" :style="{ transform: backdrop }" aria-hidden="true">
      <g :transform="`translate(0 ${GY})`">
        <path :d="ALPS.far" fill="#e9e8e2" />
        <path :d="ALPS.near" fill="#dcdad3" />
        <path :d="ALPS.snow" fill="var(--paper)" />
        <path :d="ALPS.ridges" fill="var(--paper)" />
      </g>
    </svg>

    <div class="world" :style="{ width: WORLD_W + 'px', transform: `translateX(${f1(-ch.cam)}px)` }">
      <svg class="art" :width="WORLD_W" height="720" :viewBox="`0 0 ${WORLD_W} 720`" role="img" aria-label="A paper cut: a person merges a piece of code into a board; three check posts turn and show checks; a deploy board lists its steps; the gate checks the served model again for a new browser engine; Sentry's board shows one bar per message, a bell rings for slow messages and an e-mail reaches a person, who rolls the site back">
        <defs v-html="SYMBOLS" />
        <use v-for="(f, i) in FIRS" :key="'f' + i" :href="`#c3-${f.n}`" :transform="`translate(${f.x} ${GY}) scale(${f.k})`" />
        <g v-for="(fe, i) in FENCES" :key="'fe' + i" :transform="`translate(0 ${GY})`"><path :d="fence(fe.x0, fe.x1)" class="ink" /></g>
        <path :d="GROUND" class="ink" />

        <!-- the code board, and the branch's piece sliding into its notch -->
        <g :transform="`translate(${X.board} ${GY})`">
          <path :d="BOARD.ink" class="ink" />
          <path :d="BOARD.holes" class="hole" />
          <path :d="`M${BOARD.FACE.x} ${BOARD.FACE.y}h${BOARD.FACE.w}v${BOARD.FACE.h}h${-BOARD.FACE.w}Z`" class="ink" />
          <path :d="code.lines" class="hole" />
          <path :d="code.notch" class="hole" :opacity="1 - ch.merge" />
          <g :transform="pieceT">
            <path :d="code.pieceInk" class="ink" />
            <path :d="code.piece" class="hole" />
            <path :d="code.pieceInk" class="seam" :opacity="1 - part(ch.merge, 0.8, 1)" />
          </g>
        </g>

        <!-- the three check posts -->
        <g v-for="(px, i) in X.posts" :key="'post' + i" :transform="`translate(${px} ${GY})`">
          <path :d="CHECK_POST.ink" class="ink" />
          <path :d="CHECK_POST.holes" class="hole" />
          <path :d="CHECK_POST.over" class="ink" />
          <g :transform="`translate(${CHECK_POST.MED.x} ${CHECK_POST.MED.y})`">
            <g :transform="`rotate(${f1(checksState[i].rot)})`" :style="vis(1 - checksState[i].t)">
              <path :d="WHEEL.ink" class="hole" /><path :d="WHEEL.holes" class="ink" />
            </g>
            <path :d="CHECK" class="hole" :transform="`scale(${(0.4 + 0.6 * outCubic(checksState[i].t)).toFixed(3)})`" :style="vis(checksState[i].t)" />
          </g>
        </g>

        <!-- the deploy board -->
        <g :transform="`translate(${X.deploy} ${GY})`">
          <path :d="DEPLOY.ink" class="ink" />
          <path :d="DEPLOY.holes" class="hole" />
        </g>

        <!-- the gate, again: its leaf, the calf, its posts -->
        <g :transform="`translate(${X.gate} ${GY}) scale(${GATE_S})`">
          <path :d="gateLeaf.ink" class="ink" /><path :d="gateLeaf.holes" class="hole" />
        </g>
        <g :transform="calf.t" :style="vis(ch.calf)"><PoyaIcon kind="int8" :width="CALF_W" /></g>
        <use href="#c3-gate" :transform="`translate(${X.gate} ${GY}) scale(${GATE_S})`" />

        <!-- the Sentry board and its chart -->
        <g :transform="`translate(${X.sentry} ${GY})`">
          <path :d="SENTRY.ink" class="ink" />
          <path :d="SENTRY.holes" class="hole" />
        </g>
        <path :d="`M${CH.x} ${CH.base}H${CH.x + CH.w}`" class="axis" />
        <path :d="`M${CH.x} ${LIMIT_Y}H${CH.x + CH.w}`" class="limit" :class="{ alert: ch.alert > 0.5 }" />
        <path :d="`M${TEST_X} ${CH.top - 4}V${CH.base}`" class="sep" :style="vis(ch.alert)" />
        <rect v-for="(b, i) in webBars" :key="'wb' + i" :x="b.x" :y="CH.base - b.h * b.g" width="14" :height="b.h * b.g" rx="2" class="bar-web" />
        <rect v-for="(b, i) in testBars" :key="'tb' + i" :x="b.x" :y="CH.base - b.h * b.g" width="15" :height="b.h * b.g" rx="2" class="bar-test" />

        <!-- the bell on its yoke -->
        <g :transform="`translate(${X.yoke} ${GY})`"><path :d="YOKE.ink" class="ink" /><path :d="YOKE.holes" class="hole" /></g>
        <path :d="`M${X.yoke - 9} ${GY + YOKE.HANG.y + 1}Q${X.yoke} ${GY + YOKE.HANG.y + 10} ${X.yoke + 9} ${GY + YOKE.HANG.y + 1}`" class="strap" />
        <g :transform="bellT"><path :d="BELL.ink" class="ink" /><path :d="BELL.holes" class="hole" /></g>
        <path v-for="(r, i) in rings" :key="'r' + i" :d="r.d" class="ring" :opacity="r.o" />
        <path :d="SOUND" class="ring" :style="vis(part(ch.ring, 0.75, 1))" />

        <!-- the app -->
        <g :transform="`translate(${X.browser} ${GY})`"><path :d="FRAME.ink" class="ink" /><path :d="FRAME.holes" class="hole" /></g>

        <!-- people -->
        <g :style="vis(herderC.o)"><use :href="herderC.href" :transform="herderC.t" class="cut" :stroke-width="(2.6 / K).toFixed(2)" /><use :href="herderC.href" :transform="herderC.t" /></g>
        <g :style="vis(herderD.o)"><use :href="herderD.href" :transform="herderD.t" class="cut" :stroke-width="(2.6 / K).toFixed(2)" /><use :href="herderD.href" :transform="herderD.t" /></g>

        <!-- the slips of time, and the e-mail -->
        <g v-for="(s, i) in slips" :key="'s' + i" :transform="s.t" :opacity="Math.min(1, s.o)">
          <rect x="-15" y="-10" width="30" height="20" rx="3" class="slip" /><circle cx="0" cy="0" r="5.5" class="slip-ink" /><path d="M0 -3V0.6L2.4 2" class="slip-hand" />
        </g>
        <g :transform="mail.t" :opacity="mail.o"><path :d="ENVELOPE.ink" class="red-ink" /><path :d="ENVELOPE.holes" class="hole" /></g>
      </svg>

      <!-- the stations, named under the ground -->
      <div class="station" :style="plaque(X.board + 165)"><span class="eyebrow">{{ stations.merge.eyebrow }}</span><span>{{ stations.merge.text }}</span></div>
      <div class="station" :style="plaque(X.posts[1])"><span class="eyebrow">{{ stations.checks.eyebrow }}</span><span>{{ stations.checks.text }}</span></div>
      <div class="station" :style="plaque(X.deploy + 400)"><span class="eyebrow">{{ stations.deploy.eyebrow }}</span><span>{{ stations.deploy.text }}</span></div>
      <div class="station" :style="plaque(X.gate)"><span class="eyebrow">{{ stations.regate.eyebrow }}</span><span>{{ stations.regate.text }}</span></div>
      <div class="station" :style="plaque(X.sentry + 300)"><span class="eyebrow">{{ stations.sentry.eyebrow }}</span><span>{{ stations.sentry.text }}</span></div>
      <div class="station" :style="plaque(X.browser + 210)"><span class="eyebrow">{{ stations.app.eyebrow }}</span><span>{{ stations.app.text }}</span></div>
      <div class="station" :style="plaque(X.herderD + 40, ch.hD)"><span class="eyebrow">{{ stations.rollback.eyebrow }}</span><span>{{ stations.rollback.text }}</span></div>

      <div class="say" :style="sayC">{{ person.merge }}</div>
      <div class="pr-tag" :style="prTag">{{ person.change }}</div>
      <div class="say" :style="sayD">{{ person.rollback }}</div>

      <!-- the names of the checks, on their planks -->
      <div v-for="(c, i) in checks" :key="'cn' + i" class="plank" :style="{ left: X.posts[i] + CHECK_POST.PLANK.x + 'px', top: GY + CHECK_POST.PLANK.y + 'px', width: CHECK_POST.PLANK.w + 'px', height: CHECK_POST.PLANK.h + 'px', ...vis(onStage(X.posts[i], 70)) }">{{ c.name }}</div>

      <!-- the deploy log, on the board's face -->
      <div class="log" :style="{ left: X.deploy + DEPLOY.FACE.x + 'px', top: GY + DEPLOY.FACE.y + 'px', width: DEPLOY.FACE.w + 'px', height: DEPLOY.FACE.h + 'px' }">
        <div class="log-head"><span>{{ deploy.title }}</span><span class="mono">{{ deploy.tag }}</span></div>
        <div v-for="(r, i) in logRows" :key="'lr' + i" class="log-row" :class="{ on: r.v > 0.05, gate: r.gate }">
          <svg class="log-ico" width="22" height="22" viewBox="-11 -11 22 22">
            <circle r="9.5" :class="r.done ? 'done' : 'open'" />
            <path v-if="r.done" d="M-4.6 0.2 L-1.4 3.4 L4.8 -3.6" pathLength="1" :style="{ strokeDashoffset: 1 - part(r.v, 0.3, 1) }" />
            <path v-else-if="r.wait" d="M-4 0H4" />
          </svg>
          <span class="log-text"><span class="log-name">{{ r.name }}</span><span v-if="r.gloss" class="log-gloss">{{ r.gloss }}</span></span>
          <span v-if="r.gate && clicks === 2" class="log-tag">{{ deploy.skipped }}</span>
        </div>
      </div>

      <!-- the gate's card -->
      <div class="checks" :style="{ left: X.card + 'px', ...vis(ch.card), transform: `translateY(${f1((1 - ch.card) * 10)}px)` }">
        <div class="head"><span class="eyebrow ink">{{ regate.title }}</span></div>
        <div v-for="(r, i) in gateRows" :key="i" class="row">
          <svg class="box" width="26" height="26" viewBox="-13 -13 26 26">
            <rect x="-11" y="-11" width="22" height="22" rx="3" />
            <path v-if="r.v > 0" d="M-6 0.5 L-2 4.5 L6.2 -4.6" pathLength="1" class="tick" :style="{ strokeDashoffset: 1 - outCubic(r.v) }" />
          </svg>
          <span>{{ r.text }}</span>
        </div>
        <div class="verdict" :style="vis(ch.pass)">{{ regate.passed }}</div>
        <div class="after" :style="vis(ch.pass)">{{ regate.after }}</div>
      </div>

      <!-- Sentry's chart words -->
      <div class="chart-head" :style="{ left: CH.x + 'px', top: GY + SENTRY.FACE.y + 12 + 'px', width: CH.w + 'px' }">{{ sentry.chart }}</div>
      <div class="chart-limit" :class="{ alert: ch.alert > 0.5 }" :style="{ left: CH.x + 'px', top: LIMIT_Y - 27 + 'px' }">{{ sentry.limit }}</div>
      <div class="chart-label" :style="{ left: CH.x + 'px', top: CH.base + 8 + 'px' }">{{ sentry.web }}</div>
      <div class="chart-label red" :style="{ left: TEST_X + 8 + 'px', top: CH.base + 8 + 'px', ...vis(ch.alert) }">{{ sentry.test }}<br />{{ sentry.date }}</div>

      <!-- the app in the browser -->
      <div class="page" :style="{ left: X.browser + FRAME.PAGE.x + 'px', top: GY + FRAME.PAGE.y + 'px', width: FRAME.PAGE.w + 'px', height: FRAME.PAGE.h + 'px' }">
        <div class="app-head"><span class="brand">{{ app.brand }}</span><span class="badge" :style="{ ...vis(ch.live), transform: `scale(${(0.8 + 0.2 * outCubic(ch.live)).toFixed(3)})` }">{{ app.newCode }}</span></div>
        <div class="bubbles">
          <i class="b me" style="width: 62%" /><i class="b" style="width: 74%" /><i class="b me" :style="{ width: '48%', ...vis(part(ch.msgs, 0, 0.3)) }" />
        </div>
        <div class="model">
          <PoyaIcon kind="int8" :width="200" />
          <span><i class="dot" />{{ app.ready }}<br /><span class="sub">{{ ch.back > 0.5 ? app.earlier : app.sameModel }}</span></span>
        </div>
      </div>
      <div class="host" :style="{ left: X.browser + FRAME.BAR.x + 'px', top: GY + FRAME.BAR.y + 'px', width: FRAME.BAR.w + 'px', height: FRAME.BAR.h + 'px' }">{{ app.host }}</div>

      <!-- the rollback workflow -->
      <div class="card rollback" :style="{ left: X.herderD + 136 + 'px', ...vis(part(ch.rb, 0, 0.5)), transform: `translateY(${f1((1 - part(ch.rb, 0, 0.5)) * 8)}px)` }">
        <div class="card-title">{{ rollback.title }}</div>
        <div v-for="(r, i) in rollback.rows" :key="i" class="row small">
          <svg class="box" width="24" height="24" viewBox="-13 -13 26 26">
            <rect x="-11" y="-11" width="22" height="22" rx="3" />
            <path v-if="ch.rb > i" d="M-6 0.5 L-2 4.5 L6.2 -4.6" pathLength="1" class="tick" :style="{ strokeDashoffset: 1 - clamp01(ch.rb - i) }" />
          </svg>
          <span>{{ r }}</span>
        </div>
        <div class="code-back" :style="vis(part(ch.rb, 3, 4))">{{ rollback.code }}</div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.code-road {
  position: absolute;
  inset: 0;
  overflow: hidden;
  pointer-events: none;
  --pa-ink: var(--ink);
  --pa-hole: var(--paper);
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
.red-ink {
  fill: var(--red);
}
.cut {
  stroke: var(--paper);
  stroke-linejoin: round;
}
.seam {
  fill: none;
  stroke: var(--paper);
  stroke-width: 1.6;
  stroke-dasharray: 4 3;
}
.axis {
  stroke: var(--on-dark-2);
  stroke-width: 1.5;
}
.limit {
  stroke: var(--on-dark);
  stroke-width: 2;
  stroke-dasharray: 7 5;
}
.limit.alert {
  stroke: var(--red-on-dark);
}
.sep {
  stroke: var(--on-dark-2);
  stroke-width: 1.4;
  stroke-dasharray: 2 4;
}
.bar-web {
  fill: #9e9c95;
}
.bar-test {
  fill: var(--red-on-dark);
}
.strap {
  fill: none;
  stroke: var(--ink);
  stroke-width: 6;
}
.ring {
  fill: none;
  stroke: var(--red);
  stroke-width: 4;
  stroke-linecap: round;
}
.slip {
  fill: var(--card);
  stroke: var(--ink);
  stroke-width: 1.5;
}
.slip-ink {
  fill: none;
  stroke: var(--ink);
  stroke-width: 1.5;
}
.slip-hand {
  fill: none;
  stroke: var(--ink);
  stroke-width: 1.4;
  stroke-linecap: round;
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
.say.right::after {
  left: auto;
  right: 22px;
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
.plank {
  position: absolute;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 18px;
  font-weight: 500;
  color: var(--paper);
  white-space: nowrap;
}
.step-name {
  position: absolute;
  width: 160px;
  text-align: center;
  font-family: var(--mono);
  font-size: 13px;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--muted-2);
}
.log {
  position: absolute;
  padding: 10px 18px;
  background: var(--charcoal);
  color: var(--on-dark);
  border-radius: 4px;
}
.log-head {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  font-size: 22px;
  font-weight: 500;
  padding-bottom: 4px;
  margin-bottom: 3px;
  border-bottom: 1px solid rgba(237, 236, 232, 0.14);
}
.log-head .mono {
  font-family: var(--mono);
  font-size: 14px;
  font-weight: 400;
  color: var(--on-dark-2);
}
.log-row {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 30px;
  padding: 1px 0;
  font-size: 19px;
  color: var(--on-dark-2);
  opacity: 0.45;
  transition: opacity 120ms linear;
}
.log-row.on {
  opacity: 1;
  color: var(--on-dark);
}
.log-row.gate.on {
  color: var(--on-dark-2);
}
.log-text {
  display: flex;
  flex-direction: column;
  line-height: 1.14;
}
.log-name {
  white-space: nowrap;
}
.log-gloss {
  font-size: 17px;
  color: #d9d8d2;
  white-space: nowrap;
}
.log-row:not(.on) .log-gloss,
.log-row.gate.on .log-gloss {
  color: var(--on-dark-2);
}
.log-tag {
  margin-left: auto;
  font-family: var(--mono);
  font-size: 13px;
  letter-spacing: 0.1em;
  text-transform: uppercase;
  color: var(--on-dark-2);
  border: 1px solid rgba(237, 236, 232, 0.3);
  border-radius: 4px;
  padding: 1px 6px;
}
.log-ico {
  flex: none;
}
.log-ico circle.done {
  fill: var(--on-dark);
}
.log-ico circle.open {
  fill: none;
  stroke: var(--on-dark-2);
  stroke-width: 1.6;
}
.log-ico path {
  fill: none;
  stroke: var(--charcoal);
  stroke-width: 2.4;
  stroke-linecap: round;
  stroke-linejoin: round;
  stroke-dasharray: 1;
}
.log-row.gate .log-ico path {
  stroke: var(--on-dark-2);
  stroke-dasharray: none;
}
.checks,
.card {
  position: absolute;
  top: 212px;
  padding: 11px 18px 12px;
  background: var(--card);
  border: 1px solid var(--hair);
  border-radius: 10px;
  box-shadow: 0 1px 0 rgba(22, 22, 22, 0.04), 0 18px 36px -24px rgba(22, 22, 22, 0.4);
}
.checks {
  width: 540px;
}
.card.rollback {
  top: 206px;
  width: 362px;
}
.pr-tag {
  position: absolute;
  font-family: var(--mono);
  font-size: 14px;
  letter-spacing: 0.1em;
  text-transform: uppercase;
  color: var(--ink);
}
.code-back {
  margin-top: 6px;
  padding-top: 6px;
  border-top: 1px solid var(--hair);
  font-size: 19px;
  color: var(--muted);
}
.card-title {
  font-size: 21px;
  font-weight: 500;
  margin-bottom: 4px;
}
.head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 4px;
}
.eyebrow.ink {
  color: var(--ink);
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
  line-height: 1.4;
}
.row.small {
  font-size: 19px;
  gap: 10px;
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
.tick {
  fill: none;
  stroke: var(--ink);
  stroke-width: 3;
  stroke-linecap: round;
  stroke-linejoin: round;
  stroke-dasharray: 1;
}
.verdict {
  margin-top: 5px;
  padding-top: 6px;
  border-top: 1px solid var(--hair);
  font-size: 21px;
  font-weight: 500;
}
.after {
  font-size: 19px;
  line-height: 1.3;
  color: var(--muted);
}
.chart-head {
  position: absolute;
  font-family: var(--mono);
  font-size: 14px;
  letter-spacing: 0.1em;
  text-transform: uppercase;
  color: #cfcec8;
}
.chart-limit {
  position: absolute;
  padding-right: 6px;
  background: var(--charcoal);
  font-size: 18px;
  color: var(--on-dark);
}
.chart-limit.alert {
  color: var(--red-on-dark);
}
.chart-label {
  position: absolute;
  font-size: 19px;
  line-height: 1.2;
  color: #cfcec8;
  white-space: nowrap;
}
.chart-label.red {
  color: var(--red-on-dark);
}
.chart-foot {
  position: absolute;
  font-size: 19px;
  color: #cfcec8;
  transform: translateY(-100%);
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
.app-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.brand {
  font-size: 21px;
  font-weight: 500;
}
.badge {
  font-family: var(--mono);
  font-size: 15px;
  padding: 1px 8px;
  border: 1.5px solid var(--ink);
  border-radius: 5px;
}
.bubbles {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 12px;
}
.bubbles .b {
  display: block;
  height: 14px;
  border-radius: 7px;
  background: var(--ui);
}
.bubbles .b.me {
  align-self: flex-end;
  background: #e2e1dc;
}
.model {
  position: absolute;
  left: 16px;
  right: 16px;
  bottom: 8px;
  display: flex;
  align-items: flex-end;
  gap: 4px;
  font-size: 21px;
  font-weight: 500;
  line-height: 1.2;
}
.model :deep(.poya-icon) {
  flex: none;
  margin: 0 0 -4px -24px;
}
.model > span {
  padding-bottom: 14px;
}
.model .sub {
  font-size: 19px;
  font-weight: 400;
  color: var(--muted);
}
.dot {
  display: inline-block;
  width: 10px;
  height: 10px;
  margin-right: 8px;
  border-radius: 50%;
  background: var(--ink);
  vertical-align: 2px;
}
</style>
