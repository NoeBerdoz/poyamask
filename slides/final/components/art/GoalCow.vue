<script setup lang="ts">
// One goal of the goals slide: a cow of the désalpe in her column, her patch of sky, and the
// goal's label under the ground line. GoalsFeast.vue places five of them and moves two numbers:
// walk (the entry, 0 to 1) and v (this goal's beat, 0 to 1 over its duration). She starts
// plain, without crown, bell or flowers; on her click she receives what the goal's result
// earns, as goals-plan.ts tells it: the feast (met), the storm (missed) or a thought bubble
// with three dots (pending). At v = 1 she shows the end state of the click (print, thumbnails,
// jumps); idle is true only in the live view, where the bubble's dots keep pulsing.
import { computed } from 'vue'
import { BELL_AT, GY, POLL, SLOTS } from './goals-art'
import { BELL_K, DROOP, DUR, FLOWERS, HEAD_PIVOT, LINE_GAP, LOOKS, MET, MISSED, PENDING, S, SKY, STATUS_AT, THINK_DOTS, boltOf, crownT, droopAt, flashAt, headAngleAt, originX, outCubic, thinkTrail, win, type Kind, type Status } from './goals-plan'

type Line = { text: string; kind: Kind }
const props = defineProps<{
  i: number
  cx: number
  goal: { id: string; name: string; status: Status; lines: Line[] }
  v: number
  walk: number
  idle?: boolean
}>()

const clamp01 = (x: number) => Math.max(0, Math.min(1, x))
const outBack = (t: number) => 1 + 2.4 * (t - 1) ** 3 + 1.4 * (t - 1) ** 2
const f1 = (n: number) => n.toFixed(1)
const f3 = (n: number) => n.toFixed(3)
// elements of a status are mounted with the cow and only shown at their moment, so a beat creates no DOM
const vis = (x: number) => (x > 0 ? 'visible' : 'hidden')

const look = computed(() => LOOKS[props.i])
const st = computed(() => props.goal.status)
const isMet = computed(() => st.value === 'met')
const isMissed = computed(() => st.value === 'missed')
const isPending = computed(() => st.value === 'pending')
const on = computed(() => props.v > 0) // this goal has been read
const ms = computed(() => (props.v >= 1 ? Infinity : props.v * DUR[st.value])) // time since the click
const settled = computed(() => props.v >= 1)
const metT = (a: number, b: number) => (isMet.value && on.value ? win(ms.value, a, b) : 0)
const misT = (a: number, b: number) => (isMissed.value && on.value ? win(ms.value, a, b) : 0)
const penT = (a: number, b: number) => (isPending.value && on.value ? win(ms.value, a, b) : 0)
const live = computed(() => on.value && ms.value !== Infinity)

// ---- the entry: the cow walks in, her legs stepping through the band's four gait poses
const WALK = 150
const walkT = computed(() => clamp01((props.walk * 1500 - props.i * 60) / 1260))
const walked = computed(() => WALK * outCubic(walkT.value))
const legsWalk = computed(() => (walkT.value >= 1 ? '#pb-cL4' : `#pb-cL${Math.floor(walked.value / 9) % 4}`))
const bob = computed(() => (walkT.value >= 1 ? 0 : -1.3 * Math.abs(Math.sin((walked.value / 9) * Math.PI))))

// ---- met: the collar and the gold bell, the crown and its flowers, the feast
const bell = computed(() => metT(MET.bell, MET.bell + 300))
const garland = computed(() => metT(MET.garland, MET.garland + 380))
const bloom = (k: number) => metT(MET.flower + k * MET.flowerGap, MET.flower + k * MET.flowerGap + MET.bloom)
const bouquet = computed(() => metT(MET.bouquet, MET.bouquet + 520))
const ribbons = computed(() => metT(MET.ribbons, MET.ribbons + 300))
const bunting = computed(() => metT(MET.bunting, MET.bunting + 520))
const burstShow = computed(() => metT(MET.burstShow, MET.burstShow + 520))
const groundConfetti = computed(() => metT(MET.ground, MET.ground + 400))
const hop = computed(() => (isMet.value && live.value ? 13 * Math.sin(Math.PI * win(ms.value, MET.hop, MET.hop + 440)) : 0))
// the bell rings as it is hung, and again, long, when she hops
const RINGS = [
  { t: MET.ring, a: 12, tau: 320, per: 300 },
  { t: MET.hop + 60, a: 22, tau: 640, per: 380 },
]
const bellSwing = computed(() => {
  if (!isMet.value || !live.value) return 0
  let a = 0
  for (const r of RINGS) {
    const t = ms.value - r.t
    if (t > 0 && t < 2400) a += r.a * Math.exp(-t / r.tau) * Math.sin((2 * Math.PI * t) / r.per)
  }
  return a
})
// the sound of each ring: two arcs that spread and fade beside the bell (a fixed set of four)
const arcs = computed(() => {
  if (!isMet.value || !live.value) return []
  const out: { r: number; o: number }[] = []
  for (const r of RINGS) {
    const big = r.a > 15
    const p = (ms.value - r.t) / (big ? 900 : 560)
    if (p > 0 && p < 1) for (const k of [0, 1]) out.push({ r: (9 + k * 5) * (0.85 + 0.5 * p) * (big ? 1.25 : 1), o: (1 - p) * (k ? 0.7 : 1) })
  }
  return out
})
const arcD = (k: number) => {
  const a = arcs.value[k]
  if (!a) return 'M0 0'
  return `M${f1(a.r * 0.64)} ${f1(-a.r * 0.77)}A${f1(a.r)} ${f1(a.r)} 0 0 1 ${f1(a.r * 0.64)} ${f1(a.r * 0.77)}`
}
// the bell is hung with a pop, then swings
const bellT = computed(() => `translate(${BELL_AT[0]} ${BELL_AT[1]}) rotate(${f1(bellSwing.value)}) scale(${f3(BELL_K * Math.max(0.001, outBack(bell.value)))})`)
const collar = computed(() => metT(0, 200))
// the crown grows from the poll, its flowers open on it one after the other
const garlandT = computed(() => `translate(${POLL[0]} ${POLL[1]}) scale(${f3(Math.max(0.001, outBack(garland.value)))}) translate(${-POLL[0]} ${-POLL[1]})`)
const SLOT = SLOTS[FLOWERS] // the flower places of the crown
const flowerT = (k: number) => {
  const [x, y] = SLOT[k]
  const b = bloom(k)
  return `translate(${x} ${y}) rotate(${f1(-50 * (1 - b))}) scale(${f3(Math.max(0.001, outBack(b)))})`
}
const bouquetT = computed(() => `translate(86 -74) scale(${f3(Math.max(0.001, outBack(bouquet.value)))}) translate(-86 74)`)

// ---- missed: the storm, its flash and its bolt, she hangs her head in the rain
const cloud = computed(() => misT(MISSED.cloud, MISSED.cloud + 560))
const rainLines = computed(() => misT(MISSED.lines, MISSED.lines + 450))
const bolt = computed(() => misT(MISSED.bolt, MISSED.bolt + 70))
const flash = computed(() => (isMissed.value && live.value ? flashAt(ms.value - MISSED.bolt) : 0))
const droop = computed(() => (on.value ? droopAt(st.value, ms.value) : 0))
// her back sags a little as she hangs her head: the legs shorten by DROOP.dy, the body follows
const sink = computed(() => DROOP.dy * droop.value)
const legsT = computed(() => (sink.value > 0 ? `translate(0 -33) scale(1 ${f3((33 - sink.value) / 33)}) translate(0 33)` : ''))

// ---- pending: three small circles rise from her head, the thought bubble opens, its dots come
const trailPop = (k: number) => penT(PENDING.trail + k * PENDING.trailGap, PENDING.trail + k * PENDING.trailGap + 220)
const bubble = computed(() => penT(PENDING.bubble, PENDING.bubbleEnd))
const dotIn = (k: number) => penT(PENDING.dots + k * PENDING.dotGap, PENDING.dots + k * PENDING.dotGap + 200)

// ---- the head: what each beat does to it (goals-plan.ts headAngleAt)
const headAngle = computed(() => (on.value ? headAngleAt(props.i, st.value, ms.value) : look.value.angle))
const headT = computed(() => `rotate(${f1(headAngle.value)} ${HEAD_PIVOT[0]} ${HEAD_PIVOT[1]})`)
const cowT = computed(() => `translate(${f1(originX(props.cx) - WALK + walked.value)} ${f1(GY + bob.value - hop.value)}) scale(${S})`)

// the sky of the column
const [skyX, skyY] = [props.cx - 128, 180]
const burst1 = SKY.burst(props.cx, props.i)
const burst2 = SKY.burst2(props.cx, props.i)
const storm = SKY.storm(props.cx, props.i)
const think = SKY.think(props.cx)
const trail = thinkTrail(props.cx, props.i)
const boltG = boltOf(props.cx, props.i)
// confetti left on the grass after the feast, the same every time
const ground = Array.from({ length: 22 }, (_, k) => {
  const r = (n: number) => ((Math.sin((k + 1) * 12.9898 + n * 78.233 + props.i * 3.1) * 43758.5453) % 1 + 1) % 1
  return { x: props.cx - 116 + r(1) * 232, y: GY - 2 + r(2) * 3, a: r(3) * 180, c: ['var(--pg-gold)', 'var(--pg-choc)', 'var(--pg-leaf)', 'var(--pg-gold-2)', 'var(--ink)'][k % 5] }
})
const rain = Array.from({ length: 15 }, (_, k) => ({ x: props.cx - 82 + k * 12 + (k % 3) * 2, y: storm[1] + 36 + (k % 4) * 10 }))

// ---- the label: the name lights up, then the verdict, then each line with its box
const lit = computed(() => (on.value ? (ms.value === Infinity ? 1 : 0.4 + 0.6 * clamp01(ms.value / 240)) : 0.4))
const shown = computed(() => (on.value ? clamp01((ms.value - STATUS_AT[st.value]) / 260) : 0))
const lineAt = (k: number) => STATUS_AT[st.value] + 140 + k * LINE_GAP
const lineO = (k: number) => (on.value ? clamp01((ms.value - lineAt(k)) / 240) : 0)
const tick = (k: number) => outCubic(clamp01((ms.value - lineAt(k) - 120) / 260))
</script>

<template>
  <div class="goal-cow" :data-goal="goal.id" :data-status="goal.status">
    <svg class="art" :viewBox="`${skyX} ${skyY} 256 340`" :style="{ left: skyX + 'px', top: skyY + 'px' }" width="256" height="340" aria-hidden="true">
      <!-- a goal met: the frozen rockets and the bunting -->
      <g v-if="isMet" :opacity="f3(burstShow)" :visibility="vis(burstShow)">
        <use href="#pg-burst" class="burst-gold" :transform="`translate(${burst1[0]} ${burst1[1]}) scale(${f3(0.7 + 0.42 * outCubic(burstShow))})`" />
        <use href="#pg-burst" class="burst-leaf" :transform="`translate(${burst2[0]} ${burst2[1]}) scale(${f3(0.45 + 0.22 * outCubic(burstShow))}) rotate(10)`" />
      </g>
      <g v-if="isMet" :transform="`translate(${cx} ${f1(SKY.bunting - 34 * (1 - outBack(bunting)))})`" :opacity="f3(Math.min(1, bunting * 3))" :visibility="vis(bunting)">
        <use href="#pg-bunting" />
      </g>
      <!-- a goal missed: the rain, the storm cloud, the bolt -->
      <g v-if="isMissed" :opacity="f3(rainLines)" :visibility="vis(rainLines)" class="rain">
        <line v-for="(r, k) in rain" :key="k" :x1="r.x" :y1="r.y" :x2="r.x - 5" :y2="r.y + 26" />
      </g>
      <g v-if="isMissed" :transform="`translate(${f1(storm[0] - 70 * (1 - outCubic(cloud)))} ${storm[1]}) scale(0.95)`" :opacity="f3(Math.min(1, cloud * 2))" :visibility="vis(cloud)">
        <use href="#pg-storm" />
        <!-- the lightning lights the cloud from inside, for a moment -->
        <use href="#pg-storm" class="lit" :opacity="f3(flash)" :visibility="vis(flash)" />
      </g>
      <use v-if="isMissed" :visibility="vis(bolt)" href="#pg-bolt" :transform="`translate(${f1(boltG.x)} ${f1(boltG.y)}) rotate(${boltG.deg}) scale(${boltG.k} ${f3(boltG.k * Math.max(0.001, bolt))})`" />
      <!-- a goal pending: her thought bubble, three dots in it; they pulse in the live view -->
      <g v-if="isPending">
        <circle v-for="(c, k) in trail" :key="k" :cx="f1(c.x)" :cy="f1(c.y)" :r="f1(c.r * outBack(trailPop(k)))" class="bubble" :visibility="vis(trailPop(k))" />
        <g :transform="`translate(${think[0]} ${think[1]}) scale(${f3(Math.max(0.001, outBack(bubble)))})`" :visibility="vis(bubble)">
          <use href="#pg-think" />
          <g :class="{ typing: idle && settled }">
            <circle v-for="(x, k) in THINK_DOTS" :key="k" :cx="x" cy="0" :r="f1(5.4 * outBack(dotIn(k)))" class="dot" :style="{ animationDelay: `${k * 0.28}s` }" :visibility="vis(dotIn(k))" />
          </g>
        </g>
      </g>

      <!-- the cow -->
      <g :transform="cowT">
        <g clip-path="url(#pg-ground)">
          <g :transform="`translate(0 ${f1(sink)})`">
            <use :href="legsWalk" :transform="legsT" />
            <use :href="'#pb-' + look.body" />
            <use :href="'#pb-cP' + look.patches" />
            <!-- a goal met: her embroidered collar and her gold bell -->
            <use v-if="isMet" href="#pb-cKq" :opacity="f3(collar)" :visibility="vis(collar)" />
            <g v-if="isMet" :transform="bellT" :visibility="vis(bell)">
              <use href="#pb-bB" class="bell-gold" />
            </g>
            <!-- the head, and for a goal met her crown -->
            <g :transform="headT">
              <use v-if="isMet" href="#pg-ribbons" :opacity="f3(ribbons)" :visibility="vis(ribbons)" />
              <use :href="'#pb-' + look.head" />
              <!-- a goal met: she smiles, her eye closed in a happy arc (head frame, cow-shape.ts EYE and MOUTH) -->
              <g v-if="isMet" class="happy" :opacity="f3(collar)" :visibility="vis(collar)">
                <ellipse class="ink" cx="87.2" cy="-50.8" rx="2.5" ry="1.9" />
                <path class="ink-line" d="M98.4 -32.4 L103 -32.8" />
                <path class="smile" d="M85.1 -50.1 Q87.2 -53.4 89.5 -50.5" />
                <path class="smile" d="M97.8 -33.6 Q100.5 -30.9 103.3 -33.3" />
              </g>
              <g v-if="isMet" :transform="crownT" :visibility="vis(garland)">
                <g :transform="garlandT"><use href="#pg-crown" /></g>
                <use :visibility="vis(bouquet)" href="#pg-qBloom" :transform="bouquetT" />
                <use v-for="k in FLOWERS" :key="k" :href="k === 1 ? '#pg-flW' : '#pg-flG'" :transform="flowerT(k - 1)" :visibility="vis(bloom(k - 1))" />
              </g>
            </g>
          </g>
        </g>
        <!-- the sound of the bell -->
        <g v-if="isMet" class="arcs" :transform="`translate(${BELL_AT[0] + 4} ${BELL_AT[1] + 11})`" :visibility="arcs.length ? 'visible' : 'hidden'">
          <path v-for="k in 4" :key="k" :d="arcD(k - 1)" :opacity="f3(arcs[k - 1]?.o ?? 0)" />
        </g>
      </g>

      <!-- confetti left on the grass -->
      <g v-if="isMet" :opacity="f3(groundConfetti)" :visibility="vis(groundConfetti)">
        <rect v-for="(c, k) in ground" :key="k" :x="c.x - 3.5" :y="c.y - 1.5" width="7" height="3" :fill="c.c" :transform="`rotate(${f1(c.a)} ${c.x} ${c.y})`" />
      </g>
    </svg>

    <div class="label" :class="[goal.status, { on }]" :style="{ left: cx + 'px', top: GY + 16 + 'px' }">
      <div class="name" :style="{ opacity: lit }"><span class="id">{{ goal.id }}</span> {{ goal.name }}</div>
      <div class="status" :style="{ opacity: shown, transform: `translateY(${f1((1 - shown) * 5)}px)` }">
        <svg v-if="goal.status === 'pending'" class="ico dots" viewBox="0 0 20 20" aria-hidden="true">
          <g :class="{ typing: idle && settled }">
            <circle v-for="k in 3" :key="k" :cx="4 + (k - 1) * 6" cy="10.5" r="2.1" class="dot" :style="{ animationDelay: `${(k - 1) * 0.28}s` }" />
          </g>
        </svg>
        <svg v-else class="ico" viewBox="0 0 16 16" aria-hidden="true">
          <path v-if="goal.status === 'met'" d="M3.4 8.4 6.6 11.4 12.8 4.6" class="mark" pathLength="1" :style="{ strokeDashoffset: 1 - shown }" />
          <template v-else>
            <path d="M4 4 12 12" class="mark" pathLength="1" :style="{ strokeDashoffset: 1 - win(shown, 0, 0.55) }" />
            <path d="M12 4 4 12" class="mark" pathLength="1" :style="{ strokeDashoffset: 1 - win(shown, 0.45, 1) }" />
          </template>
        </svg>
        {{ goal.status }}
      </div>
      <div v-for="(l, k) in goal.lines" :key="l.text" class="part" :class="l.kind" :style="{ opacity: lineO(k), transform: `translateY(${f1((1 - lineO(k)) * 6)}px)` }">
        <svg class="cb" viewBox="0 0 16 16" aria-hidden="true">
          <rect x="1" y="1" width="14" height="14" rx="3" class="cb-box" />
          <path v-if="l.kind === 'pass'" d="M4.3 8.2 7 10.9 12 5.2" pathLength="1" class="cb-mark" :style="{ strokeDashoffset: 1 - tick(k) }" />
          <template v-else-if="l.kind === 'miss'">
            <path d="M5 5 11 11" pathLength="1" class="cb-mark" :style="{ strokeDashoffset: 1 - win(tick(k), 0, 0.55) }" />
            <path d="M11 5 5 11" pathLength="1" class="cb-mark" :style="{ strokeDashoffset: 1 - win(tick(k), 0.45, 1) }" />
          </template>
        </svg>{{ l.text }}
      </div>
    </div>
  </div>
</template>

<style scoped>
.art {
  position: absolute;
  overflow: visible;
}
.burst-gold {
  --pg-burst: var(--pg-gold);
}
.burst-leaf {
  --pg-burst: var(--pg-leaf);
}
.bell-gold {
  --pa-ink: var(--pg-gold);
}
.lit {
  --pg-storm: #f3f2ec;
}
.happy .ink {
  fill: var(--ink);
}
.happy .ink-line {
  stroke: var(--ink);
  stroke-width: 1.8;
}
.happy .smile {
  fill: none;
  stroke: var(--paper);
  stroke-width: 0.9;
  stroke-linecap: round;
}
.rain line {
  stroke: var(--pg-rain);
  stroke-width: 1.6;
  stroke-linecap: round;
}
.arcs path {
  fill: none;
  stroke: var(--ink);
  stroke-width: 1;
  stroke-linecap: round;
}
/* the thought bubble: white paper, ink rim; its dots pulse one after the other, slowly (the
   same three dots stand for pending in the label) */
.bubble {
  fill: var(--pg-cloud);
  stroke: var(--ink);
  stroke-width: 2.2;
}
.dot {
  fill: var(--ink);
}
.typing .dot {
  animation: pg-type 2.1s ease-in-out infinite;
}
@keyframes pg-type {
  0%,
  55%,
  100% {
    opacity: 1;
  }
  25% {
    opacity: 0.22;
  }
}

/* the label: one column under the cow */
.label {
  position: absolute;
  width: 216px;
  transform: translateX(-50%);
  text-align: center;
}
.name {
  font-size: 20px;
  font-weight: 500;
  line-height: 1.2;
  color: var(--ink);
  white-space: nowrap;
}
.id {
  font-family: var(--mono);
  font-size: 17px;
  font-weight: 400;
  letter-spacing: 0.04em;
  color: var(--muted-2);
}
.status {
  margin-top: 3px;
  font-size: 18px;
  line-height: 1.3;
  color: var(--muted-2);
}
.label.met .status {
  color: var(--ink);
}
.label.missed .status {
  color: var(--red);
}
.label.pending .status {
  color: var(--muted);
}
.ico {
  display: inline-block;
  width: 19px;
  height: 19px;
  margin-right: 5px;
  vertical-align: -3px;
  overflow: visible;
}
.ico .mark {
  fill: none;
  stroke: currentColor;
  stroke-width: 2.4;
  stroke-linecap: round;
  stroke-linejoin: round;
  stroke-dasharray: 1;
}
.dots .dot {
  fill: currentColor;
}
.part {
  margin-top: 6px;
  font-size: 18px;
  line-height: 1.25;
  color: var(--ink);
  text-wrap: balance;
}
.part.miss {
  color: var(--red);
}
.part.todo {
  color: var(--muted);
}
/* a part's small box: ticked in ink, crossed in red, or left empty */
.cb {
  display: inline-block;
  width: 18px;
  height: 18px;
  margin-right: 6px;
  vertical-align: -3px;
  overflow: visible;
}
.cb-box {
  fill: var(--card);
  stroke: currentColor;
  stroke-width: 1.5;
}
.part.todo .cb-box {
  stroke: var(--muted-2);
}
.cb-mark {
  fill: none;
  stroke: currentColor;
  stroke-width: 2.3;
  stroke-linecap: round;
  stroke-linejoin: round;
  stroke-dasharray: 1;
}
@media (prefers-reduced-motion: reduce) {
  .typing .dot {
    animation: none;
  }
}
</style>
