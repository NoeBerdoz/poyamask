// Small pieces of the code's road (CodeRoad), cut in the same way as the procession art: closed
// shapes in the ink, with the paper showing through the cuts. The larger pieces are in
// poya-kit.ts.
//   bar(...)       a bar with round ends, for the cut lines of code
//   roundRect(...) a rounded rectangle, as a closed path
//   ENVELOPE       the alert's e-mail, 34 x 24, centred on 0
import { poly } from '../../art/cow-shape'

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
