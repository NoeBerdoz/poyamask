<script setup lang="ts">
// Our MLOps workflow for the web app, from the data to the browser, with the quality gate inside
// it. The trail runs across the top: data, training, tracking, gate, registry, app in the
// browser. One card hangs under the step being told, with the real thing that step makes. Below, the désalpe band is the gate itself, framed so that the gate stands under
// GATE: the meadow on the left (the alp, where models are trained), the road down to the village
// on the right. The champion, the model in use, wears the queen's crown on the road behind the
// gate and faces each new model across it. Nobody stands at the gate, and no person walks
// with the herd: the gate opens by itself. A person only comes in on the last click, to the
// previous version: people can roll back.
// The two duels are two runs of the web channel, told in their order in time: first the pass
// (champion v1, where the champion's own file was sent again), then, once v2 holds the label, a
// later run against v2. The gate card names the run of each. Until the later run's numbers exist,
// its count and verdict print as "to measure" chips and the challenger only waits at the gate.
// One beat per click:
//   0  data: only the first step is lit; the card, one column wide, names what DVC keeps; the
//      herd walks up to the shut gate, our student first, the next model behind it; the
//      crowned champion waits behind the gate
//   1  training: the line runs on to the second step, the card grows by one column
//   2  tracking: the same for the third step
//   3  the gate, first run: the gate card comes in with our test values, the rule and the run.
//      The champion's tag and our student's tag come up (sent again: the champion's own file);
//      a check rises, the gate opens and it walks through; the card says both scores tied and
//      all checks passed
//   4  registry: the gate shuts; v1 was in use, version 2 is registered and the champion label
//      is set on it; the crown flies from the old champion to our student, whose tag now says
//      champion, and the old champion pales, turns and steps back: it is the previous version,
//      kept in the registry
//   5  the app: the line runs on to the app in the browser; the card shows what it checks, the
//      ticks drawn one by one
//   6  the gate again, a later run: the gate card comes back with that run; the new champion
//      turns to face the gate and the next model steps up. If it was refused, its patches turn
//      red, a red cross rises and it turns back to the meadow; while the run is not measured, it
//      waits at the gate and its count and the verdict print as "to measure"
//   7  the sum: one card under the whole trail says who decides what (the gate for models,
//      people for the code, a person for a rollback); a person walks in from the village and
//      stops by the previous version; the next model's tag dims
// Words and numbers come in as props from the page. The one red is a failure: the refused cow,
// its cross, its count and the verdict line; the trail's red marker shows the step being told.
// The crown prints in ink here. The band is cut without its ornamented border, so the slide
// stays as light as the other content slides.
import { computed } from 'vue'
import PoyaBand from './PoyaBand.vue'
import ArtBadge from './ArtBadge.vue'
import { BAND, type Fig } from './band-data'
import { useBeats, inOutCubic, linear, outCubic, type Channels, type Seg } from '../lib/beats'

type Step = { label: string; tool: string }
type Tag = { label: string; value: string }
const props = defineProps<{
  steps: Step[] // six: data, training, tracking, gate, registry, app
  intro: { line: string; chip: string }[] // card 0: one column for each of the first three steps
  testset: { count: string; unit: string; line: string } // such as 1'080 / test values / in 100 texts we wrote
  duel: { title: string; rule: string; runs: [string, string]; verdicts: [string, string | null] } // the gate card: the rule, then each duel's run and verdict (null: not measured yet)
  later: { label: string; value: string | null; refused: boolean } // the later run's new model: its count (null: not measured yet) and whether the gate refused it
  todo: string // the chip for a number we do not have yet, such as "to measure"
  student: Tag // such as Our student / 956/1'080
  champion: Tag // such as Model in use / 956/1'080
  roles: { challenger: string; again: string; champion: string; before: string } // the words over the cows: New model, Sent again, Champion, Previous version
  registry: { title: string; model: string; from: string; to: string; alias: string; inUse: string; line: string }
  outputs: { title: string; chip?: string; checks: string[] }[] // the app, then the web version (chip: its address)
  people: { title: string; text: string }[] // who decides what: the gate for models, people for the code and a rollback
}>()

// ---------- the trail ----------
const N = 6
const X_FIRST = 136
const X_LAST = 1144
const sx = (i: number) => X_FIRST + (i * (X_LAST - X_FIRST)) / (N - 1)
const TRAIL_Y = 222 // the line of the trail
const MAIN = N - 1 // the last step, the app

// ---------- the stage: the gate of the pasture, a little smaller than on its own slide ----------
const S = 0.82 // px of the slide per band unit
const VIEW_W = 1280 / S
const G = BAND.GATE_X
const GY = BAND.GY
const K = BAND.K
const X0 = G - sx(3) / S // the gate stands right under GATE
const TOP = 186 // the band is cropped above this line, in band units
const BACK = GY - 12 // the lane behind the road, where a cow that steps aside stands
// middles of the cows: at the gate (Q1), waiting (Q2), on the meadow (F1), through the gate (P),
// the champion on the road (C0) and where it steps back to (CB). Our student stands first at the
// gate, the next model waits behind it.
// The person who comes in on the last click walks from M0, off the slide, to M1, by the version
// before. P keeps the tag over our student clear of the gate's roof, and C0 keeps the champion's
// tag clear of our student's and short of the far hill, whose crest would cut through it. The
// version before has a lower, one-line label, under that crest.
const Q1 = G - 186, Q2 = G - 310, F1 = G - 546, P = G + 190, C0 = G + 360, CB = G + 410
const M0 = G + 820, M1 = G + 515
const HEAD_Y = 100 // a badge sits this far above a cow's ground
const BADGE_R = 17

// ---------- states ----------
// i0..i4: the cards (intro, gate, registry, delivery, people); c1, c2: the second and third
// columns of the intro card; v1, v2: the verdicts of the first and the later run, and n2 switches
// the gate card's run label to the later run; reg, alias: version 5 is registered, then the
// champion label is set on it; k1, k2: the ticks of the two outputs. The tags: t3 our student's,
// tc the champion's, tg the previous version's, t1 the next model's (dw dims it once its step
// is told). x3, b3: our student's place and check; fs: which way it faces (1 right, -1 left);
// cf: the crown's flight; og: the old champion pales and steps back; x1, y1, f1, m1, b1: the
// next model's place, lane, facing, red patches and cross; xm: the person of the last click.
const NOW: number[][] = [[0], [1], [2], [3], [4], [5], [3], []] // the steps told on each click
const inOutSine = (t: number) => (1 - Math.cos(Math.PI * t)) / 2
const part = (v: number, a: number, b: number) => Math.max(0, Math.min(1, (v - a) / (b - a)))
function target(n: number): Channels {
  const c: Channels = {
    pan: 0, fill: 0, i0: 1, c1: 0, c2: 0, i1: 0, i2: 0, i3: 0, i4: 0, v1: 0, v2: 0, n2: 0,
    reg: 0, alias: 0, k1: 0, k2: 0,
    x3: Q1, b3: 0, fs: 1, t3: 0, tc: 0, tg: 0, gate: 0, cf: 0, og: 0,
    x1: Q2, y1: 0, f1: 1, m1: 0, b1: 0, t1: 0, dw: 0, xm: M0,
  }
  if (n >= 1) Object.assign(c, { fill: 1, c1: 1 })
  if (n >= 2) Object.assign(c, { fill: 2, c2: 1 })
  if (n >= 3) Object.assign(c, { fill: 3, i0: 0, i1: 1, v1: 1, t3: 1, tc: 1, b3: 1, gate: 1, x3: P })
  if (n >= 4) Object.assign(c, { fill: 4, i1: 0, i2: 1, reg: 1, alias: 1, cf: 1, og: 1, tc: 0, tg: 1, gate: 0 })
  if (n >= 5) Object.assign(c, { fill: MAIN, i2: 0, i3: 1, k1: 1, k2: 1 })
  if (n >= 6) Object.assign(c, { i3: 0, i1: 1, n2: 1, v2: 1, fs: -1, t1: 1, x1: Q1 }, props.later.refused ? { x1: F1, y1: 1, f1: -1, m1: 1, b1: 1 } : {})
  if (n >= 7) Object.assign(c, { i1: 0, i4: 1, xm: M1, dw: 1 })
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
    { k: 'tc', to: 1, at: 260, dur: 420 },
    { k: 't3', to: 1, at: 300, dur: 420 },
    { k: 'v1', to: 1, at: 620, dur: 420 },
    { k: 'b3', to: 1, at: 620, dur: 700, ease: linear },
    { k: 'gate', to: 1, at: 1000, dur: 380, ease: outCubic },
    { k: 'x3', to: P, at: 1150, dur: 1150, ease: inOutCubic },
  ],
  4: [
    ...step('i1', 'i2', 4),
    { k: 'gate', to: 0, at: 0, dur: 420, ease: inOutCubic },
    { k: 'reg', to: 1, at: 480, dur: 450, ease: linear },
    { k: 'tc', to: 0, at: 300, dur: 400 },
    { k: 'alias', to: 1, at: 950, dur: 650, ease: inOutCubic },
    { k: 'cf', to: 1, at: 950, dur: 900, ease: inOutCubic },
    { k: 'og', to: 1, at: 1450, dur: 900, ease: inOutCubic },
    { k: 'tg', to: 1, at: 2000, dur: 400 },
  ],
  5: [
    ...step('i2', 'i3', MAIN),
    { k: 'k1', to: 1, at: 720, dur: 500, ease: linear },
    { k: 'k2', to: 1, at: 900, dur: 1100, ease: linear },
  ],
  6: [
    // the gate card comes back for the later run: its label changes while the card is hidden
    { k: 'i3', to: 0, at: 0, dur: 280 },
    { k: 'n2', to: 1, at: 0, dur: 0 },
    { k: 'i1', to: 1, at: 360, dur: 420 },
    { k: 'fs', to: -1, at: 0, dur: 600, ease: inOutSine },
    { k: 'x1', to: Q1, at: 0, dur: 650, ease: inOutCubic },
    { k: 't1', to: 1, at: 450, dur: 400 },
    { k: 'v2', to: 1, at: 820, dur: 420 },
    // the refusal, only once the later run is measured and refused it
    ...(props.later.refused
      ? [
          { k: 'm1', to: 1, at: 800, dur: 420, ease: outCubic },
          { k: 'b1', to: 1, at: 800, dur: 700, ease: linear },
          { k: 'f1', to: -1, at: 1150, dur: 300, ease: inOutSine },
          { k: 'x1', to: F1, at: 1250, dur: 1100, ease: inOutCubic },
          { k: 'y1', to: 1, at: 1250, dur: 700, ease: inOutCubic },
        ]
      : []),
  ] as Seg[],
  7: [
    { k: 'i1', to: 0, at: 0, dur: 280 },
    { k: 'i4', to: 1, at: 300, dur: 420 },
    { k: 'xm', to: M1, at: 0, dur: 1600, ease: inOutCubic },
    { k: 'dw', to: 1, at: 300, dur: 600 },
  ],
}
// on entry the camera comes down the road and the herd walks up to the gate; only the first
// step is lit
const entry = {
  from: { pan: -150 },
  segs: [{ k: 'pan', to: 0, at: 0, dur: 1300, ease: outCubic }] as Seg[],
}
const { ch, fade, clicks } = useBeats({ target, beats, entry })
const now = computed(() => NOW[Math.max(0, Math.min(NOW.length - 1, clicks.value))])

// ---------- the trail, drawn ----------
const fillX = computed(() => sx(0) + (sx(1) - sx(0)) * Math.max(0, Math.min(MAIN, ch.fill)))
const reached = (i: number) => ch.fill >= i - 0.02
const stateOf = (i: number) => {
  if (!reached(i)) return 'todo'
  return now.value.includes(i) ? 'now' : 'done'
}

// ---------- the cards ----------
type CardId = 'i0' | 'i1' | 'i2' | 'i3' | 'i4'
const CARDS: Record<CardId, { left: number; width: number; stems: number[]; shows: number[] }> = {
  i0: { left: 72, width: 560, stems: [0, 1, 2], shows: [0, 1, 2] },
  i1: { left: Math.min(sx(3) - 465, 1208 - 930), width: 930, stems: [3], shows: [3, 6] },
  i2: { left: Math.min(sx(4) - 380, 1208 - 860), width: 860, stems: [4], shows: [4] },
  i3: { left: 1208 - 780, width: 780, stems: [5], shows: [5] },
  i4: { left: 72, width: 1136, stems: [], shows: [7] },
}
// a card that comes in arrives from the right; a card that goes leaves to the left
const dirOf = (id: CardId) => (CARDS[id].shows.includes(clicks.value) ? 1 : -1)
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
const on = (v: number) => ({ opacity: v, visibility: v > 0.001 ? ('visible' as const) : ('hidden' as const) })
// the intro card: the column (and stem) of step i shows once its step is reached
const colOn = (i: number) => (i === 0 ? 1 : i === 1 ? ch.c1 : ch.c2)
// a column's words come in once the card has grown under them
const colText = (i: number) => (i === 0 ? 1 : part(colOn(i), 0.45, 1))
// the gate card's two runs share one place: the first run's label and verdict, then the later
// run's (its label at once, its verdict once the next model has been tested)
const runsOn = computed(() => [ch.v1 * (1 - ch.n2), ch.n2])
const verdicts = computed(() => [ch.v1 * (1 - ch.n2), ch.v2])

// ---------- the registry: v4 is in use with no label; v5 comes in, then the label is set on it ----------
const regIn = computed(() => part(ch.reg, 0, 0.8))
const aliasIn = computed(() => outCubic(ch.alias))

// ---------- the outputs: each check ticks in turn ----------
const tickOf = (row: number, i: number) => {
  const v = row === 0 ? ch.k1 : ch.k2
  const n = props.outputs[row].checks.length
  return outCubic(part(v, i / n, (i + 1) / n))
}

// ---------- the stage ----------
const view = computed(() => ({ x: X0 + ch.pan, w: VIEW_W }))
const walk = (x: number) => x + ch.pan * 1.5
const lane = (y: number) => GY + (BACK - GY) * y
const mark = (m: number) => ({ '--pa-mark': `color-mix(in srgb, var(--red) ${Math.round(m * 100)}%, var(--pa-hole))` })
// the old champion pales as it steps back: its ink goes from full to about a quarter
const pale = (p: number) => {
  const c = `color-mix(in srgb, var(--ink) ${Math.round(100 - 76 * p)}%, var(--paper))`
  return { '--pa-ink': c, '--pa-red': c, '--pa-crown': c }
}
const cow1 = computed(() => ({ x: walk(ch.x1), y: lane(ch.y1) }))
const stu = computed(() => ({ x: walk(ch.x3), y: GY }))
const old = computed(() => ({ x: C0 + (CB - C0) * ch.og, y: lane(ch.og) }))
const figures = computed<Fig[]>(() => {
  // a cow further back is drawn first, so the cows on the road pass in front of it
  const list: (Fig & { z: number })[] = [
    { n: 'cowLr', x: cow1.value.x, y: cow1.value.y, face: ch.f1, style: mark(ch.m1), z: ch.y1 },
    { n: 'cowQ0', x: old.value.x, y: old.value.y, face: -1 + 2 * inOutSine(part(ch.og, 0.15, 0.85)), style: pale(ch.og), z: ch.og },
    { n: 'cowS1', x: stu.value.x, y: GY, face: ch.fs, z: 0 },
  ]
  list.sort((a, b) => b.z - a.z)
  // the person comes in from the village on the last click, facing the version before
  return [...list, { n: 'manLead', x: ch.xm, y: GY, face: -1 }]
})
// The crown: the queen's crown sits on the champion's head (facing left), then flies over to
// our student's head (facing right), turning once in the air, and settles with a small bounce.
// Once it has landed it turns with our student, when the new champion faces the gate.
// A head, in band units, for a cow whose middle is x and which faces f (1 right, -1 left).
const head = (x: number, f: number) => ({ x: x + f * K * 34, y: GY - K * 60 })
const CROWN = 1.15 // the crown a little larger than on the cover, so it reads apart from the horns
const crownT = computed(() => {
  const a = head(C0, -1)
  const b = head(stu.value.x, ch.cf < 1 ? 1 : ch.fs)
  const t = ch.cf
  const x = a.x + (b.x - a.x) * t
  const y = a.y + (b.y - a.y) * t - 36 * Math.sin(Math.PI * t)
  const turn = t < 1 ? -Math.cos(Math.PI * t) : ch.fs
  const f = Math.abs(turn) < 0.06 ? 0.06 * Math.sign(turn || 1) : turn
  const s = CROWN * (1 + 0.14 * Math.sin(Math.PI * part(t, 0.78, 1)))
  return `translate(${x.toFixed(1)} ${y.toFixed(1)}) scale(${(f * K * s).toFixed(3)} ${(K * s).toFixed(3)}) translate(-86 60)`
})
// the version before has a one-line label and no badge: it sits lower, just over the pale cow's
// back, so it stays under the crest of the far hill
const labelBottom = (y: number) => y - HEAD_Y - BADGE_R - 8
// our student's role over its tag: new model, then champion once the crown has landed (the
// first word goes before the second comes, so they never print over each other); the crown
// then takes the place of the check over its head
const crowned = computed(() => part(ch.cf, 0.75, 1))
const uncrowned = computed(() => 1 - part(ch.cf, 0.5, 0.7))
</script>

<template>
  <div class="wf" :style="{ opacity: fade }">
    <!-- the trail, from the data to the app in the browser -->
    <svg class="trail" width="1280" height="260" aria-hidden="true">
      <line :x1="sx(0)" :y1="TRAIL_Y" :x2="sx(MAIN)" :y2="TRAIL_Y" class="track" />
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

    <!-- 0, 1, 2: data, training, tracking -->
    <div class="card intro" :style="{ ...cardStyle('i0'), width: introW.toFixed(1) + 'px', gridTemplateColumns: `repeat(3, ${INTRO_COL.toFixed(2)}px)` }">
      <span v-for="i in CARDS.i0.stems" :key="i" class="stem" :style="{ left: stemLeft('i0', i), ...on(colOn(i)) }" />
      <div v-for="(c, i) in intro" :key="i" class="icol" :style="{ ...on(colText(i)), transform: `translateY(${((1 - colText(i)) * 8).toFixed(1)}px)` }">
        <p class="iline">{{ c.line }}</p>
        <span class="mono chip">{{ c.chip }}</span>
      </div>
    </div>

    <!-- 3, 4: the gate, a duel with the champion -->
    <div class="card gate" :style="cardStyle('i1')">
      <span class="stem" :style="{ left: stemLeft('i1', 3) }" />
      <div class="gcol count">
        <div class="nrow"><span class="figure-num n">{{ testset.count }}</span><span class="u">{{ testset.unit }}</span></div>
        <p class="l">{{ testset.line }}</p>
      </div>
      <div class="gcol rule">
        <div class="ehead">
          <span class="eyebrow ink">{{ duel.title }}</span>
          <span class="runs">
            <span v-for="(r, i) in duel.runs" :key="i" class="eyebrow ink run" :style="on(runsOn[i])">{{ r }}</span>
          </span>
        </div>
        <p class="rtext">{{ duel.rule }}</p>
        <div class="verdicts">
          <!-- the first run passed (a check), the later run was refused (a red cross) -->
          <template v-for="(v, i) in duel.verdicts" :key="i">
            <p v-if="v" class="verdict" :class="{ bad: i === 1 && later.refused }" :style="on(verdicts[i])">
              <svg width="20" height="20" viewBox="0 0 14 14" aria-hidden="true">
                <path v-if="i === 1 && later.refused" d="M3.4 3.4l7.2 7.2M10.6 3.4l-7.2 7.2" />
                <path v-else d="M2 7.6l3.3 3.2L12.2 3.4" />
              </svg>
              <span>{{ v }}</span>
            </p>
            <p v-else class="verdict" :style="on(verdicts[i])"><span class="todo-chip">{{ todo }}</span></p>
          </template>
        </div>
      </div>
    </div>

    <!-- 5: the registry moves the champion label -->
    <div class="card reg" :style="cardStyle('i2')">
      <span class="stem" :style="{ left: stemLeft('i2', 4) }" />
      <div class="eyebrow">{{ registry.title }}</div>
      <div class="rrow">
        <span class="mono rname">{{ registry.model }}</span>
        <span class="versions">
          <span class="mono vchip" :class="{ off: ch.alias > 0.5 }">{{ registry.from }}</span>
          <span class="mono vchip" :class="{ off: ch.alias <= 0.5 }" :style="{ ...on(regIn), transform: `scale(${(1.25 - 0.25 * regIn).toFixed(3)})` }">{{ registry.to }}</span>
          <span class="mono inuse" :style="on(1 - aliasIn)">{{ registry.inUse }}</span>
          <span class="mono alias" :style="{ ...on(aliasIn), transform: `scale(${(1.2 - 0.2 * aliasIn).toFixed(3)})` }">{{ registry.alias }}</span>
        </span>
      </div>
      <p class="rline">{{ registry.line }}</p>
    </div>

    <!-- 6: the two outputs -->
    <div class="card out" :style="cardStyle('i3')">
      <span v-for="i in CARDS.i3.stems" :key="i" class="stem" :style="{ left: stemLeft('i3', i) }" />
      <div v-for="(o, r) in outputs" :key="r" class="orow">
        <div class="ohead"><span class="eyebrow">{{ o.title }}</span><span v-if="o.chip" class="mono ochip">{{ o.chip }}</span></div>
        <div class="checks">
          <span v-for="(c, i) in o.checks" :key="i" class="check">
            <span>{{ c }}</span>
            <svg class="tick" width="18" height="18" viewBox="0 0 14 14" aria-hidden="true"><path d="M2 7.6l3.3 3.2L12.2 3.4" pathLength="1" :style="{ strokeDashoffset: 1 - tickOf(r, i) }" /></svg>
          </span>
        </div>
      </div>
    </div>

    <!-- 7: who decides what -->
    <div class="card people" :style="cardStyle('i4')">
      <div v-for="(p, i) in people" :key="i" class="pcol">
        <div class="eyebrow ink">{{ p.title }}</div>
        <p class="ptext">{{ p.text }}</p>
      </div>
    </div>

    <!-- the stage: the gate of the pasture -->
    <div class="stage">
      <PoyaBand :view="view" :top="TOP" :figures="figures" :gate="ch.gate" :border="false" label="The gate of the pasture: the champion waits behind it; our student, sent again, hides as many values, walks through and takes the crown; the old champion pales and steps back as the previous version; the next model comes to the gate; at the end a person comes to the previous version">
        <use href="#pb-crQ" :transform="crownT" stroke="var(--pa-hole)" stroke-width="2" stroke-linejoin="round" />
        <use href="#pb-crQ" :transform="crownT" />
        <ArtBadge :x="cow1.x" :y="cow1.y - HEAD_Y" kind="cross" colour="var(--red)" :v="ch.b1" :r="BADGE_R" />
        <g :opacity="1 - crowned"><ArtBadge :x="stu.x" :y="GY - HEAD_Y" kind="check" :v="ch.b3" :r="BADGE_R" /></g>
        <template #labels="{ px, py }">
          <div class="tag" :class="{ refused: later.refused }" :style="{ left: px(cow1.x) + 'px', top: py(labelBottom(cow1.y)) + 'px', ...on(ch.t1 * (1 - 0.6 * ch.dw)) }">
            <div class="role">{{ roles.challenger }}</div>
            <div class="name">{{ later.label }}</div>
            <div v-if="later.value" class="val">{{ later.value }}</div>
            <div v-else class="val"><span class="todo-chip">{{ todo }}</span></div>
          </div>
          <div class="tag" :style="{ left: px(old.x) + 'px', top: py(labelBottom(old.y)) + 'px', ...on(ch.tc) }">
            <div class="role ink">{{ roles.champion }}</div>
            <div class="name">{{ champion.label }}</div>
            <div class="val">{{ champion.value }}</div>
          </div>
          <div class="tag before" :style="{ left: px(old.x) + 'px', top: py(labelBottom(old.y) + 40) + 'px', ...on(ch.tg) }">
            <div class="name">{{ roles.before }}</div>
          </div>
          <div class="tag" :style="{ left: px(stu.x) + 'px', top: py(labelBottom(GY)) + 'px', ...on(ch.t3) }">
            <div class="roles">
              <div class="role" :style="{ opacity: uncrowned }">{{ roles.again }}</div>
              <div class="role ink" :style="{ opacity: crowned }">{{ roles.champion }}</div>
            </div>
            <div class="name">{{ student.label }}</div>
            <div class="val">{{ student.value }}</div>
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
.trail {
  position: absolute;
  left: 0;
  top: 0;
  overflow: visible;
}
.track {
  fill: none;
  stroke: var(--hair);
  stroke-width: 2;
}
.fill {
  fill: none;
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
/* a real identifier: a hash, a run */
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

/* 3, 4: the gate */
.gate {
  display: grid;
  grid-template-columns: 190px 1fr;
  column-gap: 20px;
  padding-left: 16px;
  padding-right: 16px;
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
.ehead {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 16px;
}
.runs {
  display: grid;
  justify-items: end;
}
.runs > * {
  grid-area: 1 / 1;
}
/* which run a duel comes from: a little larger than an eyebrow */
.eyebrow.run {
  font-size: 16px;
  letter-spacing: 0.1em;
  white-space: nowrap;
}
.rtext {
  margin-top: 5px;
  font-size: 20px;
  line-height: 1.34;
  color: var(--ink);
}
.verdicts {
  display: grid;
  margin-top: 7px;
}
.verdict {
  grid-area: 1 / 1;
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 20px;
  line-height: 1.3;
  color: var(--ink);
}
.verdict svg {
  flex: none;
}
.verdict svg path {
  fill: none;
  stroke: currentColor;
  stroke-width: 2;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.verdict.bad {
  color: var(--red);
}

/* 5: the registry */
.rrow {
  display: flex;
  align-items: flex-start;
  gap: 16px;
  margin-top: 8px;
  height: 58px;
}
.rname {
  font-size: 18px;
  line-height: 28px;
  color: var(--ink);
}
.versions {
  position: relative;
  display: flex;
  gap: 8px;
}
.vchip {
  width: 44px;
  text-align: center;
  font-size: 17px;
  line-height: 26px;
  color: var(--ink);
  border: 1.5px solid var(--ink);
  border-radius: 4px;
  transition: color 0.3s, border-color 0.3s;
}
.vchip.off {
  color: var(--muted-2);
  border-color: var(--hair);
}
/* under v4, before the label exists: the version in use */
.inuse {
  position: absolute;
  left: 22px;
  top: 34px;
  margin-left: -44px;
  width: 88px;
  text-align: center;
  font-size: 15px;
  line-height: 22px;
  color: var(--muted);
}
/* the MLflow alias: an ink tag under the version it names (v5), with a notch pointing up at it */
.alias {
  position: absolute;
  left: 74px;
  top: 34px;
  margin-left: -44px;
  width: 88px;
  text-align: center;
  font-size: 15px;
  line-height: 22px;
  color: var(--paper);
  background: var(--ink);
  border-radius: 3px;
}
.alias::before {
  content: '';
  position: absolute;
  left: 50%;
  top: -5px;
  margin-left: -5px;
  border: 5px solid transparent;
  border-top: 0;
  border-bottom-color: var(--ink);
}
.rline {
  margin-top: 6px;
  font-size: 18px;
  line-height: 1.32;
  color: var(--ink);
}

/* 6: the two outputs, one row each */
.out {
  padding-top: 11px;
  padding-bottom: 11px;
}
.ohead {
  display: flex;
  align-items: baseline;
  gap: 12px;
}
.ochip {
  font-size: 16px;
  color: var(--ink);
}
.orow + .orow {
  margin-top: 7px;
  padding-top: 6px;
  border-top: 1px solid var(--hair);
}
.checks {
  display: flex;
  flex-wrap: wrap;
  column-gap: 22px;
  row-gap: 0;
  margin-top: 1px;
}
.check {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 18px;
  line-height: 1.32;
  color: var(--ink);
  white-space: nowrap;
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

/* 7: who decides what, three columns under the whole trail; the code column, the longest, is
   wider, so no column runs past three lines and the card stays clear of the tags below */
.people {
  display: grid;
  grid-template-columns: 1fr 1.45fr 1fr;
  column-gap: 40px;
}
.pcol + .pcol {
  padding-left: 20px;
  margin-left: -20px;
  border-left: 1px solid var(--hair);
}
.ptext {
  margin-top: 5px;
  font-size: 20px;
  line-height: 1.34;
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
.tag .role {
  text-shadow:
    0 0 2px var(--paper),
    0 0 3px var(--paper),
    0 0 5px var(--paper),
    0 0 8px var(--paper);
}
/* the role over a cow (new model, champion): the largest line of a tag */
.tag .role {
  font-family: var(--sans);
  font-size: 20px;
  font-weight: 500;
  line-height: 1.2;
  color: var(--muted);
}
.tag .role.ink {
  color: var(--ink);
}
.roles {
  display: grid;
}
.roles > * {
  grid-area: 1 / 1;
}
.name {
  font-size: 18px;
  line-height: 1.25;
  color: var(--muted);
}
.before .name {
  color: var(--muted);
}
.val {
  margin-top: 2px;
  font-family: var(--sans);
  font-weight: 500;
  font-stretch: var(--fig-stretch);
  font-variant-numeric: lining-nums tabular-nums;
  font-size: 25px;
  line-height: 1.12;
  color: var(--ink);
}
.refused .val {
  color: var(--red);
}
</style>
