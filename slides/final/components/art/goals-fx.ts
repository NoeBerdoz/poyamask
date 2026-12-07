// The moving particles of the goals slide (GoalsFeast.vue): sparkles when a part passes,
// rockets, confetti and paper sparks when a goal is met, rain and falling petals when a goal
// or a part is missed. They are drawn on one canvas over the scene, outside Vue, so a frame
// costs a few hundred flat shapes and never re-renders the slide.
//
// Everything is cut flat like the paper cut around it: short strokes, stars, slips of paper,
// no glow. The engine only plays effects: the end state of a click is drawn by the SVG scene
// itself, so print, thumbnails and a jump back show it without any particle.
//
// Units are slide pixels (1280 x 720). play() takes events timed in ms from now.

export type FxEvent =
  | { at: number; kind: 'sparkle'; x: number; y: number; n?: number }
  | { at: number; kind: 'drops'; x: number; y: number; w: number; h: number; n?: number }
  | { at: number; kind: 'rain'; x: number; y0: number; y1: number; w: number; dur: number }
  | { at: number; kind: 'rocket'; x: number; y0: number; y1: number; colours: string[]; size?: number }
  | { at: number; kind: 'confetti'; x: number; y: number; n?: number; floor?: number }
  | { at: number; kind: 'petals'; x: number; y: number; n?: number; floor?: number }
  | { at: number; kind: 'ring'; x: number; y: number; r: number }

// The colours of the slide, shared with the scene's CSS variables (GoalsFeast.vue).
export const PALETTE = {
  ink: '#161616',
  gold: '#C4952B',
  gold2: '#E2B646',
  choc: '#5E3B24',
  leaf: '#58704C',
  red: '#DA291C',
  rain: '#8A8983',
  paper: '#F6F5F1',
}

type Kind = 'spark' | 'star' | 'slip' | 'rain' | 'petal' | 'rocket' | 'ring'
type P = {
  kind: Kind
  x: number
  y: number
  vx: number
  vy: number
  g: number // gravity, px/s2
  drag: number // velocity kept per second (0 to 1)
  life: number // s
  age: number // s
  c: string
  size: number
  rot: number
  vrot: number
  flip: number
  vflip: number
  floor: number // y where a falling drop stops
  glitter: boolean
  // a rocket: the burst it carries, and the trail of its head
  burst?: { colours: string[]; size: number }
  trail?: number[]
}

const rand = (a: number, b: number) => a + Math.random() * (b - a)
const pick = <T,>(xs: T[]) => xs[Math.floor(Math.random() * xs.length)]

export class GoalsFx {
  private ctx: CanvasRenderingContext2D | null
  private ps: P[] = []
  private queue: { t: number; e: FxEvent }[] = []
  private raf = 0
  private last = 0
  private k = 1 // canvas pixels per slide pixel

  constructor(
    private canvas: HTMLCanvasElement,
    private W = 1280,
    private H = 720,
  ) {
    this.ctx = canvas.getContext('2d')
  }

  // Match the canvas to its size on screen (the slide is scaled to the window, and the
  // screen may be dense), so the strokes stay sharp on a projector and on a laptop. The scene
  // calls it when the slide opens and after a resize, so a click never pays for it.
  private fitted = false
  fit() {
    const r = this.canvas.getBoundingClientRect()
    if (r.width < 1) return // the slide is hidden: measure again when it opens
    const k = Math.max(0.5, Math.min(4, (r.width / this.W) * (window.devicePixelRatio || 1)))
    if (Math.abs(k - this.k) > 0.01 || this.canvas.width !== Math.round(this.W * k)) {
      this.k = k
      this.canvas.width = Math.round(this.W * k)
      this.canvas.height = Math.round(this.H * k)
    }
    this.fitted = true
    this.warm()
  }
  refit() {
    this.fitted = false
  }

  // One invisible frame through every drawing path, so the first click does not pay for the
  // canvas's first use (its context, and the first run of this code).
  private warm() {
    const ctx = this.ctx
    if (!ctx) return
    const saved = this.ps
    this.ps = (['spark', 'star', 'slip', 'rain', 'petal'] as Kind[]).map((kind) => ({ ...this.p(kind, -50, -50, 1, 1, 0, 1, 1, PALETTE.gold, 3), age: 0.1 }))
    ctx.setTransform(this.k, 0, 0, this.k, 0, 0)
    this.drawAll(ctx)
    ctx.setTransform(1, 0, 0, 1, 0, 0)
    ctx.clearRect(0, 0, this.canvas.width, this.canvas.height)
    this.ps = saved
  }

  play(events: FxEvent[]) {
    if (!this.ctx) return
    if (!this.fitted) this.fit()
    const now = performance.now()
    for (const e of events) this.queue.push({ t: now + e.at, e })
    this.queue.sort((a, b) => a.t - b.t)
    if (!this.raf) {
      this.last = now
      this.raf = requestAnimationFrame(this.tick)
    }
  }

  clear() {
    this.queue = []
    this.ps = []
    if (this.raf) cancelAnimationFrame(this.raf)
    this.raf = 0
    this.ctx?.setTransform(1, 0, 0, 1, 0, 0)
    this.ctx?.clearRect(0, 0, this.canvas.width, this.canvas.height)
  }

  destroy() {
    this.clear()
    this.ctx = null
  }

  private spawn(e: FxEvent) {
    const ps = this.ps
    switch (e.kind) {
      case 'sparkle': {
        // a ring of small gold and paper stars thrown out of a flower as it opens
        const n = e.n ?? 11
        for (let i = 0; i < n; i++) {
          const a = (i / n) * Math.PI * 2 + rand(-0.2, 0.2)
          const v = rand(90, 190)
          ps.push(this.p('star', e.x, e.y, Math.cos(a) * v, Math.sin(a) * v - 30, 120, 0.12, rand(0.6, 0.85), i % 3 === 0 ? PALETTE.choc : i % 2 ? PALETTE.gold2 : PALETTE.gold, rand(4.6, 7.2)))
        }
        break
      }
      case 'drops': {
        // a few drops from a small cloud
        const n = e.n ?? 7
        for (let i = 0; i < n; i++) {
          const p = this.p('rain', e.x + rand(-e.w / 2, e.w / 2), e.y + rand(-4, 4), -18, rand(260, 340), 400, 1, 2, PALETTE.rain, 1.5)
          p.floor = e.y + e.h + rand(-6, 6)
          p.age = -rand(0, 0.45) // staggered: a drop waits before it falls
          ps.push(p)
        }
        break
      }
      case 'rain': {
        // a storm's rain: streaks across the column for dur ms, spawned at a steady rate
        const n = Math.round((e.dur / 1000) * 110)
        for (let i = 0; i < n; i++) {
          const p = this.p('rain', e.x + rand(-e.w / 2, e.w / 2 + 30), e.y0 + rand(-6, 10), -90, rand(620, 760), 300, 1, 2, PALETTE.rain, rand(1.2, 1.8))
          p.floor = e.y1 + rand(-4, 4)
          p.age = -(i / n) * (e.dur / 1000)
          ps.push(p)
        }
        break
      }
      case 'rocket': {
        // a rocket rises from behind the summit with a short trail, then bursts
        const p = this.p('rocket', e.x, e.y0, rand(-14, 14), -(e.y0 - e.y1) / 0.42, 0, 1, 0.42, PALETTE.gold, 2.6)
        p.burst = { colours: e.colours, size: e.size ?? 1 }
        p.trail = []
        ps.push(p)
        break
      }
      case 'confetti': {
        // slips of paper thrown up from the cow's back, then fluttering down
        const n = e.n ?? 80
        const cols = [PALETTE.gold, PALETTE.gold2, PALETTE.choc, PALETTE.leaf, PALETTE.ink, PALETTE.gold]
        for (let i = 0; i < n; i++) {
          const a = -Math.PI / 2 + rand(-0.95, 0.95)
          const v = rand(240, 470)
          const p = this.p('slip', e.x + rand(-20, 20), e.y, Math.cos(a) * v, Math.sin(a) * v, 420, 0.06, rand(1.7, 2.5), pick(cols), rand(5, 8.5))
          p.rot = rand(0, Math.PI)
          p.vrot = rand(-7, 7)
          p.flip = rand(0, Math.PI)
          p.vflip = rand(6, 13)
          p.age = -rand(0, 0.12)
          p.floor = (e.floor ?? Infinity) + rand(-3, 3) // it lands on the grass
          ps.push(p)
        }
        break
      }
      case 'ring': {
        // the pop round a flower that opens: a gold ring that spreads and fades
        const p = this.p('ring', e.x, e.y, 0, 0, 0, 1, 0.5, PALETTE.gold, e.r)
        ps.push(p)
        break
      }
      case 'petals': {
        const n = e.n ?? 5
        for (let i = 0; i < n; i++) {
          const p = this.p('petal', e.x + rand(-10, 10), e.y + rand(-4, 4), rand(-30, 30), rand(-20, 10), 160, 0.25, rand(1.3, 1.8), PALETTE.red, rand(3.6, 4.8))
          p.rot = rand(0, Math.PI)
          p.vrot = rand(-4, 4)
          p.flip = rand(0, 6)
          p.vflip = rand(4, 8)
          p.age = -i * 0.07
          p.floor = (e.floor ?? Infinity) + rand(-2, 2)
          ps.push(p)
        }
        break
      }
    }
  }

  private burst(x: number, y: number, colours: string[], size: number) {
    // the burst: long paper sparks thrown out in a ring, slowed by the air, falling a little;
    // a third of them glitter as they die, like the crackle of a real rocket
    const n = Math.round(64 * size)
    const vmax = 250 * size
    for (let i = 0; i < n; i++) {
      const a = (i / n) * Math.PI * 2 + rand(-0.05, 0.05)
      const v = vmax * (i % 4 === 0 ? rand(0.95, 1.05) : rand(0.45, 0.95))
      const p = this.p('spark', x, y, Math.cos(a) * v, Math.sin(a) * v, 90, 0.18, rand(0.9, 1.35), colours[i % colours.length], rand(1.9, 2.8))
      p.glitter = i % 3 === 0
      this.ps.push(p)
    }
  }

  private p(kind: Kind, x: number, y: number, vx: number, vy: number, g: number, drag: number, life: number, c: string, size: number): P {
    return { kind, x, y, vx, vy, g, drag, life, age: 0, c, size, rot: 0, vrot: 0, flip: 0, vflip: 0, floor: Infinity, glitter: false }
  }

  private tick = (now: number) => {
    const ctx = this.ctx
    if (!ctx) return
    const dt = Math.min(1 / 30, Math.max(0, (now - this.last) / 1000))
    this.last = now
    while (this.queue.length && this.queue[0].t <= now) this.spawn(this.queue.shift()!.e)

    const next: P[] = []
    for (const p of this.ps) {
      p.age += dt
      if (p.age < 0) {
        next.push(p)
        continue
      }
      const keep = Math.pow(p.drag, dt)
      p.vx *= keep
      p.vy = p.vy * keep + p.g * dt
      p.x += p.vx * dt
      p.y += p.vy * dt
      p.rot += p.vrot * dt
      p.flip += p.vflip * dt
      if (p.kind === 'slip' || p.kind === 'petal') p.x += Math.sin(p.flip * 0.5) * 18 * dt // the flutter
      if (p.kind === 'rocket') {
        p.trail!.push(p.x, p.y)
        if (p.trail!.length > 16) p.trail!.splice(0, 2)
        if (p.age >= p.life) {
          this.burst(p.x, p.y, p.burst!.colours, p.burst!.size)
          continue
        }
      }
      if (p.y >= p.floor) continue // a drop reached the ground
      if (p.age < p.life) next.push(p)
    }
    this.ps = next

    ctx.setTransform(1, 0, 0, 1, 0, 0)
    ctx.clearRect(0, 0, this.canvas.width, this.canvas.height)
    ctx.setTransform(this.k, 0, 0, this.k, 0, 0)
    ctx.lineCap = 'round'
    this.drawAll(ctx)

    if (this.ps.length || this.queue.length) this.raf = requestAnimationFrame(this.tick)
    else {
      this.raf = 0
      ctx.setTransform(1, 0, 0, 1, 0, 0)
      ctx.clearRect(0, 0, this.canvas.width, this.canvas.height)
    }
  }

  // Draw every particle in batches: one path per kind, colour and step of transparency, so a
  // frame changes the canvas state a dozen times, not once per particle.
  private drawAll(ctx: CanvasRenderingContext2D) {
    const batches = new Map<string, P[]>()
    const few: P[] = []
    for (const p of this.ps) {
      if (p.age < 0) continue
      if (p.kind === 'ring' || p.kind === 'rocket') {
        few.push(p)
        continue
      }
      const a = this.alpha(p)
      if (a <= 0.02) continue
      const key = `${p.kind}|${p.c}|${Math.ceil(a * 4) / 4}`
      let b = batches.get(key)
      if (!b) batches.set(key, (b = []))
      b.push(p)
    }
    for (const [key, list] of batches) {
      const [kind, colour, alpha] = key.split('|')
      ctx.globalAlpha = +alpha
      ctx.beginPath()
      if (kind === 'spark' || kind === 'rain') {
        ctx.strokeStyle = colour
        ctx.lineWidth = kind === 'rain' ? 1.5 : 2.2
        for (const p of list) {
          if (kind === 'rain') {
            ctx.moveTo(p.x, p.y)
            ctx.lineTo(p.x - p.vx * 0.022, p.y - p.vy * 0.022)
          } else {
            const sp = Math.hypot(p.vx, p.vy) || 1
            const len = Math.min(16, 4 + sp * 0.05)
            ctx.moveTo(p.x, p.y)
            ctx.lineTo(p.x - (p.vx / sp) * len, p.y - (p.vy / sp) * len)
          }
        }
        ctx.stroke()
        continue
      }
      ctx.fillStyle = colour
      for (const p of list) {
        const u = p.age / p.life
        if (kind === 'star') {
          // a four-point star, cut with curved sides
          const r = p.size * (u < 0.25 ? u / 0.25 : 1 - 0.7 * ((u - 0.25) / 0.75))
          ctx.moveTo(p.x, p.y - r)
          ctx.quadraticCurveTo(p.x, p.y, p.x + r, p.y)
          ctx.quadraticCurveTo(p.x, p.y, p.x, p.y + r)
          ctx.quadraticCurveTo(p.x, p.y, p.x - r, p.y)
          ctx.quadraticCurveTo(p.x, p.y, p.x, p.y - r)
        } else if (kind === 'slip') {
          // a slip of paper turning over as it falls: its height follows the flip
          const c = Math.cos(p.rot), sn = Math.sin(p.rot), hw = p.size / 2, hh = p.size * 0.28 * Math.cos(p.flip)
          ctx.moveTo(p.x + c * hw - sn * hh, p.y + sn * hw + c * hh)
          ctx.lineTo(p.x - c * hw - sn * hh, p.y - sn * hw + c * hh)
          ctx.lineTo(p.x - c * hw + sn * hh, p.y - sn * hw - c * hh)
          ctx.lineTo(p.x + c * hw + sn * hh, p.y + sn * hw - c * hh)
          ctx.closePath()
        } else if (kind === 'petal') {
          const ry = p.size * 0.55 * (0.35 + 0.65 * Math.abs(Math.cos(p.flip)))
          ctx.moveTo(p.x + p.size * Math.cos(p.rot), p.y + p.size * Math.sin(p.rot))
          ctx.ellipse(p.x, p.y, p.size, ry, p.rot, 0, Math.PI * 2)
        }
      }
      ctx.fill()
    }
    for (const p of few) this.draw(ctx, p)
    ctx.globalAlpha = 1
  }

  // how opaque a particle is at this point of its life (sparks crackle as they die)
  private alpha(p: P) {
    const u = p.age / p.life
    switch (p.kind) {
      case 'spark': {
        if (p.glitter && u > 0.55 && Math.random() < 0.45) return 0
        return u < 0.6 ? 1 : 1 - (u - 0.6) / 0.4
      }
      case 'star':
        return u < 0.7 ? 1 : 1 - (u - 0.7) / 0.3
      case 'slip':
        return u < 0.82 ? 1 : 1 - (u - 0.82) / 0.18
      case 'petal':
        return u < 0.75 ? 1 : 1 - (u - 0.75) / 0.25
      case 'rain':
        return 0.85
      default:
        return 1
    }
  }

  // the few particles drawn one by one: a flower's pop ring, a rocket and its trail
  private draw(ctx: CanvasRenderingContext2D, p: P) {
    const u = p.age / p.life // 0 to 1 through its life
    if (p.kind === 'ring') {
      const e = 1 - (1 - u) ** 3
      ctx.globalAlpha = 1 - u
      ctx.strokeStyle = p.c
      ctx.lineWidth = 3.2 * (1 - u) + 0.6
      ctx.beginPath()
      ctx.arc(p.x, p.y, p.size * (0.7 + 1.3 * e), 0, Math.PI * 2)
      ctx.stroke()
    } else if (p.kind === 'rocket') {
      const t = p.trail!
      ctx.strokeStyle = PALETTE.gold
      for (let i = 2; i < t.length; i += 2) {
        ctx.globalAlpha = i / t.length
        ctx.lineWidth = 2.4 * (i / t.length)
        ctx.beginPath()
        ctx.moveTo(t[i - 2], t[i - 1])
        ctx.lineTo(t[i], t[i + 1])
        ctx.stroke()
      }
      ctx.globalAlpha = 1
      ctx.fillStyle = PALETTE.gold2
      ctx.beginPath()
      ctx.arc(p.x, p.y, p.size, 0, Math.PI * 2)
      ctx.fill()
    }
    ctx.globalAlpha = 1
  }
}
