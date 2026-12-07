<script setup lang="ts">
// Quantization as a paper cut: the big cow (the teacher, 32-bit weights) becomes our small,
// slightly thin int8 student, while the size on disk runs down and one weight drops from 4 bytes
// to 1. One idea per click:
//   0  the teacher stands on the meadow; the size on disk and one weight of 4 bytes beside it
//   1  three of the four bytes fall away, leaving their outlines, and "4 bytes each" is struck
//      through beside "1 byte each", so the comparison stays in the printed final state; the
//      cow shrinks and grows thin (its belly tucks up, its
//      ribs and hip bones show), the size runs down to the student's and "8 times smaller"
//      comes in with the teacher's size under it; a pale cut of the teacher stays behind, with
//      its label dimmed, and our student's label comes in over the small cow
//      as it shrinks, a few slivers of paper peel off its outline and fall, as if trimmed
//   2  the result: a check rises over the small cow, its bell rings, and the share of test
//      values it still hides comes in, with the teacher's beside it
// The small cow is drawn so that its outline covers one eighth of the teacher's (linear scale
// 0.3775 with the thin body, which covers 0.869 of the full one: 0.3775 x 0.3775 x 0.869 =
// 1/8.07), as its file is 8.07 times smaller. Words and numbers come in as props from the page.
import { computed } from 'vue'
import PaperCow from './PaperCow.vue'
import { meadow, pickSymbols } from './scene-bits'
import { PATCHES_RIBS } from './cow-shape'
import { useBeats, inOutCubic, linear, outCubic, type Channels, type Seg } from '../lib/beats'

const props = defineProps<{
  from: { name: string; sub: string; mb: number; was: string } // the teacher: its name, a line, its size in MB, its size as said under ours
  to: { name: string; sub: string; mb: number } // our student
  smaller: string // such as 8 times smaller
  size: string // the label of the size, such as Size on disk
  weight: { title: string; before: string; after: string; bytes: [number, number] } // one weight: 4 bytes, then 1
  result: { title: string; value: string; note: string } // the share still hidden, and the teacher's
}>()

// ---------- the stage ----------
const GY = 640
const COW = { x: 340, k: 4.25 }
const SHRINK = 0.3775
const LOOK_BELL = 1.4
const SYMBOLS = pickSymbols(['firA', 'firB', 'firC', 'firE'], 'qs')
const GROUND = meadow(0, 1280, GY, 23)
const FIRS = [
  { n: 'firA', x: 34, k: 1.6 }, { n: 'firC', x: 78, k: 1.25 }, { n: 'firE', x: 112, k: 1.05 },
  { n: 'firE', x: 604, k: 0.95 }, { n: 'firC', x: 636, k: 1.2 },
]

// ---------- states ----------
const TRIM_MS = 1900 // the slivers' clock on click 1 (the shrink runs from 120 to 1820 ms)
function target(n: number): Channels {
  const c: Channels = { drop: 0, s: 0, fat: 1, ghost: 0, run: 0, tag: 0, swapL: 0, trim: 0, ok: 0, res: 0, hop: 0, ring: 0 }
  if (n >= 1) Object.assign(c, { drop: 1, s: 1, fat: 0, ghost: 1, run: 1, tag: 1, swapL: 1, trim: 1 })
  if (n >= 2) Object.assign(c, { ok: 1, res: 1, ring: 1 })
  return c
}
const beats: Record<number, Seg[]> = {
  1: [
    { k: 'drop', to: 1, at: 0, dur: 900, ease: linear },
    { k: 's', to: 1, at: 120, dur: 1700, ease: inOutCubic },
    { k: 'run', to: 1, at: 120, dur: 1700, ease: inOutCubic },
    { k: 'fat', to: 0, at: 380, dur: 1500, ease: inOutCubic },
    { k: 'ghost', to: 1, at: 500, dur: 900, ease: outCubic },
    { k: 'swapL', to: 1, at: 700, dur: 600, ease: linear },
    { k: 'tag', to: 1, at: 1650, dur: 500, ease: linear },
    { k: 'trim', to: 1, at: 0, dur: TRIM_MS, ease: linear },
  ],
  2: [
    { k: 'ok', to: 1, at: 0, dur: 700, ease: linear },
    { k: 'res', to: 1, at: 120, dur: 600, ease: outCubic },
    { k: 'hop', to: 1, at: 60, dur: 600, ease: linear },
    { k: 'ring', to: 1, at: 200, dur: 1300, ease: linear },
  ],
}
const { ch, fade } = useBeats({ target, beats })

// ---------- helpers ----------
const clamp01 = (v: number) => Math.max(0, Math.min(1, v))
const part = (v: number, a: number, b: number) => clamp01((v - a) / (b - a))
const vis = (v: number) => ({ opacity: v, visibility: v > 0.001 ? ('visible' as const) : ('hidden' as const) })
const outBack = (t: number) => 1 + 2.2 * (t - 1) ** 3 + 1.2 * (t - 1) ** 2

// ---------- the cow ----------
const k = computed(() => COW.k * (1 - (1 - SHRINK) * ch.s))
const look = computed(() => ({ stance: 4, patches: PATCHES_RIBS, bell: LOOK_BELL, fat: ch.fat }))
const GHOST_LOOK = { stance: 4, patches: PATCHES_RIBS, bell: LOOK_BELL }
const lift = computed(() => (ch.hop > 0 && ch.hop < 1 ? 9 * Math.sin(Math.PI * ch.hop) : 0))
const top = computed(() => GY - 73 * k.value - lift.value * k.value)
// the teacher's label stays over its pale cut and dims; our student's rides above the small cow
// and, once the check rises over the cow, makes room for it
const TOP0 = GY - 73 * COW.k
const teacherLabel = computed(() => ({ left: COW.x - 150 + 'px', top: TOP0 - 62 + 'px', opacity: 1 - 0.55 * part(ch.swapL, 0, 1) }))
const studentLabel = computed(() => ({ left: COW.x - 150 + 'px', top: top.value - 62 - 46 * outCubic(part(ch.ok, 0, 0.5)) + 'px', ...vis(part(ch.swapL, 0.35, 1)) }))
// the check over the small cow: it pops past its size and settles, then the tick is drawn
const okScale = computed(() => {
  const v = ch.ok
  if (v >= 1) return 1
  return v < 0.45 ? 1.18 * outCubic(v / 0.45) : 1.18 - 0.18 * part(v, 0.45, 0.8)
})
const okDraw = computed(() => outCubic(part(ch.ok, 0.3, 0.85)))
const okAt = computed(() => ({ x: COW.x, y: top.value - 26 }))

// ---------- the slivers: paper trimmed off the outline as the cow shrinks ----------
// Each starts on the outline (points of the band's cow, in its units) at the size the cow has
// when it peels off, then falls, turns and fades
const EDGE: [number, number][] = [[14, -61], [30, -60.5], [47, -58.6], [62, -60.6], [84, -44], [74, -28], [58, -21.8], [41, -20.6], [23, -25.4], [6, -44], [96, -54]]
const sAt = (t: number) => inOutCubic(clamp01((t * TRIM_MS - 120) / 1700)) // the shrink, at a time of the slivers' clock
const SLIVERS = EDGE.map(([ux, uy], i) => {
  const td = 0.08 + ((i * 7) % 11) * 0.05
  const kk = COW.k * (1 - (1 - SHRINK) * sAt(td))
  const len = 13 + ((i * 5) % 4) * 2.6
  return { td, x: COW.x + (ux - 52) * kk, y: GY + uy * kk, dir: ux < 52 ? -1 : 1, len, spin: (i % 2 ? 1 : -1) * (160 + ((i * 37) % 120)) }
})
const slivers = computed(() =>
  SLIVERS.flatMap((v) => {
    const a = (ch.trim - v.td) / 0.42
    if (a <= 0 || a >= 1) return []
    const x = v.x + v.dir * 26 * a, y = v.y + 150 * a * a
    const d = `M${-v.len / 2} 0 Q 0 ${-4.4} ${v.len / 2} 0 Q 0 ${-1.2} ${-v.len / 2} 0 Z`
    return [{ d, t: `translate(${x.toFixed(1)} ${y.toFixed(1)}) rotate(${(v.spin * a).toFixed(1)})`, o: 1 - a * a }]
  }),
)

// ---------- the numbers ----------
const mbNow = computed(() => Math.round(props.from.mb + (props.to.mb - props.from.mb) * ch.run).toLocaleString('en-US'))
// the bytes of one weight: the last three fall away, each turning as it drops, and leave their
// outline behind, so the four places stay visible next to the one byte that is kept
const bytes = computed(() =>
  Array.from({ length: props.weight.bytes[0] }, (_, i) => {
    if (i < props.weight.bytes[1]) return { o: 1, t: '', ghost: 0 }
    const v = part(ch.drop, (i - 1) * 0.12, (i - 1) * 0.12 + 0.62)
    const y = 70 * v * v, r = (i % 2 ? 1 : -1) * 34 * v
    return { o: 1 - part(v, 0.5, 1), t: `translate(${(i - 1) * 6 * v}px, ${y.toFixed(1)}px) rotate(${r.toFixed(1)}deg)`, ghost: part(v, 0.25, 0.8) }
  }),
)
// "4 bytes each" is struck through, then "1 byte each" comes in beside it
const strike = computed(() => outCubic(part(ch.drop, 0.3, 0.7)))
</script>

<template>
  <div class="shrink-scene" :style="{ opacity: fade }">
    <svg class="stage" width="1280" height="720" viewBox="0 0 1280 720" role="img" aria-label="A paper cut: the big cow, the teacher, becomes a small and a little thin cow, our int8 student">
      <defs v-html="SYMBOLS" />
      <use v-for="(f, i) in FIRS" :key="i" :href="`#qs-${f.n}`" :transform="`translate(${f.x} ${GY}) scale(${f.k})`" />
      <path :d="GROUND" class="ink" />
      <!-- the teacher's size, left behind as a pale cut -->
      <g class="ghost" :style="vis(ch.ghost)">
        <PaperCow :look="GHOST_LOOK" :x="COW.x" :y="GY" :k="COW.k" :cut="0" />
      </g>
      <PaperCow :look="look" :x="COW.x" :y="GY" :k="k" :lift="lift" :ring="ch.ring" />
      <path v-for="(sl, i) in slivers" :key="'sl' + i" :d="sl.d" :transform="sl.t" :opacity="sl.o.toFixed(3)" class="ink" />
      <g v-if="ch.ok > 0" :transform="`translate(${okAt.x.toFixed(1)} ${okAt.y.toFixed(1)}) scale(${okScale.toFixed(3)})`">
        <circle r="17" class="ok-ring" />
        <path d="M-7.6 0.4 L-2.3 5.6 L7.8 -5.2" pathLength="1" class="ok-tick" :style="{ strokeDashoffset: 1 - okDraw }" />
      </g>
    </svg>

    <!-- who is who: the teacher (dimmed once it is only a pale cut), then our student -->
    <div class="who" :style="teacherLabel">
      <div class="name">{{ from.name }}</div>
      <div class="sub">{{ from.sub }}</div>
    </div>
    <div class="who" :style="studentLabel">
      <div class="name">{{ to.name }}</div>
      <div class="sub">{{ to.sub }}</div>
    </div>

    <!-- the numbers beside it -->
    <div class="panel">
      <div class="block">
        <div class="eyebrow">{{ size }}</div>
        <div class="mb">
          <span class="figure-num n">{{ mbNow }}</span><span class="u">MB</span>
          <span class="tag" :style="{ ...vis(part(ch.tag, 0, 0.6)), transform: `scale(${(1.12 - 0.12 * outBack(part(ch.tag, 0, 1))).toFixed(3)})` }">{{ smaller }}</span>
        </div>
        <div class="was" :style="vis(part(ch.tag, 0.2, 0.9))">{{ from.was }}</div>
      </div>
      <div class="block">
        <div class="eyebrow">{{ weight.title }}</div>
        <div class="bytes">
          <span v-for="(b, i) in bytes" :key="i" class="slot">
            <span class="byte-ghost" :style="{ opacity: b.ghost }" />
            <span class="byte" :style="{ opacity: b.o, transform: b.t }" />
          </span>
          <span class="blabel">
            <span class="bl before" :style="{ color: `color-mix(in srgb, var(--muted-2) ${Math.round(100 * strike)}%, var(--ink))` }">{{ weight.before }}<span class="strike" :style="{ transform: `scaleX(${strike.toFixed(3)})` }" /></span>
            <span class="bl after" :style="vis(part(ch.drop, 0.55, 0.85))">{{ weight.after }}</span>
          </span>
        </div>
      </div>
      <div class="block res" :style="{ ...vis(ch.res), transform: `translateY(${((1 - ch.res) * 8).toFixed(1)}px)` }">
        <div class="eyebrow ink">{{ result.title }}</div>
        <div class="rrow">
          <span class="figure-num rv">{{ result.value }}</span>
          <span class="rnote">{{ result.note }}</span>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.shrink-scene {
  position: absolute;
  inset: 0;
  pointer-events: none;
  --pa-ink: var(--ink);
  --pa-hole: var(--paper);
}
.stage {
  position: absolute;
  left: 0;
  top: 0;
  overflow: visible;
}
.ink {
  fill: var(--ink);
}
.ghost {
  --pa-ink: color-mix(in srgb, var(--ink) 12%, var(--paper));
  --pa-hole: color-mix(in srgb, var(--ink) 12%, var(--paper));
}
.ok-ring {
  fill: var(--paper);
  stroke: var(--ink);
  stroke-width: 2.4;
}
.ok-tick {
  fill: none;
  stroke: var(--ink);
  stroke-width: 3;
  stroke-linecap: round;
  stroke-linejoin: round;
  stroke-dasharray: 1;
}

.who {
  position: absolute;
  width: 300px;
  text-align: center;
}
.name {
  font-size: 21px;
  font-weight: 500;
  line-height: 1.2;
}
.sub {
  font-size: 18px;
  line-height: 1.3;
  color: var(--muted);
}

.panel {
  position: absolute;
  left: 748px;
  top: 250px;
  width: 460px;
}
.block {
  padding: 12px 0 14px;
  border-top: 1px solid var(--hair);
}
.block:first-child {
  border-top: 1.5px solid var(--ink);
}
.eyebrow.ink {
  color: var(--ink);
}
.mb {
  display: flex;
  align-items: baseline;
  gap: 10px;
  margin-top: 4px;
}
.mb .n {
  font-size: 84px;
  line-height: 0.95;
}
.mb .u {
  font-size: 30px;
  font-weight: 500;
  color: var(--muted);
}
.tag {
  display: inline-block;
  align-self: center;
  margin-left: 10px;
  padding: 3px 10px 4px;
  white-space: nowrap;
  border: 1.5px solid var(--ink);
  border-radius: 4px;
  font-size: 20px;
  font-weight: 500;
  transform-origin: 0 50%;
}
.was {
  margin-top: 6px;
  font-size: 20px;
  line-height: 1.3;
  color: var(--muted);
}
.bytes {
  position: relative;
  display: flex;
  align-items: center;
  gap: 6px;
  height: 44px;
  margin-top: 8px;
}
.slot {
  position: relative;
  display: block;
  width: 36px;
  height: 36px;
}
.byte,
.byte-ghost {
  position: absolute;
  inset: 0;
  border-radius: 3px;
}
.byte {
  background: var(--ink);
}
.byte-ghost {
  border: 1.5px dashed color-mix(in srgb, var(--ink) 45%, var(--paper));
}
.blabel {
  display: flex;
  align-items: baseline;
  gap: 12px;
  margin-left: 14px;
  white-space: nowrap;
}
.bl {
  font-size: 22px;
  line-height: 28px;
}
.bl.before {
  position: relative;
}
.strike {
  position: absolute;
  left: -2px;
  right: -2px;
  top: 52%;
  height: 2px;
  background: currentColor;
  transform-origin: 0 50%;
}
.rrow {
  display: flex;
  align-items: baseline;
  gap: 16px;
  margin-top: 6px;
}
.rv {
  font-size: 48px;
  line-height: 1;
}
.rnote {
  font-size: 20px;
  color: var(--muted);
}
</style>
