<script setup lang="ts">
// One goal of the goals slide: a cow of the désalpe with her crown, her bell and her own patch
// of sky, and the goal's label under the ground line. GoalsFeast.vue places five of them and
// moves two numbers: walk (the entry, 0 to 1) and v (this goal's beat, 0 to 1 over dur ms).
// Everything else follows from the goal's status and the kinds of its parts, as goals-plan.ts
// describes; at v = 1 the cow shows the end state of the click (print, thumbnails, jumps).
import { computed } from 'vue'
import { GY, LIE, SLOTS, SLOT_R, BELL_AT } from './goals-art'
import { S, BELL_K, HEAD_PIVOT, LIFT, LOOKS, MET, MISSED, SKY, boltOf, crownT, endAngle, originX, slotOnSlide, smallCloudAt, timeline, type Kind, type Status } from './goals-plan'

type Line = { text: string; kind: Kind }
const props = defineProps<{
  i: number
  cx: number
  goal: { id: string; name: string; status: Status; lines: Line[] }
  slots: Kind[]
  v: number
  walk: number
}>()

const clamp01 = (x: number) => Math.max(0, Math.min(1, x))
const win = (t: number, a: number, b: number) => clamp01((t - a) / (b - a))
const outCubic = (t: number) => 1 - (1 - t) ** 3
const inOutCubic = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2)
const outBack = (t: number) => 1 + 2.4 * (t - 1) ** 3 + 1.4 * (t - 1) ** 2
const f1 = (n: number) => n.toFixed(1)
const f3 = (n: number) => n.toFixed(3)
// elements of a status are mounted with the cow and only shown at their moment, so a beat creates no DOM
const vis = (x: number) => (x > 0 ? 'visible' : 'hidden')

const look = computed(() => LOOKS[props.i])
const tl = computed(() => timeline(props.goal.status, props.slots))
const ms = computed(() => (props.v >= 1 ? Infinity : props.v * tl.value.dur))
const st = computed(() => props.goal.status)
const sv = computed(() => ms.value - tl.value.verdict) // time since the verdict began
const on = computed(() => props.v > 0) // this goal has been read
const places = computed(() => SLOTS[props.slots.length] ?? [])

// ---- the entry: the cow walks in, her legs stepping through the band's four gait poses
const WALK = 150
const walkT = computed(() => clamp01((props.walk * 1500 - props.i * 60) / 1260))
const walked = computed(() => WALK * outCubic(walkT.value))
const legsWalk = computed(() => (walkT.value >= 1 ? '#pb-cL4' : `#pb-cL${Math.floor(walked.value / 9) % 4}`))
const bob = computed(() => (walkT.value >= 1 ? 0 : -1.3 * Math.abs(Math.sin((walked.value / 9) * Math.PI))))

// ---- the parts, each in its own place on the crown
const partT = (k: number) => ms.value - tl.value.starts[k]
const bloom = (k: number) => clamp01(partT(k) / 420)
// the bell rings once per part that passed, and long for a goal met
const rings = computed(() => {
  const r: { t: number; a: number; tau: number; per: number }[] = []
  props.slots.forEach((kind, k) => {
    if (kind === 'pass') r.push({ t: tl.value.starts[k] + 90, a: 10, tau: 280, per: 300 })
  })
  if (st.value === 'met') r.push({ t: tl.value.verdict + MET.ring, a: 22, tau: 640, per: 380 })
  return r
})
const bellSwing = computed(() => {
  if (ms.value === Infinity) return 0
  let a = 0
  for (const r of rings.value) {
    const t = ms.value - r.t
    if (t > 0 && t < 2400) a += r.a * Math.exp(-t / r.tau) * Math.sin((2 * Math.PI * t) / r.per)
  }
  return a
})
// the sound of each ring: two arcs that spread and fade beside the bell
const arcs = computed(() => {
  if (ms.value === Infinity) return []
  const out: { r: number; o: number }[] = []
  for (const r of rings.value) {
    const big = r.a > 15
    const p = (ms.value - r.t) / (big ? 900 : 560)
    if (p > 0 && p < 1) for (const k of [0, 1]) out.push({ r: (9 + k * 5) * (0.85 + 0.5 * p) * (big ? 1.25 : 1), o: (1 - p) * (k ? 0.7 : 1) })
  }
  return out
})

// a fixed set of four arcs, so a ring never adds or removes elements
const arcD = (k: number) => {
  const a = arcs.value[k]
  if (!a) return 'M0 0'
  return `M${f1(a.r * 0.64)} ${f1(-a.r * 0.77)}A${f1(a.r)} ${f1(a.r)} 0 0 1 ${f1(a.r * 0.64)} ${f1(a.r * 0.77)}`
}

// ---- the verdict
const isMet = computed(() => st.value === 'met')
const isMissed = computed(() => st.value === 'missed')
const metT = (a: number, b: number) => (isMet.value ? win(sv.value, a, b) : 0)
const misT = (a: number, b: number) => (isMissed.value ? win(sv.value, a, b) : 0)
const gold = computed(() => metT(MET.gold, MET.gold + 300))
const tree = computed(() => metT(MET.tree, MET.tree + 520)) // the queen's bouquet
const ribbons = computed(() => metT(MET.tree + 120, MET.tree + 420))
const hop = computed(() => (isMet.value && ms.value !== Infinity ? 13 * Math.sin(Math.PI * win(sv.value, MET.hop, MET.hop + 440)) : 0))
const bunting = computed(() => metT(MET.bunting, MET.bunting + 520))
const burstShow = computed(() => metT(MET.burstShow, MET.burstShow + 520))
const groundConfetti = computed(() => metT(MET.ground, MET.ground + 400))
const dim = computed(() => misT(0, 520))
const cloud = computed(() => misT(MISSED.cloud, MISSED.cloud + 520))
const rainLines = computed(() => misT(1250, 1700))
// the bolt strikes the bell, then fades: the storm's end state keeps cloud, rain and the cracked bell
const bolt = computed(() => (isMissed.value && ms.value !== Infinity ? win(sv.value, MISSED.bolt, MISSED.bolt + 60) * (1 - win(sv.value, MISSED.boltOut, MISSED.boltOut + 300)) : 0))
const flash = computed(() => (isMissed.value && sv.value >= MISSED.bolt && sv.value < MISSED.bolt + 200 ? 0.8 * (1 - (sv.value - MISSED.bolt) / 200) : 0))
const crack = computed(() => misT(MISSED.crack, MISSED.crack + 140))
const fall = computed(() => misT(MISSED.fall, MISSED.land))
const wilt = computed(() => misT(MISSED.wilt, MISSED.wilt + 420))
const lie = computed(() => inOutCubic(misT(MISSED.lie, MISSED.lieEnd)))

// the head: a toss when the goal is read, then up (pending, met) or down to the grass (missed)
const headAngle = computed(() => {
  let a = look.value.angle
  if (on.value && ms.value !== Infinity) a += -7 * Math.sin(Math.PI * win(ms.value, 0, 380))
  if (st.value === 'pending') a += LIFT.pending * outCubic(win(sv.value, 0, 460))
  if (isMet.value) a += LIFT.met * outCubic(win(sv.value, 0, 420))
  a += (LIE.head.angle - look.value.angle) * lie.value
  return a
})
const headT = computed(() => `translate(${f1(LIE.head.dx * lie.value)} ${f1(LIE.head.dy * lie.value)}) rotate(${f1(headAngle.value)} ${HEAD_PIVOT[0]} ${HEAD_PIVOT[1]})`)

// the body sinks as the legs fold; past half way the folded legs take over
const sink = computed(() => LIE.dy * lie.value)
const legs = computed(() => (lie.value > 0.5 ? '#pg-legsLie' : legsWalk.value))
const legsT = computed(() => (lie.value > 0 && lie.value <= 0.5 ? `translate(0 -33) scale(1 ${f3((33 - sink.value) / 33)}) translate(0 33)` : ''))
const cowT = computed(() => `translate(${f1(originX(props.cx) - WALK + walked.value)} ${f1(GY + bob.value - hop.value)}) scale(${S})`)

// the bell: hanging and swinging, or falling once cracked, to rest crooked on its rim
const bellHang = computed(() => `translate(${BELL_AT[0]} ${BELL_AT[1]}) rotate(${f1(bellSwing.value)}) scale(${BELL_K})`)
const BELL_REST = { x: 118, y: -22.1, r: 18 }
const bellFall = computed(() => {
  const f = fall.value
  const bounce = isMissed.value && ms.value !== Infinity ? -3.5 * Math.sin(Math.PI * win(sv.value, MISSED.land, MISSED.land + 170)) : 0
  const x = BELL_AT[0] + (BELL_REST.x - BELL_AT[0]) * f
  const y = BELL_AT[1] + (BELL_REST.y - BELL_AT[1]) * f * f + bounce // falling: slow, then fast
  return `translate(${f1(x)} ${f1(y)}) rotate(${f1(BELL_REST.r * outCubic(f))}) scale(${BELL_K})`
})

// the flowers of the crown (drawn in the crown frame, see crownT)
const flowerT = (k: number) => {
  const [x, y] = places.value[k]
  const b = bloom(k)
  const droop = 38 * wilt.value
  return `translate(${x} ${f1(y + 2 * wilt.value)}) rotate(${f1(-50 * (1 - b) + droop)}) scale(${f3(Math.max(0.001, outBack(b)))})`
}
const wiltT = (k: number) => {
  const [x, y] = places.value[k]
  const b = bloom(k)
  return `translate(${x} ${y}) scale(${f3(Math.max(0.001, outBack(Math.min(1, b * 1.4))))}) rotate(${f1(-20 + 34 * outCubic(win(partT(k), 200, 620)))})`
}
const waitO = (k: number) => clamp01(partT(k) / 300)

// the small cloud of a part missed on a goal still pending, over its wilted flower
const missK = computed(() => props.slots.indexOf('miss'))
const cloudS = computed(() => (st.value === 'pending' && missK.value >= 0 ? clamp01(partT(missK.value) / 320) : 0))
const small = computed(() => (missK.value >= 0 ? smallCloudAt(slotOnSlide(props.cx, endAngle(props.i, 'pending'), props.slots.length, missK.value)) : [0, 0]))

// the sky of the column
const [skyX, skyY] = [props.cx - 128, 180]
const burst1 = SKY.burst(props.cx, props.i)
const burst2 = SKY.burst2(props.cx, props.i)
const storm = SKY.storm(props.cx, props.i)
const boltG = boltOf(props.cx, props.i)
// confetti left on the grass after the feast, the same every time
const ground = Array.from({ length: 22 }, (_, k) => {
  const r = (n: number) => ((Math.sin((k + 1) * 12.9898 + n * 78.233 + props.i * 3.1) * 43758.5453) % 1 + 1) % 1
  return { x: props.cx - 116 + r(1) * 232, y: GY - 2 + r(2) * 3, a: r(3) * 180, c: ['var(--pg-gold)', 'var(--pg-choc)', 'var(--pg-leaf)', 'var(--pg-gold-2)', 'var(--ink)'][k % 5] }
})
const rain = Array.from({ length: 15 }, (_, k) => ({ x: props.cx - 82 + k * 12 + (k % 3) * 2, y: storm[1] + 36 + (k % 4) * 10 }))

// ---- the label
const lit = computed(() => (on.value ? (ms.value === Infinity ? 1 : 0.4 + 0.6 * clamp01(ms.value / 240)) : 0.4))
const shown = computed(() => (on.value ? clamp01(sv.value / 260) : 0))
const lineO = (k: number) => (on.value ? clamp01((ms.value - tl.value.starts[k] + 80) / 240) : 0)
const mark = (k: number) => outCubic(clamp01((ms.value - tl.value.starts[k] - 140) / 260))
</script>

<template>
  <div class="goal-cow" :data-goal="goal.id">
    <svg class="art" :viewBox="`${skyX} ${skyY} 256 340`" :style="{ left: skyX + 'px', top: skyY + 'px' }" width="256" height="340" aria-hidden="true">
      <!-- a goal missed: the sky darkens -->
      <rect v-if="isMissed" :x="cx - 150" y="186" width="300" :height="GY + 4 - 186" fill="url(#pg-dim)" :opacity="f3(dim)" :visibility="vis(dim)" />
      <!-- a goal met: the frozen rockets, the bunting -->
      <g v-if="isMet" :opacity="f3(burstShow)" :visibility="vis(burstShow)">
        <use href="#pg-burst" class="burst-gold" :transform="`translate(${burst1[0]} ${burst1[1]}) scale(${f3(0.7 + 0.42 * outCubic(burstShow))})`" />
        <use href="#pg-burst" class="burst-leaf" :transform="`translate(${burst2[0]} ${burst2[1]}) scale(${f3(0.45 + 0.22 * outCubic(burstShow))}) rotate(10)`" />
      </g>
      <g v-if="isMet" :transform="`translate(${cx} ${f1(SKY.bunting - 34 * (1 - outBack(bunting)))})`" :opacity="f3(Math.min(1, bunting * 3))" :visibility="vis(bunting)">
        <use href="#pg-bunting" />
      </g>
      <!-- a goal missed: the storm cloud, its rain, the bolt -->
      <g v-if="isMissed" :opacity="f3(rainLines)" :visibility="vis(rainLines)" class="rain">
        <line v-for="(r, k) in rain" :key="k" :x1="r.x" :y1="r.y" :x2="r.x - 5" :y2="r.y + 26" />
      </g>
      <g v-if="isMissed" :transform="`translate(${f1(storm[0] - 70 * (1 - outCubic(cloud)))} ${storm[1]}) scale(0.95)`" :opacity="f3(Math.min(1, cloud * 2))" :visibility="vis(cloud)">
        <use href="#pg-storm" />
      </g>
      <use v-if="isMissed" :visibility="vis(bolt)" href="#pg-bolt" :transform="`translate(${f1(boltG.x)} ${f1(boltG.y)}) rotate(${f1(boltG.deg)}) scale(${f3(boltG.k)} ${f3(boltG.k * Math.min(1, bolt * 4))})`" :opacity="f3(bolt)" />
      <!-- a part missed on a goal still waiting: a small grey cloud over its wilted flower -->
      <g v-if="st === 'pending' && missK >= 0" :transform="`translate(${f1(small[0] - 26 * (1 - outCubic(cloudS)))} ${f1(small[1])}) scale(1.4)`" :opacity="f3(cloudS)" :visibility="vis(cloudS)">
        <use href="#pg-cloudS" />
      </g>

      <!-- the cow -->
      <g :transform="cowT">
        <g clip-path="url(#pg-ground)">
          <g :transform="`translate(0 ${f1(sink)})`">
            <use :href="legs" :transform="legsT" />
            <use :href="'#pb-' + look.body" />
            <use :href="'#pb-cP' + look.patches" />
            <use href="#pb-cKq" />
            <!-- the bell, hanging and ringing (gold for a goal met) -->
            <g :transform="bellHang" :visibility="fall > 0 ? 'hidden' : 'visible'">
              <use href="#pb-bB" />
              <use v-if="isMet" href="#pb-bB" class="bell-gold" :opacity="f3(gold)" :visibility="vis(gold)" />
              <polyline v-if="isMissed" :visibility="vis(crack)" class="crack draw" points="1.3,1.2 -0.7,3.5 1.5,5.8 -0.9,8.3 1,10.5 -0.4,12.4" pathLength="1" :stroke-dashoffset="f3(1 - crack)" />
            </g>
            <!-- the head and her crown -->
            <g :transform="headT">
              <use v-if="isMet" href="#pg-ribbons" :opacity="f3(ribbons)" :visibility="vis(ribbons)" />
              <use :href="'#pb-' + look.head" />
              <g :transform="crownT">
                <use href="#pg-crown" />
                <use v-if="isMet" :visibility="vis(tree)" href="#pg-qBloom" :transform="`translate(86 -74) scale(${f3(Math.max(0.001, outBack(tree)))}) translate(-86 74)`" />
                <template v-for="(kind, k) in slots" :key="k">
                  <g v-if="kind === 'todo'" :transform="`translate(${places[k][0]} ${places[k][1]})`" :opacity="f3(waitO(k))">
                    <circle class="socket" :r="SLOT_R + 1.5" />
                    <circle class="ring" :class="{ turn: waitO(k) >= 1 && st === 'pending' }" :r="SLOT_R + 1.5" />
                  </g>
                  <use v-else-if="kind === 'pass'" :href="k % 2 ? '#pg-flG' : '#pg-flW'" :transform="flowerT(k)" :visibility="vis(bloom(k))" />
                  <use v-else-if="kind === 'miss'" href="#pg-flX" :transform="wiltT(k)" :visibility="vis(bloom(k))" />
                </template>
              </g>
            </g>
          </g>
        </g>
        <!-- the cracked bell on the ground, cut free of the cow by a thin paper edge -->
        <g v-if="isMissed" :transform="bellFall" :visibility="vis(fall)">
          <use href="#pb-bB" class="cut" />
          <use href="#pb-bB" />
          <polyline class="crack" points="1.3,1.2 -0.7,3.5 1.5,5.8 -0.9,8.3 1,10.5 -0.4,12.4" />
        </g>
        <!-- the sound of the bell -->
        <g class="arcs" :transform="`translate(${BELL_AT[0] + 4} ${BELL_AT[1] + 11})`" :visibility="arcs.length ? 'visible' : 'hidden'">
          <path v-for="k in 4" :key="k" :d="arcD(k - 1)" :opacity="f3(arcs[k - 1]?.o ?? 0)" />
        </g>
      </g>

      <!-- confetti left on the grass -->
      <g v-if="isMet" :opacity="f3(groundConfetti)" :visibility="vis(groundConfetti)">
        <rect v-for="(c, k) in ground" :key="k" :x="c.x - 3.5" :y="c.y - 1.5" width="7" height="3" :fill="c.c" :transform="`rotate(${f1(c.a)} ${c.x} ${c.y})`" />
      </g>
      <!-- the lightning's flash -->
      <rect v-if="isMissed" :visibility="vis(flash)" :x="cx - 170" :y="skyY" width="340" :height="GY - skyY + 30" fill="url(#pg-flash)" :opacity="f3(flash)" />
    </svg>

    <div class="label" :class="[goal.status, { on }]" :style="{ left: cx + 'px', top: GY + 16 + 'px' }">
      <div class="name" :style="{ opacity: lit }"><span class="id">{{ goal.id }}</span> {{ goal.name }}</div>
      <div class="status" :style="{ opacity: shown, transform: `translateY(${f1((1 - shown) * 5)}px)` }">
        <svg v-if="goal.status === 'pending'" class="ico clock" viewBox="-10 -10 20 20" aria-hidden="true">
          <circle r="8.6" class="face" />
          <path v-for="h in 12" :key="h" :d="`M0 -7.4V${h % 3 === 1 ? -5.2 : -6.3}`" :transform="`rotate(${h * 30})`" class="tick" />
          <path d="M0 0V-4.4" class="hand" transform="rotate(-60)" />
          <path d="M0 0V-6.3" class="hand" />
          <g :class="{ sweep: on && shown >= 1 }"><path d="M0 1.6V-6.6" class="second" /></g>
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
          <path v-if="l.kind === 'pass'" d="M4.3 8.2 7 10.9 12 5.2" pathLength="1" class="cb-mark" :style="{ strokeDashoffset: 1 - mark(k) }" />
          <template v-else-if="l.kind === 'miss'">
            <path d="M5 5 11 11" pathLength="1" class="cb-mark" :style="{ strokeDashoffset: 1 - win(mark(k), 0, 0.55) }" />
            <path d="M11 5 5 11" pathLength="1" class="cb-mark" :style="{ strokeDashoffset: 1 - win(mark(k), 0.45, 1) }" />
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
.cut {
  stroke: var(--pa-hole);
  stroke-width: 1.5;
  stroke-linejoin: round;
}
.crack {
  fill: none;
  stroke: var(--pg-red);
  stroke-width: 0.95;
  stroke-linejoin: round;
  stroke-linecap: round;
}
.crack.draw {
  stroke-dasharray: 1;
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
/* an empty place on the crown: a paper socket under a dotted ring that turns while it waits */
.socket {
  fill: var(--paper);
  stroke: none;
}
.ring {
  fill: none;
  stroke: var(--ink);
  stroke-width: 1.1;
  stroke-dasharray: 2.4 1.9;
}
.turn {
  animation: pg-turn 7s linear infinite;
}
@keyframes pg-turn {
  to {
    transform: rotate(360deg);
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
.ico {
  display: inline-block;
  width: 17px;
  height: 17px;
  margin-right: 5px;
  vertical-align: -3px;
  overflow: visible;
}
.ico .mark {
  fill: none;
  stroke: currentColor;
  stroke-width: 2.2;
  stroke-linecap: round;
  stroke-linejoin: round;
  stroke-dasharray: 1;
}
.clock .face {
  fill: var(--card);
  stroke: currentColor;
  stroke-width: 1.4;
}
.clock .tick,
.clock .hand {
  stroke: currentColor;
  stroke-width: 1.3;
  stroke-linecap: round;
}
.clock .hand {
  stroke-width: 1.7;
}
.clock .second {
  stroke: currentColor;
  stroke-width: 0.9;
  stroke-linecap: round;
}
.clock .sweep {
  animation: pg-sweep 4s linear infinite;
}
@keyframes pg-sweep {
  to {
    transform: rotate(360deg);
  }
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
  width: 16px;
  height: 16px;
  margin-right: 6px;
  vertical-align: -2px;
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
  stroke-width: 2;
  stroke-linecap: round;
  stroke-linejoin: round;
  stroke-dasharray: 1;
}
@media (prefers-reduced-motion: reduce) {
  .turn,
  .clock .sweep {
    animation: none;
  }
}
</style>
