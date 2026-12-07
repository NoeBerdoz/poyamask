<script setup lang="ts">
// Distillation as a paper cut: a calf (our student, 6 layers) learns from an adult cow (the
// teacher, 12 layers) on the alp, one idea per click. A card over them holds one example
// sentence, with two bars over each word: how sure the teacher is that the word is personal
// (ink) and how sure the student is (grey). The bars are labelled as illustrative on every
// click and no number is printed for them: they show the idea, they are not scores from our
// models (see data/scenes.ts). The names of the two animals stand under the ground line, so
// the calf can walk under the card.
//   0  the cow and the calf, the sentence between them, all in ink
//   1  the same sentence goes to both: two paper slips fly from the card to their heads
//   2  the teacher gives its scores: a chip of bars rises from the cow into the card, its bars
//      rise, and the cow nods
//   3  the student tries: the same from the calf; its bars rise, most of them wrong
//   4  it compares: the right answers come in under the sentence (which words are a person or
//      an address; those words turn red, the deck's mark of a personal value), and an arrow on
//      each student bar shows the way to the teacher's score
//   5  it adjusts: its bars move toward the teacher's in steps that get smaller, while a counter
//      runs through the 50,000 training examples twice, and with each step the calf walks
//      toward the cow; it ends close to the teacher (and nose to nose with the cow), not on it
//   6  the result after int8, as two bars, on the side the calf has left: our student and the
//      same student trained on the right answers alone, and one line under them for the same
//      pair on texts never used before; the calf gives a little hop and its bell rings, the cow
//      nods
// The theory rides on the same clicks, on the empty sky left of the card (the `loss` prop):
//   4  the student's loss, written with the card's own keys: an ink bar for the teacher's
//      scores, the bracket for the right answers, each with its weight
//   5  why it helps, in one line
// Words and numbers come in as props from the page; the slide's one red idea is the personal
// values of the example, red from the moment the right answers show them, as on the recap slide.
import { computed } from 'vue'
import PaperCow from './PaperCow.vue'
import { meadow, pickSymbols } from './scene-bits'
import { PATCHES } from './cow-shape'
import { useBeats, inOutCubic, linear, outCubic, type Channels, type Seg } from '../lib/beats'
// the words the picture itself must show: the bars' label and what the counter counts
import { SCENE_TEXT } from '../../data/scenes'

type Word = { w: string; right?: string; teacher: number; first: number; learned: number }
type Row = { label: string; value: number; display: string; soft?: boolean }
// One term of the loss: its weight, which of the card's keys it uses, and what it compares
type Term = { w: string; key: 'ink' | 'bracket'; text: string } // key: the teacher's ink bar or the right answers' bracket
type Loss = { title: string; terms: Term[]; note: string; whyTitle: string; why: string }
const props = defineProps<{
  words: Word[] // the example sentence, word by word, with the drawn bar heights (0 to 1)
  teacher: { name: string; sub: string } // such as Teacher / 12 layers
  student: { name: string; sub: string } // such as Student / 6 layers
  captions: string[] // one per click, 0 to 6 (an empty string leaves the line empty)
  rightLabel: string // the name of the right answers row
  sure?: string // no longer drawn: the label next to the bars is SCENE_TEXT.scores, whole
  training: { rows: number; passes: number } // the training sentences and how many passes
  result: { title: string; rows: Row[]; more?: string } // the two bars of the last click, and a line under them
  loss?: Loss // the theory of clicks 4 and 5, left of the card
}>()

// ---------- the stage ----------
const GY = 630 // the ground line; the names stand under it
const T = { x: 250, k: 3.1 } // the cow, facing right
// the calf, facing left: it starts on the right and ends nose to nose with the cow (its nose
// 27 px from hers), its head under the card
const S = { x: 1000, end: 536, k: 2.4 }
const COW_EYE = { x: T.x + (87.1 - 52) * T.k, y: GY - 50.8 * T.k }
const CALF_EYE = { x: S.x - (79.2 - 52) * S.k, y: GY - 53 * S.k }
const CARD = { left: 424, top: 186, width: 512 }
const CHART_H = 96 // the height of a full bar, in px
const SCORES = SCENE_TEXT.scores // Illustrative word scores, next to the bars on every click
const UNIT = SCENE_TEXT.unit // examples: what the counter counts
const SYMBOLS = pickSymbols(['firA', 'firB', 'firC', 'firE'], 'cs')
const GROUND = meadow(0, 1280, GY, 11)
const FIRS = [
  { n: 'firA', x: 30, k: 1.55 }, { n: 'firC', x: 74, k: 1.25 }, { n: 'firE', x: 108, k: 1.1 },
  // on the right, short and past the result's numbers, which come in on the last click
  { n: 'firE', x: 1196, k: 0.75 }, { n: 'firB', x: 1234, k: 1.2 }, { n: 'firC', x: 1266, k: 1 },
]

// ---------- states ----------
const N = 6
function target(n: number): Channels {
  const c: Channels = { slip: 0, giveT: 0, giveS: 0, tb: 0, sb: 0, ra: 0, gap: 0, learn: 0, res: 0, nodT: 0, nodS: 0, hop: 0, ring: 0, nodT2: 0, lo: 0, wy: 0 }
  if (n >= 1) c.slip = 1
  if (n >= 2) Object.assign(c, { tb: 1, giveT: 1 })
  if (n >= 3) Object.assign(c, { sb: 1, giveS: 1 })
  if (n >= 4) Object.assign(c, { ra: 1, gap: 1, lo: 1 })
  if (n >= 5) Object.assign(c, { learn: 1, wy: 1 })
  if (n >= 6) c.res = 1
  for (let i = 0; i <= N; i++) c['c' + i] = i === Math.min(n, N) ? 1 : 0
  return c
}
// the caption of the past click fades out, the new one fades in
const swap = (n: number): Seg[] => [
  { k: 'c' + (n - 1), to: 0, at: 0, dur: 160 },
  { k: 'c' + n, to: 1, at: 180, dur: 320 },
]
const beats: Record<number, Seg[]> = {
  1: [...swap(1), { k: 'slip', to: 1, at: 0, dur: 1100, ease: linear }],
  2: [...swap(2), { k: 'giveT', to: 1, at: 0, dur: 620, ease: linear }, { k: 'tb', to: 1, at: 380, dur: 1100, ease: linear }, { k: 'nodT', to: 1, at: 0, dur: 800, ease: linear }],
  3: [...swap(3), { k: 'giveS', to: 1, at: 0, dur: 620, ease: linear }, { k: 'sb', to: 1, at: 380, dur: 1100, ease: linear }, { k: 'nodS', to: 1, at: 0, dur: 800, ease: linear }],
  4: [...swap(4), { k: 'ra', to: 1, at: 0, dur: 700, ease: outCubic }, { k: 'gap', to: 1, at: 380, dur: 420, ease: outCubic }, { k: 'lo', to: 1, at: 0, dur: 900, ease: linear }],
  5: [...swap(5), { k: 'learn', to: 1, at: 0, dur: 2300, ease: linear }, { k: 'wy', to: 1, at: 0, dur: 600, ease: linear }],
  6: [...swap(6), { k: 'res', to: 1, at: 0, dur: 900, ease: linear }, { k: 'hop', to: 1, at: 250, dur: 650, ease: linear }, { k: 'ring', to: 1, at: 300, dur: 1300, ease: linear }, { k: 'nodT2', to: 1, at: 150, dur: 900, ease: linear }],
}
const { ch, fade } = useBeats({ target, beats })

// ---------- helpers ----------
const clamp01 = (v: number) => Math.max(0, Math.min(1, v))
const part = (v: number, a: number, b: number) => clamp01((v - a) / (b - a))
const ease = (t: number) => outCubic(clamp01(t))
const easeIO = (t: number) => inOutCubic(clamp01(t))
const vis = (v: number) => ({ opacity: v, visibility: v > 0.001 ? ('visible' as const) : ('hidden' as const) })

// ---------- the slips: two copies of the sentence fly to the heads ----------
type Slip = { x: number; y: number; r: number; s: number; o: number }
function slipAt(v: number, from: { x: number; y: number }, to: { x: number; y: number }, bend: { x: number; y: number }, delay: number): Slip {
  // thrown: it leaves at once and slows down as it lands
  const t = ease(part(v, delay, delay + 0.78))
  const u = 1 - t
  const x = u * u * from.x + 2 * u * t * bend.x + t * t * to.x
  const y = u * u * from.y + 2 * u * t * bend.y + t * t * to.y
  const land = part(v, delay + 0.7, delay + 0.9)
  return { x, y, r: (to.x < from.x ? -1 : 1) * 14 * Math.sin(Math.PI * t), s: 1 - 0.75 * land, o: v <= 0 || v >= 1 ? 0 : (1 - land) * clamp01(part(v, delay, delay + 0.78) * 14) }
}
const FROM = { x: CARD.left + CARD.width / 2, y: CARD.top + 250 }
const slips = computed(() => [
  slipAt(ch.slip, FROM, COW_EYE, { x: 470, y: 600 }, 0),
  slipAt(ch.slip, FROM, CALF_EYE, { x: 900, y: 610 }, 0.08),
])
// the dotted trails stay faintly behind the slips while they fly
const TRAILS = [
  `M ${FROM.x} ${FROM.y} Q 470 600 ${COW_EYE.x} ${COW_EYE.y}`,
  `M ${FROM.x} ${FROM.y} Q 900 610 ${CALF_EYE.x} ${CALF_EYE.y}`,
]
const trailO = computed(() => (ch.slip > 0 && ch.slip < 1 ? Math.sin(Math.PI * ch.slip) * 0.9 : 0))
// 2 and 3: each model gives its scores: a small chip of bars rises from its mouth into the card
const COW_MOUTH = { x: T.x + (100 - 52) * T.k, y: GY - 37 * T.k }
const CALF_MOUTH = { x: S.x - (97 - 52) * S.k, y: GY - 40 * S.k }
const GIVE = [
  { from: COW_MOUTH, to: { x: CARD.left + CARD.width / 2 - 34, y: CARD.top + 118 }, bend: { x: COW_MOUTH.x + 60, y: CARD.top + 150 }, k: 'giveT', soft: false },
  { from: CALF_MOUTH, to: { x: CARD.left + CARD.width / 2 + 34, y: CARD.top + 118 }, bend: { x: CALF_MOUTH.x - 40, y: CARD.top + 160 }, k: 'giveS', soft: true },
]
const gives = computed(() =>
  GIVE.map((g) => {
    const v = ch[g.k]
    const t = ease(part(v, 0, 0.8))
    const u = 1 - t
    const x = u * u * g.from.x + 2 * u * t * g.bend.x + t * t * g.to.x
    const y = u * u * g.from.y + 2 * u * t * g.bend.y + t * t * g.to.y
    const o = v <= 0 || v >= 1 ? 0 : Math.min(1, part(v, 0, 0.8) * 14) * (1 - part(v, 0.72, 0.95))
    return { x, y, o, soft: g.soft, d: `M ${g.from.x} ${g.from.y} Q ${g.bend.x} ${g.bend.y} ${g.to.x} ${g.to.y}`, trail: v > 0 && v < 1 ? Math.sin(Math.PI * Math.min(1, v * 1.1)) * 0.8 : 0 }
  }),
)

// ---------- the bars ----------
// The student's bars move toward the teacher's in four steps that get smaller (the training),
// each step eased in and out
const STEPS = [0.52, 0.8, 0.93, 1]
function trained(v: number) {
  if (v <= 0) return 0
  if (v >= 1) return 1
  const i = Math.min(STEPS.length - 1, Math.floor(v * STEPS.length))
  const a = i === 0 ? 0 : STEPS[i - 1]
  return a + (STEPS[i] - a) * easeIO(v * STEPS.length - i)
}
const tH = (i: number) => props.words[i].teacher * ease(part(ch.tb, i * 0.07, i * 0.07 + 0.55))
const sNow = (i: number) => {
  const w = props.words[i]
  return w.first + (w.learned - w.first) * trained(ch.learn)
}
const sH = (i: number) => sNow(i) * ease(part(ch.sb, i * 0.07, i * 0.07 + 0.55))
// the gap arrow: from the top of the student's bar to the teacher's score, fading as it closes
const gapOf = (i: number) => {
  const from = sNow(i), to = props.words[i].teacher
  const o = ch.gap * (1 - part(ch.learn, 0.55, 0.85))
  return { from, to, up: to > from, o: Math.abs(to - from) * CHART_H < 9 ? 0 : o }
}
// the words, grouped by the value of the right answers they belong to
const groups = computed(() => {
  const out: { right?: string; idx: number[] }[] = []
  props.words.forEach((w, i) => {
    const last = out[out.length - 1]
    if (w.right && last && last.right === w.right) last.idx.push(i)
    else out.push({ right: w.right, idx: [i] })
  })
  return out
})

// ---------- the counter of the training ----------
const counter = computed(() => {
  const v = ch.learn
  if (v <= 0) return null
  const total = props.training.rows * props.training.passes
  const done = Math.round(total * Math.min(1, v * 1.04))
  const pass = Math.min(props.training.passes, Math.floor(done / props.training.rows - 1e-9) + 1)
  const inPass = done - (pass - 1) * props.training.rows
  return { pass, seen: Math.max(0, Math.min(props.training.rows, inPass)).toLocaleString('en-US') }
})

// ---------- the figures ----------
const cowHead = computed(() => -2 + 6 * Math.sin(Math.PI * ch.nodT) * (ch.nodT < 1 ? 1 : 0) + 5 * Math.sin(Math.PI * ch.nodT2) * (ch.nodT2 < 1 ? 1 : 0))
// The walk: the calf moves with the training steps (the same four steps that get smaller as
// the bars'), its legs running through the four walking poses as it goes, a few poses per step
// for the long first step and fewer for the short last ones; between steps it stands
const WALK = [0, 1, 2, 3]
const calfAt = computed(() => S.x + (S.end - S.x) * trained(ch.learn))
const gait = computed(() => {
  const v = ch.learn
  if (v <= 0 || v >= 1) return { stance: 5, bob: 0 }
  const i = Math.min(STEPS.length - 1, Math.floor(v * STEPS.length))
  const f = v * STEPS.length - i
  if (f < 0.06 || f > 0.94) return { stance: 5, bob: 0 }
  const dist = Math.abs(S.end - S.x) * (STEPS[i] - (i === 0 ? 0 : STEPS[i - 1]))
  const poses = Math.max(2, Math.round(dist / 40))
  const ph = ((f - 0.06) / 0.88) * poses
  return { stance: WALK[Math.floor(ph) % WALK.length], bob: 1.6 * Math.abs(Math.sin(Math.PI * ph)) }
})
const calfHead = computed(() => {
  // it looks up at the card, then at the cow as it comes close
  let a = -7 + 4 * trained(ch.learn)
  a += 7 * Math.sin(Math.PI * ch.nodS) * (ch.nodS < 1 ? 1 : 0)
  return a
})
const calfLift = computed(() => gait.value.bob + (ch.hop > 0 && ch.hop < 1 ? 7 * Math.sin(Math.PI * ch.hop) : 0))
const COW_LOOK = { stance: 4, patches: PATCHES[0], bell: 1.8 }
const calfLook = computed(() => ({ kind: 'calf' as const, stance: gait.value.stance, patches: PATCHES[1] }))
const resRow = (i: number) => {
  const v = part(ch.res, 0.12 + i * 0.16, 0.6 + i * 0.16)
  return { ...vis(ease(v * 1.6)), transform: `translateY(${((1 - ease(v)) * 6).toFixed(1)}px)` }
}
// the theory: the title, then each term slides in after the other, then the note
const lossPart = (i: number) => {
  const v = ease(part(ch.lo, i * 0.18, i * 0.18 + 0.5))
  return { ...vis(v), transform: `translateX(${((1 - v) * -10).toFixed(1)}px)` }
}
const whyPart = computed(() => {
  const v = ease(ch.wy)
  return { ...vis(v), transform: `translateY(${((1 - v) * 6).toFixed(1)}px)` }
})
const resBar = (i: number, value: number) => (value / 100) * ease(part(ch.res, 0.2 + i * 0.16, 0.85 + i * 0.16))
</script>

<template>
  <div class="calf-scene" :style="{ opacity: fade }">
    <!-- the meadow, the cow and the calf -->
    <svg class="stage" width="1280" height="720" viewBox="0 0 1280 720" role="img" :aria-label="`A paper cut: an adult cow, the teacher, and a calf, the student, read the same sentence`">
      <defs v-html="SYMBOLS" />
      <g class="firs">
        <use v-for="(f, i) in FIRS" :key="i" :href="`#cs-${f.n}`" :transform="`translate(${f.x} ${GY}) scale(${f.k})`" />
      </g>
      <path :d="GROUND" class="ink" />
      <path v-for="(d, i) in TRAILS" :key="'t' + i" :d="d" class="trail" :style="{ opacity: trailO }" />
      <PaperCow :look="COW_LOOK" :x="T.x" :y="GY" :k="T.k" :head="cowHead" />
      <PaperCow :look="calfLook" :x="calfAt" :y="GY" :k="S.k" flip :head="calfHead" :lift="calfLift" :ring="ch.ring" />
      <path v-for="(g, i) in gives" :key="'gt' + i" :d="g.d" class="trail" :style="{ opacity: g.trail }" />
    </svg>

    <!-- who is who: under the ground line, under each animal (the calf's name walks with it) -->
    <div class="who" :style="{ left: T.x + 'px', top: GY + 10 + 'px' }">
      <div class="name"><span class="swatch ink-sw" />{{ teacher.name }}</div>
      <div class="sub">{{ teacher.sub }}</div>
    </div>
    <div class="who" :style="{ left: calfAt + 'px', top: GY + 10 + 'px' }">
      <div class="name"><span class="swatch soft-sw" />{{ student.name }}</div>
      <div class="sub">{{ student.sub }}</div>
    </div>

    <!-- the card: the example sentence and the two bars over each word -->
    <div class="card" :style="{ left: CARD.left + 'px', top: CARD.top + 'px', width: CARD.width + 'px' }">
      <!-- the sentence and the training's progress; the bars' label and the right answers' -->
      <div class="head">
        <span class="eyebrow">Example sentence</span>
        <span v-if="counter" class="eyebrow ink counter">pass {{ counter.pass }} of {{ training.passes }}, {{ counter.seen }} {{ UNIT }}</span>
      </div>
      <div class="head two">
        <span class="eyebrow ink scores">{{ SCORES }}</span>
        <span class="eyebrow ink legend" :style="vis(ch.ra)"><span class="mini-bracket" />{{ rightLabel }}</span>
      </div>
      <div class="chart" :style="{ height: CHART_H + 'px' }">
        <span class="sure-line" />
      </div>
      <div class="cols">
        <div v-for="(g, gi) in groups" :key="gi" class="group">
          <div class="group-cols">
            <div v-for="i in g.idx" :key="i" class="col">
              <div class="bars" :style="{ height: CHART_H + 'px' }">
                <span class="bar t" :style="{ transform: `scaleY(${tH(i).toFixed(4)})` }" />
                <span class="bar s" :style="{ transform: `scaleY(${sH(i).toFixed(4)})` }" />
                <svg v-if="gapOf(i).o > 0" class="gap" width="13" :height="CHART_H" :style="{ opacity: gapOf(i).o }" aria-hidden="true">
                  <line x1="6.5" :y1="CHART_H * (1 - gapOf(i).from)" x2="6.5" :y2="CHART_H * (1 - gapOf(i).to) + (gapOf(i).up ? 3 : -3)" />
                  <path v-if="gapOf(i).up" :d="`M2 ${CHART_H * (1 - gapOf(i).to) + 6} L6.5 ${CHART_H * (1 - gapOf(i).to)} L11 ${CHART_H * (1 - gapOf(i).to) + 6}`" />
                  <path v-else :d="`M2 ${CHART_H * (1 - gapOf(i).to) - 6} L6.5 ${CHART_H * (1 - gapOf(i).to)} L11 ${CHART_H * (1 - gapOf(i).to) - 6}`" />
                </svg>
              </div>
              <div class="word" :style="words[i].right ? { color: `color-mix(in srgb, var(--red) ${Math.round(100 * ch.ra)}%, var(--ink))` } : undefined">{{ words[i].w }}</div>
            </div>
          </div>
          <div class="right" :style="vis(g.right ? ch.ra : 0)">
            <template v-if="g.right">
              <span class="bracket" :style="{ transform: `scaleX(${ease(ch.ra).toFixed(3)})` }" />
              <span class="rlabel mono">{{ g.right }}</span>
            </template>
          </div>
        </div>
      </div>
      <div class="captions">
        <p v-for="(c, i) in captions" :key="i" :style="vis(ch['c' + i] ?? 0)">{{ c }}</p>
      </div>
    </div>

    <!-- what flies: the slips of click 1 and the chips of scores of clicks 2 and 3, over the card -->
    <svg class="fly" width="1280" height="720" viewBox="0 0 1280 720" aria-hidden="true">
      <g v-for="(g, i) in gives" :key="'g' + i">
        <g :transform="`translate(${g.x.toFixed(1)} ${g.y.toFixed(1)})`" :style="vis(g.o)">
          <rect x="-13" y="-11" width="26" height="22" rx="3" class="slip" />
          <path d="M-7 6 V-1 M0 6 V-6 M7 6 V2" :class="g.soft ? 'chip-bars soft' : 'chip-bars'" />
        </g>
      </g>
      <g v-for="(s, i) in slips" :key="'s' + i" :transform="`translate(${s.x.toFixed(1)} ${s.y.toFixed(1)}) rotate(${s.r.toFixed(1)}) scale(${s.s.toFixed(3)})`" :style="vis(s.o)">
        <rect x="-24" y="-15" width="48" height="30" rx="3" class="slip" />
        <path d="M-15 -6 H15 M-15 0 H9 M-15 6 H13" class="slip-lines" />
      </g>
    </svg>

    <!-- 4 and 5: the theory, on the sky left of the card -->
    <div v-if="loss" class="theory">
      <div class="eyebrow ink" :style="lossPart(0)">{{ loss.title }}</div>
      <div class="terms">
        <div v-for="(t, i) in loss.terms" :key="i" class="term" :style="lossPart(i + 1)">
          <span class="op mono">{{ i === 0 ? '' : '+' }}</span>
          <span class="tw figure-num">{{ t.w }} ×</span>
          <span class="key" :class="'k-' + t.key" aria-hidden="true"><i /></span>
          <span class="tt">{{ t.text }}</span>
        </div>
      </div>
      <div class="tnote mono" :style="lossPart(loss.terms.length + 1)">{{ loss.note }}</div>
      <div class="why" :style="whyPart">
        <div class="eyebrow ink">{{ loss.whyTitle }}</div>
        <p>{{ loss.why }}</p>
      </div>
    </div>

    <!-- 6: the result after int8 -->
    <div class="result">
      <div class="eyebrow ink" :style="resRow(0)">{{ result.title }}</div>
      <div v-for="(r, i) in result.rows" :key="r.label" class="rrow" :class="{ soft: r.soft }" :style="resRow(i + 1)">
        <span class="rl">{{ r.label }}</span>
        <span class="rtrack"><span class="rfill" :style="{ transform: `scaleX(${resBar(i, r.value).toFixed(4)})` }" /></span>
        <span class="rv figure-num">{{ r.display }}</span>
      </div>
      <div v-if="result.more" class="rmore" :style="resRow(result.rows.length + 1)">{{ result.more }}</div>
    </div>
  </div>
</template>

<style scoped>
.calf-scene {
  position: absolute;
  inset: 0;
  pointer-events: none;
  --pa-ink: var(--ink);
  --pa-hole: var(--paper);
  --soft: color-mix(in srgb, var(--ink) 35%, var(--paper));
}
.stage,
.fly {
  position: absolute;
  left: 0;
  top: 0;
  overflow: visible;
}
.firs {
  --pa-ink: var(--ink);
}
.ink {
  fill: var(--ink);
}
.trail {
  fill: none;
  stroke: var(--ink);
  stroke-width: 1.6;
  stroke-dasharray: 2 6;
  stroke-linecap: round;
}
.slip {
  fill: var(--card);
  stroke: var(--ink);
  stroke-width: 1.4;
}
.chip-bars {
  fill: none;
  stroke: var(--ink);
  stroke-width: 3.4;
}
.chip-bars.soft {
  stroke: var(--soft);
}
.slip-lines {
  fill: none;
  stroke: var(--ink);
  stroke-width: 2;
  stroke-linecap: round;
}

/* who is who, over each animal */
.who {
  position: absolute;
  transform: translateX(-50%);
  text-align: center;
  white-space: nowrap;
}
.swatch {
  display: inline-block;
  width: 13px;
  height: 13px;
  margin-right: 8px;
  border-radius: 2px;
  transform: translateY(1px);
}
.ink-sw {
  background: var(--ink);
}
.soft-sw {
  background: var(--soft);
}
.name {
  font-size: 20px;
  font-weight: 500;
  line-height: 1.2;
}
.sub {
  font-size: 18px;
  line-height: 1.3;
  color: var(--muted);
}

/* the card */
.card {
  position: absolute;
  padding: 14px 20px 14px;
  background: var(--card);
  border: 1px solid var(--hair);
  border-radius: 8px;
  box-shadow:
    0 1px 0 rgba(22, 22, 22, 0.04),
    0 16px 30px -22px rgba(22, 22, 22, 0.38);
}
.head {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  height: 18px;
}
.head.two {
  margin-top: 3px;
  height: 17px;
}
.eyebrow.ink {
  color: var(--ink);
}
.counter {
  font-variant-numeric: tabular-nums;
  letter-spacing: 0.08em;
}
.chart {
  position: absolute;
  left: 20px;
  right: 20px;
  top: 60px; /* the padding, the two lines of the head and the gap above the bars */
}
.sure-line {
  position: absolute;
  left: 0;
  right: 0;
  top: 0;
  border-top: 1.5px dashed var(--hair);
}
.cols {
  position: relative;
  display: flex;
  gap: 9px;
  margin-top: 8px;
}
.group {
  display: flex;
  flex-direction: column;
}
.group-cols {
  display: flex;
  gap: 9px;
}
.col {
  display: flex;
  flex-direction: column;
  align-items: center;
  min-width: 34px;
}
.bars {
  position: relative;
  display: flex;
  align-items: flex-end;
  gap: 4px;
  border-bottom: 1.5px solid var(--ink);
  padding: 0 3px;
}
.bar {
  display: block;
  width: 13px;
  height: 100%;
  transform-origin: 50% 100%;
}
.bar.t {
  background: var(--ink);
}
.bar.s {
  background: var(--soft);
}
.gap {
  position: absolute;
  right: 3px;
  top: 0;
  overflow: visible;
}
.gap line,
.gap path {
  fill: none;
  stroke: var(--ink);
  stroke-width: 2;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.word {
  margin-top: 6px;
  font-size: 22px;
  line-height: 28px;
  white-space: nowrap;
}
.right {
  position: relative;
  height: 26px;
  margin-top: 2px;
}
.bracket {
  position: absolute;
  left: 2px;
  right: 2px;
  top: 0;
  height: 7px;
  border: 1.5px solid var(--ink);
  border-top: none;
  border-radius: 0 0 3px 3px;
  transform-origin: 50% 0;
}
.rlabel {
  position: absolute;
  left: 0;
  right: 0;
  top: 9px;
  text-align: center;
  font-size: 14px;
  letter-spacing: 0.1em;
  line-height: 1.2;
}
.legend {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}
.mini-bracket {
  display: inline-block;
  width: 22px;
  height: 6px;
  border: 1.5px solid var(--ink);
  border-top: none;
  border-radius: 0 0 2px 2px;
  transform: translateY(-2px);
}
.captions {
  position: relative;
  height: 26px;
  margin-top: 6px;
}
.captions p {
  position: absolute;
  left: 0;
  right: 0;
  top: 0;
  font-size: 20px;
  line-height: 26px;
  color: var(--ink);
}

/* the theory, left of the card */
.theory {
  position: absolute;
  left: 72px;
  top: 180px;
  width: 334px;
}
.terms {
  margin-top: 10px;
}
.term {
  display: grid;
  grid-template-columns: 12px 46px 24px 1fr;
  align-items: center;
  column-gap: 5px;
  min-height: 30px;
}
.op {
  font-size: 20px;
  color: var(--ink);
}
.tw {
  font-size: 20px;
  white-space: nowrap;
}
.tt {
  font-size: 18px;
  line-height: 1.25;
  white-space: nowrap;
}
/* the card's own keys: the teacher's ink bar and the bracket of the right answers */
.key {
  display: inline-flex;
  align-items: flex-end;
  gap: 2px;
  height: 20px;
}
.key.k-ink i {
  display: block;
  width: 7px;
  height: 18px;
  background: var(--ink);
}
.key.k-bracket i {
  display: block;
  width: 22px;
  height: 7px;
  margin-bottom: 6px;
  border: 1.5px solid var(--ink);
  border-top: none;
  border-radius: 0 0 2px 2px;
}
.tnote {
  margin-top: 6px;
  padding-left: 20px;
  font-size: 14px;
  letter-spacing: 0.04em;
  color: var(--muted);
}
.why {
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px solid var(--hair);
}
.why p {
  margin: 4px 0 0;
  font-size: 18px;
  line-height: 1.3;
}

/* the result */
.result {
  position: absolute;
  left: 776px;
  top: 480px;
  width: 432px;
}
.rrow {
  display: grid;
  grid-template-columns: 190px 1fr 78px;
  align-items: center;
  column-gap: 14px;
  margin-top: 10px;
}
.rl {
  font-size: 20px;
  line-height: 1.2;
}
.rtrack {
  display: block;
  height: 12px;
  background: var(--wash);
}
.rfill {
  display: block;
  height: 100%;
  background: var(--ink);
  transform-origin: 0 50%;
}
.soft .rfill {
  background: var(--soft);
}
.soft .rl,
.soft .rv {
  color: var(--muted);
}
.rmore {
  margin-top: 12px;
  font-size: 18px;
  line-height: 1.3;
  color: var(--ink);
}
.rv {
  font-size: 26px;
  line-height: 1;
  text-align: right;
}
</style>
