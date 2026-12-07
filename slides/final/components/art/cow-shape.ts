// The paper-cut cows of the two build scenes (distillation and quantization), drawn at run
// time so that a cow can change shape while it moves. The outlines, legs, patches, head, collar
// and bell are the procession band's own drawing (the same points, the same smoothing); two new
// looks are built on them:
//   calf     a young Fribourg calf: a short, shallow body on long thin legs, a big head with
//            big ears and eyes, no horns yet, a short tail, a small bell on a thin collar
//   fat      from 1 (the cow as on the band) to 0 (a thin cow: the belly tucked up, the spine
//            and the hip bones showing, ribs cut in the flank, thinner legs and neck)
// Units as on the band: a figure stands on y = 0 and faces right; an adult is about 104 units
// long and 72 high. Every shape is a closed path, clockwise, so shapes merged into one path
// never cancel. The ink paths are the cut paper (--pa-ink), the holes the paper seen through a
// cut (--pa-hole). The head is drawn in its own frame and placed by the figure (PaperCow.vue),
// so a head can turn or nod without new geometry.

export type Pt = [number, number]

// ---------------------------------------------------------------- geometry
const rr = (n: number) => Math.round(n * 100) / 100
const D = Math.PI / 180

function rot([x, y]: Pt, a: number, [cx, cy]: Pt = [0, 0]): Pt {
  const c = Math.cos(a), s = Math.sin(a)
  const dx = x - cx, dy = y - cy
  return [cx + dx * c - dy * s, cy + dx * s + dy * c]
}
function area(pts: Pt[]) {
  let a = 0
  for (let i = 0; i < pts.length; i++) {
    const p = pts[i], q = pts[(i + 1) % pts.length]
    a += p[0] * q[1] - q[0] * p[1]
  }
  return a / 2
}
const cw = (pts: Pt[]) => (area(pts) < 0 ? pts.slice().reverse() : pts)

export function smooth(pts: Pt[], t = 0.5): string {
  pts = cw(pts)
  const n = pts.length
  const P = (i: number) => pts[(i + n) % n]
  let d = `M${rr(pts[0][0])} ${rr(pts[0][1])}`
  for (let i = 0; i < n; i++) {
    const p0 = P(i - 1), p1 = P(i), p2 = P(i + 1), p3 = P(i + 2)
    const c1x = p1[0] + ((p2[0] - p0[0]) * t) / 3, c1y = p1[1] + ((p2[1] - p0[1]) * t) / 3
    const c2x = p2[0] - ((p3[0] - p1[0]) * t) / 3, c2y = p2[1] - ((p3[1] - p1[1]) * t) / 3
    d += `C${rr(c1x)} ${rr(c1y)} ${rr(c2x)} ${rr(c2y)} ${rr(p2[0])} ${rr(p2[1])}`
  }
  return d + 'Z'
}
export function poly(pts: Pt[]): string {
  pts = cw(pts)
  return 'M' + pts.map((p) => `${rr(p[0])} ${rr(p[1])}`).join('L') + 'Z'
}
// a band of width w along a polyline (cut lines, straps, the tail)
export function band(pts: Pt[], w0: number, w1 = w0, rounded = false): string {
  const L: Pt[] = [], R: Pt[] = []
  for (let i = 0; i < pts.length; i++) {
    const a = pts[Math.max(0, i - 1)], b = pts[Math.min(pts.length - 1, i + 1)]
    let dx = b[0] - a[0], dy = b[1] - a[1]
    const l = Math.hypot(dx, dy) || 1
    dx /= l
    dy /= l
    const w = (w0 + ((w1 - w0) * i) / (pts.length - 1)) / 2
    L.push([pts[i][0] - dy * w, pts[i][1] + dx * w])
    R.push([pts[i][0] + dy * w, pts[i][1] - dx * w])
  }
  const ring = L.concat(R.reverse())
  return rounded ? smooth(ring, 0.35) : poly(ring)
}
export function bez(p0: Pt, p1: Pt, p2: Pt, p3: Pt, n = 12): Pt[] {
  const out: Pt[] = []
  for (let i = 0; i <= n; i++) {
    const t = i / n, u = 1 - t
    out.push([
      u * u * u * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t * t * t * p3[0],
      u * u * u * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t * t * t * p3[1],
    ])
  }
  return out
}
export function circle(x: number, y: number, r: number): string {
  return `M${rr(x - r)} ${rr(y)}a${rr(r)} ${rr(r)} 0 1 1 ${rr(2 * r)} 0a${rr(r)} ${rr(r)} 0 1 1 ${rr(-2 * r)} 0Z`
}
export function heart(cx: number, cy: number, r: number): string {
  return smooth([[cx, cy + r * 1.05], [cx - r * 0.95, cy + r * 0.05], [cx - r * 0.8, cy - r * 0.75], [cx - r * 0.3, cy - r * 0.85], [cx, cy - r * 0.45], [cx + r * 0.3, cy - r * 0.85], [cx + r * 0.8, cy - r * 0.75], [cx + r * 0.95, cy + r * 0.05]], 0.45)
}
const lerp = (a: number, b: number, t: number) => a + (b - a) * t
const clamp01 = (v: number) => Math.max(0, Math.min(1, v))
const smoothstep = (a: number, b: number, v: number) => {
  const t = clamp01((v - a) / (b - a))
  return t * t * (3 - 2 * t)
}

// ---------------------------------------------------------------- the band's cow, as points
// leg outlines, hip or shoulder at (0, 0), y down, x forward, hoof sole at y = 33.4;
// J: the joint's y and the first and last index of the points below it (they turn when bent)
const HIND: Pt[] = [[9, 0], [9.6, 6], [7.6, 11], [3.8, 15.4], [2.6, 19], [2.3, 24], [2.6, 29.4], [3.4, 31], [5.6, 33.4], [3.4, 33.4], [2.9, 32.3], [2.4, 33.4], [-0.3, 33.4], [-0.7, 30.6], [-0.9, 25], [-1.4, 21.4], [-5.2, 19.2], [-6, 16.4], [-7.6, 9], [-11.4, 0]]
const HJ: [number, number, number] = [19.2, 4, 15]
const FRONT: Pt[] = [[6, 0], [5, 8], [3.8, 14.6], [4.4, 18.6], [2.9, 21.6], [2.5, 27], [2.9, 30.2], [5.4, 33.4], [3.1, 33.4], [2.7, 32.3], [2.2, 33.4], [-0.3, 33.4], [-0.6, 30], [-0.5, 24], [-0.7, 19.6], [-1.5, 17], [-2.6, 10], [-5.6, 3], [-7, 0]]
const FJ: [number, number, number] = [19, 4, 14]
// the stances: [near hind, far hind, near front, far front], each [angle, bend]
const STANCES: [number, number][][] = [
  [[-16, 0], [12, 0], [18, 0], [-14, 34]],
  [[10, 0], [-8, 28], [-10, 30], [14, 0]],
  [[-4, 26], [14, 0], [6, 0], [-16, 0]],
  [[16, 0], [-12, 0], [-14, 34], [10, 0]],
  [[2, 0], [-2, 0], [4, 0], [-3, 0]],
  [[7, 0], [-6, 0], [9, 0], [-7, 0]], // 5: standing with the legs a little apart, as a calf does
]
// one leg from its hip at (x, y) to the ground; wx narrows it, ground is where its sole lands
function leg(tpl: Pt[], J: [number, number, number], x: number, y: number, a: number, bend = 0, wx = 1, ground = 0): string {
  const k = (ground - y) / 33.4
  let pts: Pt[] = tpl.map(([px, py]) => [px * wx, py * k])
  if (bend) {
    const jy = J[0] * k, jx = pts[J[1]][0] * 0.5 + pts[J[2]][0] * 0.5
    pts = pts.map((p, i) => (i >= J[1] && i <= J[2] ? rot(p, bend * D, [jx, jy]) : p))
  }
  const rp = pts.map((p) => rot(p, a * D))
  const bottom = Math.max(...rp.map((p) => p[1]))
  // a planted leg is stretched to meet the ground, a flexed one stays lifted
  const s = bend ? 1 : (ground - y) / bottom
  return poly(rp.map(([px, py]) => [x + px, y + py * s] as Pt))
}

const BODY: Pt[] = [
  [5.4, -54], [9, -59.4], [15, -61], [21, -62.4], [25, -62.9], [29, -60.6], [38, -58.6], [48, -58.4], [56, -58.4], [62, -60.6], [67, -62.2], [74, -59.6], [80, -56],
  [86, -48], [84, -40], [79, -33.6], [73, -27.6], [67, -23.6], [57, -21.6], [45, -20.2], [35, -21.4], [25, -24], [17, -27.4], [10, -31.6], [5.6, -39], [3.6, -47.6],
]
const NECK_A: Pt[] = [[74, -60.6], [82, -58], [88, -50], [87, -40], [81, -34], [74, -36], [71, -48]]
const NECK_B: Pt[] = [[86.6, -41.6], [83.6, -34.4], [78.6, -28.6], [72.6, -24.2], [70, -27], [75, -35], [81, -43]]
const HEAD: Pt[] = [[78, -58.4], [84.4, -61], [90.4, -59.6], [96, -50.4], [100.8, -42], [104.4, -37.6], [104.6, -33], [100.4, -30.4], [95, -31.6], [89.4, -36], [84, -40.6], [79.4, -46]]
const EAR: Pt[] = [[82.4, -56.6], [76.6, -60.8], [70.8, -61.8], [69.2, -60.4], [73.4, -56.6], [80.6, -53.2]]
const EAR_HOLE: Pt[] = [[78.4, -57.2], [74.4, -59.4], [72.4, -59.4], [75, -57.2]]
const FACE: Pt[] = [[88.4, -57.4], [90.6, -56.4], [93, -51.6], [97.2, -44.4], [100.6, -39.8], [99.4, -37.4], [96.2, -38.6], [92.8, -42.8], [90.4, -47.6], [89.2, -53.4]]
const BLAZE: Pt[] = [[88.4, -57.6], [90.6, -57], [91.6, -54.4], [94.2, -49.4], [98.6, -42.2], [99.8, -39.6], [98, -39.6], [94, -44.8], [90.8, -51], [89.6, -54.6]]
const EYE: Pt[] = [[85.2, -50.2], [87, -52], [89.4, -51.6], [88, -49.4]]
const NOSTRIL: Pt[] = [[101.6, -37], [103, -36.4], [102.4, -34.8], [101, -35.4]]
const MOUTH: Pt[] = [[98.4, -32.4], [103, -32.8]]
const HORNS: Record<'cow' | 'young', Pt[][]> = {
  cow: [
    [[83, -58.4], [83.2, -64], [85.8, -69.4], [90.6, -72.4], [94, -72], [90.6, -69.4], [88.2, -65.2], [87.2, -58.4]],
    [[86.4, -57.8], [88.6, -63], [92.6, -66.6], [97.2, -67.2], [99.6, -65.8], [95.6, -64.6], [92, -61.6], [89.6, -57]],
  ],
  young: [
    [[83.8, -58.4], [85, -62.6], [87, -63.6], [87.4, -58]],
    [[86.8, -58], [89, -61.4], [90.8, -61.2], [89.2, -57.2]],
  ],
}
// Fribourg black-pied markings, kept at least 2.6 units inside the outline so the cut holds
export const PATCHES: Pt[][][] = [
  [
    [[31, -51], [35, -55], [41, -54.6], [44, -51.4], [49, -52.6], [53.6, -49], [53, -43.6], [55.6, -39], [52, -34.6], [46, -36.6], [42.6, -33.2], [37, -34.6], [35.6, -39.6], [31, -41.6], [29.4, -46.4]],
    [[22, -28.2], [30, -25.4], [40, -24], [52, -24], [62, -25.6], [64.6, -28.6], [58, -28.4], [54.6, -31.2], [50, -28.6], [42, -29.2], [37.6, -31.8], [32, -29.4], [26.6, -31]],
    [[64.4, -50.4], [68, -52.6], [71.4, -50.2], [70, -46], [66.6, -44.4], [64.6, -46.6]],
  ],
  [
    [[8.6, -52], [12, -57], [18, -58.4], [22.4, -55], [26.6, -56.4], [29.4, -51], [26.4, -46.6], [28, -41], [23, -37.6], [17.6, -39.6], [13, -36.6], [9.6, -40.8], [8, -46]],
    [[42, -54.6], [48, -54.6], [52.6, -56.4], [58, -53], [56.6, -48.6], [59, -44], [55, -41.4], [50, -43], [45.6, -40.6], [42.4, -44.6], [44, -49]],
    [[40, -27.6], [46, -24.4], [54, -24], [59.6, -26.6], [55, -29.6], [48, -28.6], [44, -31]],
  ],
  [
    [[20, -47.6], [24, -53.4], [29.6, -54.6], [33, -50.6], [37.4, -50], [38.6, -45], [35, -41.6], [30.6, -42.6], [27.6, -38.6], [22.4, -40.6]],
    [[47.6, -44], [51, -49.6], [56.6, -50], [59.4, -46], [63.6, -44.6], [63, -38.4], [58, -35.4], [53, -37.6], [49, -36.6]],
    [[9.4, -37], [13, -41.4], [17.6, -39.6], [19, -34.6], [15, -31.6], [11.4, -32.6]],
    [[63.6, -55.8], [67.6, -57.6], [71, -55], [68.4, -51.6], [64.6, -52.6]],
  ],
]
// The thin cow's markings: the rump, a spot at the shoulder and the belly, so the ribs are cut
// in the black of the flank
export const PATCHES_RIBS: Pt[][] = [PATCHES[1][0], PATCHES[0][2], PATCHES[1][2]]
const UDDER: Pt[] = [[22, -26], [22.6, -19.8], [25.6, -16.8], [31, -16.4], [35.4, -18.6], [37, -24.4]]
const COLLAR_OUT: [Pt, Pt, Pt, Pt] = [[73.4, -60.4], [76.4, -52.6], [78.4, -44], [78.4, -36]]
const COLLAR_IN: [Pt, Pt, Pt, Pt] = [[78, -59.4], [80.8, -51.6], [82.4, -43.4], [82.4, -36.2]]
const BELL_AT: Pt = [80.4, -35.2]
const HEAD_PIVOT: Pt = [82, -52]

function bellShape(bx: number, by: number, k: number): string {
  const pts: Pt[] = [[-2, 0], [2, 0], [3.2, 2.6], [3.8, 6.4], [4.8, 9.4], [6.6, 11.4], [6.6, 12.4], [-6.6, 12.4], [-6.6, 11.4], [-4.8, 9.4], [-3.8, 6.4], [-3.2, 2.6]]
  return smooth(pts.map(([x, y]) => [bx + x * k, by + y * k] as Pt), 0.3)
}
// the great bell cut in black, as on the band: a band at the shoulder, a band near the mouth and
// an edelweiss in between; hanging point at (0, 0)
function bell(): { ink: string; holes: string } {
  const ink = poly([[-1.6, -2.6], [1.6, -2.6], [1.8, 0.8], [-1.8, 0.8]]) + bellShape(0, 0, 1)
  let holes = band([[-3.1, 3.4], [3.1, 3.4]], 0.7) + band([[-5.9, 10.2], [5.9, 10.2]], 0.75)
  const cx = 0, cy = 6.9, r = 2.1
  for (let i = 0; i < 6; i++) {
    const a = (i * Math.PI) / 3 + Math.PI / 6
    holes += smooth([[cx + Math.cos(a) * r * 0.2, cy + Math.sin(a) * r * 0.2], [cx + Math.cos(a - 0.4) * r * 0.62, cy + Math.sin(a - 0.4) * r * 0.62], [cx + Math.cos(a) * r, cy + Math.sin(a) * r], [cx + Math.cos(a + 0.4) * r * 0.62, cy + Math.sin(a + 0.4) * r * 0.62]], 0.4)
  }
  return { ink, holes }
}
export const BELL = bell()

// ---------------------------------------------------------------- the head, in its own frame
export type HeadLook = { face?: 'white' | 'blaze' | 'black'; horns?: 'cow' | 'young' | 'none'; calf?: boolean }
// The calf's head, cut for this scene in the band's manner: a domed brow, a short muzzle with
// a broad nose, big ears held out to the side, a big eye with its pupil, a forelock and no horns
// yet. Drawn in the adult head frame (pivot (82, -52)), so it sits on the neck as the band's
// heads do.
const CALF_HEAD: Pt[] = [[78.4, -58.6], [83.4, -62.6], [90, -62.2], [95, -57.4], [97.8, -50.8], [100, -45.6], [101.9, -41.8], [101.6, -37.8], [98.2, -35.2], [92.8, -36.4], [86.8, -40.4], [80.6, -46.6]]
const CALF_EAR: Pt[] = [[83, -59.2], [78, -61.6], [71.8, -61.2], [65.8, -58.4], [71.4, -55.6], [77.6, -54.8], [81.8, -55.4]]
// the ear's crease: one short cut along its middle, no hole, so the ear reads as a leaf
const CALF_EAR_CREASE: Pt[] = [[80.4, -57.4], [76, -58.2], [71.2, -58.4]]
const CALF_EYE: Pt[] = [[86, -51.2], [88.2, -53.8], [91.4, -53.4], [90.2, -50.2], [87.6, -49.6]]
const CALF_PUPIL: Pt[] = [[88.6, -52.6], [90.4, -52.6], [90.2, -50.8], [88.6, -51]]
const CALF_FACE: Pt[] = [[89.6, -61.2], [92.4, -60.4], [95, -55.6], [97.6, -49.6], [99.8, -45], [99.2, -42.6], [96.8, -43.8], [94.4, -47.4], [92, -52.6], [90.4, -57.2]]
const CALF_NOSTRIL: Pt[] = [[99.2, -42.4], [100.6, -41.8], [100.4, -40.2], [99, -40.8]]
const CALF_MOUTH: Pt[] = [[96.4, -37.4], [99.8, -38]]
const CALF_TUFT: Pt[] = [[84.4, -62], [85.6, -65.4], [87.8, -66.4], [87.2, -64.4], [89.6, -65.2], [89.4, -62.8], [87.4, -61.6]]

// ear: drawn after the head with a thin paper outline, so it stands free of the neck
export function headPaths(o: HeadLook = {}): { ink: string; holes: string; over: string; ear: string } {
  if (o.calf) {
    const ink = smooth(CALF_HEAD, 0.6) + smooth(CALF_TUFT, 0.5)
    let holes = smooth(CALF_EYE, 0.7) + smooth(CALF_NOSTRIL, 0.6) + band(CALF_MOUTH, 0.8) + band(CALF_EAR_CREASE, 0.75, 0.35, true)
    if ((o.face ?? 'white') !== 'black') holes += smooth(CALF_FACE, 0.55)
    return { ink, holes, over: smooth(CALF_PUPIL, 0.8), ear: smooth(CALF_EAR, 0.6) }
  }
  const face = o.face ?? 'white'
  const horns = o.horns ?? 'cow'
  let ink = smooth(HEAD, 0.6) + smooth(EAR, 0.6)
  if (horns !== 'none') for (const h of HORNS[horns]) ink += smooth(h, 0.5)
  let holes = smooth(EYE, 0.7) + smooth(NOSTRIL, 0.6) + band(MOUTH, 0.8) + smooth(EAR_HOLE, 0.6)
  if (face === 'white') holes += smooth(FACE, 0.55)
  else if (face === 'blaze') holes += smooth(BLAZE, 0.55)
  return { ink, holes, over: '', ear: '' }
}

// ---------------------------------------------------------------- the body maps
type Map = (p: Pt) => Pt
const ID: Map = (p) => p

// The thin cow: f = 1 as drawn, f = 0 thin. The belly is tucked up most at the flank and least
// at the chest; the loin sinks a little so the spine and the hip bones stand out.
function thinMap(f: number): Map {
  const u = 1 - f
  if (u <= 0) return ID
  return ([x, y]) => {
    // the belly: points under the middle line rise, more the lower they are
    const reach = smoothstep(4, 26, x) * (1 - 0.6 * smoothstep(58, 84, x))
    const below = clamp01((y + 46) / 26)
    let ny = y - u * 8.8 * reach * below
    // the loin sinks between the hip bones and the withers
    const loin = smoothstep(28, 36, x) * (1 - smoothstep(52, 60, x)) * clamp01((-52 - y) / 6)
    ny += u * 2.9 * loin
    // the hip bones lift and the rump narrows
    const hip = Math.exp(-(((x - 23) / 4.5) ** 2)) * clamp01((-56 - y) / 4)
    ny -= u * 2.2 * hip
    const rump = (1 - smoothstep(4, 12, x)) * clamp01((-36 - y) / 10)
    const nx = x + u * 1.4 * rump
    return [nx, ny]
  }
}
// the neck of the thin cow comes in toward its middle line
function thinNeck(f: number): Map {
  const u = 1 - f
  if (u <= 0) return ID
  return ([x, y]) => {
    const mx = 79 + (y + 60) * 0.18 // the neck's middle line, leaning forward as it goes down
    return [x + (mx - x) * 0.16 * u, y]
  }
}

// The calf: the body shorter and shallower and set higher (long legs), the neck short and
// thick, the head big. All in the adult's units; the figure is then drawn smaller.
const CALF = {
  sx: 0.74, sy: 0.64, cx: 44, top: -61.5, // the body map
  neck: 0.86, neckAt: [72.6, -53.4] as Pt, // the neck: scaled about the head's pivot, moved here
  head: 0.98, // the head's scale, about its pivot, placed at neckAt
}
const calfBody: Map = ([x, y]) => [CALF.cx + (x - CALF.cx) * CALF.sx, CALF.top + (y + 63) * CALF.sy]
const calfNeck: Map = ([x, y]) => [CALF.neckAt[0] + (x - HEAD_PIVOT[0]) * CALF.neck, CALF.neckAt[1] + (y - HEAD_PIVOT[1]) * CALF.neck]

// ---------------------------------------------------------------- a whole figure
export type CowLook = {
  kind?: 'cow' | 'calf'
  fat?: number // 1 as drawn, 0 thin (cow only)
  stance?: number // 0 to 3 walking, 4 standing still, 5 standing with the legs apart
  patches?: Pt[][] // the markings, in the adult body frame
  udder?: boolean
  collar?: boolean
  bell?: number // the bell's size, 0 for none
  tail?: number // the tail's swing
  face?: 'white' | 'blaze' | 'black'
  horns?: 'cow' | 'young' | 'none'
}
export type CowDrawing = {
  ink: string
  holes: string
  bell: { x: number; y: number; k: number } | null // where the bell hangs, and its size
  head: { ink: string; holes: string; over: string; ear: string; x: number; y: number; k: number } // the head frame: pivot moved to (x, y), scaled by k
}

export function cowShape(o: CowLook = {}): CowDrawing {
  const calf = o.kind === 'calf'
  const f = calf ? 1 : clamp01(o.fat ?? 1)
  const body = calf ? calfBody : thinMap(f)
  const neck = calf ? calfNeck : thinNeck(f)
  const st = STANCES[Math.max(0, Math.min(STANCES.length - 1, Math.round(o.stance ?? 4)))]
  const wLeg = calf ? 0.72 : 1 - 0.24 * (1 - f)
  const M = (pts: Pt[], m: Map) => pts.map(m)

  // the legs hang from their hips, wherever the body map puts them
  const hips: [Pt[], [number, number, number], Pt, [number, number]][] = [
    [HIND, HJ, [15.5, -33], st[1]],
    [FRONT, FJ, [64, -30], st[3]],
    [HIND, HJ, [19, -33], st[0]],
    [FRONT, FJ, [69, -30], st[2]],
  ]
  let ink = ''
  for (const [tpl, J, hip, [a, b]] of hips) {
    const [hx, hy] = body(hip)
    ink += leg(tpl, J, hx, hy, a, b, wLeg)
  }
  ink += smooth(M(BODY, body), 0.55)
  ink += smooth(M(NECK_A, neck), 0.6) + smooth(M(NECK_B, neck), 0.6)
  // the tail
  const tw = o.tail ?? 0
  if (calf) {
    const t0 = body([7.4, -56]), t1 = body([3.2, -46])
    const tip: Pt = [t1[0] - 0.8 + tw * 0.5, t1[1] + 9]
    ink += band([t0, [t0[0] - 2.2, t0[1] + 4], t1, [tip[0] + 0.2, tip[1] - 3], tip], 1.9, 1.2, true)
    ink += smooth([[tip[0], tip[1] - 2.6], [tip[0] - 1.8, tip[1] + 1], [tip[0] - 1.2, tip[1] + 4.4], [tip[0] + 0.6, tip[1] + 5.8], [tip[0] + 2.2, tip[1] + 4.2], [tip[0] + 2.2, tip[1] + 0.8]], 0.6)
  } else {
    const tl: Pt[] = M([[7.4, -56], [4.4, -50], [2.6, -41]], body)
    tl.push([1.8 + tw * 0.6, -31], [1.6 + tw, -21])
    ink += band(tl, 2.6 * (0.8 + 0.2 * f), 1.6 * (0.85 + 0.15 * f), true)
    ink += smooth([[1.6 + tw, -24.6], [-0.8 + tw * 1.1, -19.4], [-0.6 + tw * 1.2, -13.6], [1.6 + tw * 1.2, -10.6], [3.8 + tw * 1.2, -13.6], [4 + tw * 1.1, -19.4]], 0.6)
  }
  // the udder, a little smaller on the thin cow
  if (!calf && (o.udder ?? true)) {
    const k = 1 - 0.22 * (1 - f)
    const top = body([29.5, -24.6])
    const um: Map = ([x, y]) => [top[0] + (x - 29.5) * k, top[1] + (y + 24.6) * k]
    ink += smooth(M(UDDER, um), 0.6)
    for (const tx of [26, 29.6, 33]) ink += smooth(M([[tx - 1, -18], [tx + 1, -18], [tx + 0.7, -14.2], [tx - 0.7, -14.2]], um), 0.4)
  }

  let holes = ''
  for (const p of o.patches ?? PATCHES[0]) holes += smooth(M(p, body), 0.55)
  // the thin cow's ribs and hip bone, cut in the black of the flank; they open as f falls
  const u = 1 - f
  if (!calf && u > 0.02) {
    const w = 1.25 * smoothstep(0.05, 0.7, u)
    for (let i = 0; i < 5; i++) {
      const x0 = 34.5 + i * 5.2
      const rib = bez([x0 + 2.2, -54 + i * 0.4], [x0 - 0.8, -47.5], [x0 - 2.6, -41.5], [x0 - 1.6, -34.6 - i * 0.5], 8).map(body)
      holes += band(rib, w, w * 0.55, true)
    }
    const hb = bez([25.5, -58.6], [23.6, -55.4], [22.6, -52.6], [23.2, -49.6], 6).map(body)
    holes += band(hb, w * 0.9, w * 0.5, true)
  }

  // the collar: a broad strap round the neck, shown by two cut lines, with the bell at the throat
  let bellAt: CowDrawing['bell'] = null
  const bk = o.bell ?? (calf ? 0.9 : 1.4)
  if (o.collar ?? true) {
    const w = calf ? 0.9 : 1.1
    holes += band(bez(...COLLAR_OUT, 10).map(neck), w) + band(bez(...COLLAR_IN, 10).map(neck), w)
  }
  if (bk > 0) {
    const [bx, by] = neck(BELL_AT)
    bellAt = { x: bx, y: by, k: bk * (calf ? CALF.neck : 1) }
  }

  const head = headPaths({ face: o.face ?? 'white', horns: o.horns ?? (calf ? 'none' : 'cow'), calf })
  const [hx, hy] = calf ? CALF.neckAt : HEAD_PIVOT
  return { ink, holes, bell: bellAt, head: { ...head, x: hx, y: hy, k: calf ? CALF.head : 1 } }
}

// the head frame's transform inside the figure: the pivot moves to (x, y), the head turns by
// angle (degrees, positive: the nose goes down) and is scaled by k
export function headTransform(h: { x: number; y: number; k: number }, angle = 0): string {
  return `translate(${rr(h.x)} ${rr(h.y)}) rotate(${rr(angle)}) scale(${rr(h.k)}) translate(${-HEAD_PIVOT[0]} ${-HEAD_PIVOT[1]})`
}
