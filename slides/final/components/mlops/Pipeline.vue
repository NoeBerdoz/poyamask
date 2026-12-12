<script setup lang="ts">
// The whole pipeline on one page, seen from above, built up in three steps the speaker can walk:
//   0  the model road: data, training, release workflow, web gate, registry, then the site
//   1  the code road: checks, merge, deploy, the gate again, then the same site
//   2  in use: your browser, Sentry and its alert, the rollback
// Each step is a card: what it is, then the tool and its role in a few words. A badge marks the
// steps a person starts; the others run by themselves. A heavier border marks a check that can
// stop a release. Words come in as props from the page.
import { computed } from 'vue'
import { useBeats, outCubic, type Channels, type Seg } from '../lib/beats'

type Card = { name: string; tool: string; person?: boolean; check?: boolean }
const props = defineProps<{
  lanes: { label: string; cards: Card[] }[] // the model road (5 cards), the code road (4), in use (3)
  site: Card
  note?: string // a line over the code road's last arrow, such as the first real run of the gate again
  legend: { person: string; auto: string; check: string }
}>()

// ---------- the grid, in slide px ----------
const COL_W = 168
const GAP = 24
const colX = (i: number) => 72 + i * (COL_W + GAP)
const SITE = { x: 1040, w: 168 }
const CARD_H = 84
const ROW_Y = [236, 364, 500] // the top of each lane's cards
const midY = (r: number) => ROW_Y[r] + CARD_H / 2
// in use runs from the site's foot to the left: your browser under the site, then Sentry, then
// the rollback
const useX = (i: number) => (i === 0 ? SITE.x : colX(5 - i))
const cardsAt = computed(() => props.lanes.map((lane, r) => lane.cards.map((card, i) => ({
  ...card,
  x: r === 2 ? useX(i) : colX(i),
  w: r === 2 && i === 0 ? SITE.w : COL_W,
  y: ROW_Y[r],
}))))

// ---------- the arrows ----------
type Arrow = { d: string; head: string; lane: number; i: number }
function right(x0: number, x1: number, y: number, lane: number, i: number): Arrow {
  return { d: `M${x0} ${y}H${x1 - 2}`, head: `M${x1 - 9} ${y - 5.5}L${x1} ${y}L${x1 - 9} ${y + 5.5}`, lane, i }
}
function left(x0: number, x1: number, y: number, lane: number, i: number): Arrow {
  return { d: `M${x0} ${y}H${x1 + 2}`, head: `M${x1 + 9} ${y - 5.5}L${x1} ${y}L${x1 + 9} ${y + 5.5}`, lane, i }
}
const arrows = computed<Arrow[]>(() => {
  const a: Arrow[] = []
  const [model, code] = props.lanes
  model.cards.forEach((_, i) => {
    const x0 = colX(i) + COL_W + 4
    a.push(right(x0, i < model.cards.length - 1 ? colX(i + 1) - 4 : SITE.x - 4, midY(0), 0, i))
  })
  code.cards.forEach((_, i) => {
    const x0 = colX(i) + COL_W + 4
    a.push(right(x0, i < code.cards.length - 1 ? colX(i + 1) - 4 : SITE.x - 4, midY(1), 1, i))
  })
  // the site down to your browser, then on to Sentry and the rollback
  const sx = SITE.x + SITE.w / 2
  a.push({ d: `M${sx} ${ROW_Y[1] + CARD_H + 4}V${ROW_Y[2] - 6}`, head: `M${sx - 5.5} ${ROW_Y[2] - 13}L${sx} ${ROW_Y[2] - 4}L${sx + 5.5} ${ROW_Y[2] - 13}`, lane: 2, i: -1 })
  a.push(left(SITE.x - 4, colX(4) + COL_W + 4, midY(2), 2, 0))
  a.push(left(colX(4) - 4, colX(3) + COL_W + 4, midY(2), 2, 1))
  return a
})

// ---------- the build-up ----------
const target = (n: number): Channels => ({ l0: 1, l1: n >= 1 ? 1 : 0, l2: n >= 2 ? 1 : 0 })
const beats: Record<number, Seg[]> = {
  1: [{ k: 'l1', to: 1, at: 0, dur: 900, ease: (t) => t }],
  2: [{ k: 'l2', to: 1, at: 0, dur: 900, ease: (t) => t }],
}
const { ch, fade } = useBeats({ target, beats, entry: { from: { l0: 0 }, segs: [{ k: 'l0', to: 1, at: 0, dur: 900, ease: (t) => t }] } })
const laneV = (r: number) => (r === 0 ? ch.l0 : r === 1 ? ch.l1 : ch.l2)
const clamp01 = (v: number) => Math.max(0, Math.min(1, v))
// the cards of a lane come in one after the other, the arrow before each card draws first
const cardIn = (r: number, i: number, n: number) => {
  const v = outCubic(clamp01((laneV(r) - i * (0.6 / n)) / 0.4))
  return { opacity: v, visibility: v > 0.001 ? ('visible' as const) : ('hidden' as const), transform: `translateY(${((1 - v) * 8).toFixed(1)}px)` }
}
const arrowIn = (a: Arrow) => {
  const n = props.lanes[a.lane].cards.length
  const start = a.i < 0 ? 0 : (a.i + 0.6) * (0.6 / n)
  return clamp01((laneV(a.lane) - start) / 0.25)
}
const siteIn = computed(() => cardIn(0, props.lanes[0].cards.length, props.lanes[0].cards.length + 1))
const labelIn = (r: number) => ({ opacity: clamp01(laneV(r) * 3) })
</script>

<template>
  <div class="pipeline" :style="{ opacity: fade }">
    <svg class="arrows" width="1280" height="720" aria-hidden="true">
      <g v-for="(a, k) in arrows" :key="k" :style="{ opacity: arrowIn(a) > 0 ? 1 : 0 }">
        <path :d="a.d" class="line" pathLength="1" :style="{ strokeDashoffset: 1 - arrowIn(a) }" />
        <path :d="a.head" class="head" :style="{ opacity: arrowIn(a) > 0.95 ? 1 : 0 }" />
      </g>
    </svg>

    <div v-for="(lane, r) in lanes" :key="lane.label" class="lane" :style="{ top: ROW_Y[r] - 26 + 'px', left: (r === 2 ? colX(3) : 72) + 'px', ...labelIn(r) }">{{ lane.label }}</div>
    <div v-if="note" class="note" :style="{ left: colX(3) + COL_W + 16 + 'px', top: midY(1) - 50 + 'px', width: SITE.x - colX(3) - COL_W - 32 + 'px', opacity: clamp01((laneV(1) - 0.75) / 0.25) }">{{ note }}</div>

    <template v-for="(cards, r) in cardsAt" :key="'r' + r">
      <div v-for="(c, i) in cards" :key="c.name" class="card" :class="{ check: c.check }"
        :style="{ left: c.x + 'px', top: c.y + 'px', width: c.w + 'px', height: CARD_H + 'px', ...cardIn(r, i, cards.length) }">
        <div class="name">{{ c.name }}</div>
        <div class="tool">{{ c.tool }}</div>
        <span v-if="c.person" class="badge" aria-label="A person starts it">
          <svg width="14" height="14" viewBox="0 0 14 14"><circle cx="7" cy="4.2" r="2.9" /><path d="M1.6 13.4C1.9 9.9 4.2 8.3 7 8.3S12.1 9.9 12.4 13.4Z" /></svg>
        </span>
      </div>
    </template>

    <div class="card site" :class="{ check: site.check }" :style="{ left: SITE.x + 'px', top: ROW_Y[0] + 'px', width: SITE.w + 'px', height: ROW_Y[1] + CARD_H - ROW_Y[0] + 'px', ...siteIn }">
      <div class="name">{{ site.name }}</div>
      <div class="tool">{{ site.tool }}</div>
    </div>

    <div class="legend">
      <span><span class="badge inline"><svg width="14" height="14" viewBox="0 0 14 14"><circle cx="7" cy="4.2" r="2.9" /><path d="M1.6 13.4C1.9 9.9 4.2 8.3 7 8.3S12.1 9.9 12.4 13.4Z" /></svg></span>{{ legend.person }}</span>
      <span><i class="swatch" />{{ legend.auto }}</span>
      <span><i class="swatch heavy" />{{ legend.check }}</span>
    </div>
  </div>
</template>

<style scoped>
.pipeline {
  position: absolute;
  inset: 0;
  pointer-events: none;
}
.arrows {
  position: absolute;
  left: 0;
  top: 0;
}
.line {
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
.lane {
  position: absolute;
  left: 72px;
  font-family: var(--mono);
  font-size: 14px;
  letter-spacing: 0.12em;
  text-transform: uppercase;
  color: var(--muted-2);
}
.note {
  position: absolute;
  white-space: pre-line;
  text-align: center;
  font-size: 15px;
  line-height: 1.2;
  color: var(--muted);
}
.card {
  position: absolute;
  box-sizing: border-box;
  padding: 10px 12px;
  background: var(--card);
  border: 1px solid var(--hair);
  border-radius: 10px;
  box-shadow: 0 1px 0 rgba(22, 22, 22, 0.04), 0 14px 28px -22px rgba(22, 22, 22, 0.4);
}
.card.check {
  border: 2px solid var(--ink);
  padding: 9px 11px;
}
.name {
  font-size: 19px;
  font-weight: 500;
  line-height: 1.15;
  letter-spacing: -0.01em;
}
.tool {
  margin-top: 3px;
  font-size: 15.5px;
  line-height: 1.25;
  color: var(--muted);
}
.site {
  display: flex;
  flex-direction: column;
  justify-content: center;
}
.site .name {
  font-size: 22px;
}
.badge {
  position: absolute;
  top: -10px;
  right: -10px;
  display: grid;
  place-items: center;
  width: 24px;
  height: 24px;
  border-radius: 50%;
  background: var(--ink);
  border: 2px solid var(--paper);
}
.badge svg {
  fill: var(--paper);
}
.badge.inline {
  position: relative;
  top: 0;
  right: 0;
  display: inline-grid;
  margin-right: 8px;
  vertical-align: -6px;
}
.legend {
  position: absolute;
  left: 72px;
  top: 610px;
  display: flex;
  gap: 32px;
  font-size: 17px;
  color: var(--muted);
}
.legend > span {
  display: inline-flex;
  align-items: center;
}
.swatch {
  display: inline-block;
  width: 26px;
  height: 18px;
  margin-right: 8px;
  border: 1px solid var(--hair);
  border-radius: 5px;
  background: var(--card);
}
.swatch.heavy {
  border: 2px solid var(--ink);
}
</style>
