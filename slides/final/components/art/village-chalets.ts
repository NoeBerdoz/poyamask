// The chalets of the village on the closing slide, cut from the same paper as the alp chalet
// of the cover (band-data.ts, pb-chalet): low, wide roofs with shingles cut in two rows, a
// heart under the ridge, rows of teardrops, balconies of heart-cut boards, four-pane windows
// and a stone base with an arched door, as on the farms of a Poya. They take the place of the
// band's five village houses (pb-gh0 to pb-gh4) in the scene ArrivalScene.vue draws; the
// lesson slide's picture "home" (LessonPicture.vue) shows the alp chalet alone.
// Units as on the band: a chalet stands on y = 0 with its middle at x = 0, y grows downward.
// Every shape is a closed clockwise path (cow-shape.ts), so the shapes of one layer merge.
// Each chalet is three layers: ink (the cut paper), holes (the paper seen through a cut) and
// over (ink drawn inside a hole, such as the cross of a window).
import { band, circle, heart, poly, smooth, type Pt } from './cow-shape'

type Box = [number, number, number, number] // x0, y0, x1, y1
type Cut = { ink: string; holes: string; over: string; solid: Box[] }
const INK = 'var(--pa-ink,#161616)'
const HOLE = 'var(--pa-hole,#F6F5F1)'
const newCut = (): Cut => ({ ink: '', holes: '', over: '', solid: [] })

const rect = (x: number, y: number, w: number, h: number) => poly([[x, y], [x + w, y], [x + w, y + h], [x, y + h]])

// an arch: the points of a half circle of radius r over (cx, cy), from left to right
function halfCircle(cx: number, cy: number, r: number, n = 12): Pt[] {
  const pts: Pt[] = []
  for (let i = 0; i <= n; i++) pts.push([cx - r * Math.cos((i * Math.PI) / n), cy - r * Math.sin((i * Math.PI) / n)])
  return pts
}
// an arched opening standing on y0: w wide, h high
const arch = (cx: number, y0: number, w: number, h: number) => poly([[cx - w / 2, y0], ...halfCircle(cx, y0 - h + w / 2, w / 2), [cx + w / 2, y0]])

// a teardrop hanging from its top at (x, y), the point down; turned by a (radians) about its top
function drop(x: number, y: number, len: number, a = 0): string {
  const w = len * 0.36
  const P = (dx: number, dy: number): Pt => [x + dx * Math.cos(a) - dy * Math.sin(a), y + dx * Math.sin(a) + dy * Math.cos(a)]
  return smooth([P(0, 0), P(w, len * 0.22), P(w * 0.8, len * 0.55), P(0, len), P(-w * 0.8, len * 0.55), P(-w, len * 0.22)], 0.5)
}

// a four-pane window in a solid frame: the planks stop at the frame
function window4(cut: Cut, cx: number, top: number, w: number, h: number) {
  cut.solid.push([cx - w / 2 - 2, top - 2, cx + w / 2 + 2, top + h + 2])
  cut.holes += rect(cx - w / 2, top, w, h)
  cut.over += rect(cx - 0.75, top, 1.5, h) + rect(cx - w / 2, top + h * 0.45 - 0.75, w, 1.5)
}

// the planks of a wooden wall: thin cuts every step from y0 up to y1, stopped at each solid box;
// a piece shorter than 6 units between two frames is left out
function planks(cut: Cut, x0: number, x1: number, y0: number, y1: number, step: number) {
  for (let y = y0; y > y1; y -= step) {
    const cuts = cut.solid.filter((b) => y > b[1] - 0.6 && y < b[3] + 0.6).sort((a, b) => a[0] - b[0])
    let x = x0
    for (const b of cuts) {
      if (b[0] - x > 6) cut.holes += rect(x, y - 0.5, b[0] - x, 1)
      x = Math.max(x, b[2])
    }
    if (x1 - x > 6) cut.holes += rect(x, y - 0.5, x1 - x, 1)
  }
}

// The roof seen from the gable end: a chevron from the eaves (half span a, at y = e) to the
// ridge (y = r), t thick, with two staggered rows of shingle cuts along each slope, and a
// row of small teeth hanging under the overhang, from the wall (half width w) to the eave.
// Under it, the gable down to y = foot, cut free of the roof by a line of paper of even width.
function roof(cut: Cut, a: number, e: number, r: number, t: number, w: number, foot: number) {
  cut.ink += poly([[-a, e], [0, r], [a, e], [a, e + t], [0, r + t], [-a, e + t]])
  const slope = (e - r) / a
  const apex = r + t + 1.8, yw = apex + slope * w
  cut.ink += poly([[-w, foot], [-w, yw], [0, apex], [w, yw], [w, foot]])
  const L = Math.hypot(a, e - r)
  const ux = a / L, uy = (e - r) / L // down the right slope
  for (const side of [-1, 1]) {
    const tx = side * ux, ty = uy // along the slope, downward
    const nx = -side * uy, ny = ux // across the slope, toward the eave's underside
    for (let row = 0; row < 2; row++) {
      const depth = t * (row === 0 ? 0.3 : 0.68)
      for (let s = 9 + row * 4; s < L - 5; s += 8) {
        const x = tx * s, y = r + ty * s + depth
        const hw = 0.8, hl = 1.9 // a shingle cut: a short bar across the slope
        cut.holes += poly([
          [x - tx * hw - nx * hl, y - ty * hw - ny * hl],
          [x + tx * hw - nx * hl, y + ty * hw - ny * hl],
          [x + tx * hw + nx * hl, y + ty * hw + ny * hl],
          [x - tx * hw + nx * hl, y - ty * hw + ny * hl],
        ])
      }
    }
    // the teeth under the overhang, hanging from the underside of the roof
    for (let x = w + 2.4; x < a - 2; x += 4.2) {
      const y0 = r + t + slope * x, y1 = r + t + slope * (x + 3.2)
      cut.ink += poly([[side * x, y0 - 0.6], [side * (x + 3.2), y1 - 0.6], [side * (x + 1.6), (y0 + y1) / 2 + 3.2]])
    }
  }
}

// a row of hearts cut in a board from x0 to x1 at height cy, about every step units
function heartRow(cut: Cut, x0: number, x1: number, cy: number, r: number, step: number) {
  const n = Math.max(1, Math.round((x1 - x0) / step))
  const dx = (x1 - x0) / n
  for (let i = 0; i < n; i++) cut.holes += heart(x0 + dx * (i + 0.5), cy, r)
}

// a row of teardrops hanging under a line at y, from x0 to x1
function dropRow(cut: Cut, x0: number, x1: number, y: number, len: number, step: number) {
  for (let x = x0; x <= x1 + 0.01; x += step) cut.holes += drop(x, y, len)
}

// a row of stones on the base: rounded cuts, left out where a door stands
function stones(cut: Cut, x0: number, x1: number, y: number, gaps: [number, number][], shift = 0) {
  let x = x0 + 2 + shift, k = 0
  while (x < x1 - 4) {
    const end = Math.min(x + 7 + ((k * 5) % 4), x1 - 2)
    if (!gaps.some(([g0, g1]) => end > g0 - 1.5 && x < g1 + 1.5)) cut.holes += band([[x + 1.2, y], [end - 1.2, y]], 2.6, 2.6, true)
    x = end + 2.2
    k++
  }
}

// A: the big farm. A stone base with the arched door, two floors of planks, a balcony with a
// row of hearts between them, and under the roof the round arch of the gable (the Ründi of the
// farms of the Fribourg and Bernese hills) with a fan of teardrops and a heart.
function farm(): Cut {
  const cut = newCut()
  const W = 58
  cut.ink += rect(-W - 2, -14, 2 * W + 4, 14) // the stone base
  cut.ink += rect(-W, -76, 2 * W, 64) // the two floors
  cut.ink += rect(-W - 6, -50, 2 * W + 12, 11) // the balcony, wider than the house
  for (const x of [-42, -24, 24, 42]) window4(cut, x, -35, 10, 12)
  for (const x of [-42, -24, 0, 24, 42]) window4(cut, x, -70, 10, 12.5)
  cut.solid.push([-9, -26, 9, 0]) // the door's frame
  planks(cut, -W + 3, W - 3, -18, -38, 5)
  planks(cut, -W + 3, W - 3, -55, -73, 5)
  // the balcony: a cut line above and below, and a board of hearts
  cut.holes += rect(-W - 6, -49.2, 2 * W + 12, 1.1) + rect(-W - 6, -40.4, 2 * W + 12, 1.1)
  heartRow(cut, -W - 4, W + 4, -44.8, 2.6, 7.4)
  cut.holes += arch(0, 0, 13, 22) // the door
  stones(cut, -W - 2, W + 2, -6, [[-8, 8]])
  // the Ründi: a round arch cut under the roof, a fan of teardrops inside, a heart at the top
  const ax = 46, ay = -76, ah = 30
  const ring: Pt[] = []
  for (let i = 0; i <= 24; i++) ring.push([-ax * Math.cos((i * Math.PI) / 24), ay - ah * Math.sin((i * Math.PI) / 24)])
  cut.holes += band(ring, 1.6)
  for (let i = 1; i < 12; i++) {
    const x = -(ax - 7) * Math.cos((i * Math.PI) / 12), y = ay - (ah - 6) * Math.sin((i * Math.PI) / 12)
    cut.holes += drop(x, y, 7, Math.atan2(ay - y, -x) - Math.PI / 2) // each drop points to the arch's foot
  }
  cut.holes += heart(0, -86, 5.2)
  roof(cut, 86, -74, -124, 10, W, -74)
  // the chimney on the right slope, with its little roof
  cut.ink += rect(30, -118, 8, 22) + poly([[26, -118], [42, -118], [40, -122], [28, -122]])
  cut.holes += rect(31.6, -112, 4.8, 1)
  // the ridge: a thin post with a ball
  cut.ink += rect(-0.8, -132, 1.6, 10) + circle(0, -133, 2.2)
  return cut
}

// B: the chalet of the alp brought down to the village: one floor of logs on a tall stone
// base (the byre, with its wide door), a row of teardrops under the gable as on the cover's
// chalet, and a heart between two small windows in the gable.
function alpine(): Cut {
  const cut = newCut()
  const W = 50
  cut.ink += rect(-W - 2, -24, 2 * W + 4, 24) // the tall stone base
  cut.ink += rect(-W, -58, 2 * W, 36) // the log floor
  cut.holes += arch(0, 0, 20, 21) // the byre's wide door
  cut.ink += rect(-0.8, -14, 1.6, 14) // between its two leaves
  cut.holes += rect(-32, -21, 6, 4) + rect(26, -21, 6, 4) // the byre's small windows
  stones(cut, -W - 2, W + 2, -6, [[-12, 12]])
  stones(cut, -W - 2, W + 2, -12.5, [[-12, 12]], 4)
  stones(cut, -W - 2, W + 2, -19, [[-12, 12], [-34, -24], [24, 34]])
  for (const x of [-32, -14, 14, 32]) window4(cut, x, -50, 10, 12.5)
  planks(cut, -W + 3, W - 3, -27, -56, 4.5)
  // the row of teardrops under the gable's foot
  cut.ink += rect(-W - 4, -66, 2 * W + 8, 9)
  cut.holes += rect(-W - 4, -57.8, 2 * W + 8, 1)
  dropRow(cut, -W + 1, W - 1, -64.8, 6.6, 6.2)
  cut.holes += heart(0, -76, 5.6)
  cut.holes += rect(-22, -74, 6, 5) + rect(16, -74, 6, 5)
  roof(cut, 76, -62, -98, 9, W, -58)
  cut.ink += rect(-34, -94, 7, 18) + poly([[-38, -94], [-23, -94], [-25, -98], [-36, -98]])
  return cut
}

// C: a small chalet, a granary of planks on a low stone base: a door with a heart cut in it,
// a small window each side, a row of teardrops and a heart in the gable.
function granary(): Cut {
  const cut = newCut()
  const W = 30
  cut.ink += rect(-W - 2, -9, 2 * W + 4, 9)
  stones(cut, -W - 2, W + 2, -4.5, [])
  cut.ink += rect(-W, -46, 2 * W, 38)
  for (const x of [-20, 20]) window4(cut, x, -34, 8, 11)
  cut.solid.push([-8, -36, 8, -9]) // the door's frame
  planks(cut, -W + 3, W - 3, -12, -44, 4.5)
  // the door: an ink leaf outlined by a cut, a heart cut in it
  cut.holes += band([[-5.5, -9], ...halfCircle(0, -28.5, 5.5), [5.5, -9]], 1.3)
  cut.holes += heart(0, -25, 2.6)
  cut.ink += rect(-W - 3, -50, 2 * W + 6, 5)
  dropRow(cut, -W + 1, W - 1, -49.2, 4.6, 5.8)
  cut.holes += heart(0, -56, 3.8)
  roof(cut, 46, -48, -72, 8, W, -46)
  return cut
}

// One chalet in the band at x on the ground line gy, scaled by k: first a thin outline in the
// paper, as for every shape of the band, then the ink, the holes and the ink inside the holes.
function place(c: Cut, x: number, gy: number, k: number): string {
  const sw = (3.2 / k).toFixed(2)
  return (
    `<g transform="translate(${x} ${gy}) scale(${k})">` +
    `<path fill="${HOLE}" stroke="${HOLE}" stroke-width="${sw}" stroke-linejoin="round" d="${c.ink}"/>` +
    `<path fill="${INK}" d="${c.ink}"/><path fill="${HOLE}" d="${c.holes}"/><path fill="${INK}" d="${c.over}"/></g>`
  )
}

// a fir of the band (band-data.ts symbols), cut free of what stands behind it
const fir = (n: string, x: number, gy: number, k: number) =>
  `<use href="#pb-${n}" transform="translate(${x} ${gy}) scale(${k})" stroke="${HOLE}" stroke-width="${(3.2 / k).toFixed(2)}" stroke-linejoin="round"/>` +
  `<use href="#pb-${n}" transform="translate(${x} ${gy}) scale(${k})"/>`

// The village of the closing slide, as SVG markup in band units on the ground line gy: the
// farm, two firs, the alp chalet, a fir, the granary.
export function villageChalets(gy: number): string {
  return (
    place(farm(), 4700, gy, 1) +
    fir('firD', 4806, gy, 0.95) +
    fir('firF', 4826, gy, 0.8) +
    place(alpine(), 4908, gy, 1) +
    fir('firH', 4990, gy, 0.85) +
    place(granary(), 5060, gy, 1)
  )
}

// One chalet alone, as SVG markup on the ground line gy, for a small picture
const CHALETS = { farm, alpine, granary }
export function chalet(kind: keyof typeof CHALETS, x: number, gy: number, k: number): string {
  return place(CHALETS[kind](), x, gy, k)
}
