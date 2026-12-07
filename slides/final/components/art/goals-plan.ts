// The plan of the goals slide, shared by the scene (GoalsFeast.vue, GoalCow.vue) and its
// particles (goals-fx.ts): where each cow stands, how a goal's beat is timed, and where its
// effects fire. All in slide pixels and milliseconds.
//
// The slide opens on five plain cows: no crown, no bell, no flowers. A goal is read in one
// click, and its cow receives what the result earns:
//   met      the feast: her embroidered collar and a gold bell that rings; the désalpe crown
//            grows over her head, two flowers open on it, the queen's bouquet rises on top and
//            two ribbons fall down her neck; two rockets burst over her summit, the bunting
//            drops, confetti flies and she hops for joy, her eye closed in a smile and her mouth smiling
//   missed   the storm: a black cloud rolls over her summit, it flashes white, a short yellow
//            bolt hangs under it as in a weather sign and the rain falls; she hangs her head
//            in the rain (sad, never hurt: the bolt stays far above her, nothing red is on
//            her, nothing dims her, she stays on her feet)
//   pending  she waits: a thought bubble rises from her head, three dots in it, as a chat
//            shows someone still typing; the dots keep pulsing slowly
import type { FxEvent } from './goals-fx'
import { PALETTE } from './goals-fx'
import { GY, POLL, SLOTS, TOPS } from './goals-art'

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
// a met cow's crown: two flowers on the garland (an edelweiss, an arnica), the bouquet on top
export const FLOWERS = 2

// The moments of each beat, in ms after the click (GoalCow.vue draws them, fxPlan fires them).
export const MET = { garland: 140, flower: 330, flowerGap: 160, bloom: 420, bouquet: 600, ribbons: 700, bell: 40, ring: 300, rocket1: 640, rocket2: 900, bunting: 760, hop: 820, confetti: 980, burstShow: 1120, ground: 1460, end: 2000 }
export const MISSED = { cloud: 0, rain: 180, bolt: 500, droop: 620, droopEnd: 1400, lines: 1200, end: 1800 }
export const PENDING = { trail: 60, trailGap: 110, bubble: 330, bubbleEnd: 750, dots: 640, dotGap: 120, lift: 120, liftEnd: 800, end: 1200 }
export const DUR: Record<Status, number> = { met: MET.end, missed: MISSED.end, pending: PENDING.end }
// when the label prints the verdict, then its lines one after the other
export const STATUS_AT: Record<Status, number> = { met: 120, missed: 360, pending: 220 }
export const LINE_GAP = 170

// Each cow's coat and her head at rest (degrees, clockwise = down).
export const LOOKS = [
  { body: 'cB', patches: 0, head: 'cHcw', angle: -4 },
  { body: 'cBt', patches: 1, head: 'cHck', angle: 3 },
  { body: 'cB', patches: 2, head: 'cHcb', angle: -2 },
  { body: 'cBt', patches: 0, head: 'cHcb', angle: 5 },
  { body: 'cB', patches: 1, head: 'cHcw', angle: -3 },
]
// the head at the end of a beat: up with pride (met), up to her thought (pending); a missed
// cow hangs it (DROOP.head degrees) and her back sags a little (DROOP.dy, body units)
export const LIFT = { met: -12, pending: -9 }
export const DROOP = { head: 24, dy: 1.4 }

const clamp01 = (x: number) => Math.max(0, Math.min(1, x))
export const win = (t: number, a: number, b: number) => clamp01((t - a) / (b - a))
export const outCubic = (t: number) => 1 - (1 - t) ** 3
export const inOutCubic = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2)

// how far a missed cow hangs her head, 0 to 1, at ms after the click (Infinity: the end state)
export const droopAt = (status: Status, ms: number) => (status === 'missed' ? inOutCubic(win(ms, MISSED.droop, MISSED.droopEnd)) : 0)

// the head's angle at ms after the click, for a cow that has been read (Infinity: the end state)
export function headAngleAt(i: number, status: Status, ms: number) {
  const rest = LOOKS[i].angle
  let a = rest
  if (ms !== Infinity) {
    // the first move of every click: a toss up (met, pending) or a flinch down (missed)
    const toss = status === 'missed' ? 5 : status === 'met' ? -7 : -5
    a += toss * Math.sin(Math.PI * win(ms, 0, status === 'missed' ? 300 : 380))
  }
  if (status === 'met') a += LIFT.met * outCubic(win(ms, 200, 620))
  if (status === 'pending') a += LIFT.pending * outCubic(win(ms, PENDING.lift, PENDING.liftEnd))
  a += DROOP.head * droopAt(status, ms)
  return a
}

// a point of the head frame on the slide, for a cow standing in column cx
export function headToSlide(cx: number, angle: number, [x, y]: [number, number]): [number, number] {
  const a = (angle * Math.PI) / 180
  const dx = x - HEAD_PIVOT[0], dy = y - HEAD_PIVOT[1]
  const hx = HEAD_PIVOT[0] + dx * Math.cos(a) - dy * Math.sin(a)
  const hy = HEAD_PIVOT[1] + dx * Math.sin(a) + dy * Math.cos(a)
  return [originX(cx) + hx * S, GY + hy * S]
}
export const bodyToSlide = (cx: number, [x, y]: [number, number]): [number, number] => [originX(cx) + x * S, GY + y * S]
// where flower k of a met crown sits on the slide, the head at the given angle
export const flowerOnSlide = (cx: number, angle: number, k: number) => headToSlide(cx, angle, crownToHead(SLOTS[FLOWERS][k] as [number, number]))

// the sky of each column
export const SKY = {
  burst: (cx: number, i: number): [number, number] => [cx - 40, TOPS[i] + 10],
  burst2: (cx: number, i: number): [number, number] => [cx + 64, TOPS[i] - 10],
  storm: (cx: number, i: number): [number, number] => [cx + 2, TOPS[i] + 30],
  // the thought bubble floats over her, in front of her summit
  think: (cx: number): [number, number] => [cx + 30, 266],
  bunting: 202,
}
// the thought bubble's three dots (from its centre) and the three small circles that lead up
// from her head to it, the smallest first
export const THINK_DOTS = [-21, 0, 21]
export function thinkTrail(cx: number, i: number): { x: number; y: number; r: number }[] {
  const [hx, hy] = headToSlide(cx, LOOKS[i].angle + LIFT.pending, [92, -77]) // just over her horns
  const [bx, by] = SKY.think(cx)
  const to: [number, number] = [bx - 14, by + 38]
  return [0.18, 0.5, 0.82].map((t, k) => ({ x: hx + (to[0] - hx) * t, y: hy + (to[1] - hy) * t, r: 3.6 + k * 1.9 }))
}
// the bolt: short, hanging from the storm's underside as in a weather sign, at least about 30
// px above her back (the bolt symbol runs from (0, 0) to (0, 100), drawn here 36 px long)
export const boltOf = (cx: number, i: number) => {
  const [sx, sy] = SKY.storm(cx, i)
  return { x: sx + 12, y: sy + 16, k: 0.36, deg: 8 }
}
// the cloud's flash when the bolt comes: two quick white flickers, ms after MISSED.bolt
export function flashAt(t: number) {
  const pulse = (a: number, b: number) => (t > a && t < b ? Math.sin((Math.PI * (t - a)) / (b - a)) : 0)
  return 0.8 * pulse(0, 110) + 0.55 * pulse(150, 270)
}

export function fxPlan(cx: number, i: number, status: Status): FxEvent[] {
  const ev: FxEvent[] = []
  if (status === 'met') {
    // each flower opens with a gold ring and a spray of stars, where the head is at that moment
    for (let k = 0; k < FLOWERS; k++) {
      const t = MET.flower + k * MET.flowerGap
      const [x, y] = flowerOnSlide(cx, headAngleAt(i, status, t + 110), k)
      ev.push({ at: t + 110, kind: 'ring', x, y, r: 13 }, { at: t + 120, kind: 'sparkle', x, y, n: 14 })
    }
    const [b1x, b1y] = SKY.burst(cx, i), [b2x, b2y] = SKY.burst2(cx, i)
    ev.push({ at: MET.rocket1, kind: 'rocket', x: b1x, y0: GY - 130, y1: b1y, colours: [PALETTE.gold, PALETTE.gold2, PALETTE.choc], size: 1 })
    ev.push({ at: MET.rocket2, kind: 'rocket', x: b2x, y0: GY - 130, y1: b2y, colours: [PALETTE.leaf, PALETTE.gold2, PALETTE.ink], size: 0.66 })
    const [bx, by] = bodyToSlide(cx, [56, -64])
    ev.push({ at: MET.confetti, kind: 'confetti', x: bx, y: by, n: 90, floor: GY })
    for (let k = 0; k < FLOWERS; k++) {
      const [x, y] = flowerOnSlide(cx, headAngleAt(i, status, Infinity), k)
      ev.push({ at: MET.bouquet + 60 + k * 40, kind: 'sparkle', x, y, n: 8 })
    }
  }
  if (status === 'missed') {
    const [sx, sy] = SKY.storm(cx, i)
    ev.push({ at: MISSED.rain, kind: 'rain', x: sx - 6, y0: sy + 24, y1: GY - 2, w: 170, dur: 1500 })
  }
  // pending: nothing flies, it waits
  return ev
}
