<script setup lang="ts">
// A laptop seen from the front and a little above, drawn to a real laptop's proportions: a 16:10
// screen in a black glass bezel with its camera, a thin aluminium rim, the dark hinge, the
// keyboard deck in perspective with its keys and trackpad, the front edge with its notch, and a
// soft shadow on the table.
// The slot is laid out at its own size (w x h, in slide pixels) and scaled into the screen, so
// the app inside keeps its layout and its clicks; only its size on the slide changes. Give w and
// h at 16:10 (w = 1.6 h) and the screen keeps a laptop's shape.
// Use: <AppLaptop :w="800" :h="500" :scale="0.88"> ...the app window... </AppLaptop>
// Palette: ink for the glass, the keys and the hinge, neutral greys for the aluminium
// (slides/seminar/THEME.md). Only gradients, no filters, so the PDF export stays crisp.
import { computed } from 'vue'

const props = withDefaults(defineProps<{ w: number; h: number; scale?: number }>(), { scale: 0.9 })

// the lid
const RIM = 3 // the aluminium edge of the lid, seen around the glass
const BEZEL_X = 11 // left and right bezel
const BEZEL_TOP = 14 // the camera sits in it
const BEZEL_BOTTOM = 13
const LID_R = 16 // outer corner radius of the lid
// the base, seen from a little above: the deck is foreshortened and its front edge is nearer,
// so it is drawn wider than the lid (perspective)
const DECK_H = 62 // the keyboard deck from the hinge to the front, foreshortened
const EDGE_H = 11 // the front face of the base
const NEAR = 1.05 // how much wider the front of the base looks than its back
const SHADOW = 12 // room under the base for the shadow on the table

const sw = computed(() => Math.round(props.w * props.scale))
const sh = computed(() => Math.round(props.h * props.scale))
const lidW = computed(() => sw.value + 2 * (BEZEL_X + RIM))
const lidH = computed(() => sh.value + BEZEL_TOP + BEZEL_BOTTOM + 2 * RIM)
const baseW = computed(() => Math.round(lidW.value * NEAR))
const W = computed(() => baseW.value)
const H = computed(() => lidH.value + DECK_H + EDGE_H + SHADOW)
const lidX = computed(() => (W.value - lidW.value) / 2)
const deckY = computed(() => lidH.value)
const frontY = computed(() => lidH.value + DECK_H)

// A point on the deck, from its real place: a across the width (0 left, 1 right) and u in depth
// (0 at the hinge, 1 at the front edge). Nearer points are drawn lower and further apart.
function deckPt(a: number, u: number): [number, number] {
  const z = 1 - u * (1 - 1 / NEAR) // distance to the eye, 1 at the hinge
  const k = 1 / z // 1 at the hinge, NEAR at the front
  const x = W.value / 2 + (a - 0.5) * lidW.value * k
  const y = deckY.value + (DECK_H * (k - 1)) / (NEAR - 1)
  return [x, y]
}
const quad = (a0: number, a1: number, u0: number, u1: number) =>
  [deckPt(a0, u0), deckPt(a1, u0), deckPt(a1, u1), deckPt(a0, u1)].map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(' ')

// The keyboard of a 13-inch laptop: a short function row and five rows of keys, in key units
// (each row is 14.5 units wide), drawn between 14 % and 60 % of the deck's depth.
const KB = { a0: 0.075, a1: 0.925, u0: 0.14, u1: 0.6 }
const ROWS: { h: number; keys: number[] }[] = [
  { h: 0.55, keys: [1.5, ...Array(12).fill(1), 1] },
  { h: 1, keys: [...Array(13).fill(1), 1.5] },
  { h: 1, keys: [1.5, ...Array(13).fill(1)] },
  { h: 1, keys: [1.75, ...Array(11).fill(1), 1.75] },
  { h: 1, keys: [2.25, ...Array(10).fill(1), 2.25] },
  { h: 1, keys: [1, 1, 1, 1.25, 5, 1.25, 1, 1, 1, 1] },
]
const keys = computed(() => {
  const out: string[] = []
  const total = ROWS.reduce((s, r) => s + r.h, 0)
  // the gaps stay wide enough to show each row and each key from the back of a room
  const gapU = 0.34 // share of a row's depth between two rows
  const gapA = 0.2 // gap between two keys, in key units
  let depth = 0
  for (const row of ROWS) {
    const u0 = KB.u0 + ((KB.u1 - KB.u0) * depth) / total
    const u1 = KB.u0 + ((KB.u1 - KB.u0) * (depth + row.h * (1 - gapU))) / total
    depth += row.h
    let at = 0
    for (const k of row.keys) {
      const a0 = KB.a0 + ((KB.a1 - KB.a0) * (at + gapA / 2)) / 14.5
      const a1 = KB.a0 + ((KB.a1 - KB.a0) * (at + k - gapA / 2)) / 14.5
      at += k
      out.push(quad(a0, a1, u0, u1))
    }
  }
  return out
})
const pad = computed(() => quad(0.3, 0.7, 0.645, 0.955))
// the front lip of the trackpad's glass, where it catches the light
const padLip = computed(() => {
  const [x0, y0] = deckPt(0.302, 0.947)
  const [x1] = deckPt(0.698, 0.947)
  return { x0, x1, y: y0 }
})

// the outline of the deck, and the front edge with its rounded bottom corners
const deck = computed(() => {
  const [x0, y0] = deckPt(0, 0)
  const [x1] = deckPt(1, 0)
  const [x2, y2] = deckPt(1, 1)
  const [x3] = deckPt(0, 1)
  return `M${x0.toFixed(1)} ${y0} L${x1.toFixed(1)} ${y0} L${x2.toFixed(1)} ${y2.toFixed(1)} L${x3.toFixed(1)} ${y2.toFixed(1)} Z`
})
const edge = computed(() => {
  const y0 = frontY.value
  const y1 = y0 + EDGE_H
  const r = 7
  return `M0 ${y0} H${W.value} V${y1 - r} Q${W.value} ${y1} ${W.value - r * 2} ${y1} H${r * 2} Q0 ${y1} 0 ${y1 - r} Z`
})
// the notch in the front edge where a thumb opens the lid
const notch = computed(() => {
  const c = W.value / 2
  const y = frontY.value
  return `M${c - 62} ${y} C${c - 46} ${y} ${c - 44} ${y + 3.4} ${c - 30} ${y + 3.4} H${c + 30} C${c + 44} ${y + 3.4} ${c + 46} ${y} ${c + 62} ${y} Z`
})
// the lid, its glass and the hinge under it
const lid = computed(() => ({ x: lidX.value, w: lidW.value, h: lidH.value }))
const glass = computed(() => ({ x: lidX.value + RIM, y: RIM, w: lidW.value - 2 * RIM, h: lidH.value - 2 * RIM }))
const screen = computed(() => ({ x: lidX.value + RIM + BEZEL_X, y: RIM + BEZEL_TOP, w: sw.value, h: sh.value }))
const hinge = computed(() => ({ x: lidX.value + 26, w: lidW.value - 52, y: lidH.value - 1 }))
</script>

<template>
  <div class="lt" :style="{ width: `${W}px`, height: `${H}px` }">
    <svg class="lt-body" :width="W" :height="H" :viewBox="`0 0 ${W} ${H}`" aria-hidden="true">
      <defs>
        <linearGradient id="lt-alu-lid" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stop-color="#d9d8d3" />
          <stop offset="1" stop-color="#b9b8b3" />
        </linearGradient>
        <linearGradient id="lt-glass" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stop-color="#262625" />
          <stop offset="0.45" stop-color="#141414" />
          <stop offset="1" stop-color="#0e0e0e" />
        </linearGradient>
        <linearGradient id="lt-deck" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stop-color="#c9c8c3" />
          <stop offset="0.18" stop-color="#d9d8d3" />
          <stop offset="1" stop-color="#e7e6e1" />
        </linearGradient>
        <linearGradient id="lt-edge" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stop-color="#f4f3ef" />
          <stop offset="0.3" stop-color="#cfcec9" />
          <stop offset="1" stop-color="#9f9e99" />
        </linearGradient>
        <linearGradient id="lt-hinge" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stop-color="#1a1a19" />
          <stop offset="0.4" stop-color="#4b4a47" />
          <stop offset="0.58" stop-color="#76746f" />
          <stop offset="0.8" stop-color="#3b3a37" />
          <stop offset="1" stop-color="#1f1f1e" />
        </linearGradient>
        <linearGradient id="lt-pad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stop-color="#d3d2cd" />
          <stop offset="1" stop-color="#dfded9" />
        </linearGradient>
        <radialGradient id="lt-shadow" cx="0.5" cy="0.5" r="0.5">
          <stop offset="0" stop-color="#161616" stop-opacity="0.5" />
          <stop offset="0.55" stop-color="#161616" stop-opacity="0.2" />
          <stop offset="1" stop-color="#161616" stop-opacity="0" />
        </radialGradient>
        <linearGradient id="lt-sides" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" stop-color="#161616" stop-opacity="0.09" />
          <stop offset="0.16" stop-color="#161616" stop-opacity="0" />
          <stop offset="0.84" stop-color="#161616" stop-opacity="0" />
          <stop offset="1" stop-color="#161616" stop-opacity="0.09" />
        </linearGradient>
        <linearGradient id="lt-sheen" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stop-color="#ffffff" stop-opacity="0.09" />
          <stop offset="0.35" stop-color="#ffffff" stop-opacity="0" />
        </linearGradient>
      </defs>

      <!-- the shadow on the table: a wide soft one and a dark one where the base touches it -->
      <ellipse :cx="W / 2" :cy="frontY + EDGE_H" :rx="W / 2 + 16" :ry="12" fill="url(#lt-shadow)" opacity="0.75" />
      <ellipse :cx="W / 2" :cy="frontY + EDGE_H - 1" :rx="W / 2 - 4" :ry="5" fill="url(#lt-shadow)" />

      <!-- the base: the deck, the keys, the trackpad, the front edge -->
      <path :d="deck" fill="url(#lt-deck)" />
      <path :d="deck" fill="url(#lt-sides)" />
      <polygon v-for="(p, i) in keys" :key="i" :points="p" fill="#262625" />
      <polygon :points="pad" fill="url(#lt-pad)" stroke="#b9b8b3" stroke-width="0.8" stroke-linejoin="round" />
      <line :x1="padLip.x0" :x2="padLip.x1" :y1="padLip.y" :y2="padLip.y" stroke="#f6f5f1" stroke-width="0.8" stroke-opacity="0.9" />
      <path :d="edge" fill="url(#lt-edge)" />
      <line x1="7" :x2="W - 7" :y1="frontY + 0.4" :y2="frontY + 0.4" stroke="#ffffff" stroke-width="0.8" stroke-opacity="0.75" />
      <path :d="notch" fill="#a9a8a3" />

      <!-- the hinge between the lid and the deck: a dark metal bar with a lit middle -->
      <rect :x="hinge.x" :y="hinge.y" :width="hinge.w" height="8" rx="4" fill="url(#lt-hinge)" />

      <!-- the lid: aluminium rim, black glass, the camera -->
      <rect :x="lid.x" y="0" :width="lid.w" :height="lid.h" :rx="LID_R" fill="url(#lt-alu-lid)" stroke="#161616" stroke-opacity="0.22" stroke-width="0.8" />
      <rect :x="glass.x" :y="glass.y" :width="glass.w" :height="glass.h" :rx="LID_R - RIM" fill="url(#lt-glass)" />
      <circle :cx="W / 2" :cy="RIM + BEZEL_TOP / 2" r="2.6" fill="#2c2c2b" />
      <circle :cx="W / 2" :cy="RIM + BEZEL_TOP / 2" r="1.1" fill="#4a4a4f" />
      <rect :x="screen.x - 1" :y="screen.y - 1" :width="screen.w + 2" :height="screen.h + 2" rx="3" fill="#050505" />
      <!-- a faint reflection on the glass of the bezel, never over the app -->
      <rect :x="glass.x" :y="glass.y" :width="glass.w" :height="glass.h" :rx="LID_R - RIM" fill="url(#lt-sheen)" />
    </svg>

    <div class="lt-screen" :style="{ left: `${screen.x}px`, top: `${screen.y}px`, width: `${screen.w}px`, height: `${screen.h}px` }">
      <div class="lt-content" :style="{ width: `${w}px`, height: `${h}px`, transform: `scale(${scale})` }">
        <slot />
      </div>
    </div>
  </div>
</template>

<style scoped>
.lt {
  position: relative;
  margin: 0 auto;
}
.lt-body {
  position: absolute;
  left: 0;
  top: 0;
  display: block;
  overflow: visible;
}
.lt-screen {
  position: absolute;
  overflow: hidden;
  border-radius: 3px 3px 2px 2px;
  background: var(--card);
}
.lt-content {
  transform-origin: 0 0;
}
</style>
