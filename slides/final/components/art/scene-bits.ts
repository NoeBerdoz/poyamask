// Small pieces of scenery for the two build scenes (CalfScene, ShrinkScene), taken from the
// procession band's own drawing so the meadow matches the rest of the talk.
//   pickSymbols(names, prefix)  the band's symbols (firs, flowers) under ids of their own, so a
//                               scene does not depend on another slide's <defs>
//   meadow(x0, x1, y, seed)     a ground line with tufts of grass and small flowers, as one path
import { BAND_SYMBOLS } from './band-data'
import { poly, smooth, circle } from './cow-shape'

export function pickSymbols(names: string[], prefix: string): string {
  let out = ''
  for (const n of names) {
    const m = BAND_SYMBOLS.match(new RegExp(`<symbol id="pb-${n}"[^>]*>[\\s\\S]*?</symbol>`))
    if (m) out += m[0].replace(`id="pb-${n}"`, `id="${prefix}-${n}"`).replace(/href="#pb-/g, `href="#${prefix}-`)
  }
  return out
}

function rng(seed: number) {
  let s = seed >>> 0
  return () => {
    s = (s * 1664525 + 1013904223) >>> 0
    return s / 4294967296
  }
}

// The ground of a scene: a line of cut paper 3 px thick, with a tuft of grass every 30 to 50 px
// and now and then a small flower on a stem, all in the ink.
export function meadow(x0: number, x1: number, y: number, seed = 7): string {
  const R = rng(seed)
  let d = poly([[x0, y - 1.4], [x1, y - 1.4], [x1, y + 1.6], [x0, y + 1.6]])
  let x = x0 + 14 + R() * 20
  while (x < x1 - 10) {
    const h = 5 + R() * 4
    if (R() < 0.22) {
      // a small flower: a stem, two leaves and five petals round a hole-less heart
      const fh = 9 + R() * 5
      d += poly([[x - 0.5, y], [x + 0.5, y], [x + 0.4, y - fh], [x - 0.4, y - fh]])
      d += smooth([[x, y - fh * 0.38], [x - 3.4, y - fh * 0.6], [x - 4.6, y - fh * 0.5], [x - 1.6, y - fh * 0.3]], 0.6)
      d += smooth([[x, y - fh * 0.5], [x + 3.4, y - fh * 0.72], [x + 4.6, y - fh * 0.62], [x + 1.6, y - fh * 0.42]], 0.6)
      for (let i = 0; i < 5; i++) {
        const a = (i * 2 * Math.PI) / 5 + R()
        d += circle(x + Math.cos(a) * 1.7, y - fh - 1 + Math.sin(a) * 1.7, 1.25)
      }
    } else {
      // a tuft: three blades leaning out
      for (const [dx, lean, hh] of [[-1.6, -2.6, 0.75], [0, 0.4, 1], [1.6, 2.8, 0.8]] as const) {
        const bx = x + dx, top = y - h * hh
        d += poly([[bx - 0.9, y], [bx + 0.9, y], [bx + lean + 0.2, top], [bx + lean - 0.2, top]])
      }
    }
    x += 30 + R() * 22
  }
  return d
}
