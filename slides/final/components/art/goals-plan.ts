// The plan of the goals slide, shared by the scene (GoalsFeast.vue, GoalCow.vue) and its
// particles (goals-fx.ts): where each cow stands, how a goal's beat is timed, and where its
// effects fire. All in slide pixels and milliseconds.
//
// A goal is read in one click, in two movements:
//   its parts   one after the other, each in its own place on the cow's crown:
//                 pass  a flower opens, gold sparks fly, the bell rings once
//                 miss  a small grey cloud comes, rain falls on a red flower that wilts
//                 todo  the place stays empty, a dotted ring turning slowly: waiting
//   its verdict  met      the feast: the queen's tree, a gold bell ringing, two rockets over
//                         the summit, confetti, bunting, the cow jumps for joy
//                missed   the storm: a black cloud, rain, lightning on the bell, the bell
//                         cracks and falls, the flowers wilt, the cow lies down
//                pending  the cow lifts her head and waits; the empty places keep turning
import type { FxEvent } from './goals-fx'
import { PALETTE } from './goals-fx'
import { BELL_AT, GY, POLL, SLOTS, TOPS } from './goals-art'

export type Status = 'met' | 'missed' | 'pending'
export type Kind = 'pass' | 'miss' | 'todo'

// the cow: her scale, where her origin stands in a column, the bell's scale, the head's pivot
export const S = 1.72
export const BELL_K = 1.6
export const HEAD_PIVOT: [number, number] = [82, -52]
export const originX = (cx: number) => cx - 60 * S
// the crown, drawn bigger than the head (the désalpe crowns are taller than the head)
export const CROWN = { k: 1.6, dy: -3 }
export const crownT = `translate(${POLL[0]} ${POLL[1] + CROWN.dy}) scale(${CROWN.k}) translate(${-POLL[0]} ${-POLL[1]})`
const crownToHead = ([x, y]: [number, number]): [number, number] => [POLL[0] + (x - POLL[0]) * CROWN.k, POLL[1] + CROWN.dy + (y - POLL[1]) * CROWN.k]

// The places on the crown: one per part, and for a goal still pending without a part left to
// measure, one more empty place for its verdict to come. At most four.
export function slotsOf(status: Status, kinds: Kind[]): Kind[] {
  const s = kinds.slice(0, 4)
  if (status === 'pending' && !s.includes('todo') && s.length < 4) s.push('todo')
  if (status === 'met' && !s.length) s.push('pass')
  if (status === 'missed' && !s.includes('miss')) s.splice(Math.min(s.length, 3), 1, 'miss')
  return s
}

// The beat of one goal: when each part starts, when the verdict starts, how long it all runs.
export type Timeline = { starts: number[]; verdict: number; dur: number }
const T0 = 110
const TAIL: Record<Status, number> = { pending: 480, met: 1500, missed: 1520 }
export function timeline(status: Status, slots: Kind[]): Timeline {
  const gap = slots.length >= 3 ? 320 : 360
  const starts = slots.map((_, k) => T0 + k * gap)
  const verdict = T0 + slots.length * gap
  return { starts, verdict, dur: verdict + TAIL[status] }
}

// Each cow's coat and her head at rest (degrees, clockwise = down). How the beat moves the
// head: a toss when her goal is read, then up for pending and met, down to the grass for missed.
export const LOOKS = [
  { body: 'cB', patches: 0, head: 'cHcw', angle: -4 },
  { body: 'cBt', patches: 1, head: 'cHck', angle: 3 },
  { body: 'cB', patches: 2, head: 'cHcb', angle: -2 },
  { body: 'cBt', patches: 0, head: 'cHcb', angle: 5 },
  { body: 'cB', patches: 1, head: 'cHcw', angle: -3 },
]
export const LIFT = { pending: -6, met: -8 }
export const endAngle = (i: number, status: Status) => LOOKS[i].angle + (status === 'pending' ? LIFT.pending : status === 'met' ? LIFT.met : 0)

// a point of the head frame on the slide, for a cow standing in column cx
export function headToSlide(cx: number, angle: number, [x, y]: [number, number]): [number, number] {
  const a = (angle * Math.PI) / 180
  const dx = x - HEAD_PIVOT[0], dy = y - HEAD_PIVOT[1]
  const hx = HEAD_PIVOT[0] + dx * Math.cos(a) - dy * Math.sin(a)
  const hy = HEAD_PIVOT[1] + dx * Math.sin(a) + dy * Math.cos(a)
  return [originX(cx) + hx * S, GY + hy * S]
}
export const bodyToSlide = (cx: number, [x, y]: [number, number]): [number, number] => [originX(cx) + x * S, GY + y * S]
// where flower place k of n sits on the slide, the head at the given angle
export const slotOnSlide = (cx: number, angle: number, n: number, k: number) => headToSlide(cx, angle, crownToHead(SLOTS[n][k] as [number, number]))

// the sky of each column
export const SKY = {
  burst: (cx: number, i: number): [number, number] => [cx - 40, TOPS[i] + 10],
  burst2: (cx: number, i: number): [number, number] => [cx + 64, TOPS[i] - 10],
  storm: (cx: number, i: number): [number, number] => [cx + 2, TOPS[i] + 30],
  bunting: 202,
}
// the small cloud of a part missed hangs over its wilted flower
export const smallCloudAt = (flower: [number, number]): [number, number] => [flower[0] + 8, flower[1] - 66]
// the bolt: from the storm's hem to the bell where it hangs, as a length and an angle
export function boltOf(cx: number, i: number) {
  const [sx, sy] = SKY.storm(cx, i)
  const from: [number, number] = [sx - 36, sy + 22]
  const [bx, by] = bodyToSlide(cx, [BELL_AT[0], BELL_AT[1] + 4])
  const len = Math.hypot(bx - from[0], by - from[1])
  const deg = (-Math.atan2(bx - from[0], by - from[1]) * 180) / Math.PI
  return { x: from[0], y: from[1], k: len / 102, deg }
}

// the moments of a verdict, in ms after it begins (GoalCow.vue draws them, fxPlan fires them)
export const MET = { tree: 0, gold: 80, ring: 120, rocket1: 140, rocket2: 400, bunting: 220, hop: 260, confetti: 430, burstShow: 600, ground: 900 }
export const MISSED = { cloud: 0, rain: 200, bolt: 460, boltOut: 980, crack: 490, fall: 560, land: 900, wilt: 600, lie: 720, lieEnd: 1500 }

export function fxPlan(cx: number, i: number, status: Status, slots: Kind[]): FxEvent[] {
  const tl = timeline(status, slots)
  const look = LOOKS[i]
  const ev: FxEvent[] = []
  const n = slots.length
  slots.forEach((kind, k) => {
    const t = tl.starts[k]
    const [x, y] = slotOnSlide(cx, look.angle, n, k)
    if (kind === 'pass') ev.push({ at: t + 110, kind: 'ring', x, y, r: 13 }, { at: t + 120, kind: 'sparkle', x, y, n: 14 })
    if (kind === 'miss') {
      const [cxs, cys] = smallCloudAt([x, y])
      ev.push({ at: t + 230, kind: 'drops', x: cxs - 2, y: cys + 20, w: 52, h: y - cys - 18, n: 10 })
      ev.push({ at: t + 440, kind: 'petals', x, y: y + 8, n: 2, floor: GY })
    }
  })
  const v = tl.verdict
  const end = endAngle(i, status)
  if (status === 'met') {
    const [b1x, b1y] = SKY.burst(cx, i), [b2x, b2y] = SKY.burst2(cx, i)
    ev.push({ at: v + MET.rocket1, kind: 'rocket', x: b1x, y0: GY - 130, y1: b1y, colours: [PALETTE.gold, PALETTE.gold2, PALETTE.choc], size: 1 })
    ev.push({ at: v + MET.rocket2, kind: 'rocket', x: b2x, y0: GY - 130, y1: b2y, colours: [PALETTE.leaf, PALETTE.gold2, PALETTE.ink], size: 0.66 })
    const [bx, by] = bodyToSlide(cx, [56, -64])
    ev.push({ at: v + MET.confetti, kind: 'confetti', x: bx, y: by, n: 90, floor: GY })
    slots.forEach((_, k) => {
      const [x, y] = slotOnSlide(cx, end, n, k)
      ev.push({ at: v + 60 + k * 40, kind: 'sparkle', x, y, n: 8 })
    })
  }
  if (status === 'missed') {
    const [sx, sy] = SKY.storm(cx, i)
    ev.push({ at: v + MISSED.rain, kind: 'rain', x: sx - 6, y0: sy + 24, y1: GY - 2, w: 170, dur: 1450 })
    slots.forEach((_, k) => {
      const [x, y] = slotOnSlide(cx, look.angle, n, k)
      ev.push({ at: v + MISSED.wilt + k * 60, kind: 'petals', x, y, n: 3, floor: GY })
    })
  }
  return ev
}
