<script setup lang="ts">
// Our MLOps workflow, from the data to the app, with the quality gate inside it. The trail of
// seven steps runs across the top. One card hangs under the step being told, with the real
// thing that step makes. Below, the désalpe band is the gate itself, framed so that each place
// on the road stands under its step: the meadow under the first steps (the alp, where models
// are trained), the gate under GATE, the armailli who lets a cow through under APPROVAL, the
// road down to the village under REGISTRY and APP.
// One step of the trail per click, so each step has its own moment:
//   0  data: only the first step is lit; the card, one column wide, names what DVC keeps; the
//      herd walks up to the shut gate
//   1  training: the line runs on to the second step, the card grows by one column and its
//      column comes in
//   2  tracking: the same for the third step
//   3  the gate: the line runs on to GATE and the gate card comes in, with our test values,
//      an example text and the bar. The weaker model is tested: in the example it misses a
//      value, its patches turn red, a red cross rises and it turns back to the meadow; our
//      student steps up to the gate
//   4  our student is tested: it hides both values, the gate opens, it walks through, a check
//      rises over it, the gate shuts behind it
//   5  approval: a person reviews the gate result, ticks the environment and approves
//   6  registry: the version gets its number, in a card as wide as the registry alone; the
//      student walks a few steps on down the road, behind the armailli
//   7  app: the line reaches the app, the card grows to hold it, the app checks the file and
//      installs it
//   8  the gate card comes back: our student takes the queen's crown, the bar rises from the
//      demo floor to the champion, the next model (a pale cow, not trained yet) comes to the
//      gate, and the line closes into a loop from the app back to the data
// Words and numbers come in as props from the page; the example text is headed with
// SCENE_TEXT.example, since the prompt and the two predictions are made up. The counts the page
// gives (806/1,080) print as shares of the 1,080 test values (74.6 %), computed here. The
// scene's one red is a failure: the refused cow, its cross and share, the value it missed; the
// trail's red marker shows the step being told. The crown prints in ink here. The band is cut
// without its ornamented border, so the slide stays as light as the other content slides.
import { computed } from 'vue'
import PoyaBand from './PoyaBand.vue'
import ArtBadge from './ArtBadge.vue'
import { BAND, type Fig } from './band-data'
import { useBeats, inOutCubic, linear, outCubic, type Channels, type Seg } from '../lib/beats'
import { SCENE_TEXT } from '../../data/scenes'

type Part = { t: string; ph?: string; missedByWeaker?: boolean } // a piece of the example text; ph: a test value
type Step = { label: string; tool: string }
const props = defineProps<{
  steps: Step[] // the seven steps, in order: data, training, tracking, gate, approval, registry, app
  intro: { line: string; chip: string }[] // card 0: one column for each of the first three steps
  testset: { count: string; unit: string; line: string } // such as 1,080 / test values / in 100 texts we wrote
  example: Part[] // the example test text, cut into pieces
  captions: [string, string, string] // under the example: before a test, the weaker model, our student
  rule: { title: string; text: string } // the gate card on the last click: the bar rises / the rule
  weaker: { label: string; value: string } // such as Weaker model / 806/1,080
  student: { label: string; value: string } // such as Our int8 student / 954/1,080
  champion: string // the word over our student once crowned
  next: { label: string; need: string } // such as Next model / at least the champion
  bar: { title: string; floor: string; floorLabel: string; floorNote: string; champLabel: string; champNote: string }
  approval: { title: string; env: string; button: string; why: string; whyText: string }
  ship: { registry: string; model: string; version: string; laptop: string; check: string; line: string }
}>()

// ---------- the trail ----------
const N = 7
const X_FIRST = 136
const X_LAST = 1144
const sx = (i: number) => X_FIRST + (i * (X_LAST - X_FIRST)) / (N - 1)
const TRAIL_Y = 222 // the line of the trail
const LOOP_Y = 197 // the loop runs back over the trail at this height

// ---------- the stage: the gate of the pasture, a little smaller than on its own slide ----------
const S = 0.82 // px of the slide per band unit
const VIEW_W = 1280 / S
const G = BAND.GATE_X
const GY = BAND.GY
const K = BAND.K
const X0 = G - sx(3) / S // the gate stands right under GATE
const TOP = 186 // the band is cropped above this line, in band units
const BACK = GY - 12 // the meadow in front of the pasture fence, where a refused cow stands
// middles of the cows: at the gate (Q1), waiting (Q2), on the meadow (F1), passed (P, under
// APPROVAL), a few steps down the road (A), where the next model comes from (N0) and where it
// waits (QN). The armailli who leads walks from L0 to L1. A stays short of the far hill, whose
// crest would cut through the labels over a cow.
const Q1 = G - 168, Q2 = G - 294, F1 = G - 546, P = G + 220, A = G + 300, N0 = G - 980, QN = G - 212
const L0 = G + 344, L1 = G + 470
const HEAD_Y = 100 // a badge sits this far above a cow's ground
const BADGE_R = 17

// ---------- states ----------
// i0..i4: the cards (intro, gate, approval, ship); c1, c2: the second and third columns of the
// intro card; app: the app's half of the ship card; sw: the gate card shows the rule
const CUR = [0, 1, 2, 3, 3, 4, 5, 6, 7] // the step told on each click (7: past the last step)
const inOutSine = (t: number) => (1 - Math.cos(Math.PI * t)) / 2
const part = (v: number, a: number, b: number) => Math.max(0, Math.min(1, (v - a) / (b - a)))
const clamp01 = (v: number) => Math.max(0, Math.min(1, v))
function target(n: number): Channels {
  const c: Channels = {
    pan: 0, fill: 0, loop: 0, i0: 1, c1: 0, c2: 0, i1: 0, i3: 0, i4: 0, t1: 0, t2: 0, sw: 0,
    x1: Q1, y1: 0, f1: 1, m1: 0, b1: 0, x3: Q2, b3: 0, gate: 0, ok: 0, reg: 0, app: 0, xl: L0,
    cr: 0, bar: 0, xg: N0, go: 0,
  }
  if (n >= 1) Object.assign(c, { fill: 1, c1: 1 })
  if (n >= 2) Object.assign(c, { fill: 2, c2: 1 })
  if (n >= 3) Object.assign(c, { fill: 3, i0: 0, i1: 1, t1: 1, x1: F1, y1: 1, f1: -1, m1: 1, b1: 1, x3: Q1 })
  if (n >= 4) Object.assign(c, { t2: 1, x3: P, b3: 1 })
  if (n >= 5) Object.assign(c, { fill: 4, i1: 0, i3: 1, ok: 1 })
  if (n >= 6) Object.assign(c, { fill: 5, i3: 0, i4: 1, reg: 1, x3: A, xl: L1 })
  if (n >= 7) Object.assign(c, { fill: 6, app: 1 })
  if (n >= 8) Object.assign(c, { i4: 0, i1: 1, sw: 1, cr: 1, bar: 1, xg: QN, go: 1, loop: 1 })
  return c
}
// One step forward: the card of the past step leaves to the left, the ink line runs on, the
// new card comes in
const step = (from: string, to: string, fill: number, dur = 650): Seg[] => [
  { k: from, to: 0, at: 0, dur: 280 },
  { k: 'fill', to: fill, at: 0, dur, ease: inOutCubic },
  { k: to, to: 1, at: 360, dur: 420 },
]
// the line runs on to the next of the first three steps and its column comes into the card
const grow = (col: string, fill: number): Seg[] => [
  { k: 'fill', to: fill, at: 0, dur: 600, ease: inOutCubic },
  { k: col, to: 1, at: 260, dur: 420 },
]
const beats: Record<number, Seg[]> = {
  1: grow('c1', 1),
  2: grow('c2', 2),
  3: [
    ...step('i0', 'i1', 3),
    { k: 't1', to: 1, at: 420, dur: 650, ease: linear },
    { k: 'b1', to: 1, at: 900, dur: 700, ease: linear },
    { k: 'm1', to: 1, at: 940, dur: 420, ease: outCubic },
    { k: 'f1', to: -1, at: 1320, dur: 300, ease: inOutSine },
    { k: 'x1', to: F1, at: 1420, dur: 1100, ease: inOutCubic },
    { k: 'y1', to: 1, at: 1420, dur: 700, ease: inOutCubic },
    { k: 'x3', to: Q1, at: 1800, dur: 800, ease: inOutCubic },
  ],
  4: [
    { k: 't2', to: 1, at: 0, dur: 600, ease: linear },
    { k: 'gate', to: 1, at: 420, dur: 380, ease: outCubic },
    { k: 'x3', to: P, at: 580, dur: 1150, ease: inOutCubic },
    { k: 'b3', to: 1, at: 1500, dur: 700, ease: linear },
    { k: 'gate', to: 0, at: 1700, dur: 420, ease: inOutCubic },
  ],
  5: [...step('i1', 'i3', 4), { k: 'ok', to: 1, at: 820, dur: 700, ease: linear }],
  6: [
    ...step('i3', 'i4', 5),
    { k: 'reg', to: 1, at: 620, dur: 500, ease: linear },
    { k: 'xl', to: L1, at: 0, dur: 1300, ease: inOutCubic },
    { k: 'x3', to: A, at: 160, dur: 1200, ease: inOutCubic },
  ],
  7: [
    { k: 'fill', to: 6, at: 0, dur: 600, ease: inOutCubic },
    { k: 'app', to: 1, at: 200, dur: 900, ease: linear },
  ],
  8: [
    { k: 'i4', to: 0, at: 0, dur: 280 },
    { k: 'i1', to: 1, at: 300, dur: 420 },
    { k: 'sw', to: 1, at: 0, dur: 0 },
    { k: 'cr', to: 1, at: 0, dur: 700, ease: outCubic },
    { k: 'go', to: 1, at: 0, dur: 300, ease: outCubic },
    { k: 'xg', to: QN, at: 0, dur: 1500, ease: inOutCubic },
    { k: 'bar', to: 1, at: 650, dur: 900, ease: inOutCubic },
    { k: 'loop', to: 1, at: 450, dur: 1300, ease: inOutCubic },
  ],
}
// on entry the camera comes down the road and the herd walks up to the gate; only the first
// step is lit
const entry = {
  from: { pan: -150 },
  segs: [{ k: 'pan', to: 0, at: 0, dur: 1300, ease: outCubic }] as Seg[],
}
const { ch, fade, clicks } = useBeats({ target, beats, entry })
const cur = computed(() => CUR[Math.max(0, Math.min(CUR.length - 1, clicks.value))])

// ---------- the trail, drawn ----------
const fillX = computed(() => sx(0) + (sx(1) - sx(0)) * Math.max(0, Math.min(N - 1, ch.fill)))
const stateOf = (i: number) => {
  const reached = ch.fill >= i - 0.02
  if (!reached) return 'todo'
  return i === cur.value ? 'now' : 'done'
}
const LOOP = `M ${sx(6)} ${TRAIL_Y - 10} V ${LOOP_Y + 12} Q ${sx(6)} ${LOOP_Y} ${sx(6) - 12} ${LOOP_Y} H ${sx(0) + 12} Q ${sx(0)} ${LOOP_Y} ${sx(0)} ${LOOP_Y + 12} V ${TRAIL_Y - 13}`

// ---------- the cards ----------
type CardId = 'i0' | 'i1' | 'i3' | 'i4'
const CARDS: Record<CardId, { left: number; width: number; stems: number[]; shows: number[] }> = {
  i0: { left: 72, width: 560, stems: [0, 1, 2], shows: [0, 1, 2] },
  i1: { left: sx(3) - 412, width: 824, stems: [3], shows: [3, 4, 8] },
  i3: { left: sx(4) - 300, width: 560, stems: [4], shows: [5] },
  i4: { left: 1208 - 560, width: 560, stems: [5, 6], shows: [6, 7] },
}
// a card that comes in arrives from the right, except the gate card coming back at the end,
// which arrives from the left; a card that goes leaves to the left
const dirOf = (id: CardId) => {
  const n = clicks.value
  if (!CARDS[id].shows.includes(n)) return -1
  return id === 'i1' && n === 8 ? -1 : 1
}
const cardStyle = (id: CardId) => {
  const v = ch[id]
  const c = CARDS[id]
  return {
    left: c.left + 'px',
    width: c.width + 'px',
    opacity: v,
    visibility: v > 0.001 ? ('visible' as const) : ('hidden' as const),
    transform: `translateX(${((1 - v) * 22 * dirOf(id)).toFixed(1)}px)`,
  }
}
const stemLeft = (id: CardId, i: number) => sx(i) - CARDS[id].left + 'px'
// The intro card is as wide as the columns it shows: one column at the first step, then it grows
// by one column with each step (its columns keep their width and place)
const INTRO_PAD = 40, INTRO_GAP = 22
const INTRO_COL = (CARDS.i0.width - INTRO_PAD - 2 * INTRO_GAP) / 3
const introW = computed(() => INTRO_PAD + INTRO_COL + (INTRO_COL + INTRO_GAP) * (ch.c1 + ch.c2))
// The ship card holds the registry alone at its step, then grows to the app's
const SHIP_REG = 360
const shipW = computed(() => SHIP_REG + (CARDS.i4.width - SHIP_REG) * appIn.value)
const on = (v: number) => ({ opacity: v, visibility: v > 0.001 ? ('visible' as const) : ('hidden' as const) })

// ---------- the example test text ----------
// A value is raw (still visible, red), found (hidden behind its placeholder chip) or missed
// (visible, underlined in red).
type Look = { raw: number; chip: number; miss: number }
function looks(p: Part): Look {
  if (!p.ph) return { raw: 1, chip: 0, miss: 0 }
  const r1 = part(ch.t1, p.missedByWeaker ? 0.5 : 0.25, p.missedByWeaker ? 0.9 : 0.6) // the weaker model's result
  const r2 = part(ch.t2, 0.15, 0.7) // our student's result: every value found
  let chip = p.missedByWeaker ? 0 : r1
  let miss = p.missedByWeaker ? r1 : 0
  chip = chip + (1 - chip) * r2
  miss = miss * (1 - r2)
  return { raw: Math.max(0, 1 - chip), chip, miss }
}
// the caption under the example: before a test, the weaker model, our student; in each beat
// the old caption fades out before the new one fades in
const caption = computed(() => {
  const out = (t: number) => part(t, 0, 0.45), into = (t: number) => part(t, 0.5, 0.95)
  return [1 - out(ch.t1), into(ch.t1) * (1 - out(ch.t2)), into(ch.t2)]
})

// ---------- the bar: a gauge of values found, from 820 to 970 ----------
const GAUGE = { lo: 820, hi: 970, top: 14, h: 62 }
const countOf = (s: string) => Number(s.split('/')[0].replace(/[,’]/g, ''))
const floorN = computed(() => countOf(props.bar.floor))
const champN = computed(() => countOf(props.student.value))
const gy = (n: number) => GAUGE.top + GAUGE.h * (1 - (n - GAUGE.lo) / (GAUGE.hi - GAUGE.lo))
const barY = computed(() => gy(floorN.value) + (gy(champN.value) - gy(floorN.value)) * ch.bar)

// ---------- the approval and the delivery ----------
const okBox = computed(() => part(ch.ok, 0, 0.45)) // the environment is ticked
const okPress = computed(() => part(ch.ok, 0.45, 1)) // then the button is pressed
const press = computed(() => 1 - 0.05 * Math.sin(Math.PI * okPress.value))
const regTag = computed(() => part(ch.reg, 0, 0.8))
const appIn = computed(() => part(ch.app, 0, 0.4)) // the app's half of the card comes in
const regCheck = computed(() => part(ch.app, 0.45, 1)) // then the file check ticks
// the intro card: the column (and stem) of step i shows once its step is reached
const colOn = (i: number) => (i === 0 ? 1 : i === 1 ? ch.c1 : ch.c2)
// a column's words come in once the card has grown under them
const colText = (i: number) => (i === 0 ? 1 : part(colOn(i), 0.45, 1))

// ---------- counts as shares of the test values ----------
// "954/1,080" prints as "88.3 %" (one decimal); the gauge still places levels by the counts
function share(s: string) {
  const m = s.replace(/[,’]/g, '').match(/^(\d+)\/(\d+)$/)
  return m ? `${((100 * Number(m[1])) / Number(m[2])).toFixed(1)} %` : s
}

// ---------- the stage ----------
const view = computed(() => ({ x: X0 + ch.pan, w: VIEW_W }))
const walk = (x: number) => x + ch.pan * 1.5
const lane = (y: number) => GY + (BACK - GY) * y
const mark = (m: number) => ({ '--pa-mark': `color-mix(in srgb, var(--red) ${Math.round(m * 100)}%, var(--pa-hole))` })
const GHOST = 'color-mix(in srgb, var(--ink) 24%, var(--paper))'
const ghostStyle = { '--pa-ink': GHOST, '--pa-red': GHOST, '--pa-crown': GHOST }
const cow1 = computed(() => ({ x: walk(ch.x1), y: lane(ch.y1) }))
const stu = computed(() => ({ x: walk(ch.x3), y: GY }))
const ghost = computed(() => ({ x: walk(ch.xg), y: GY }))
// the next model's label comes in as it reaches the gate, so it never crosses the refused cow's
const ghostTag = computed(() => ch.go * part((ch.xg - N0) / (QN - N0), 0.7, 1))
const figures = computed<Fig[]>(() => {
  // the cow on the meadow is further back: drawn first, so the cows on the road pass in front
  const list: (Fig & { z: number })[] = [
    { n: 'cowLr', x: cow1.value.x, y: cow1.value.y, face: ch.f1, style: mark(ch.m1), z: ch.y1 },
    { n: 'cowS1', x: stu.value.x, y: GY, face: 1, z: 0 },
    { n: 'cowC', x: ghost.value.x, y: GY, face: 1, o: ch.go, style: ghostStyle, z: 0 },
  ]
  list.sort((a, b) => b.z - a.z)
  return [...list, { n: 'manStop', x: G + 104, y: GY, flip: true }, { n: 'manLead', x: ch.xl, y: GY }]
})
// the crown, set in our student's head frame: it drops a little and settles as it grows
const crownT = computed(() => {
  const s = ch.cr < 1 ? 0.4 + 0.6 * outCubic(ch.cr) + 0.12 * Math.sin(Math.PI * ch.cr) : 1
  const drop = (1 - ch.cr) * -16
  return `translate(${stu.value.x.toFixed(1)} ${GY}) scale(${K}) translate(-52 ${drop.toFixed(1)}) translate(86 -60) scale(${s.toFixed(3)}) translate(-86 60)`
})
const labelBottom = (y: number) => y - HEAD_Y - BADGE_R - 8
</script>

<template>
  <div class="wf" :style="{ opacity: fade }">
    <!-- the loop back from the app to the data, drawn on the last click -->
    <svg class="loop" width="1280" height="260" aria-hidden="true">
      <defs>
        <marker id="wf-ah" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="5" markerHeight="5" orient="auto">
          <path d="M1 1 L9 5 L1 9 z" fill="var(--ink)" />
        </marker>
      </defs>
      <path :d="LOOP" pathLength="1" class="loop-path" :style="{ strokeDashoffset: 1 - ch.loop, opacity: ch.loop > 0.001 ? 1 : 0 }" :marker-end="ch.loop > 0.97 ? 'url(#wf-ah)' : undefined" />
      <path :d="`M ${640 + 6} ${LOOP_Y - 7} L ${640 - 3} ${LOOP_Y} L ${640 + 6} ${LOOP_Y + 7}`" class="loop-chev" :style="on(clamp01(ch.loop * 4 - 2))" />
    </svg>

    <!-- the trail of the seven steps -->
    <svg class="trail" width="1280" height="260" aria-hidden="true">
      <line :x1="sx(0)" :y1="TRAIL_Y" :x2="sx(N - 1)" :y2="TRAIL_Y" class="track" />
      <line :x1="sx(0)" :y1="TRAIL_Y" :x2="fillX" :y2="TRAIL_Y" class="fill" />
      <g v-for="(s, i) in steps" :key="s.label">
        <circle v-if="stateOf(i) === 'now'" :cx="sx(i)" :cy="TRAIL_Y" r="14" class="halo" />
        <circle :cx="sx(i)" :cy="TRAIL_Y" r="7" class="node" :class="stateOf(i)" />
      </g>
    </svg>
    <div v-for="(s, i) in steps" :key="'l' + s.label" class="wf-step" :class="stateOf(i)" :style="{ left: sx(i) + 'px', top: TRAIL_Y + 20 + 'px' }">
      <span class="lab">{{ s.label }}</span>
      <span class="tool">{{ s.tool }}</span>
    </div>

    <!-- 0 data, training, tracking -->
    <div class="card intro" :style="{ ...cardStyle('i0'), width: introW.toFixed(1) + 'px', gridTemplateColumns: `repeat(3, ${INTRO_COL.toFixed(2)}px)` }">
      <span v-for="i in CARDS.i0.stems" :key="i" class="stem" :style="{ left: stemLeft('i0', i), ...on(colOn(i)) }" />
      <div v-for="(c, i) in intro" :key="i" class="icol" :style="{ ...on(colText(i)), transform: `translateY(${((1 - colText(i)) * 8).toFixed(1)}px)` }">
        <p class="iline">{{ c.line }}</p>
        <span class="mono chip">{{ c.chip }}</span>
      </div>
    </div>

    <!-- 1, 2 and 5 the gate -->
    <div class="card gate" :style="cardStyle('i1')">
      <span class="stem" :style="{ left: stemLeft('i1', 3) }" />
      <div class="gcol count">
        <div class="nrow"><span class="figure-num n">{{ testset.count }}</span><span class="u">{{ testset.unit }}</span></div>
        <p class="l">{{ testset.line }}</p>
      </div>
      <div class="gcol mid">
        <div class="swap" :style="on(1 - ch.sw)">
          <div class="eyebrow">{{ SCENE_TEXT.example }}</div>
          <p class="sentence">
            <template v-for="(p, i) in example" :key="i">
              <span v-if="!p.ph">{{ p.t }}</span>
              <span v-else class="value" :class="{ hidden: looks(p).chip >= 0.5 }">
                <span class="raw" :style="{ opacity: looks(p).raw }">{{ p.t }}<span class="squiggle" :style="{ transform: `scaleX(${looks(p).miss})` }" /></span>
                <span class="chip-ph" :style="{ opacity: looks(p).chip }">{{ p.ph }}</span>
              </span>
            </template>
          </p>
          <div class="captions">
            <p v-for="(c, i) in captions" :key="i" :class="{ bad: i === 1 }" :style="{ opacity: caption[i] }">{{ c }}</p>
          </div>
        </div>
        <div class="swap rule" :style="on(ch.sw)">
          <div class="eyebrow ink">{{ rule.title }}</div>
          <p class="rtext">{{ rule.text }}</p>
        </div>
      </div>
      <div class="gcol gauge-col">
        <div class="eyebrow ink">{{ bar.title }}</div>
        <div class="gauge-box">
          <svg class="gauge" width="40" height="88" viewBox="0 0 40 88" aria-hidden="true">
            <line x1="20" :y1="GAUGE.top - 8" x2="20" :y2="GAUGE.top + GAUGE.h + 8" class="axis" />
            <line x1="13" :y1="gy(floorN)" x2="27" :y2="gy(floorN)" class="tick" />
            <line x1="13" :y1="gy(champN)" x2="27" :y2="gy(champN)" class="tick" :style="{ opacity: ch.bar }" />
            <rect x="3" :y="barY - 3.5" width="34" height="7" rx="1.5" class="slat" />
          </svg>
          <div class="lvl champ" :style="{ top: gy(champN) + 'px', opacity: ch.bar }">
            <div class="v"><span class="w">{{ bar.champLabel }}</span></div>
            <div class="eyebrow">{{ bar.champNote }}</div>
          </div>
          <div class="lvl floor" :style="{ top: gy(floorN) + 'px', opacity: 1 - 0.45 * ch.bar }">
            <div class="v">{{ share(bar.floor) }}</div>
            <div class="eyebrow">{{ bar.floorLabel }}</div>
          </div>
        </div>
      </div>
    </div>

    <!-- 3 approval -->
    <div class="card approve" :style="cardStyle('i3')">
      <span class="stem" :style="{ left: stemLeft('i3', 4) }" />
      <div class="eyebrow">{{ approval.title }}</div>
      <div class="arow">
        <span class="cbox" :class="{ ticked: okBox > 0.5 }">
          <svg width="16" height="16" viewBox="0 0 14 14" aria-hidden="true"><path d="M2.5 7.4l3 3 6-6.6" pathLength="1" :style="{ strokeDashoffset: 1 - okBox }" /></svg>
        </span>
        <span class="mono env">{{ approval.env }}</span>
        <span class="btn" :style="{ transform: `scale(${press.toFixed(3)})` }">{{ approval.button }}</span>
      </div>
      <p class="why"><b>{{ approval.why }}</b> {{ approval.whyText }}</p>
    </div>

    <!-- 4 registry and app -->
    <div class="card ship" :style="{ ...cardStyle('i4'), width: shipW.toFixed(1) + 'px' }">
      <span v-for="i in CARDS.i4.stems" :key="i" class="stem" :style="{ left: stemLeft('i4', i), ...on(i === 6 ? appIn : 1) }" />
      <div class="srow">
        <div class="sblock">
          <div class="eyebrow">{{ ship.registry }}</div>
          <div class="sval">
            <span>{{ ship.model }}</span>
            <span class="vtag mono" :style="{ ...on(regTag), transform: `scale(${(1.2 - 0.2 * regTag).toFixed(3)})` }">{{ ship.version }}</span>
          </div>
        </div>
        <svg class="sarrow" :style="on(appIn)" width="34" height="16" viewBox="0 0 34 16" aria-hidden="true"><line x1="2" y1="8" x2="28" y2="8" /><path d="M23 3l6 5-6 5" /></svg>
        <div class="sblock app" :style="{ ...on(appIn), transform: `translateX(${((1 - appIn) * 12).toFixed(1)}px)` }">
          <div class="eyebrow">{{ ship.laptop }}</div>
          <div class="sval ok">
            <span>{{ ship.check }}</span>
            <svg class="tick" width="18" height="18" viewBox="0 0 14 14" aria-hidden="true"><path d="M2 7.6l3.3 3.2L12.2 3.4" pathLength="1" :style="{ strokeDashoffset: 1 - regCheck }" /></svg>
          </div>
        </div>
      </div>
      <div class="sline-box" :style="{ height: (appIn * 58).toFixed(1) + 'px' }">
        <p class="sline" :style="on(appIn)">{{ ship.line }}</p>
      </div>
    </div>

    <!-- the stage: the gate of the pasture -->
    <div class="stage">
      <PoyaBand :view="view" :top="TOP" :figures="figures" :gate="ch.gate" :border="false" label="The gate of the pasture: a weaker cow is refused and turns back, our student passes, walks down toward the village, takes the crown, and the next model comes to the gate">
        <use v-if="ch.cr > 0" href="#pb-crQ" :transform="crownT" stroke="var(--pa-hole)" stroke-width="2" stroke-linejoin="round" />
        <use v-if="ch.cr > 0" href="#pb-crQ" :transform="crownT" />
        <ArtBadge :x="cow1.x" :y="cow1.y - HEAD_Y" kind="cross" colour="var(--red)" :v="ch.b1" :r="BADGE_R" />
        <ArtBadge :x="stu.x" :y="GY - HEAD_Y" kind="check" :v="ch.b3" :r="BADGE_R" />
        <template #labels="{ px, py }">
          <div class="tag refused" :style="{ left: px(cow1.x) + 'px', top: py(labelBottom(cow1.y)) + 'px', opacity: Math.min(1, ch.b1 * 2.5) }">
            <div class="name">{{ weaker.label }}</div>
            <div class="val">{{ share(weaker.value) }}</div>
          </div>
          <div class="tag" :style="{ left: px(stu.x) + 'px', top: py(labelBottom(GY)) + 'px', opacity: Math.min(1, ch.b3 * 2.5) }">
            <div class="eyebrow champ" :style="{ opacity: ch.cr }">{{ champion }}</div>
            <div class="name">{{ student.label }}</div>
            <div class="val">{{ share(student.value) }}</div>
          </div>
          <div class="tag" :style="{ left: px(ghost.x) - 14 + 'px', top: py(labelBottom(GY)) + 'px', ...on(ghostTag) }">
            <div class="name">{{ next.label }}</div>
            <div class="val"><span class="need">{{ next.need }}</span></div>
          </div>
        </template>
      </PoyaBand>
    </div>
  </div>
</template>

<style scoped>
.wf {
  position: absolute;
  inset: 0;
  pointer-events: none;
  --pa-red: var(--ink);
  --pa-crown: var(--ink);
}

/* the trail */
.trail,
.loop {
  position: absolute;
  left: 0;
  top: 0;
  overflow: visible;
}
.track {
  stroke: var(--hair);
  stroke-width: 2;
}
.fill {
  stroke: var(--ink);
  stroke-width: 3.5;
  stroke-linecap: round;
}
.node {
  fill: var(--paper);
  stroke: rgba(22, 22, 22, 0.32);
  stroke-width: 2;
}
.node.done {
  fill: var(--ink);
  stroke: var(--ink);
}
.node.now {
  fill: var(--red);
  stroke: var(--red);
}
.halo {
  fill: var(--red-soft);
}
.wf-step {
  position: absolute;
  transform: translateX(-50%);
  display: flex;
  flex-direction: column;
  align-items: center;
  white-space: nowrap;
}
.lab {
  font-family: var(--mono);
  font-size: 18px;
  line-height: 1.2;
  letter-spacing: 0.1em;
  text-transform: uppercase;
  color: var(--muted-2);
}
.tool {
  margin-top: 2px;
  font-size: 18px;
  line-height: 1.25;
  color: var(--muted-2);
}
.wf-step.done .lab,
.wf-step.now .lab {
  color: var(--ink);
}
.wf-step.done .tool,
.wf-step.now .tool {
  color: var(--muted);
}
.loop-path {
  fill: none;
  stroke: var(--ink);
  stroke-width: 2.5;
  stroke-linecap: round;
  stroke-linejoin: round;
  stroke-dasharray: 1;
}
.loop-chev {
  fill: none;
  stroke: var(--ink);
  stroke-width: 2.5;
  stroke-linecap: round;
  stroke-linejoin: round;
}

/* the cards, each hung under its step */
.card {
  position: absolute;
  top: 306px;
  padding: 13px 20px 14px;
  background: var(--card);
  border: 1px solid var(--hair);
  border-radius: 8px;
  box-shadow:
    0 1px 0 rgba(22, 22, 22, 0.04),
    0 16px 30px -22px rgba(22, 22, 22, 0.38);
}
.stem {
  position: absolute;
  top: -20px;
  height: 20px;
  width: 0;
  border-left: 1.5px solid var(--ink);
}
.stem::after {
  content: '';
  position: absolute;
  left: -4.5px;
  bottom: -4px;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--ink);
}
.eyebrow.ink {
  color: var(--ink);
}
.mono {
  font-family: var(--mono);
}
/* a real identifier: a hash, a run, a GPU */
.chip {
  display: inline-block;
  margin-top: 8px;
  font-size: 16px;
  color: var(--ink);
  background: var(--ui);
  border: 1px solid var(--hair);
  border-radius: 4px;
  padding: 2px 8px 3px;
  white-space: nowrap;
}

/* 0: the columns keep their width; the card grows under them (introW) */
.intro {
  display: grid;
  column-gap: 22px;
}
.iline {
  font-size: 18px;
  line-height: 1.3;
  color: var(--ink);
}

/* 1, 2, 5 the gate */
.gate {
  display: grid;
  grid-template-columns: 206px 1fr 168px;
  column-gap: 22px;
}
.nrow {
  display: flex;
  align-items: baseline;
  gap: 8px;
  white-space: nowrap;
}
.count .n {
  font-size: 42px;
  line-height: 1;
}
.count .u {
  font-size: 20px;
  line-height: 1.2;
}
.count .l {
  margin-top: 6px;
  font-size: 18px;
  line-height: 1.3;
  color: var(--muted);
}
.mid {
  display: grid;
}
.swap {
  grid-area: 1 / 1;
}
.sentence {
  margin-top: 4px;
  font-size: 20px;
  line-height: 1.4;
  color: var(--ink);
}
.value {
  position: relative;
  display: inline-block;
  white-space: nowrap;
}
/* the value or its chip holds the line; the other one fades over it */
.value .chip-ph,
.value.hidden .raw {
  position: absolute;
  left: 0;
  top: 50%;
  transform: translateY(-50%);
}
.value.hidden .chip-ph {
  position: static;
  transform: none;
}
.raw {
  color: var(--red);
}
.squiggle {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 1px;
  height: 2px;
  background: var(--red);
  transform-origin: left center;
}
.chip-ph {
  font-family: var(--mono);
  font-size: 16px;
  line-height: 1.2;
  color: var(--paper);
  background: var(--ink);
  border-radius: 3px;
  padding: 1px 6px 2px;
  white-space: nowrap;
}
.captions {
  display: grid;
  margin-top: 2px;
}
.captions p {
  grid-area: 1 / 1;
  font-size: 18px;
  line-height: 1.3;
  color: var(--muted);
}
.captions p.bad {
  color: var(--red);
}
.rtext {
  margin-top: 6px;
  font-size: 20px;
  line-height: 1.38;
  color: var(--ink);
}
.gauge-box {
  position: relative;
  height: 88px;
  margin-top: 2px;
}
.gauge {
  position: absolute;
  left: 0;
  top: 0;
  overflow: visible;
}
.axis,
.tick {
  stroke: var(--ink);
  stroke-width: 1.5;
}
.slat {
  fill: var(--ink);
}
.lvl {
  position: absolute;
  left: 48px;
  transform: translateY(-12px);
  white-space: nowrap;
}
.lvl .v {
  font-family: var(--sans);
  font-weight: 500;
  font-stretch: var(--fig-stretch);
  font-variant-numeric: lining-nums tabular-nums;
  font-size: 22px;
  line-height: 1.1;
  color: var(--ink);
}
.lvl .w {
  font-family: var(--sans);
  font-weight: 400;
  font-stretch: normal;
  font-size: 18px;
}
.lvl .eyebrow {
  font-size: 16px;
  letter-spacing: 0.08em;
}

/* 3 approval */
.arow {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 8px;
}
.cbox {
  flex: none;
  width: 22px;
  height: 22px;
  border: 1.6px solid var(--ink);
  border-radius: 4px;
  display: grid;
  place-items: center;
  background: var(--card);
}
.cbox svg path {
  fill: none;
  stroke: var(--ink);
  stroke-width: 2;
  stroke-linecap: round;
  stroke-linejoin: round;
  stroke-dasharray: 1;
}
.env {
  font-size: 18px;
  color: var(--ink);
}
.btn {
  margin-left: auto;
  font-size: 18px;
  line-height: 1.2;
  color: var(--paper);
  background: var(--ink);
  border-radius: 6px;
  padding: 4px 14px 5px;
}
.why {
  margin-top: 10px;
  font-size: 18px;
  line-height: 1.32;
  color: var(--ink);
}
.why b {
  font-weight: 500;
}

/* 4 registry and app */
.srow {
  display: flex;
  align-items: center;
  gap: 14px;
}
.sblock {
  flex: none;
  width: 250px;
}
/* the app's half takes the room the card gains when it grows */
.sblock.app {
  flex: 1;
  width: auto;
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
}
.sval {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 4px;
  font-size: 20px;
  line-height: 1.2;
  color: var(--ink);
}
.vtag {
  font-size: 17px;
  color: var(--paper);
  background: var(--ink);
  border-radius: 4px;
  padding: 2px 8px 3px;
}
.sarrow {
  flex: none;
  stroke: var(--ink);
  stroke-width: 1.5;
  fill: none;
}
.tick {
  flex: none;
}
.tick path {
  fill: none;
  stroke: var(--ink);
  stroke-width: 2;
  stroke-linecap: round;
  stroke-linejoin: round;
  stroke-dasharray: 1;
}
.sline-box {
  overflow: hidden;
}
.sline {
  width: 520px;
  margin-top: 10px;
  font-size: 18px;
  line-height: 1.32;
  color: var(--ink);
}

/* the stage */
.stage {
  position: absolute;
  left: 0;
  bottom: 18px; /* the band has no border now: it comes down into the room the border left */
  width: 1280px;
}
.tag {
  position: absolute;
  text-align: center;
  white-space: nowrap;
  transform: translate(-50%, -100%);
}
/* a halo of paper round the words, so a hill or a fir behind a label never cuts through it */
.tag .name,
.tag .val,
.tag .eyebrow {
  text-shadow:
    0 0 2px var(--paper),
    0 0 3px var(--paper),
    0 0 5px var(--paper),
    0 0 8px var(--paper);
}
.tag .eyebrow.champ {
  color: var(--ink);
}
.name {
  font-size: 18px;
  line-height: 1.25;
  color: var(--muted);
}
.val {
  margin-top: 2px;
  font-family: var(--sans);
  font-weight: 500;
  font-stretch: var(--fig-stretch);
  font-variant-numeric: lining-nums tabular-nums;
  font-size: 23px;
  line-height: 1.15;
  color: var(--ink);
}
.refused .val {
  color: var(--red);
}
.tag .need {
  text-shadow: none;
}
.need {
  display: inline-block;
  font-family: var(--mono);
  font-weight: 400;
  font-stretch: normal;
  padding: 1px 8px 2px;
  border-radius: 3px;
  background: var(--ink);
  color: var(--paper);
  font-size: 16px;
}
</style>
