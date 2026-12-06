<script setup lang="ts">
// A laptop seen from the front and a little above: a dark screen bezel with its camera, the
// screen, the hinge, the keyboard deck in perspective and the front edge, on a soft shadow.
// The slot is laid out at its own size (w x h, in slide pixels) and scaled into the screen,
// so the app inside keeps its layout and its clicks; only its size on the slide changes.
// Use: <AppLaptop :w="1136" :h="432" :scale="0.9"> ...the app window... </AppLaptop>
// Palette: ink and charcoal for the bezel, neutral greys for the aluminium (slides/seminar/THEME.md).
import { computed } from 'vue'

const props = withDefaults(defineProps<{ w: number; h: number; scale?: number }>(), { scale: 0.9 })

const BEZEL_X = 12 // left and right bezel
const BEZEL_TOP = 14 // the camera sits in it
const BEZEL_BOTTOM = 12
const SPREAD = 46 // how much wider the front edge of the base is than the screen, each side
const DECK_H = 22 // the keyboard deck, foreshortened
const EDGE_H = 8 // the front edge of the base

const screen = computed(() => ({ w: Math.round(props.w * props.scale), h: Math.round(props.h * props.scale) }))
const lidW = computed(() => screen.value.w + 2 * BEZEL_X)
const baseW = computed(() => lidW.value + 2 * SPREAD)

// the keyboard: rows of keys drawn as quads, narrower at the back (top) than at the front
const keys = computed(() => {
  const W = baseW.value
  const xAt = (y: number, u: number) => {
    // u in 0..1 across the deck at depth y (0 = back at the hinge, DECK_H = front)
    const inset = SPREAD * (1 - y / DECK_H)
    const left = inset + 34 * (1 - y / DECK_H) + 26 * (y / DECK_H)
    const right = W - left
    return left + (right - left) * u
  }
  const rows = [
    { y0: 2.2, y1: 5.0, n: 15 },
    { y0: 6.0, y1: 9.2, n: 14 },
    { y0: 10.2, y1: 13.8, n: 13 },
  ]
  const out: string[] = []
  const gap = 0.16 // share of a key cell left empty
  for (const r of rows) {
    for (let i = 0; i < r.n; i++) {
      const a = (i + gap / 2) / r.n
      const b = (i + 1 - gap / 2) / r.n
      out.push(
        [
          [xAt(r.y0, a), r.y0],
          [xAt(r.y0, b), r.y0],
          [xAt(r.y1, b), r.y1],
          [xAt(r.y1, a), r.y1],
        ]
          .map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`)
          .join(' '),
      )
    }
  }
  // the space bar row: a long bar in the middle and short keys at the ends
  const y0 = 14.8
  const y1 = 18.6
  for (const [a, b] of [
    [0.005, 0.07],
    [0.08, 0.145],
    [0.155, 0.22],
    [0.23, 0.77],
    [0.78, 0.845],
    [0.855, 0.92],
    [0.93, 0.995],
  ]) {
    out.push(
      [
        [xAt(y0, a), y0],
        [xAt(y0, b), y0],
        [xAt(y1, b), y1],
        [xAt(y1, a), y1],
      ]
        .map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`)
        .join(' '),
    )
  }
  return out
})

const deck = computed(() => {
  const W = baseW.value
  return `${SPREAD},0 ${W - SPREAD},0 ${W},${DECK_H} 0,${DECK_H}`
})
</script>

<template>
  <div class="lt" :style="{ width: `${baseW}px`, marginLeft: `calc(50% - ${baseW / 2}px)` }">
    <div
      class="lt-lid"
      :style="{ width: `${lidW}px`, padding: `${BEZEL_TOP}px ${BEZEL_X}px ${BEZEL_BOTTOM}px` }"
    >
      <i class="lt-cam" aria-hidden="true" />
      <div class="lt-screen" :style="{ width: `${screen.w}px`, height: `${screen.h}px` }">
        <div class="lt-content" :style="{ width: `${w}px`, height: `${h}px`, transform: `scale(${scale})` }">
          <slot />
        </div>
        <i class="lt-glass" aria-hidden="true" />
      </div>
    </div>
    <svg
      class="lt-base"
      :width="baseW"
      :height="DECK_H + EDGE_H"
      :viewBox="`0 0 ${baseW} ${DECK_H + EDGE_H}`"
      aria-hidden="true"
    >
      <defs>
        <linearGradient id="lt-deck" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stop-color="#cfcec9" />
          <stop offset="1" stop-color="#e6e5e0" />
        </linearGradient>
        <linearGradient id="lt-edge" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stop-color="#f3f2ee" />
          <stop offset="0.45" stop-color="#c9c8c3" />
          <stop offset="1" stop-color="#9c9b96" />
        </linearGradient>
      </defs>
      <!-- the hinge shadow at the back of the deck -->
      <polygon :points="deck" fill="url(#lt-deck)" />
      <rect :x="SPREAD - 2" y="0" :width="baseW - 2 * SPREAD + 4" height="2.2" fill="#8f8e89" />
      <polygon v-for="(p, i) in keys" :key="i" :points="p" class="lt-key" />
      <!-- the trackpad -->
      <polygon
        :points="`${baseW / 2 - 92},19.4 ${baseW / 2 + 92},19.4 ${baseW / 2 + 96},${DECK_H} ${baseW / 2 - 96},${DECK_H}`"
        fill="rgba(22,22,22,0.07)"
      />
      <!-- the front edge, with the notch to open the lid -->
      <path
        :d="`M0 ${DECK_H} H${baseW} V${DECK_H + EDGE_H - 5} Q${baseW} ${DECK_H + EDGE_H} ${baseW - 14} ${DECK_H + EDGE_H} H14 Q0 ${DECK_H + EDGE_H} 0 ${DECK_H + EDGE_H - 5} Z`"
        fill="url(#lt-edge)"
      />
      <path
        :d="`M${baseW / 2 - 64} ${DECK_H} h128 v1.6 q0 2.6 -4 2.6 h-120 q-4 0 -4 -2.6 Z`"
        fill="#a9a8a3"
      />
    </svg>
    <i class="lt-floor" aria-hidden="true" />
  </div>
</template>

<style scoped>
.lt {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
}
/* the lid: a dark bezel with a thin aluminium rim, like a real screen */
.lt-lid {
  position: relative;
  box-sizing: content-box;
  border-radius: 18px 18px 4px 4px;
  background: linear-gradient(180deg, #2b2b2a 0%, #1a1a1a 100%);
  box-shadow:
    0 0 0 1.5px #b8b7b2,
    0 0 0 2.5px rgba(22, 22, 22, 0.18),
    inset 0 0 0 1px rgba(255, 255, 255, 0.07),
    0 26px 40px -30px rgba(22, 22, 22, 0.55);
}
.lt-cam {
  position: absolute;
  top: 5px;
  left: 50%;
  width: 5px;
  height: 5px;
  margin-left: -2.5px;
  border-radius: 50%;
  background: #3d3d3b;
  box-shadow: 0 0 0 1.5px #232323;
}
.lt-screen {
  position: relative;
  overflow: hidden;
  border-radius: 3px;
  background: var(--card);
}
.lt-content {
  transform-origin: 0 0;
}
/* a faint reflection on the glass, never strong enough to dim the text */
.lt-glass {
  position: absolute;
  inset: 0;
  pointer-events: none;
  background: linear-gradient(118deg, rgba(255, 255, 255, 0) 55%, rgba(255, 255, 255, 0.07) 55.2%, rgba(255, 255, 255, 0) 80%);
}
.lt-base {
  position: relative;
  display: block;
  margin-top: -1px;
  overflow: visible;
}
.lt-key {
  fill: rgba(22, 22, 22, 0.27);
}
/* the soft shadow the laptop casts on the table */
.lt-floor {
  position: absolute;
  left: 4%;
  right: 4%;
  bottom: -9px;
  height: 14px;
  border-radius: 50%;
  background: radial-gradient(closest-side, rgba(22, 22, 22, 0.28), rgba(22, 22, 22, 0));
  z-index: -1;
}
</style>
