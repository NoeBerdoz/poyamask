// The paper cuts of the two MLOps roads (ModelRoad, CodeRoad), drawn at the scale of the
// build scenes and in the grammar of the procession band (band-data.ts): closed shapes cut from
// the ink (--pa-ink), the paper (--pa-hole) showing through each cut, hearts, dotted bands and
// friezes as ornaments. Each piece stands on y = 0 and grows up (y < 0), in screen pixels; the
// scene places it. A piece returns its ink and its cuts as two paths, plus the points the scene
// needs (a doorway, a window, a fan's centre). Parts that move are separate pieces.
import { band, circle, heart, poly, smooth, type Pt } from '../../art/cow-shape'

export type Cut = { ink: string; holes: string }

const r2 = (n: number) => Math.round(n * 100) / 100

// a rectangle as a closed path
export function rect(x: number, y: number, w: number, h: number): string {
  return poly([[x, y], [x + w, y], [x + w, y + h], [x, y + h]])
}
// a rounded rectangle as a closed path, clockwise
export function rrect(x: number, y: number, w: number, h: number, r: number): string {
  r = Math.min(r, w / 2, h / 2)
  return `M${r2(x + r)} ${r2(y)}H${r2(x + w - r)}Q${r2(x + w)} ${r2(y)} ${r2(x + w)} ${r2(y + r)}V${r2(y + h - r)}Q${r2(x + w)} ${r2(y + h)} ${r2(x + w - r)} ${r2(y + h)}H${r2(x + r)}Q${r2(x)} ${r2(y + h)} ${r2(x)} ${r2(y + h - r)}V${r2(y + r)}Q${r2(x)} ${r2(y)} ${r2(x + r)} ${r2(y)}Z`
}
// a line of small dots between two points, as carved on a bargeboard
export function dots(a: Pt, b: Pt, step: number, r: number): string {
  const n = Math.max(1, Math.round(Math.hypot(b[0] - a[0], b[1] - a[1]) / step))
  let d = ''
  for (let i = 0; i <= n; i++) d += circle(a[0] + ((b[0] - a[0]) * i) / n, a[1] + ((b[1] - a[1]) * i) / n, r)
  return d
}
// small triangles hanging under a line, the frieze under the eaves of the band's chalets
export function frieze(x0: number, x1: number, y: number, step: number, w: number, h: number): string {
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
export function edelweiss(cx: number, cy: number, r: number): string {
  let d = ''
  for (let i = 0; i < 6; i++) {
    const a = (i * Math.PI) / 3 - Math.PI / 2
    const p = (t: number, s: number): Pt => [cx + Math.cos(a + s) * r * t, cy + Math.sin(a + s) * r * t]
    d += smooth([p(0.22, 0), p(0.62, -0.42), p(1, 0), p(0.62, 0.42)], 0.45)
  }
  return d + circle(cx, cy, r * 0.2)
}
function rng(seed: number) {
  let s = seed >>> 0
  return () => {
    s = (s * 1664525 + 1013904223) >>> 0
    return s / 4294967296
  }
}

// ---------------------------------------------------------------- the Alps behind the road
// Two ranges in the greys of the goals slide (far #e9e8e2, near #dcdad3) with paper snow and
// paper ridges, as one long strip from x0 to x1 standing on y = 0. The near range has its big
// peaks where `peaks` says (x positions), so a peak can stand behind a station.
export function alps(x0: number, x1: number, peaks: number[], seed = 11) {
  const R = rng(seed)
  // the near range: a sum of peaks, each a sharp ridge with a little noise
  const P = peaks.map((x) => ({ x, h: 150 + R() * 70, w: 210 + R() * 120, lean: (R() - 0.5) * 0.35 }))
  const nearH = (x: number) => {
    let h = 46 + 10 * Math.sin(x / 97) + 7 * Math.sin(x / 41)
    for (const p of P) {
      const dx = (x - p.x) / p.w
      const side = dx < 0 ? 1 + p.lean : 1 - p.lean
      h = Math.max(h, p.h * Math.max(0, 1 - Math.abs(dx) * side) ** 1.15)
    }
    return h
  }
  const near: Pt[] = [[x0, 0]]
  const snowPts: Pt[][] = []
  for (let x = x0; x <= x1; x += 9) near.push([x, -(nearH(x) + (R() - 0.5) * 7)])
  near.push([x1, 0])
  // the far range: smaller, many peaks, set a little higher so it shows over the near one
  const far: Pt[] = [[x0, 0]]
  let fh = 120
  for (let x = x0; x <= x1; x += 15) {
    fh += (R() - 0.5) * 36
    fh = Math.max(90, Math.min(205, fh))
    const peak = Math.abs(Math.sin(x / 63)) * 24
    far.push([x, -(fh + peak)])
  }
  far.push([x1, 0])
  // snow on the big peaks: the top of the outline down to a jagged line
  for (const p of P) {
    const top = nearH(p.x)
    const limit = top * 0.7
    const run = near.filter(([x, y]) => x > p.x - p.w && x < p.x + p.w && -y > limit)
    if (run.length < 3) continue
    const pts: Pt[] = [...run]
    const xa = run[0][0], xb = run[run.length - 1][0]
    const n = Math.max(3, Math.round((xb - xa) / 13))
    for (let i = n; i >= 0; i--) {
      const x = xa + ((xb - xa) * i) / n
      pts.push([x, -limit + (i % 2 ? 10 + R() * 8 : -2)])
    }
    snowPts.push(pts)
  }
  let ridges = ''
  for (const p of P) {
    const top = nearH(p.x)
    for (const [dx, len] of [[-0.12, 0.62], [0.1, 0.55], [0.32, 0.4]] as const) {
      const xs = p.x + dx * p.w * 0.4
      const pts: Pt[] = []
      for (let i = 0; i <= 8; i++) {
        const t = i / 8
        pts.push([xs + dx * p.w * t * 0.9 + Math.sin(t * 5 + dx * 9) * 4, -top * (0.92 - len * t)])
      }
      ridges += band(pts, 1.6, 0.5)
    }
  }
  return { far: poly(far), near: poly(near), snow: snowPts.map((s) => poly(s)).join(''), ridges }
}

// ---------------------------------------------------------------- the granary (DVC)
// A Valais raccard: a log storehouse on stilts, each stilt capped with a flat round stone so
// no mouse climbs in. Its double door opens on shelves of hay bales: one exact version of each
// data file. 300 wide, about 296 high; the door's leaves are drawn by leaf() from DOOR.
export const GRANARY = (() => {
  const W = 300
  let ink = '', holes = ''
  for (const cx of [46, 150, 254]) {
    ink += poly([[cx - 12, 0], [cx + 12, 0], [cx + 9, -33], [cx - 9, -33]])
    ink += smooth([[cx - 31, -39], [cx - 25, -46.5], [cx, -48.5], [cx + 25, -46.5], [cx + 31, -39], [cx + 24, -33], [cx, -32], [cx - 24, -33]], 0.5)
    holes += band([[cx - 25, -40], [cx, -41.5], [cx + 25, -40]], 1.5)
    holes += poly([[cx - 2, -4], [cx + 2, -4], [cx + 1.5, -26], [cx - 1.5, -26]])
  }
  // the sill and the log body
  ink += rect(10, -60, 280, 12)
  holes += rect(16, -55.5, 268, 1.6)
  ink += rect(20, -202, 260, 142)
  // the logs, with their ends crossing at the corners
  for (let i = 0, y = -60; y > -202; i++, y -= 15.5) {
    holes += rect(28, y - 15.5 + 0.8, 244, 1.7)
    for (const [x, s] of [[10, 1], [290, -1]] as const) {
      const xe = x + s * (i % 2 ? 0 : -3)
      ink += rect(Math.min(xe, xe + s * 14), y - 14.5, 14, 13)
      holes += circle(xe + s * 7, y - 8, 2.4)
    }
  }
  // the gable, cut in logs too, with a heart and a small vent
  ink += poly([[20, -202], [280, -202], [150, -282]])
  for (let y = -217.5; y > -270; y -= 15.5) {
    const half = ((y + 282) / 80) * 130 - 12
    if (half > 8) holes += rect(150 - half, y, 2 * half, 1.7)
  }
  holes += heart(150, -246, 11)
  holes += rect(141, -224, 4, 13) + rect(148, -226, 4, 15) + rect(155, -224, 4, 13)
  // the roof: two broad bargeboards meeting at a finial, carved with dots and a frieze under
  const roof: Pt[] = [[-20, -195], [150, -301], [320, -195], [310, -187], [150, -286], [-10, -187]]
  ink += poly(roof)
  holes += dots([-8, -194], [146, -290], 9, 1.9) + dots([154, -290], [308, -194], 9, 1.9)
  ink += poly([[145, -298], [150, -316], [155, -298]]) + circle(150, -318, 4.2)
  holes += frieze(30, 270, -202, 13, 7, 7)
  // the doorway: dark when shut, the bales show when the leaves open
  const DOOR = { x0: 103, x1: 197, y0: -66, y1: -186 }
  holes += rect(DOOR.x0 - 4, DOOR.y1 - 4, DOOR.x1 - DOOR.x0 + 8, 2.2)
  return { ink, holes, W, H: 318, DOOR }
})()

// The inside of the granary: the room (a soft grey, as the far hills), one shelf and four
// bales of hay, each tied once and wearing its own small paper tag on a string: one version
// of one data file each.
export const GRANARY_INSIDE = (() => {
  const { x0, x1, y0, y1 } = GRANARY.DOOR
  const room = rect(x0, y1, x1 - x0, y0 - y1)
  let ink = ''
  let holes = ''
  // the back wall's planks, the shelf and its brackets
  let planks = ''
  for (let x = x0 + 12; x < x1; x += 15) planks += rect(x, y1, 1.2, y0 - y1)
  ink += rect(x0, -128, x1 - x0, 5) + poly([[x0 + 6, -123], [x0 + 14, -123], [x0 + 6, -113]]) + poly([[x1 - 6, -123], [x1 - 14, -123], [x1 - 6, -113]])
  const bales: [number, number][] = [[x0 + 5, -128], [x0 + 49, -128], [x0 + 5, -66], [x0 + 49, -66]]
  bales.forEach(([bx, by], i) => {
    ink += rrect(bx, by - 30, 40, 30, 5)
    // straw: short cuts that lean a little, and the twine round the middle
    for (const [sx, sy, len] of [[5, 6, 11], [21, 8, 12], [8, 14, 9], [24, 17, 10], [6, 23, 12], [22, 24, 10]] as const) holes += band([[bx + sx, by - 30 + sy], [bx + sx + len, by - 30 + sy - 1.4]], 1.1)
    holes += rect(bx + 18.8, by - 30, 2.4, 30)
    // the tag: a string from the twine, a paper label with a punched hole
    const tx = bx + (i % 2 ? 31 : 9), ty = by - 30 + 4
    ink += band([[bx + 20, by - 30], [tx, ty]], 1)
    holes += poly([[tx - 5, ty], [tx + 5, ty], [tx + 5, ty + 12], [tx - 5, ty + 12]])
    ink += circle(tx, ty + 3, 1.3)
  })
  return { room, planks, ink, holes }
})()

// One leaf of a door or a gate as points, so it can swing in perspective (swing()).
// A board leaf: a frame, a Z brace and a heart, hinged on the left at x = 0, w wide, y from
// top to bottom (negative up). Returns polygons for the ink and for the cuts.
export function leafShapes(w: number, top: number, bottom: number): { ink: Pt[][]; holes: Pt[][] } {
  const h = bottom - top
  const ink: Pt[][] = [[[0, top], [w, top], [w, bottom], [0, bottom]]]
  const holes: Pt[][] = []
  const m = 5.5
  // the frame cut: four thin slits inside the edge
  holes.push([[m, top + m], [w - m, top + m], [w - m, top + m + 1.8], [m, top + m + 1.8]])
  holes.push([[m, bottom - m - 1.8], [w - m, bottom - m - 1.8], [w - m, bottom - m], [m, bottom - m]])
  holes.push([[w - m - 1.8, top + m], [w - m, top + m], [w - m, bottom - m], [w - m - 1.8, bottom - m]])
  holes.push([[m, top + m], [m + 1.8, top + m], [m + 1.8, bottom - m], [m, bottom - m]])
  // the Z brace: two rails and a diagonal, as cut lines
  const ra = top + h * 0.3, rb = top + h * 0.74
  holes.push([[m + 4, ra], [w - m - 4, ra], [w - m - 4, ra + 2], [m + 4, ra + 2]])
  holes.push([[m + 4, rb], [w - m - 4, rb], [w - m - 4, rb + 2], [m + 4, rb + 2]])
  holes.push([[m + 5, rb - 1], [m + 8, rb], [w - m - 5, ra + 3], [w - m - 8, ra + 2]])
  // a heart between the top and the upper rail, as points
  const hc: Pt = [w / 2, top + h * 0.17]
  const r = Math.min(w, h) * 0.11
  holes.push([[hc[0], hc[1] + r * 1.05], [hc[0] - r * 0.95, hc[1] + r * 0.05], [hc[0] - r * 0.8, hc[1] - r * 0.75], [hc[0] - r * 0.3, hc[1] - r * 0.85], [hc[0], hc[1] - r * 0.45], [hc[0] + r * 0.3, hc[1] - r * 0.85], [hc[0] + r * 0.8, hc[1] - r * 0.75], [hc[0] + r * 0.95, hc[1] + r * 0.05]])
  // two iron straps at the hinge
  holes.push([[m + 1, top + h * 0.12], [w * 0.46, top + h * 0.12], [w * 0.46, top + h * 0.12 + 2.2], [m + 1, top + h * 0.12 + 2.2]])
  holes.push([[m + 1, top + h * 0.88], [w * 0.46, top + h * 0.88], [w * 0.46, top + h * 0.88 + 2.2], [m + 1, top + h * 0.88 + 2.2]])
  return { ink, holes }
}
// Turn a leaf about its hinge, in perspective: angle a in radians (0 shut, positive toward the
// viewer), hinge at x = hx, focal length f; mirror = -1 for a leaf hinged on its right.
export function swing(shapes: { ink: Pt[][]; holes: Pt[][] }, hx: number, a: number, mirror = 1, f = 950, yMid = 0) {
  const map = ([x, y]: Pt): Pt => {
    const X = x * Math.cos(a)
    const Z = x * Math.sin(a)
    const s = f / (f - Z)
    return [hx + mirror * X * s, yMid + (y - yMid) * s]
  }
  const toPath = (list: Pt[][], round: boolean) => list.map((pts) => (round && pts.length === 8 ? smooth(pts.map(map), 0.45) : poly(pts.map(map)))).join('')
  return { ink: toPath(shapes.ink, false), holes: toPath(shapes.holes, true) }
}

// ---------------------------------------------------------------- the graphics card (Vertex AI)
// A large graphics card planted upright in a slot in the meadow, its fans facing us: the I/O
// bracket on the left with heart vents, the shroud with three fans and an edelweiss between
// them, the heat sink fins along the top, the power socket, the gold fingers in the slot. A cow
// walks behind it and comes out trained. 500 wide, about 268 high. The fans are drawn by fan().
export const GPU = (() => {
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
export const FAN = (() => {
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

// ---------------------------------------------------------------- the ledger (MLflow)
// The alp's ledger on a carved lectern: an open book with lines and a small bar chart on its
// pages, and a quill. 150 wide, about 196 high. LINE is where the scene writes a new line.
export const LEDGER = (() => {
  let ink = '', holes = ''
  // the lectern: two splayed feet, a turned post, a slanted desk
  ink += poly([[30, 0], [120, 0], [112, -9], [38, -9]])
  ink += smooth([[66, -9], [62, -24], [68, -40], [64, -62], [68, -84], [62, -98], [88, -98], [82, -84], [86, -62], [82, -40], [88, -24], [84, -9]], 0.4)
  holes += rect(70, -62, 10, 2) + rect(70, -40, 10, 2) + heart(75, -76, 4.5)
  ink += poly([[12, -100], [138, -100], [146, -116], [4, -116]])
  holes += rect(16, -106, 118, 1.6)
  // the open book on the desk, its pages tilted toward us
  const book = 'M10 -118Q40 -170 75 -150Q110 -170 140 -118Q110 -128 75 -112Q40 -128 10 -118Z'
  ink += book
  holes += 'M16 -122Q40 -160 72 -146L72 -118Q44 -132 16 -122Z' + 'M78 -146Q110 -160 134 -122Q106 -132 78 -118Z'
  // the lines of past runs on the left page, a small chart on the right page
  let lines = ''
  for (let i = 0; i < 4; i++) lines += band([[24 + i * 2, -132 - i * 5.5], [66, -128 - i * 5.5 - 6]], 1.6)
  const chart = rect(92, -133, 5, 9) + rect(100, -138, 5, 14) + rect(108, -134, 5, 10) + rect(116, -142, 5, 18)
  return { ink, holes, lines, chart, LINE: { a: [84, -146] as Pt, b: [128, -138] as Pt } }
})()

// ---------------------------------------------------------------- the workshop (GitHub Actions)
// A log workshop in the band's manner, with a wide barn doorway and the Actions wheel turning
// in the round window of its gable. 340 wide, about 352 high. DOOR is the doorway (paper
// inside), WINDOW the round window's centre and radius.
export const SHOP = (() => {
  let ink = '', holes = ''
  // the walls, logs and corner ends
  ink += rect(22, -214, 296, 214)
  for (let i = 0, y = 0; y > -214; i++, y -= 16) {
    holes += rect(30, y - 16 + 0.8, 280, 1.7)
    for (const [x, s] of [[22, 1], [318, -1]] as const) {
      const xe = x + s * (i % 2 ? 0 : -3) - (s > 0 ? 14 : 0)
      ink += rect(xe, y - 15, 14, 13.4)
      holes += circle(xe + 7, y - 8.3, 2.4)
    }
  }
  ink += rect(14, -4, 312, 4)
  // two small windows with heart shutters beside the doorway
  let over = ''
  for (const wx of [30, 282]) {
    holes += rect(wx, -150, 28, 34)
    over += rect(wx + 12.8, -150, 2.4, 34) + rect(wx, -134.2, 28, 2.4)
  }
  // the gable and its round window ringed with dots
  ink += poly([[22, -214], [318, -214], [170, -318]])
  for (let y = -230; y > -300; y -= 16) {
    const half = ((y + 318) / 104) * 148 - 14
    if (half > 8) holes += rect(170 - half, y, 2 * half, 1.7)
  }
  const WINDOW = { x: 170, y: -262, r: 34 }
  holes += circle(WINDOW.x, WINDOW.y, WINDOW.r + 9)
  ink += circle(WINDOW.x, WINDOW.y, WINDOW.r + 4)
  holes += circle(WINDOW.x, WINDOW.y, WINDOW.r)
  for (let i = 0; i < 20; i++) {
    const a = (i * Math.PI) / 10
    holes += circle(WINDOW.x + Math.cos(a) * (WINDOW.r + 15), WINDOW.y + Math.sin(a) * (WINDOW.r + 15), 2)
  }
  // the roof: broad bargeboards, carved dots, a frieze under the eaves, the finial, a chimney
  ink += poly([[-16, -206], [170, -334], [356, -206], [345, -197], [170, -318], [-5, -197]])
  holes += dots([-2, -205], [166, -322], 9.5, 2) + dots([174, -322], [342, -205], 9.5, 2)
  ink += poly([[165, -331], [170, -350], [175, -331]]) + circle(170, -352, 4.5)
  ink += rect(262, -306, 18, 40) + rect(258, -312, 26, 8)
  holes += frieze(34, 306, -214, 13, 7, 7)
  // the doorway, wide enough for a calf, under a carved lintel
  const DOOR = { x0: 76, x1: 264, y1: -176 }
  ink += rect(DOOR.x0 - 10, DOOR.y1 - 14, DOOR.x1 - DOOR.x0 + 20, 12)
  holes += rect(DOOR.x0 - 4, DOOR.y1 - 9.5, DOOR.x1 - DOOR.x0 + 8, 1.6)
  holes += heart(170, DOOR.y1 - 8, 4.2)
  return { ink, holes, over, W: 340, H: 352, DOOR, WINDOW }
})()

// The inside of the workshop, seen through its doorway: the room in a soft grey, the planks of
// the back wall, a beam with a lamp, a saw and a hammer hanging on the wall.
export const SHOP_INSIDE = (() => {
  const { x0, x1, y1 } = SHOP.DOOR
  const room = rect(x0, y1, x1 - x0, -y1)
  let planks = ''
  for (let x = x0 + 14; x < x1; x += 17) planks += rect(x, y1, 1.3, -y1)
  let ink = rect(x0, y1, x1 - x0, 9)
  let holes = ''
  // the lamp on a short cord
  ink += rect(169.3, y1 + 9, 1.4, 12) + poly([[162, y1 + 21], [178, y1 + 21], [184, y1 + 31], [156, y1 + 31]])
  holes += circle(170, y1 + 30, 3)
  // a saw: its blade with teeth and its handle, on a peg
  const sy = y1 + 26
  let saw: Pt[] = [[x0 + 14, sy], [x0 + 58, sy - 4], [x0 + 58, sy + 6]]
  for (let i = 0; i < 9; i++) saw.push([x0 + 54 - i * 4.6, sy + 6 + (i % 2 ? 0 : 2.6)])
  saw.push([x0 + 14, sy + 8])
  ink += poly(saw) + rrect(x0 + 56, sy - 7, 14, 17, 4)
  holes += rrect(x0 + 60, sy - 3, 6, 9, 2.5)
  // a hammer
  ink += rect(x0 + 24, sy + 22, 3.2, 30) + rrect(x0 + 16, sy + 17, 19, 8, 2)
  return { room, planks, ink, holes }
})()

// The Actions wheel for the round window: twelve teeth with a notch in each, round a hub.
export function cogPath(r: number): Cut {
  let ink = circle(0, 0, r * 0.82)
  let holes = ''
  for (let i = 0; i < 12; i++) {
    const a = (i * Math.PI) / 6
    const rot = ([x, y]: Pt): Pt => [x * Math.cos(a) - y * Math.sin(a), x * Math.sin(a) + y * Math.cos(a)]
    ink += poly(([[-r * 0.2, -r * 0.78], [-r * 0.14, -r], [r * 0.14, -r], [r * 0.2, -r * 0.78]] as Pt[]).map(rot))
    holes += poly(([[0, -r * 0.92], [r * 0.05, -r * 0.82], [0, -r * 0.72], [-r * 0.05, -r * 0.82]] as Pt[]).map(rot))
  }
  holes += circle(0, 0, r * 0.56)
  ink += circle(0, 0, r * 0.2)
  return { ink, holes }
}

// ---------------------------------------------------------------- a split-rail fence
export function fence(x0: number, x1: number, h = 46, step = 46): string {
  let d = ''
  const n = Math.max(1, Math.round((x1 - x0) / step))
  for (let i = 0; i <= n; i++) {
    const x = x0 + ((x1 - x0) * i) / n
    d += poly([[x - 3.2, 0], [x + 3.2, 0], [x + 3.2, -h], [x, -h - 7], [x - 3.2, -h]])
  }
  for (const y of [-h * 0.3, -h * 0.68]) d += rect(x0 - 6, y - 2.6, x1 - x0 + 12, 5.2)
  return d
}

// ---------------------------------------------------------------- the gate's leaf, as points
// The band's gate leaf (band-data.ts, gateLeaf) redrawn as polygons so it can swing open in
// perspective instead of being squeezed: two stiles, four rails, the brace, a heart on the top
// rail, the hinge straps and the latch. Band units, hinge on the right post at x = 64.6; the
// points are given as the distance from the hinge (x > 0 to the left), for swing(..., -1).
export const GATE_HINGE = 64.6
export function gateLeafShapes(): { ink: Pt[][]; holes: Pt[][] } {
  const H = GATE_HINGE
  const L = (x: number) => H - x // band x to the distance from the hinge
  const R = (x0: number, y0: number, x1: number, y1: number): Pt[] => [[L(x0), y0], [L(x1), y0], [L(x1), y1], [L(x0), y1]]
  const ink: Pt[][] = [
    R(-64.6, -86, -58.6, -9),
    R(58.6, -90, 64.6, -9),
    R(-62.6, -84, 62.6, -74),
    R(-62.6, -62, 62.6, -53),
    R(-62.6, -41, 62.6, -32),
    R(-62.6, -21, 62.6, -11),
    [[L(56.1), -12.2], [L(-58.1), -75.2], [L(-55.1), -80.8], [L(59.1), -17.8]],
    R(63.6, -82.6, 70.6, -77.4),
    R(63.6, -18.6, 70.6, -13.4),
    R(-71.6, -60, -62.6, -55.4),
  ]
  const holes: Pt[][] = []
  for (const y of [-57.9, -36.7, -16]) {
    holes.push(R(-52.6, y, -34.6, y + 0.8))
    holes.push(R(30.6, y, 48.6, y + 0.8))
  }
  // the heart on the top rail, eight points as heart() draws it
  const r = 3.1, cx = L(0), cy = -78.6
  holes.push([[cx, cy + r * 1.05], [cx - r * 0.95, cy + r * 0.05], [cx - r * 0.8, cy - r * 0.75], [cx - r * 0.3, cy - r * 0.85], [cx, cy - r * 0.45], [cx + r * 0.3, cy - r * 0.85], [cx + r * 0.8, cy - r * 0.75], [cx + r * 0.95, cy + r * 0.05]])
  return { ink, holes }
}

// ---------------------------------------------------------------- the browser, cut in paper
// A browser window in a carved frame on two small feet: the title bar with its three dots and
// the address slot, the page (the scene puts the app in it), small hearts at the lower corners
// and a dotted band along the foot. W x H with the page's box in PAGE and the address in BAR.
export function browserFrame(W = 420, H = 336) {
  let ink = '', holes = ''
  const foot = 14
  ink += rrect(0, -H, W, H - foot, 16)
  ink += poly([[40, -foot - 2], [70, -foot - 2], [76, 0], [34, 0]]) + poly([[W - 70, -foot - 2], [W - 40, -foot - 2], [W - 34, 0], [W - 76, 0]])
  // the title bar: three dots and the address slot
  for (const x of [26, 44, 62]) holes += circle(x, -H + 24, 5.2)
  const BAR = { x: 84, y: -H + 10, w: W - 102, h: 28 }
  holes += rrect(BAR.x, BAR.y, BAR.w, BAR.h, 14)
  // the page, and a cut line round it
  const PAGE = { x: 14, y: -H + 46, w: W - 28, h: H - foot - 46 - 24 }
  holes += rrect(PAGE.x, PAGE.y, PAGE.w, PAGE.h, 6)
  // the foot of the frame: a dotted band and two hearts
  holes += dots([40, -foot - 12], [W - 40, -foot - 12], 10, 1.9)
  holes += heart(22, -foot - 12, 5.5) + heart(W - 22, -foot - 12, 5.5)
  return { ink, holes, W, H, PAGE, BAR }
}

// ---------------------------------------------------------------- the delivery by cable
// A pulley on a bracket, the wheel turning: centred on 0, radius r.
export function pulley(r = 11): Cut {
  let ink = circle(0, 0, r)
  let holes = circle(0, 0, r * 0.62)
  ink += circle(0, 0, r * 0.28)
  for (let i = 0; i < 4; i++) {
    const a = (i * Math.PI) / 2
    ink += poly([[Math.cos(a) * r * 0.25 - Math.sin(a) * 1.1, Math.sin(a) * r * 0.25 + Math.cos(a) * 1.1], [Math.cos(a) * r * 0.25 + Math.sin(a) * 1.1, Math.sin(a) * r * 0.25 - Math.cos(a) * 1.1], [Math.cos(a) * r * 0.66 + Math.sin(a) * 1.1, Math.sin(a) * r * 0.66 - Math.cos(a) * 1.1], [Math.cos(a) * r * 0.66 - Math.sin(a) * 1.1, Math.sin(a) * r * 0.66 + Math.cos(a) * 1.1]])
  }
  return { ink, holes }
}
// The trolley that runs on the cable and the parcel of model files under it, hanging from
// (0, 0) on the cable: two small wheels, a hanger, the parcel tied with a cross and a heart tag.
export const TROLLEY = (() => {
  let ink = circle(-8, -3, 5.5) + circle(8, -3, 5.5) + rect(-13, -2, 26, 5)
  let holes = circle(-8, -3, 2) + circle(8, -3, 2)
  ink += rect(-1.6, 2, 3.2, 22)
  // the parcel: a box seen from the front, its lid band, the string, and a tag
  ink += rrect(-30, 24, 60, 46, 4)
  holes += rect(-26, 33, 52, 1.8) + rect(-1.2, 35, 2.4, 31) + rect(-26, 49, 52, 2.4)
  ink += poly([[30, 34], [44, 38], [46, 56], [32, 56]])
  holes += heart(39, 46, 3.6)
  return { ink, holes }
})()

// ---------------------------------------------------------------- the cows of this road
// The published model, as the model chapter draws it: almost all black, a few small white
// patches, no bell and no collar.
export const BASE_PATCHES: Pt[][] = [
  [[16, -52], [19.5, -55], [23.5, -53.6], [23, -49.6], [18.6, -48.6]],
  [[44, -40.4], [47.6, -43], [51.8, -41.4], [51, -37.4], [46.4, -36.6]],
  [[66.6, -50.6], [69, -52.4], [71.4, -50.6], [69.6, -48]],
]
export const BASE_LOOK = { patches: BASE_PATCHES, bell: 0, collar: false, face: 'black' as const }

// ---------------------------------------------------------------- the notice boards
// A village notice board: a framed board under a small shingled gable roof, on two posts with
// feet. W wide; the face (FACE) is the board's inside, where the scene puts code lines, a log
// or a chart; its top sits `lift` px over the ground. The roof's gable carries a heart.
export function noticeBoard(W: number, faceH: number, lift = 70, roofH?: number) {
  let ink = '', holes = ''
  const fy1 = -lift, fy0 = fy1 - faceH // the face, from fy0 (top) to fy1 (bottom)
  // the posts and their feet
  for (const px of [30, W - 30]) {
    ink += rect(px - 7, fy0 - 10, 14, -fy0 + 10)
    ink += poly([[px - 16, 0], [px + 16, 0], [px + 10, -8], [px - 10, -8]])
    holes += rect(px - 1.4, fy1 + 10, 2.8, lift - 22)
  }
  // the frame round the face
  ink += rrect(8, fy0 - 14, W - 16, faceH + 28, 6)
  holes += dots([28, fy1 + 7], [W - 28, fy1 + 7], 9, 1.7)
  const FACE = { x: 20, y: fy0, w: W - 40, h: faceH }
  // the roof: two slopes, shingle scallops along the eave, a heart in the gable, a finial
  const ry = fy0 - 14, rh = roofH ?? Math.min(70, W * 0.14)
  ink += poly([[-12, ry + 4], [W / 2, ry - rh], [W + 12, ry + 4], [W + 4, ry + 12], [W / 2, ry - rh + 14], [-4, ry + 12]])
  ink += poly([[20, ry], [W - 20, ry], [W / 2, ry - rh + 16]])
  holes += dots([0, ry + 2], [W / 2 - 6, ry - rh + 10], 9, 1.8) + dots([W / 2 + 6, ry - rh + 10], [W, ry + 2], 9, 1.8)
  holes += heart(W / 2, ry - rh * 0.36, Math.min(9, rh * 0.16))
  holes += frieze(34, W - 34, ry, 12, 6, 6)
  ink += poly([[W / 2 - 4, ry - rh - 2], [W / 2, ry - rh - 18], [W / 2 + 4, ry - rh - 2]]) + circle(W / 2, ry - rh - 20, 3.8)
  return { ink, holes, FACE, W, top: ry - rh - 24 }
}

// ---------------------------------------------------------------- a check post (CI)
// A carved post with a round medallion ringed with dots, where a wheel turns and then shows a
// check, and a plank for the check's name under it. Centred on x = 0; MED is the medallion's
// centre and radius, PLANK the name board.
export const CHECK_POST = (() => {
  let ink = '', holes = '', over = ''
  const MED = { x: 0, y: -232, r: 38 }
  ink += rect(-7, MED.y, 14, -MED.y) + poly([[-18, 0], [18, 0], [12, -9], [-12, -9]])
  holes += rect(-1.3, -112, 2.6, 88)
  // the medallion: an outer ring with a row of dots, a paper gap, the disc inside (over)
  ink += circle(MED.x, MED.y, MED.r + 12)
  holes += circle(MED.x, MED.y, MED.r + 4)
  over += circle(MED.x, MED.y, MED.r)
  for (let i = 0; i < 16; i++) {
    const a = (i * Math.PI) / 8
    holes += circle(MED.x + Math.cos(a) * (MED.r + 8), MED.y + Math.sin(a) * (MED.r + 8), 1.9)
  }
  ink += poly([[-5, MED.y - MED.r - 12], [0, MED.y - MED.r - 26], [5, MED.y - MED.r - 12]]) + circle(0, MED.y - MED.r - 28, 3.4)
  // the name plank: solid ink with a cut line inside its edge, the name in paper on it
  const PLANK = { x: -70, y: -164, w: 140, h: 38 }
  ink += rrect(PLANK.x, PLANK.y, PLANK.w, PLANK.h, 8)
  holes += band([[PLANK.x + 8, PLANK.y + 4], [PLANK.x + PLANK.w - 8, PLANK.y + 4]], 1.4) + band([[PLANK.x + 8, PLANK.y + PLANK.h - 4], [PLANK.x + PLANK.w - 8, PLANK.y + PLANK.h - 4]], 1.4)
  return { ink, holes, over, MED, PLANK }
})()
// The big check cut into a medallion once its wheel stops, as a closed path centred on 0.
export function checkMark(r: number): string {
  return poly([[-0.55 * r, -0.02 * r], [-0.34 * r, -0.24 * r], [-0.12 * r, -0.02 * r], [0.36 * r, -0.5 * r], [0.57 * r, -0.29 * r], [-0.12 * r, 0.4 * r]])
}

// ---------------------------------------------------------------- the alarm bell (Sentry)
// A great bell on a carved yoke, as the herd's bells are carried at the désalpe: two posts, a
// beam with dots, the strap and the bell (the band's bell, BELL in cow-shape.ts, the scene
// scales it). Centred on x = 0; HANG is where the strap ends and the bell hangs.
export const YOKE = (() => {
  let ink = '', holes = ''
  for (const px of [-56, 56]) {
    ink += rect(px - 6, -238, 12, 238) + poly([[px - 15, 0], [px + 15, 0], [px + 9, -8], [px - 9, -8]])
    holes += rect(px - 1.2, -200, 2.4, 170)
  }
  ink += rrect(-78, -252, 156, 18, 5)
  holes += dots([-66, -243], [66, -243], 9, 1.7)
  ink += poly([[-84, -246], [-78, -258], [-70, -246]]) + poly([[84, -246], [78, -258], [70, -246]])
  return { ink, holes, HANG: { x: 0, y: -234 } }
})()
