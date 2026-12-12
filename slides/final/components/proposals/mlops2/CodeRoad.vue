<script setup lang="ts">
// The code's road and what happens once the app is in use, as one paper cut that the camera
// follows, in the look of the model's road (ModelRoad). The herder marks what a person does.
//   0  a person merges a change: when the slide opens, the branch's piece of code slides into
//      the notch of the main board and the seam closes
//   1  the tests run by themselves (ci.yml): the three wheels turn, then tick one by one
//   2  the camera moves on: the deploy log (deploy.yml) scrolls, step after step; the page in
//      the browser reloads with the new code, and its model stays the same
//   3  the camera reaches production: each message in the app sends its masking time (no
//      text) through our backend to Sentry, which draws one bar per message under the 10 s
//      line; the bars are drawn, not measured, and carry no value
//   4  the alert, apart from the web app's bars: the one test, on our laptop app, where slow
//      messages crossed the line; the bell rings and an e-mail goes to the herder. The slide
//      does not claim the alert for the web app (data/alert.ts)
//   5  the herder starts the rollback workflow: it checks an earlier version and puts the
//      site back on it
// Words and numbers come in as props from the page. The one red is the alert (click 4).
import { computed } from 'vue'
import PoyaIcon from '../../art/PoyaIcon.vue'
import { meadow, pickSymbols } from '../../art/scene-bits'
import { useBeats, inOutCubic, linear, outCubic, type Channels, type Seg } from '../../lib/beats'

// Pans and walks: in-out, with a small speed from the first frame, so a click shows at once.
const glide = (t: number) => 0.2 * t + 0.8 * inOutCubic(t)
import { ENVELOPE, bar, cog } from './road-bits'

type Label = { eyebrow: string; text: string }
const props = defineProps<{
  captions: string[] // one line per click, 0 to 5
  stations: { code: Label; tests: Label; deploy: Label; site: Label; watch: Label; rollback: Label }
  person: string[] // what the herder says on click 0 and on click 5
  tests: { title: string; names: string[] }
  deploy: { title: string; tag: string; steps: string[] }
  app: { host: string; brand: string; ready: string; newCode: string; sameModel: string; earlier: string }
  sentry: { title: string; chart: string; limit: string; also: string; web: string; test: string; date: string }
  rollback: { title: string; rows: string[] }
}>()

// ---------- the world ----------
const GY = 392
const WORLD_W = 2700
const K = 1.7
const SYMBOLS = pickSymbols(['manStop', 'manStand', 'firA', 'firB', 'firC', 'firE'], 'cr')
const GROUND = meadow(-400, WORLD_W, GY, 47) // from left of 0: the first camera stop looks a little left of it
const FIRS = [
  { n: 'firE', x: -60, k: 0.9 }, { n: 'firA', x: 60, k: 1.55 }, { n: 'firE', x: 92, k: 1.05 }, { n: 'firC', x: 126, k: 0.8 },
  { n: 'firC', x: 584, k: 1.1 }, { n: 'firE', x: 606, k: 0.8 },
  { n: 'firA', x: 2620, k: 1.4 }, { n: 'firE', x: 2652, k: 1 },
]
const X = { herder: 250, board: 290, ci: 660, term: 970, browser: 1450, sentry: 1780, bell: 2180, herder2: 2440, card: 2330 }

// ---------- the code board: a notch on the right of three rows, and the branch's piece ----------
const CW = 9 // px per character
const B = { w: 262, h: 178, pad: 18, lh: 17, r: 8, nx: 112 } // nx: the notch starts here
const ROWS: [number, number][] = [[0, 14], [1, 19], [2, 11], [2, 22], [3, 16], [2, 20], [1, 9], [0, 13], [0, 17]]
const NY0 = B.pad + 3 * B.lh - 7
const NY1 = B.pad + 6 * B.lh - 8
const board = (() => {
  const { w, h, r, nx } = B
  const ink = `M${r} 0H${w - r}Q${w} 0 ${w} ${r}V${NY0}H${nx}V${NY1}H${w}V${h - r}Q${w} ${h} ${w - r} ${h}H${r}Q0 ${h} 0 ${h - r}V${r}Q0 0 ${r} 0Z`
  let holes = ''
  ROWS.forEach(([ind, len], i) => {
    const x0 = B.pad + ind * CW
    const y = B.pad + i * B.lh
    const x1 = i >= 3 && i <= 5 ? nx - 10 : x0 + len * CW
    if (x1 > x0 + 6) holes += bar(x0, y, x1 - x0, 5.6)
  })
  return { ink, holes }
})()
const PIECE = { w: B.w - B.nx, h: NY1 - NY0 }
const piece = (() => {
  let holes = ''
  const lens = [11, 6, 12]
  lens.forEach((len, i) => {
    holes += bar(8, B.pad + (3 + i) * B.lh - NY0, len * CW, 5.6)
  })
  return { ink: `M0 0H${PIECE.w}V${PIECE.h}H0Z`, holes }
})()
const BOARD_Y = GY - 268 // the board's top, on two posts

// ---------- the CI wheels ----------
const WHEEL = cog(30)
const WHEEL_X = [X.ci, X.ci + 112, X.ci + 224]
const WHEEL_Y = GY - 196

// ---------- states ----------
const CAM = [-110, -110, 490, 1430, 1430, 1430]
function target(n: number): Channels {
  const c: Channels = {
    cam: CAM[n], merge: 1, hsig: 1, seam: 0,
    spin: 0, t0: 0, t1: 0, t2: 0,
    term: 0, log: 0, reload: 0, fresh: 0,
    msgs: 0, alert: 0, ring: 0, mail: 0,
    h2: 0, rb: 0, back: 0,
  }
  if (n >= 1) Object.assign(c, { hsig: 0, spin: 3, t0: 1, t1: 1, t2: 1 })
  if (n >= 2) Object.assign(c, { term: 1, log: 6, reload: 1, fresh: 1 })
  if (n >= 3) Object.assign(c, { msgs: 5 })
  if (n >= 4) Object.assign(c, { alert: 1, ring: 1, mail: 1 })
  if (n >= 5) Object.assign(c, { h2: 1, rb: 4, back: 1 })
  return c
}
const beats: Record<number, Seg[]> = {
  1: [
    { k: 'hsig', to: 0, at: 0, dur: 1, ease: linear },
    { k: 'spin', to: 3, at: 0, dur: 1900, ease: linear },
    { k: 't0', to: 1, at: 550, dur: 320, ease: linear },
    { k: 't1', to: 1, at: 1050, dur: 320, ease: linear },
    { k: 't2', to: 1, at: 1550, dur: 320, ease: linear },
  ],
  2: [
    { k: 'cam', to: 490, at: 0, dur: 1000, ease: glide },
    { k: 'term', to: 1, at: 0, dur: 300, ease: outCubic },
    { k: 'log', to: 6, at: 150, dur: 1700, ease: linear },
    { k: 'reload', to: 1, at: 1700, dur: 500, ease: inOutCubic },
    { k: 'fresh', to: 1, at: 1800, dur: 450, ease: outCubic },
  ],
  3: [
    { k: 'cam', to: 1430, at: 0, dur: 1100, ease: glide },
    { k: 'msgs', to: 5, at: 700, dur: 1800, ease: linear },
  ],
  4: [
    { k: 'alert', to: 1, at: 0, dur: 700, ease: outCubic },
    { k: 'ring', to: 1, at: 500, dur: 1200, ease: linear },
    { k: 'mail', to: 1, at: 1000, dur: 900, ease: inOutCubic },
  ],
  5: [
    { k: 'h2', to: 1, at: 0, dur: 150, ease: linear },
    { k: 'rb', to: 4, at: 200, dur: 1300, ease: linear },
    { k: 'back', to: 1, at: 1500, dur: 900, ease: inOutCubic },
  ],
}
const { ch, fade, clicks } = useBeats({
  target,
  beats,
  entry: {
    from: { merge: 0, hsig: 0, seam: 0 },
    segs: [
      { k: 'hsig', to: 1, at: 300, dur: 150, ease: linear },
      { k: 'merge', to: 1, at: 450, dur: 1100, ease: inOutCubic },
    ],
  },
})

// ---------- helpers ----------
const clamp01 = (v: number) => Math.max(0, Math.min(1, v))
const part = (v: number, a: number, b: number) => clamp01((v - a) / (b - a))
const vis = (v: number) => ({ opacity: v, visibility: v > 0.001 ? ('visible' as const) : ('hidden' as const) })
const f1 = (v: number) => v.toFixed(1)

// ---------- the merge ----------
const pieceT = computed(() => {
  const m = ch.merge
  const x = X.board + B.nx - 150 * (1 - m)
  const y = BOARD_Y + NY0 - 120 * (1 - m)
  return `translate(${f1(x)} ${f1(y)}) rotate(${f1(-9 * (1 - m))} ${PIECE.w / 2} ${PIECE.h / 2})`
})
// the seam: a thin paper cut round the piece while it moves, gone once it sits in place
const seam = computed(() => (ch.merge < 1 ? 3 : 1.6))

// ---------- the herders ----------
const herder1 = computed(() => ({ href: `#cr-${ch.hsig > 0.5 ? 'manStop' : 'manStand'}`, t: `translate(${f1(X.herder - 12 * K)} ${GY}) scale(${K})` }))
const herder2 = computed(() => ({ href: `#cr-${ch.h2 > 0.5 ? 'manStop' : 'manStand'}`, t: `translate(${f1(X.herder2 - 12 * K)} ${GY}) scale(${K})` }))
const say1 = computed(() => ({ right: WORLD_W - X.herder - 30 + 'px', top: GY - 86 * K - 58 + 'px', ...vis(ch.hsig * (clicks.value === 0 ? 1 : 0)) }))
const say2 = computed(() => ({ right: WORLD_W - X.herder2 - 30 + 'px', top: GY - 86 * K - 58 + 'px', ...vis(ch.h2) }))

// ---------- the CI wheels ----------
const wheels = computed(() =>
  [ch.t0, ch.t1, ch.t2].map((v, i) => {
    const pop = v > 0 && v < 1 ? 1 + 0.18 * Math.sin(Math.PI * v) : 1
    const turning = ch.spin > 0 && v < 1 ? ch.spin * 120 : v >= 1 ? 3 * 120 : 0
    return { x: WHEEL_X[i], name: props.tests.names[i], done: v, pop, rot: turning, draw: outCubic(part(v, 0.3, 1)) }
  }),
)

// ---------- the deploy log: one step per unit of log, the last five in view ----------
const ROW_H = 30
const logRows = computed(() => {
  const n = ch.log
  return props.deploy.steps.map((text, i) => {
    const shown = part(n, i, i + 0.35)
    const done = part(n, i + 0.55, i + 0.9)
    return { text, shown, done, spinning: shown > 0 && done < 1 }
  })
})
const logShift = computed(() => Math.max(0, ch.log - 5) * ROW_H)

// ---------- the browser: the page reloads with the new code ----------
const reloadRot = computed(() => ch.reload * 360)

// ---------- Sentry: one bar per message, under the 10 s line; the test's slow ones over it ----------
// bar heights as shares of the 10 s line: drawn, not measured (no number is shown for them)
const CALM = [0.22, 0.31, 0.18, 0.27, 0.24, 0.33]
const SLOW = [1.22, 1.25, 1.21, 1.27, 1.23]
const CH = { x: 22, y: 60, w: 316, h: 118, line: 0.68 } // the chart in the panel; line: where 10 s sits
const bars = computed(() => {
  const out: { x: number; h: number; red: boolean; o: number }[] = []
  const calmShown = 1 + ch.msgs
  CALM.forEach((f, i) => {
    const v = clamp01(calmShown - i)
    if (v > 0) out.push({ x: CH.x + 6 + i * 22, h: f * CH.h * CH.line * outCubic(v), red: false, o: 1 })
  })
  SLOW.forEach((f, i) => {
    const v = part(ch.alert, i * 0.12, i * 0.12 + 0.4)
    if (v > 0) out.push({ x: CH.x + 6 + (CALM.length + i) * 22 + 10, h: f * CH.h * CH.line * outCubic(v), red: true, o: 1 })
  })
  return out
})
// the timings in flight, from the browser to Sentry: dot i leaves at msgs = i, lands at i + 1
const DOT_FROM = { x: X.browser + 260, y: 150 }
const DOT_TO = { x: X.sentry + 120, y: 230 }
const dots = computed(() => {
  const out: { x: number; y: number }[] = []
  for (let i = 0; i < 5; i++) {
    const p = ch.msgs - i
    if (p <= 0 || p >= 1) continue
    const e = inOutCubic(p)
    out.push({ x: DOT_FROM.x + (DOT_TO.x - DOT_FROM.x) * e, y: DOT_FROM.y + (DOT_TO.y - DOT_FROM.y) * e - 70 * Math.sin(Math.PI * e) })
  }
  return out
})

// ---------- the e-mail and the rollback ----------
const MAIL_FROM = { x: X.bell + 50, y: GY - 200 }
const MAIL_TO = { x: X.herder2 - 4, y: GY - 150 }
const mail = computed(() => {
  const p = ch.mail
  const x = MAIL_FROM.x + (MAIL_TO.x - MAIL_FROM.x) * p
  const y = MAIL_FROM.y + (MAIL_TO.y - MAIL_FROM.y) * p - 50 * Math.sin(Math.PI * p)
  return { t: `translate(${f1(x)} ${f1(y)}) rotate(${f1(-12 + 12 * p)})`, o: p > 0 && clicks.value <= 4 ? 1 : 0 }
})
const rbRows = computed(() => props.rollback.rows.map((text, i) => ({ text, v: part(ch.rb, i, i + 0.6) })))
const BACK_FROM = { x: X.card + 100, y: 120 }
const BACK_TO = { x: X.browser + 230, y: 150 }
const backParcel = computed(() => {
  const p = ch.back
  const x = BACK_FROM.x + (BACK_TO.x - BACK_FROM.x) * p
  const y = BACK_FROM.y + (BACK_TO.y - BACK_FROM.y) * p - 70 * Math.sin(Math.PI * p)
  return { t: `translate(${f1(x - 28)} ${f1(y - 22)})`, o: p > 0 && p < 1 ? 1 : 0 }
})
</script>

<template>
  <div class="code-road" :style="{ opacity: fade }">
    <Transition name="cap" mode="out-in">
      <p :key="clicks" class="cap">{{ captions[Math.min(clicks, captions.length - 1)] }}</p>
    </Transition>
    <div class="stage">
      <div class="world" :style="{ width: WORLD_W + 'px', transform: `translateX(${f1(-ch.cam)}px)` }">
        <svg class="art" :width="WORLD_W" height="480" :viewBox="`0 0 ${WORLD_W} 480`" role="img" aria-label="A paper cut: a herder merges a piece of code into a board, three test wheels tick, the deploy log scrolls, the site reloads, Sentry gets the masking times, a bell rings, and the herder rolls back">
          <defs v-html="SYMBOLS" />
          <use v-for="(f, i) in FIRS" :key="'f' + i" :href="`#cr-${f.n}`" :transform="`translate(${f.x} ${GY}) scale(${f.k})`" />
          <path :d="GROUND" class="ink" />

          <!-- the code board on its two posts, and the branch's piece -->
          <path :d="`M${X.board + 30} ${BOARD_Y + B.h}h7v${GY - BOARD_Y - B.h}h-7ZM${X.board + B.w - 37} ${BOARD_Y + B.h}h7v${GY - BOARD_Y - B.h}h-7Z`" class="ink" />
          <g :transform="`translate(${X.board} ${BOARD_Y})`">
            <path :d="board.ink" class="ink" />
            <path :d="board.holes" class="hole" />
          </g>
          <g :transform="pieceT">
            <path :d="piece.ink" class="ink" stroke="var(--paper)" :stroke-width="seam" />
            <path :d="piece.holes" class="hole" />
          </g>

          <!-- the CI wheels -->
          <g v-for="(w, i) in wheels" :key="'w' + i" :transform="`translate(${w.x} ${WHEEL_Y}) scale(${w.pop.toFixed(3)})`">
            <g :transform="`rotate(${f1(w.rot)})`" :class="w.done >= 0.3 ? 'ink' : 'pale'">
              <path :d="WHEEL.teeth" />
              <path :d="WHEEL.notches" class="hole" />
            </g>
            <path :d="WHEEL.hole" class="hole" />
            <path v-if="w.done > 0" d="M-11 1 L-3.5 8.5 L12 -8" pathLength="1" class="tick" :style="{ strokeDashoffset: 1 - w.draw }" />
          </g>

          <!-- the herders -->
          <use :href="herder1.href" :transform="herder1.t" class="cut" :stroke-width="(2.6 / K).toFixed(2)" />
          <use :href="herder1.href" :transform="herder1.t" />
          <use :href="herder2.href" :transform="herder2.t" class="cut" :stroke-width="(2.6 / K).toFixed(2)" />
          <use :href="herder2.href" :transform="herder2.t" />

          <!-- the bell of the alert, on its post -->
          <g :style="vis(part(ch.alert, 0, 0.3))">
            <path :d="`M${X.bell + 46} ${GY - 142}h8v142h-8ZM${X.bell + 30} ${GY - 4}h40v4h-40Z`" class="ink" />
            <g :transform="`translate(${X.bell} ${GY - 205})`">
              <PoyaIcon kind="alert" :width="100" :phase="ch.ring > 0 && ch.ring < 1 ? 0.5 + 0.5 * Math.sin(Math.PI * 6 * ch.ring) : 1" />
            </g>
          </g>


          <!-- the timings in flight, and the e-mail -->
          <circle v-for="(d, i) in dots" :key="'d' + i" :cx="d.x" :cy="d.y" r="7" class="ink" />
          <g :transform="mail.t" :style="{ opacity: mail.o }">
            <path :d="ENVELOPE.ink" class="ink" stroke="var(--paper)" stroke-width="2" transform="scale(1.4)" />
            <path :d="ENVELOPE.holes" class="hole" transform="scale(1.4)" />
          </g>
          <g :transform="backParcel.t" :style="{ opacity: backParcel.o }">
            <PoyaIcon kind="release" :width="58" :phase="ch.back" />
          </g>
        </svg>

        <!-- the stations, named under the ground -->
        <div class="station" :style="{ left: X.board + B.w / 2 - 120 + 'px' }"><span class="eyebrow">{{ stations.code.eyebrow }}</span><span>{{ stations.code.text }}</span></div>
        <div class="station" :style="{ left: X.ci + 112 - 120 + 'px' }"><span class="eyebrow">{{ stations.tests.eyebrow }}</span><span>{{ stations.tests.text }}</span></div>
        <div class="station" :style="{ left: X.term + 220 - 120 + 'px', ...vis(ch.term) }"><span class="eyebrow">{{ stations.deploy.eyebrow }}</span><span>{{ stations.deploy.text }}</span></div>
        <div class="station" :style="{ left: X.browser + 150 - 120 + 'px' }"><span class="eyebrow">{{ stations.site.eyebrow }}</span><span>{{ stations.site.text }}</span></div>
        <div class="station" :style="{ left: X.sentry + 180 - 120 + 'px' }"><span class="eyebrow">{{ stations.watch.eyebrow }}</span><span>{{ stations.watch.text }}</span></div>
        <div class="station" :style="{ left: X.card + 140 - 120 + 'px' }"><span class="eyebrow">{{ stations.rollback.eyebrow }}</span><span>{{ stations.rollback.text }}</span></div>

        <div class="say right" :style="say1">{{ person[0] }}</div>
        <div class="say right" :style="say2">{{ person[1] }}</div>

        <!-- the names of the three tests -->
        <div class="eyebrow ink tests-title" :style="{ left: X.ci - 40 + 'px', top: WHEEL_Y - 78 + 'px' }">{{ tests.title }}</div>
        <div v-for="(w, i) in wheels" :key="'n' + i" class="wheel-name" :class="{ dim: w.done < 0.5 }" :style="{ left: w.x - 55 + 'px', top: WHEEL_Y + 40 + 'px' }">{{ w.name }}</div>

        <!-- the deploy log -->
        <div class="term" :style="{ left: X.term + 'px', ...vis(ch.term), transform: `translateY(${f1((1 - ch.term) * 10)}px)` }">
          <div class="term-bar"><span class="dots"><i /><i /><i /></span><span class="t-title">{{ deploy.title }}</span><span class="t-tag">{{ deploy.tag }}</span></div>
          <div class="term-body">
            <div class="term-view">
            <div class="term-rows" :style="{ transform: `translateY(${f1(-logShift)}px)` }">
              <div v-for="(r, i) in logRows" :key="i" class="t-row" :style="vis(r.shown)">
                <svg width="20" height="20" viewBox="-10 -10 20 20" class="t-mark">
                  <circle v-if="r.done < 1" r="7.5" class="t-ring" :style="{ strokeDashoffset: f1(-ch.log * 60) }" />
                  <g v-if="r.done > 0" :style="{ opacity: r.done }">
                    <circle r="9" class="t-ok" />
                    <path d="M-4.5 0.3 L-1.4 3.4 L4.6 -3.4" class="t-tick" />
                  </g>
                </svg>
                <span>{{ r.text }}</span>
              </div>
            </div>
            </div>
          </div>
        </div>

        <!-- the web app in the browser -->
        <div class="browser" :style="{ left: X.browser + 'px' }">
          <div class="bar">
            <span class="dots"><i /><i /><i /></span>
            <svg class="reload" width="16" height="16" viewBox="0 0 16 16" :style="{ transform: `rotate(${f1(reloadRot)}deg)` }"><path d="M12.6 8.6a4.7 4.7 0 1 1-1.4-3.9" /><path d="M11.6 2.4v2.6H9" /></svg>
            <span class="host">{{ app.host }}</span>
          </div>
          <div class="page">
            <div class="wipe" :style="{ opacity: (0.9 * Math.sin(Math.PI * ch.reload)).toFixed(3) }" />
            <div class="brand"><span>{{ app.brand }}</span><span class="chip-new" :style="vis(ch.fresh)">{{ app.newCode }}</span></div>
            <div class="msgs">
              <div class="skel" :class="{ fresh: ch.fresh > 0.5 }"><i /><i /></div>
              <div v-for="i in 5" :key="i" class="msg" :style="vis(clamp01(ch.msgs - i + 1.2))"><i :style="{ width: 60 + ((i * 37) % 70) + 'px' }" /></div>
            </div>
            <div class="model">
              <div class="m-calf"><PoyaIcon kind="int8" :width="112" /></div>
              <div class="m-text">
                <div class="m-ready"><i class="dot" />{{ app.ready }}</div>
                <div class="m-note" :style="vis(ch.fresh * (1 - ch.back))">{{ app.sameModel }}</div>
                <div class="m-note back" :style="vis(ch.back)">{{ app.earlier }}</div>
              </div>
            </div>
          </div>
        </div>

        <!-- Sentry -->
        <div class="sentry" :style="{ left: X.sentry + 'px' }">
          <div class="s-bar"><span class="t-title">{{ sentry.title }}</span></div>
          <div class="s-body">
            <div class="eyebrow on-dark">{{ sentry.chart }}</div>
            <svg class="chart" :width="CH.w + 40" :height="CH.h + 8" :viewBox="`0 0 ${CH.w + 40} ${CH.h + 8}`">
              <path :d="`M${CH.x} ${CH.h}H${CH.w + 20}`" class="axis" />
              <path :d="`M${CH.x} ${f1(CH.h - CH.h * CH.line)}H${CH.w + 20}`" class="limit" :class="{ hot: ch.alert > 0.5 }" />
              <path :d="`M${CH.x + 6 + CALM.length * 22 + 2} 6V${CH.h}`" class="divide" :style="vis(part(ch.alert, 0, 0.3))" />
              <rect v-for="(b, i) in bars" :key="'b' + i" :x="b.x" :y="CH.h - b.h" width="13" :height="b.h" rx="2" :class="b.red ? 'b-red' : 'b-calm'" />
            </svg>
            <div class="limit-label" :class="{ hot: ch.alert > 0.5 }" :style="{ top: 47 + 'px' }">{{ sentry.limit }}</div>
            <div class="groups">
              <span class="g-web">{{ sentry.web }}</span>
              <span class="g-test" :style="vis(part(ch.alert, 0.3, 1))">{{ sentry.test }}<br>{{ sentry.date }}</span>
            </div>
            <div class="s-also">{{ sentry.also }}</div>
          </div>
        </div>

        <!-- the rollback workflow, started by a person -->
        <div class="rb" :style="{ left: X.card + 'px', ...vis(ch.h2), transform: `translateY(${f1((1 - ch.h2) * 8)}px)` }">
          <div class="rb-title">{{ rollback.title }}</div>
          <div v-for="(r, i) in rbRows" :key="i" class="rb-row" :style="{ opacity: 0.35 + 0.65 * r.v }">
            <svg width="22" height="22" viewBox="-11 -11 22 22"><rect x="-9.5" y="-9.5" width="19" height="19" rx="3" /><path v-if="r.v > 0" d="M-5 0.4 L-1.6 3.8 L5.2 -3.8" pathLength="1" :style="{ strokeDashoffset: 1 - outCubic(r.v) }" /></svg>
            <span>{{ r.text }}</span>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.code-road {
  position: absolute;
  inset: 0;
  pointer-events: none;
  --pa-ink: var(--ink);
  --pa-hole: var(--paper);
  --pa-red: var(--ink);
  --pa-crown: var(--ink);
}
.cap {
  position: absolute;
  left: var(--margin);
  top: 152px;
  width: 1136px;
  margin: 0;
  font-size: var(--fs-lede);
  line-height: 1.34;
  color: var(--muted);
}
.cap-enter-active {
  transition: opacity 160ms var(--ease), transform 220ms var(--ease-out);
}
.cap-leave-active {
  transition: opacity 70ms linear;
}
.cap-enter-from {
  opacity: 0;
  transform: translateY(5px);
}
.cap-leave-to {
  opacity: 0;
}
.stage {
  position: absolute;
  left: 0;
  top: 196px;
  width: 1280px;
  height: 480px;
  overflow: hidden;
}
.world {
  position: absolute;
  left: 0;
  top: 0;
  height: 480px;
}
.art {
  position: absolute;
  left: 0;
  top: 0;
  overflow: visible;
  fill: var(--ink);
}
.ink {
  fill: var(--ink);
}
.hole {
  fill: var(--paper);
}
.pale {
  fill: color-mix(in srgb, var(--ink) 22%, var(--paper));
}
.pale .hole {
  fill: var(--paper);
}
.cut {
  stroke: var(--paper);
  stroke-linejoin: round;
}
.tick {
  fill: none;
  stroke: var(--ink);
  stroke-width: 4.5;
  stroke-linecap: round;
  stroke-linejoin: round;
  stroke-dasharray: 1;
}
.station {
  position: absolute;
  top: 404px;
  width: 240px;
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  font-size: var(--fs-label);
  line-height: 1.3;
  color: var(--muted);
}
.station .eyebrow {
  color: var(--ink);
  margin-bottom: 2px;
}
.eyebrow.ink {
  color: var(--ink);
}
.tests-title {
  position: absolute;
  white-space: nowrap;
}
.wheel-name {
  position: absolute;
  width: 110px;
  text-align: center;
  font-size: 20px;
  font-weight: 500;
  transition: color 200ms;
}
.wheel-name.dim {
  color: var(--muted-2);
  font-weight: 400;
}
.say {
  position: absolute;
  white-space: nowrap;
  font-size: var(--fs-label);
  line-height: 1.2;
  color: var(--ink);
  background: var(--card);
  border: 1.5px solid var(--ink);
  border-radius: 8px;
  padding: 5px 11px 6px;
}
.say::after {
  content: '';
  position: absolute;
  left: 22px;
  bottom: -7px;
  width: 11px;
  height: 11px;
  background: var(--card);
  border-right: 1.5px solid var(--ink);
  border-bottom: 1.5px solid var(--ink);
  transform: rotate(45deg);
}
.say.right::after {
  left: auto;
  right: 22px;
}
/* the deploy log: the charcoal panel of a remote service */
.term,
.sentry {
  position: absolute;
  top: 70px;
  border-radius: 10px;
  overflow: hidden;
  background: var(--charcoal);
  color: var(--on-dark);
  box-shadow: 0 18px 36px -22px rgba(22, 22, 22, 0.5);
}
.term {
  width: 440px;
}
.term-bar,
.s-bar {
  display: flex;
  align-items: center;
  gap: 12px;
  height: 38px;
  padding: 0 14px;
  background: var(--charcoal-bar);
}
.term .dots i {
  background: rgba(237, 236, 232, 0.25);
}
.t-title {
  font-size: 19px;
  font-weight: 500;
}
.t-tag {
  margin-left: auto;
  font-family: var(--mono);
  font-size: 15px;
  color: var(--on-dark-2);
}
.term-body {
  padding: 10px 16px 12px;
}
.term-view {
  position: relative;
  height: 150px;
  overflow: hidden;
}
.term-rows {
  will-change: transform;
}
.t-row {
  display: flex;
  align-items: center;
  gap: 10px;
  height: 30px;
  font-family: var(--mono);
  font-size: 16px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.t-row span {
  overflow: hidden;
  text-overflow: ellipsis;
}
.t-mark {
  flex: none;
}
.t-ring {
  fill: none;
  stroke: var(--on-dark-2);
  stroke-width: 2;
  stroke-dasharray: 30 18;
}
.t-ok {
  fill: var(--on-dark);
}
.t-tick {
  fill: none;
  stroke: var(--charcoal);
  stroke-width: 2.4;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.dots {
  display: flex;
  gap: 5px;
}
.link {
  fill: none;
  stroke: var(--ink);
  stroke-width: 1.6;
  stroke-dasharray: 3 5;
  stroke-linecap: round;
}
.dots i {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: rgba(22, 22, 22, 0.14);
}
/* the browser */
.browser {
  position: absolute;
  top: 60px;
  width: 300px;
  height: 320px;
  background: var(--card);
  border: 1px solid var(--hair);
  border-radius: 10px;
  overflow: hidden;
  box-shadow: 0 1px 0 rgba(22, 22, 22, 0.04), 0 18px 36px -22px rgba(22, 22, 22, 0.38);
}
.browser .bar {
  display: flex;
  align-items: center;
  gap: 10px;
  height: 34px;
  padding: 0 12px;
  border-bottom: 1px solid var(--hair);
  background: #faf9f6;
}
.reload {
  flex: none;
  fill: none;
  stroke: var(--muted);
  stroke-width: 1.6;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.host {
  flex: 1;
  font-size: 16px;
  color: var(--muted);
  background: var(--ui);
  border-radius: 12px;
  padding: 1px 10px;
}
.page {
  position: relative;
  height: 286px;
  padding: 12px 16px;
}
.wipe {
  position: absolute;
  inset: 0;
  z-index: 2;
  background: var(--card);
}
.brand {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 20px;
  font-weight: 500;
}
.chip-new {
  font-size: 17px;
  font-family: var(--mono);
  font-weight: 400;
  border: 1px solid var(--ink);
  border-radius: 5px;
  padding: 0 6px;
}
.msgs {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 6px;
  height: 120px;
  margin-top: 8px;
  overflow: hidden;
}
.skel {
  align-self: stretch;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.skel i {
  display: block;
  height: 10px;
  width: 70%;
  border-radius: 5px;
  background: var(--ui);
}
.skel i + i {
  width: 45%;
}
.skel.fresh i {
  width: 56%;
  background: #e4e3de;
}
.skel.fresh i + i {
  width: 80%;
}
.msg i {
  display: block;
  height: 18px;
  border-radius: 9px;
  background: var(--ui);
}
.model {
  position: absolute;
  left: 12px;
  right: 12px;
  bottom: 12px;
  height: 84px;
  border: 1px solid var(--hair);
  border-radius: 8px;
  overflow: hidden;
}
.m-calf {
  position: absolute;
  left: -6px;
  top: -10px;
}
.m-text {
  position: absolute;
  left: 104px;
  top: 14px;
}
.m-ready {
  font-size: 19px;
  font-weight: 500;
  white-space: nowrap;
}
.m-ready .dot {
  display: inline-block;
  width: 9px;
  height: 9px;
  margin-right: 7px;
  border-radius: 50%;
  background: var(--ink);
  vertical-align: 2px;
}
.m-note {
  position: absolute;
  margin-top: 1px;
  white-space: nowrap;
  font-size: 20px;
  font-weight: 500;
  color: var(--ink);
}
.m-note.back {
  color: var(--ink);
}
/* Sentry */
.sentry {
  width: 370px;
}
.s-body {
  position: relative;
  padding: 10px 16px 12px;
  height: 270px;
}
.eyebrow.on-dark {
  color: var(--on-dark-2);
}
.chart {
  display: block;
  margin-top: 8px;
  overflow: visible;
}
.axis {
  stroke: var(--on-dark-2);
  stroke-width: 1.4;
}
.limit {
  stroke: var(--on-dark);
  stroke-width: 2;
  stroke-dasharray: 6 5;
}
.limit.hot {
  stroke: var(--red-on-dark);
}
.divide {
  stroke: var(--on-dark-2);
  stroke-width: 1.2;
  stroke-dasharray: 2 4;
}
.b-calm {
  fill: var(--on-dark-2);
}
.b-red {
  fill: var(--red-on-dark);
}
.limit-label {
  position: absolute;
  left: 22px;
  font-size: var(--fs-label);
  font-variant-numeric: tabular-nums;
  color: var(--on-dark);
  background: var(--charcoal);
  padding: 0 4px;
}
.limit-label.hot {
  color: var(--red-on-dark);
}
.groups {
  position: relative;
  height: 50px;
  margin-top: 4px;
  font-size: var(--fs-label);
  line-height: 1.3;
}
.g-web {
  position: absolute;
  left: 22px;
  color: var(--on-dark-2);
}
.g-test {
  position: absolute;
  left: 170px;
  color: var(--red-on-dark);
  white-space: nowrap;
}
.s-also {
  position: absolute;
  left: 16px;
  bottom: 12px;
  font-size: var(--fs-label);
  color: var(--on-dark-2);
}
/* the rollback workflow */
.rb {
  position: absolute;
  top: 4px;
  width: 300px;
  padding: 12px 16px;
  background: var(--card);
  border: 1px solid var(--hair);
  border-radius: 10px;
  box-shadow: 0 1px 0 rgba(22, 22, 22, 0.04), 0 18px 36px -24px rgba(22, 22, 22, 0.4);
}
.rb-title {
  font-size: 20px;
  font-weight: 500;
  line-height: 1.2;
  margin-bottom: 6px;
}
.rb-row {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: var(--fs-label);
  line-height: 1.6;
}
.rb-row svg {
  flex: none;
}
.rb-row rect {
  fill: var(--paper);
  stroke: var(--ink);
  stroke-width: 1.8;
}
.rb-row path {
  fill: none;
  stroke: var(--ink);
  stroke-width: 2.6;
  stroke-linecap: round;
  stroke-linejoin: round;
  stroke-dasharray: 1;
}
</style>
