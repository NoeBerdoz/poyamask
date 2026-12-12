// New paper-cut pieces for the two MLOps scenes (ModelRoad, CodeRoad), cut in the same way as
// the procession art: closed shapes in the ink, with the paper showing through the cuts.
// Every piece is drawn in its own small frame; the scenes place and scale it.
//   CLOUD          the cloud of the Vertex AI icon (PoyaIcon kind="training"), 160 x 120 frame,
//                  flat along y = 104, so a figure walking on the ground goes behind it
//   cog(r)         the CI wheel of PoyaIcon kind="ci": twelve teeth round a disc, centred on 0
//   SHOP           the workshop of the release workflow: a gabled shed with a round window for
//                  the wheel and a wide open doorway, 240 x 236 frame, standing on y = 236
//   bar(...)       a bar with round ends, for the cut lines of code
//   ENVELOPE       the alert's e-mail, 34 x 24
import { heart, poly, type Pt } from '../../art/cow-shape'

export const CLOUD = 'M31 104C15 104 5 94 5 79Q4 60 23 53Q20 30 45 30C56 1 99 2 110 28Q135 25 139 55C163 63 160 103 134 104Z'

// The wheel: the twelve teeth with a small diamond cut in each, then the paper disc inside.
// teeth: the ink ring and teeth; hole: the paper disc (radius 0.75 r)
export function cog(r = 44): { teeth: string; hole: string; notches: string } {
  const s = r / 44
  let teeth = `M${-r} 0A${r} ${r} 0 1 0 ${r} 0A${r} ${r} 0 1 0 ${-r} 0Z`
  let notches = ''
  for (let i = 0; i < 12; i++) {
    const a = (i * Math.PI) / 6
    const rot = (p: Pt): Pt => [p[0] * Math.cos(a) - p[1] * Math.sin(a), p[0] * Math.sin(a) + p[1] * Math.cos(a)]
    teeth += poly(([[-10, -41], [-7, -53], [7, -53], [10, -41]] as Pt[]).map(([x, y]) => rot([x * s, y * s])))
    notches += poly(([[0, -46], [2.3, -41], [0, -36], [-2.3, -41]] as Pt[]).map(([x, y]) => rot([x * s, y * s])))
  }
  const h = 33 * s
  return { teeth, hole: `M${-h} 0A${h} ${h} 0 1 0 ${h} 0A${h} ${h} 0 1 0 ${-h} 0Z`, notches }
}

// The workshop, 240 wide, standing on y = 236: a gabled shed with a wide open doorway, so a
// calf can stand inside it against the paper. The round window of the gable is centred on
// (120, 70), radius 26; the scene draws the turning wheel in it.
export const SHOP = (() => {
  const W = 240, G = 236
  // the eaves, a broad band with a ridge piece, and the walls under them
  let ink = poly([[-8, 98], [120, 8], [248, 98], [238, 106], [120, 23], [2, 106]])
  ink += poly([[16, 100], [120, 30], [224, 100], [224, G], [16, G]])
  ink += poly([[113, 11], [120, -2], [127, 11], [120, 17]])
  ink += poly([[4, G - 3], [W - 4, G - 3], [W - 4, G + 1], [4, G + 1]])
  // the cuts: the round window, a frieze of small points, a rail, two hearts
  let holes = 'M94 70A26 26 0 1 0 146 70A26 26 0 1 0 94 70Z'
  for (let i = 0; i < 13; i++) {
    const x = 36 + i * 14
    holes += poly([[x - 3, 108], [x + 3, 108], [x, 115]])
  }
  holes += poly([[24, 119], [216, 119], [216, 122.5], [24, 122.5]])
  holes += heart(48, 98, 7) + heart(192, 98, 7)
  // the doorway, open, with its two leaves folded back against the walls
  holes += poly([[34, 130], [206, 130], [206, G - 3], [34, G - 3]])
  holes += poly([[19, 134], [29, 132], [29, G - 6], [19, G - 8]]) + poly([[221, 134], [211, 132], [211, G - 6], [221, G - 8]])
  return { ink, holes, W, G, window: { x: 120, y: 70, r: 26 }, door: { x0: 34, x1: 206 } }
})()

// a bar with round ends, as a closed path
export function bar(x: number, y: number, w: number, t: number): string {
  const r = t / 2
  return `M${x + r} ${y}H${x + w - r}A${r} ${r} 0 0 1 ${x + w - r} ${y + t}H${x + r}A${r} ${r} 0 0 1 ${x + r} ${y}Z`
}

export function roundRect(x: number, y: number, w: number, h: number, r: number): string {
  return `M${x + r} ${y}H${x + w - r}Q${x + w} ${y} ${x + w} ${y + r}V${y + h - r}Q${x + w} ${y + h} ${x + w - r} ${y + h}H${x + r}Q${x} ${y + h} ${x} ${y + h - r}V${y + r}Q${x} ${y} ${x + r} ${y}Z`
}

// A small paper envelope (the alert e-mail), 34 x 24, centred on 0.
export const ENVELOPE = {
  ink: roundRect(-17, -12, 34, 24, 2.5),
  holes: poly([[-13.5, -8.5], [13.5, -8.5], [0, 3]]) + poly([[-13.5, -4], [-4.5, 3.5], [-13.5, 8.5]]) + poly([[13.5, -4], [4.5, 3.5], [13.5, 8.5]]),
}

