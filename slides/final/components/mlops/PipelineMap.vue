<script setup lang="ts">
// The whole MLOps pipeline of the project on one still page (pages/appendix-architecture.md).
// Three columns, read left to right, each from top to bottom:
//   1 Train     DVC keeps the data, Vertex AI trains the teacher then the student, MLflow logs
//   2 Release   the release workflow on GitHub Actions: ONNX, int8, the gate, then publication
//   3 In use    Firebase Hosting, your browser, our backend with Gemini, and Sentry
// and the code road along the foot of the first two columns. It ends in the same site and
// backend, and it starts the gate again when the browser engine changed. A badge marks each
// step a person starts; everything else runs by itself. Red marks only the gate's refusal.
// No clicks and no motion: the page prints as one PDF page and nothing depends on an animation.
// Words and numbers come in as props from the page.
type Card = { name: string; lines: string[]; person?: string }
type Head = { title: string; where: string }
type Station = { name: string; lines: string[]; person?: boolean }
const props = defineProps<{
  heads: Head[] // Train, Release, In use
  dvc: Card
  training: Card
  mlflow: Card
  release: { name: string; person: string; steps: string[]; gate: number; checks: string[]; refused: string }
  hosting: Card
  browser: Card
  backend: Card
  gemini: Card
  sentry: Card
  code: { title: string; stations: Station[]; regate: string[] }
  legend: string
  labels: { testSet: string; student: string; logs: string; model: string; files: string; masked: string; times: string; errors: string }
}>()

// ---------- the grid, in slide px (1280 x 720) ----------
type Box = { x: number; y: number; w: number; h: number }
const COLS = [
  { x: 72, w: 220 }, // 1 train
  { x: 356, w: 376 }, // 2 release
  { x: 788, w: 420 }, // 3 in use
]
const [CA, CB, CC] = COLS
const HEAD_Y = 152 // top of the column heads
const TOP = 198 // top of the first cards
const B: Record<string, Box> = {
  dvc: { x: CA.x, y: TOP, w: CA.w, h: 80 },
  training: { x: CA.x, y: 304, w: CA.w, h: 108 },
  mlflow: { x: CA.x, y: 438, w: CA.w, h: 104 },
  release: { x: CB.x, y: TOP, w: CB.w, h: 314 },
  hosting: { x: CC.x, y: TOP, w: CC.w, h: 58 },
  browser: { x: CC.x, y: 286, w: CC.w, h: 112 },
  backend: { x: CC.x, y: 430, w: 204, h: 62 },
  gemini: { x: CC.x + 240, y: 430, w: CC.w - 240, h: 62 },
  sentry: { x: CC.x, y: 526, w: CC.w, h: 84 },
}
const A_MID = CA.x + CA.w / 2
const R = (b: Box) => b.x + b.w
const Bm = (b: Box) => b.y + b.h
const mid = (b: Box) => b.y + b.h / 2
const box = (b: Box) => ({ left: b.x + 'px', top: b.y + 'px', width: b.w + 'px', height: b.h + 'px' })

// column 3: the files and the masked text go down one lane, the times down another
const LANE_TEXT = CC.x + 42
const LANE_TIME = R(B.backend) - 28
// the code road: one line along the foot of columns 1 and 2 with its stations, then a trunk
// that climbs the gutter to the backend and the site
const ROAD_Y = 590
const ROAD_X0 = 84
const TRUNK_X = (R(B.release) + CC.x) / 2
const STATION_X = [100, 268, 446]
const DEPLOY_X = STATION_X[2]

// ---------- arrows ----------
type P = [number, number]
const RADIUS = 8
function pathOf(pts: P[]) {
  let d = `M ${pts[0][0]} ${pts[0][1]}`
  for (let i = 1; i < pts.length; i++) {
    const [x, y] = pts[i]
    if (i === pts.length - 1) {
      d += ` L ${x} ${y}`
      break
    }
    const [px, py] = pts[i - 1]
    const [nx, ny] = pts[i + 1]
    const r = Math.min(RADIUS, Math.hypot(x - px, y - py) / 2, Math.hypot(nx - x, ny - y) / 2)
    const ax = x - Math.sign(x - px) * r, ay = y - Math.sign(y - py) * r
    const bx = x + Math.sign(nx - x) * r, by = y + Math.sign(ny - y) * r
    d += ` L ${ax} ${ay} Q ${x} ${y} ${bx} ${by}`
  }
  return d
}
// an arrowhead at the end of a route (or at its start), pointing along its last run
function headOf(pts: P[], atStart = false) {
  const [a, b] = atStart ? [pts[1], pts[0]] : [pts[pts.length - 2], pts[pts.length - 1]]
  const dx = Math.sign(b[0] - a[0]), dy = Math.sign(b[1] - a[1])
  const L = 9, H = 4.6
  const bx = b[0] - dx * L, by = b[1] - dy * L
  return `M ${b[0]} ${b[1]} L ${bx - dy * H} ${by + dx * H} L ${bx + dy * H} ${by - dx * H} Z`
}
type Arrow = { pts: P[]; back?: boolean; dashed?: boolean }
const ARROWS: Arrow[] = [
  // 1 train: the data to the job, the run to MLflow, the test set and the student to the release
  { pts: [[A_MID, Bm(B.dvc)], [A_MID, B.training.y]] },
  { pts: [[A_MID, Bm(B.training)], [A_MID, B.mlflow.y]] },
  { pts: [[R(B.dvc), mid(B.dvc)], [B.release.x, mid(B.dvc)]] },
  { pts: [[R(B.training), mid(B.training)], [B.release.x, mid(B.training)]] },
  // 2 the release reads the champion in MLflow and writes the new one; it deploys the site
  { pts: [[B.release.x, mid(B.mlflow)], [R(B.mlflow), mid(B.mlflow)]], back: true },
  { pts: [[R(B.release), B.hosting.y + 18], [B.hosting.x, B.hosting.y + 18]] },
  // 3 in use
  { pts: [[LANE_TEXT, Bm(B.hosting)], [LANE_TEXT, B.browser.y]] },
  { pts: [[LANE_TEXT, Bm(B.browser)], [LANE_TEXT, B.backend.y]], back: true },
  { pts: [[LANE_TIME, Bm(B.browser)], [LANE_TIME, B.backend.y]] },
  { pts: [[R(B.backend), mid(B.backend)], [B.gemini.x, mid(B.gemini)]], back: true },
  { pts: [[LANE_TIME, Bm(B.backend)], [LANE_TIME, B.sentry.y]] },
  // the code road, and its trunk up to the backend and the site
  { pts: [[ROAD_X0, ROAD_Y], [TRUNK_X, ROAD_Y], [TRUNK_X, B.hosting.y + 40], [B.hosting.x, B.hosting.y + 40]] },
  { pts: [[TRUNK_X, ROAD_Y - 40], [TRUNK_X, mid(B.backend)], [B.backend.x, mid(B.backend)]] },
  // the gate again, which the code deployment starts by itself
  { pts: [[DEPLOY_X, ROAD_Y - 11], [DEPLOY_X, Bm(B.release)]], dashed: true },
]
const DRAWN = ARROWS.map((a) => ({
  d: pathOf(a.pts),
  head: headOf(a.pts),
  tail: a.back ? headOf(a.pts, true) : '',
  dashed: !!a.dashed,
}))

// the words on the arrows: where they sit and the side they grow from (c centred, l rightwards)
type At = { x: number; y: number; side: 'c' | 'l'; text: string }
const LABELS = (): At[] => [
  { x: (R(B.dvc) + B.release.x) / 2, y: mid(B.dvc) - 13, side: 'c', text: props.labels.testSet },
  { x: (R(B.training) + B.release.x) / 2, y: mid(B.training) - 13, side: 'c', text: props.labels.student },
  { x: A_MID + 10, y: (Bm(B.training) + B.mlflow.y) / 2, side: 'l', text: props.labels.logs },
  { x: (R(B.release) + B.hosting.x) / 2, y: B.hosting.y + 4, side: 'c', text: props.labels.model },
  { x: LANE_TEXT + 10, y: (Bm(B.hosting) + B.browser.y) / 2, side: 'l', text: props.labels.files },
  { x: LANE_TEXT + 10, y: (Bm(B.browser) + B.backend.y) / 2, side: 'l', text: props.labels.masked },
  { x: LANE_TIME + 10, y: (Bm(B.browser) + B.backend.y) / 2, side: 'l', text: props.labels.times },
  { x: LANE_TIME + 10, y: (Bm(B.backend) + B.sentry.y) / 2, side: 'l', text: props.labels.errors },
]
// the person glyph of a badge
const PERSON = 'M7 1.3a2.9 2.9 0 1 1 0 5.8a2.9 2.9 0 1 1 0-5.8ZM1.6 13.4C1.9 9.9 4.2 8.3 7 8.3S12.1 9.9 12.4 13.4Z'
</script>

<template>
  <div class="pmap">
    <!-- the column heads -->
    <div v-for="(h, i) in heads" :key="h.title" class="head" :style="{ left: COLS[i].x + 'px', top: HEAD_Y + 'px', width: COLS[i].w + 'px' }">
      <span class="num mono">{{ i + 1 }}</span>
      <span class="title">{{ h.title }}</span>
      <span class="where">{{ h.where }}</span>
    </div>

    <!-- the arrows, under the cards -->
    <svg class="wires" width="1280" height="720" viewBox="0 0 1280 720" aria-hidden="true">
      <g v-for="(a, i) in DRAWN" :key="i" :class="{ dashed: a.dashed }">
        <path :d="a.d" class="line" />
        <path :d="a.head" class="tip" />
        <path v-if="a.tail" :d="a.tail" class="tip" />
      </g>
      <template v-for="(s, i) in code.stations" :key="s.name">
        <circle v-if="!s.person" :cx="STATION_X[i]" :cy="ROAD_Y" r="6.5" class="stop" />
        <g v-else :transform="`translate(${STATION_X[i]} ${ROAD_Y})`">
          <circle r="12" class="badge-dot" />
          <path :d="PERSON" transform="translate(-6.3 -7) scale(0.9)" class="badge-glyph" />
        </g>
      </template>
    </svg>

    <!-- 1 train -->
    <div class="card" :style="box(B.dvc)">
      <div class="name">{{ dvc.name }}</div>
      <div v-for="l in dvc.lines" :key="l" class="line">{{ l }}</div>
    </div>
    <div class="card" :style="box(B.training)">
      <div class="name">{{ training.name }}</div>
      <div v-if="training.person" class="person">
        <svg class="badge" width="20" height="20" viewBox="-10 -10 20 20" aria-hidden="true"><circle r="10" /><path :d="PERSON" transform="translate(-5.6 -6.2) scale(0.8)" /></svg>{{ training.person }}
      </div>
      <div v-for="l in training.lines" :key="l" class="line">{{ l }}</div>
    </div>
    <div class="card" :style="box(B.mlflow)">
      <div class="name">{{ mlflow.name }}</div>
      <div v-for="l in mlflow.lines" :key="l" class="line">{{ l }}</div>
    </div>

    <!-- 2 the release workflow -->
    <div class="card release" :style="box(B.release)">
      <div class="rhead">
        <span class="name">{{ release.name }}</span>
        <span class="person">
          <svg class="badge" width="20" height="20" viewBox="-10 -10 20 20" aria-hidden="true"><circle r="10" /><path :d="PERSON" transform="translate(-5.6 -6.2) scale(0.8)" /></svg>{{ release.person }}
        </span>
      </div>
      <ol class="steps">
        <template v-for="(s, i) in release.steps" :key="s">
          <li :class="{ gate: i + 1 === release.gate }"><span class="n mono">{{ i + 1 }}</span><span>{{ s }}</span></li>
          <li v-if="i + 1 === release.gate" class="checks">
            <div v-for="c in release.checks" :key="c" class="check">
              <svg width="16" height="16" viewBox="-8 -8 16 16" aria-hidden="true"><rect x="-6.5" y="-6.5" width="13" height="13" rx="2" /><path d="M-3.6 0.2L-1.1 2.7L3.8 -2.6" /></svg>
              <span>{{ c }}</span>
            </div>
            <div class="refused">
              <svg width="16" height="16" viewBox="-8 -8 16 16" aria-hidden="true"><path d="M-4 -4L4 4M4 -4L-4 4" /></svg>
              <span>{{ release.refused }}</span>
            </div>
          </li>
        </template>
      </ol>
    </div>

    <!-- 3 in use -->
    <div class="card" :style="box(B.hosting)">
      <div class="name">{{ hosting.name }}</div>
      <div v-for="l in hosting.lines" :key="l" class="line">{{ l }}</div>
    </div>
    <div class="card" :style="box(B.browser)">
      <div class="rhead">
        <span class="name">{{ browser.name }}</span>
        <span v-if="browser.person" class="person">
          <svg class="badge" width="20" height="20" viewBox="-10 -10 20 20" aria-hidden="true"><circle r="10" /><path :d="PERSON" transform="translate(-5.6 -6.2) scale(0.8)" /></svg>{{ browser.person }}
        </span>
      </div>
      <div v-for="l in browser.lines" :key="l" class="line">{{ l }}</div>
    </div>
    <div v-for="k in (['backend', 'gemini', 'sentry'] as const)" :key="k" class="card" :style="box(B[k])">
      <div class="name">{{ props[k].name }}</div>
      <div v-for="l in props[k].lines" :key="l" class="line">{{ l }}</div>
    </div>

    <!-- the code road -->
    <div class="road-title eyebrow" :style="{ left: CA.x + 'px', top: ROAD_Y - 36 + 'px' }">{{ code.title }}</div>
    <div v-for="(s, i) in code.stations" :key="s.name" class="station" :style="{ left: STATION_X[i] - 14 + 'px', top: ROAD_Y + 16 + 'px', width: (i === code.stations.length - 1 ? TRUNK_X - STATION_X[i] : STATION_X[i + 1] - STATION_X[i]) + 'px' }">
      <div class="name">{{ s.name }}</div>
      <div v-for="l in s.lines" :key="l" class="line">{{ l }}</div>
    </div>
    <div class="regate" :style="{ left: DEPLOY_X + 12 + 'px', top: (Bm(B.release) + ROAD_Y) / 2 - 22 + 'px' }">
      <div v-for="l in code.regate" :key="l">{{ l }}</div>
    </div>

    <!-- the key to the badges -->
    <div class="key" :style="{ left: CC.x + 'px', top: Bm(B.sentry) + 16 + 'px' }">
      <svg class="badge" width="20" height="20" viewBox="-10 -10 20 20" aria-hidden="true"><circle r="10" /><path :d="PERSON" transform="translate(-5.6 -6.2) scale(0.8)" /></svg>{{ legend }}
    </div>

    <!-- the words on the arrows -->
    <span v-for="l in LABELS()" :key="l.text" class="label" :class="l.side" :style="{ left: l.x + 'px', top: l.y + 'px' }">{{ l.text }}</span>
  </div>
</template>

<style scoped>
.pmap {
  position: absolute;
  inset: 0;
  pointer-events: none;
}
.mono {
  font-family: var(--mono);
}

/* the column heads: number, title and where it runs, over an ink rule */
.head {
  position: absolute;
  display: flex;
  align-items: center;
  gap: 10px;
  padding-bottom: 8px;
  border-bottom: 1px solid var(--ink);
}
.head .num {
  display: grid;
  place-items: center;
  width: 24px;
  height: 24px;
  border-radius: 50%;
  background: var(--ink);
  color: var(--paper);
  font-size: 13px;
}
.head .title {
  font-size: 22px;
  font-weight: 500;
  letter-spacing: -0.01em;
}
.head .where {
  margin-left: auto;
  font-family: var(--mono);
  font-size: 12px;
  letter-spacing: 0.14em;
  text-transform: uppercase;
  color: var(--muted-2);
}

/* the arrows */
.wires {
  position: absolute;
  left: 0;
  top: 0;
  overflow: visible;
}
.line {
  fill: none;
  stroke: var(--ink);
  stroke-width: 1.6;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.dashed .line {
  stroke-dasharray: 4 4;
  stroke-linecap: butt;
}
.tip {
  fill: var(--ink);
}
.stop {
  fill: var(--ink);
  stroke: var(--paper);
  stroke-width: 2.5;
}
.badge-dot {
  fill: var(--ink);
  stroke: var(--paper);
  stroke-width: 2.5;
}
.badge-glyph {
  fill: var(--paper);
}

/* a card: the name, then a few short lines */
.card {
  position: absolute;
  box-sizing: border-box;
  padding: 9px 14px 10px;
  background: var(--card);
  border: 1px solid var(--hair);
  border-radius: 10px;
  box-shadow:
    0 1px 0 rgba(22, 22, 22, 0.04),
    0 14px 28px -22px rgba(22, 22, 22, 0.4);
}
.card .name {
  font-size: 19px;
  font-weight: 500;
  line-height: 1.2;
  letter-spacing: -0.01em;
}
.card .line {
  font-size: 16px;
  line-height: 1.3;
  color: var(--muted);
}
.card .name + .line,
.card .person + .line,
.card .rhead + .line {
  margin-top: 2px;
}
.rhead {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.person {
  display: flex;
  align-items: center;
  gap: 7px;
  margin-top: 3px;
  font-size: 15px;
  line-height: 1.2;
  color: var(--ink);
}
.rhead .person {
  margin-top: 0;
}
.badge {
  flex: none;
}
.badge circle {
  fill: var(--ink);
}
.badge path {
  fill: var(--paper);
}

/* the release workflow: numbered steps, the gate's checks and its refusal */
.steps {
  list-style: none;
  margin: 7px 0 0;
  padding: 0;
}
.steps li {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 26px;
  font-size: 16.5px;
  line-height: 1.25;
}
.steps .n {
  display: grid;
  place-items: center;
  flex: none;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  border: 1.4px solid var(--ink);
  font-size: 13px;
}
.steps li.gate {
  font-weight: 500;
}
.steps li.gate .n {
  background: var(--ink);
  color: var(--paper);
}
.steps li.checks {
  display: block;
  margin: 0 0 3px 9px;
  padding: 1px 0 3px 19px;
  border-left: 2px solid var(--ink);
}
.check,
.refused {
  display: flex;
  align-items: center;
  gap: 7px;
  font-size: 15px;
  line-height: 1.27;
}
.check svg rect {
  fill: var(--paper);
  stroke: var(--ink);
  stroke-width: 1.4;
}
.check svg path {
  fill: none;
  stroke: var(--ink);
  stroke-width: 1.8;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.refused {
  margin-top: 1px;
  color: var(--red);
}
.refused svg path {
  fill: none;
  stroke: var(--red);
  stroke-width: 2;
  stroke-linecap: round;
}

/* the code road */
.road-title {
  position: absolute;
  color: var(--ink);
}
.station {
  position: absolute;
}
.station .name {
  font-size: 17px;
  font-weight: 500;
  line-height: 1.2;
}
.station .line {
  font-size: 15px;
  line-height: 1.25;
  color: var(--muted);
}
.regate {
  position: absolute;
  font-size: 15px;
  line-height: 1.22;
  color: var(--ink);
}
.key {
  position: absolute;
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 15px;
  line-height: 1.2;
  color: var(--muted);
}

/* the words on the arrows */
.label {
  position: absolute;
  transform: translate(-50%, -50%);
  padding: 0 4px 1px;
  background: var(--paper);
  font-size: 15px;
  line-height: 1.2;
  color: var(--ink);
  white-space: nowrap;
}
.label.l {
  transform: translate(0, -50%);
}
</style>
