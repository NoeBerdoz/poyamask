<script setup lang="ts">
// Place the left bracket at x = 0 on the ground line. The board extends
// up 276 units. A scene supplies the number of turns for the three fans.
import { band, circle, heart, poly, smooth, type Pt } from './cow-shape'

withDefaults(defineProps<{ turns?: number }>(), { turns: 0 })

const r2 = (n: number) => Math.round(n * 100) / 100

// a rectangle as a closed path
function rect(x: number, y: number, w: number, h: number): string {
  return poly([[x, y], [x + w, y], [x + w, y + h], [x, y + h]])
}
// a rounded rectangle as a closed path, clockwise
function rrect(x: number, y: number, w: number, h: number, r: number): string {
  r = Math.min(r, w / 2, h / 2)
  return `M${r2(x + r)} ${r2(y)}H${r2(x + w - r)}Q${r2(x + w)} ${r2(y)} ${r2(x + w)} ${r2(y + r)}V${r2(y + h - r)}Q${r2(x + w)} ${r2(y + h)} ${r2(x + w - r)} ${r2(y + h)}H${r2(x + r)}Q${r2(x)} ${r2(y + h)} ${r2(x)} ${r2(y + h - r)}V${r2(y + r)}Q${r2(x)} ${r2(y)} ${r2(x + r)} ${r2(y)}Z`
}

// small triangles hanging under a line, the frieze under the eaves of the band's chalets
function frieze(x0: number, x1: number, y: number, step: number, w: number, h: number): string {
  let d = ''
  const n = Math.floor((x1 - x0) / step)
  const off = (x1 - x0 - n * step) / 2
  for (let i = 0; i <= n; i++) {
    const x = x0 + off + i * step
    d += poly([[x - w / 2, y], [x + w / 2, y], [x, y + h]])
  }
  return d
}
// a small six-petal edelweiss, as on the bell of the band's cows
function edelweiss(cx: number, cy: number, r: number): string {
  let d = ''
  for (let i = 0; i < 6; i++) {
    const a = (i * Math.PI) / 3 - Math.PI / 2
    const p = (t: number, s: number): Pt => [cx + Math.cos(a + s) * r * t, cy + Math.sin(a + s) * r * t]
    d += smooth([p(0.22, 0), p(0.62, -0.42), p(1, 0), p(0.62, 0.42)], 0.45)
  }
  return d + circle(cx, cy, r * 0.2)
}

const GPU = (() => {
  const W = 500
  let ink = '', holes = ''
  // the slot in the meadow: a long socket with its latch
  ink += poly([[36, 0], [446, 0], [446, -30], [36, -30]])
  holes += rect(44, -25, 394, 2) + rect(44, -9, 394, 1.6)
  for (let x = 54; x < 432; x += 14) holes += rect(x, -20, 6, 7)
  ink += poly([[446, -30], [462, -30], [466, -18], [462, 0], [446, 0]])
  // the board under the shroud, its edge and the gold fingers going into the slot
  ink += poly([[28, -30], [482, -30], [482, -50], [28, -50]])
  for (let x = 70; x < 420; x += 9) holes += rect(x, -48, 4.6, 14)
  holes += rect(286, -48, 10, 16)
  // the I/O bracket: a tall plate with a bent tab, heart vents and the display sockets
  ink += poly([[0, -6], [20, -6], [20, -262], [-12, -262], [-12, -250], [0, -250]])
  holes += circle(-4, -256, 2.6)
  for (let i = 0; i < 6; i++) holes += heart(10, -232 + i * 21, 5.2)
  holes += rrect(5, -96, 10, 18, 2) + rrect(5, -74, 10, 18, 2) + rrect(5, -52, 10, 14, 2)
  // the heat sink: fins standing along the top edge, and their stack showing at the right end
  for (let x = 48; x < 470; x += 7) ink += rect(x, -262, 3.6, 22)
  ink += rect(40, -246, 440, 8)
  // the shroud, with its chamfered corners and a cut line along its edge
  const shroud: Pt[] = [[26, -240], [452, -240], [486, -212], [486, -66], [470, -50], [56, -50], [26, -78]]
  ink += poly(shroud)
  const inner: Pt[] = [[36, -231], [448, -231], [476, -208], [476, -70], [466, -60], [60, -60], [36, -82]]
  holes += band([...inner, inner[0]], 2)
  // a frieze of small triangles along the shroud's top, as under a chalet's eaves
  holes += frieze(70, 440, -231, 12, 6.5, 6.5)
  // the fans' rims
  const FANS: Pt[] = [[124, -145], [262, -145], [400, -145]]
  for (const [fx, fy] of FANS) holes += circle(fx, fy, 63)
  // an edelweiss medallion between the fans, and small diamonds above and below it
  for (const mx of [193, 331]) {
    holes += poly([[mx, -213], [mx + 4, -205], [mx, -197], [mx - 4, -205]])
    holes += poly([[mx, -93], [mx + 4, -85], [mx, -77], [mx - 4, -85]])
    holes += circle(mx, -145, 7.5)
  }
  // the power socket on the top edge, with its eight pins
  ink += rect(396, -276, 54, 22)
  for (let i = 0; i < 4; i++) for (let j = 0; j < 2; j++) holes += rect(401 + i * 12.5, -272 + j * 9, 7, 5.5)
  // screws on the shroud
  for (const [sx, sy] of [[46, -222], [462, -84], [70, -70]] as Pt[]) holes += circle(sx, sy, 2.6)
  return { ink, holes, W, H: 276, FANS, FAN_R: 59 }
})()

// One fan, centred on 0: nine curved blades cut round a hub with an edelweiss. Rotate it.
const FAN = (() => {
  let holes = ''
  for (let i = 0; i < 9; i++) {
    const a = (i * 2 * Math.PI) / 9
    const rot = ([x, y]: Pt): Pt => [x * Math.cos(a) - y * Math.sin(a), x * Math.sin(a) + y * Math.cos(a)]
    holes += smooth(([[-3, -15], [-16, -27], [-17, -41], [-8, -52], [3, -54], [-3, -45], [-1, -32], [6, -19]] as Pt[]).map(rot), 0.55)
  }
  holes += circle(0, 0, 15)
  // disc: the dark fan under the blades; hub: the ink hub and its paper edelweiss
  return { disc: circle(0, 0, 59), holes, ink: circle(0, 0, 12), hub: edelweiss(0, 0, 10) }
})()
</script>

<template>
  <g class="gpu-card" fill="var(--pa-ink, var(--ink))">
    <path :d="GPU.ink" />
    <path :d="GPU.holes" class="hole" />
    <g v-for="([x, y], i) in GPU.FANS" :key="i" class="rotor"
      :transform="`translate(${x} ${y}) rotate(${((turns * 360 + i * 40) % 360).toFixed(1)})`">
      <path :d="FAN.disc" />
      <path :d="FAN.holes" class="hole" />
      <path :d="FAN.ink" />
      <path :d="FAN.hub" class="hole" />
    </g>
  </g>
</template>

<style scoped>
.hole {
  fill: var(--pa-hole, var(--paper));
}
</style>
