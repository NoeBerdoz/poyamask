<script setup lang="ts">
// The big picture of how we built the model (from the seminar's ModelChain, now with what
// really happened). Four models in a chain, read left to right, one step per click, then what
// the whole thing cost and where the last model runs.
//   0  GLiNER2-PII as published, in the zone where we train (Google Cloud); the user's device waits
//   1  step 1, fine-tune GLiNER2-PII on our data to find what it missed: the teacher (the
//      delivered teacher v2; the v1 to v2 story is on the fine-tuning slide)
//   2  step 2, distill: the student, 6 layers, learns from the teacher's scores
//   3  step 3, quantize: the int8 student crosses to the user's device, 8.07 times smaller
//   4  the cost of the whole project on Google Cloud, in one line
// The last card is the PyTorch int8 student, the one the gate approved (154 MB, 954/1,080), and
// its tag says PyTorch. The web app runs an ONNX copy of the same student (about 155 MB,
// 952/1,080 in the web gate, data/gate.ts WEB_DUEL): the line under the card gives its share, so
// the card's numbers stay its own under "Your device".
// A model is a card, a step is an arrow with a verb. Only the numbers that matter: the share of
// the 1,080 test values each model hides (a percentage, one decimal; the counts stay in the
// notes and the appendix) and the size path. The slide says "our test texts" for T2-dev, our
// 100 development texts (1,080 values, data/testset.ts): the class does not know the name. Every number: data/build.ts, data/size.ts,
// data/distillation.ts and data/cost.ts, each with its source.
// The slide's one red is the headline's emphasis: the figure stays ink.
import { useBeats, inOutCubic, type Channels, type Seg } from './lib/beats'
import { PUBLISHED, TEACHER_V2, DISTILL } from '../data/build'
import { SIZE_PATH, O3_TEACHER_BYTES, STUDENT_TIMES_SMALLER } from '../data/size'
import { DISTILLED } from '../data/distillation'
import { PROJECT_COST } from '../data/cost'
import { WEB_DUEL } from '../data/gate'
import { pct } from '../data/util'

const W = 1136
const MB = (b: number) => Math.round(b / 1e6).toLocaleString('de-CH')
const P = (n: number) => pct({ n, of: PUBLISHED.t2dev.of }).replace(' ', '\u00a0')
const student = SIZE_PATH[SIZE_PATH.length - 1]

// ---------- geometry, in figure coordinates ----------
const CARDS = [
  { x: 0, w: 156 },
  { x: 274, w: 204 },
  { x: 584, w: 188 },
  { x: 904, w: 232 },
]
const LINE_X = 888
const CARD_Y = 40
const CARD_H = 252
const CARD_B = CARD_Y + CARD_H
const ARROW_Y = CARD_Y + 62
const STEPS = CARDS.slice(0, 3).map((c, i) => {
  const x1 = c.x + c.w + 8
  const x2 = CARDS[i + 1].x - 10
  const end = i === 2 ? LINE_X - 4 : CARDS[i + 1].x
  return { x1, x2, mid: (c.x + c.w + end) / 2, room: end - c.x - c.w - 6 }
})
// Under each arrow, what the step does in plain words. Step 1 says what we fine-tuned and why;
// step 3 avoids bytes (they stay in the notes and the appendix).
const HOW = [
  ['on our data,', 'to find what', 'it missed'],
  ['the teacher', 'teaches'],
  ['smaller', 'numbers for', 'the weights'],
]
const FOOT_Y = CARD_B + 40
const H = FOOT_Y + 96

// ---------- states ----------
function target(n: number): Channels {
  return {
    a0: n >= 1 ? 1 : 0, l0: n >= 1 ? 1 : 0, m1: n >= 1 ? 1 : 0,
    a1: n >= 2 ? 1 : 0, l1: n >= 2 ? 1 : 0, m2: n >= 2 ? 1 : 0,
    a2: n >= 3 ? 1 : 0, l2: n >= 3 ? 1 : 0, m3: n >= 3 ? 1 : 0,
    foot: n >= 4 ? 1 : 0,
  }
}
const step = (i: number): Seg[] => [
  { k: 'l' + i, to: 1, at: 0, dur: 300 },
  { k: 'a' + i, to: 1, at: 0, dur: 520, ease: inOutCubic },
  { k: 'm' + (i + 1), to: 1, at: 380, dur: 420 },
]
const beats: Record<number, Seg[]> = {
  1: step(0),
  2: step(1),
  3: step(2),
  4: [{ k: 'foot', to: 1, at: 0, dur: 420 }],
}
const { ch, fade } = useBeats({ target, beats })

// ---------- what each state shows ----------
const vis = (v: number) => ({ opacity: v, visibility: v > 0.001 ? ('visible' as const) : ('hidden' as const) })
const rise = (v: number, d = 8) => ({ ...vis(v), transform: `translateY(${(1 - v) * d}px)` })
const card = (i: number) => {
  const v = i === 0 ? 1 : ch['m' + i]
  return {
    left: CARDS[i].x + 'px',
    top: CARD_Y + 'px',
    width: CARDS[i].w + 'px',
    height: CARD_H + 'px',
    ...vis(v),
    transform: `translateX(${(1 - v) * -14}px)`,
  }
}
</script>

<template>
  <div class="chain" :style="{ opacity: fade, height: H + 'px' }">
    <!-- where each model runs -->
    <div class="zone" :style="{ left: 0, width: LINE_X - 16 + 'px' }"><span class="eyebrow">Google Cloud, where we train</span></div>
    <div class="zone" :style="{ left: LINE_X + 16 + 'px', width: W - LINE_X - 16 + 'px' }"><span class="eyebrow">Your device</span></div>
    <div class="divide" :style="{ left: LINE_X + 'px', height: H - 6 + 'px' }" />

    <!-- the arrows of the three steps -->
    <svg class="wires" :width="W" :height="H" aria-hidden="true">
      <g v-for="(s, i) in STEPS" :key="'a' + i">
        <path :d="`M ${s.x1} ${ARROW_Y} H ${s.x2}`" pathLength="1" class="shaft" :style="{ strokeDashoffset: 1 - ch['a' + i], ...vis(ch['a' + i]) }" />
        <path :d="`M ${s.x2 - 7} ${ARROW_Y - 6} L ${s.x2 + 1} ${ARROW_Y} L ${s.x2 - 7} ${ARROW_Y + 6}`" class="head" :style="vis(ch['a' + i] > 0.92 ? 1 : 0)" />
      </g>
    </svg>

    <!-- the steps: a verb above the arrow, how below -->
    <div
      v-for="(t, i) in ['Fine-tune', 'Distill', 'Quantize']"
      :key="t"
      class="verb"
      :style="{ left: STEPS[i].mid - STEPS[i].room / 2 + 'px', width: STEPS[i].room + 'px', top: ARROW_Y - 46 + 'px', ...rise(ch['l' + i], 6) }"
    >
      <span class="eyebrow">Step {{ i + 1 }}</span>
      <span class="vb">{{ t }}</span>
    </div>
    <div
      v-for="(h, i) in HOW"
      :key="h[0]"
      class="how"
      :style="{ left: STEPS[i].mid - STEPS[i].room / 2 + 'px', width: STEPS[i].room + 'px', top: ARROW_Y + 12 + 'px', ...vis(ch['l' + i]) }"
    >
      <span v-for="line in h" :key="line">{{ line }}</span>
    </div>

    <!-- the models -->
    <div class="model" :style="card(0)">
      <div class="tagrow"><span class="eyebrow">As published</span></div>
      <div class="mname">{{ PUBLISHED.name }}</div>
      <div class="spec"><span>{{ PUBLISHED.layers }} layers</span><span class="figure-num">{{ MB(O3_TEACHER_BYTES) }} MB</span></div>
      <div class="hid"><span class="figure-num big">{{ P(PUBLISHED.t2dev.n) }}</span><span class="of">hidden on our test texts</span></div>
    </div>
    <div class="model" :style="card(1)">
      <div class="tagrow"><span class="eyebrow">Fine-tuned</span></div>
      <div class="mname">The teacher</div>
      <div class="spec"><span>{{ PUBLISHED.layers }} layers</span><span>trained on our data</span></div>
      <div class="hid"><span class="figure-num big">{{ P(TEACHER_V2.t2dev.n) }}</span><span class="of">hidden on our test texts</span></div>
    </div>
    <div class="model" :style="card(2)">
      <div class="tagrow"><span class="eyebrow">32-bit</span></div>
      <div class="mname">The student</div>
      <div class="spec"><span>{{ DISTILL.layers }} layers</span><span>smaller dictionary</span></div>
      <div class="hid"><span class="figure-num big">{{ P(DISTILLED.fp32.recall.n) }}</span><span class="of">hidden on our test texts</span></div>
    </div>
    <div class="model ship" :style="card(3)">
      <div class="tagrow"><span class="eyebrow ink">int8, PyTorch</span></div>
      <div class="mname">The student we ship</div>
      <div class="spec"><span>{{ student.layers }} layers, <span class="figure-num">{{ MB(student.bytes) }} MB</span></span><span><span class="figure-num">{{ STUDENT_TIMES_SMALLER }}</span> times smaller</span></div>
      <div class="hid"><span class="figure-num big">{{ P(DISTILLED.int8.recall.n) }}</span><span class="of">hidden on our test texts</span></div>
    </div>
    <!-- under the card: the web app runs an ONNX copy of this student, scored by the web gate -->
    <p class="web" :style="{ left: CARDS[3].x + 'px', top: CARD_B + 16 + 'px', width: CARDS[3].w + 'px', ...rise(ch.m3, 6) }">The browser runs an ONNX copy: <span class="figure-num">{{ P(WEB_DUEL.challenger.n) }}</span>.</p>

    <!-- what the whole project cost -->
    <div class="foot" :style="{ top: FOOT_Y + 'px', width: LINE_X - 32 + 'px', ...rise(ch.foot) }">
      <p>Google Cloud reported <span class="figure-num">${{ PROJECT_COST.grossUsd }}</span> gross for the project, covered by {{ PROJECT_COST.coveredBy }}.</p>
    </div>
  </div>
</template>

<style scoped>
.chain {
  position: relative;
  width: 1136px;
  margin-top: 44px;
}
.ink {
  color: var(--ink);
}
.zone {
  position: absolute;
  top: 0;
  padding-bottom: 8px;
  border-bottom: 1px solid var(--hair);
}
.zone .eyebrow {
  display: block;
}
.divide {
  position: absolute;
  top: 0;
  border-left: 1.5px dashed rgba(22, 22, 22, 0.3);
}
.wires {
  position: absolute;
  left: 0;
  top: 0;
  overflow: visible;
}
.shaft {
  fill: none;
  stroke: var(--ink);
  stroke-width: 2;
  stroke-dasharray: 1;
}
.head {
  fill: none;
  stroke: var(--ink);
  stroke-width: 2;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.verb {
  position: absolute;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
  white-space: nowrap;
}
.vb {
  font-family: var(--mono);
  font-size: 16px;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--ink);
}
.how {
  position: absolute;
  display: flex;
  flex-direction: column;
  align-items: center;
  font-size: 17px;
  line-height: 1.25;
  color: var(--muted);
  white-space: nowrap;
}
.model {
  position: absolute;
  display: flex;
  flex-direction: column;
  padding: 14px 14px;
  background: var(--card);
  border: 1px solid var(--hair);
  border-radius: 10px;
  box-shadow:
    0 1px 0 rgba(22, 22, 22, 0.04),
    0 18px 36px -22px rgba(22, 22, 22, 0.38);
}
.model.ship {
  border: 2px solid var(--ink);
}
.tagrow {
  display: flex;
  align-items: center;
  gap: 8px;
  height: 24px;
  white-space: nowrap;
}
.mname {
  margin-top: 6px;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--hair);
  font-size: 22px;
  font-weight: 500;
  line-height: 1.15;
  letter-spacing: -0.01em;
  white-space: nowrap;
}
.spec {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin-top: 8px;
  font-size: 19px;
  line-height: 1.25;
  white-space: nowrap;
}
.spec .figure-num {
  font-size: 21px;
}
.hid {
  margin-top: auto;
  padding-top: 8px;
  border-top: 1px solid var(--hair);
  display: flex;
  flex-direction: column;
}
.hid .big {
  font-size: 34px;
  line-height: 1.05;
  white-space: nowrap;
}
.hid .of {
  font-size: 18px;
  color: var(--muted);
}
.web {
  position: absolute;
  margin: 0;
  font-size: 18px;
  line-height: 1.3;
  color: var(--muted);
}
.foot {
  position: absolute;
  left: 0;
  padding-top: 10px;
  border-top: 1px solid var(--ink);
}
.foot p {
  margin: 6px 0 0;
  font-size: 21px;
  line-height: 1.3;
}
.foot .figure-num {
  font-size: 24px;
}
</style>
