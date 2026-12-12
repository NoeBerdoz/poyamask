<script setup lang="ts">
// The model's road, from the public model to the browser, as one paper cut that the camera
// follows. The herder (the armailli of the procession) marks every step a person starts; from
// the release workflow on, the model goes on alone. One idea per click:
//   0  the public model (a plain cow: no patches, no bell) stands by the hayloft, where DVC
//      keeps the data versions, and the herder waits at the cloud; the hayloft's doors open
//   1  the herder raises his hand and the cow walks past him into the cloud of GPUs (Vertex
//      AI): the fans turn, the cow comes out with its patches and its bell, our teacher, and
//      its bell rings; the MLflow book writes the run
//   2  a second job: the fans turn again and the student calf walks out of the cloud
//   3  the camera moves on; the herder walks to the workshop of the release workflow (GitHub
//      Actions) and starts it; the calf stands in the doorway, the wheel turns and the calf
//      becomes the int8 student (PoyaIcon kind="int8", its phase from 0 to 1)
//   4  the camera follows the calf down to the gate; the herder stays behind, his hand down;
//      the card of the four checks comes in over the gate, where another student waits
//   5  the checks fill for that student: one red cross, so it is refused; it turns red and
//      turns back (the web gate's real refusal, run 48360099580: data/gate.ts WEB_REFUSAL)
//   6  the refused one leaves, our student steps up: four ticks, the gate opens, it walks
//      through, and MLflow registers a new version
//   7  the camera reaches the village: the site (Firebase) serves it; in the browser you click
//      Install, the files come down, each file is checked, and the model is ready
// Words and numbers come in as props from the page. The one red is the refusal (click 5).
import { computed } from 'vue'
import PaperCow from '../../art/PaperCow.vue'
import PoyaIcon from '../../art/PoyaIcon.vue'
import { PATCHES, type CowLook } from '../../art/cow-shape'
import { meadow, pickSymbols } from '../../art/scene-bits'
import { useBeats, inOutCubic, linear, outCubic, type Channels, type Seg } from '../../lib/beats'

// Pans and walks: in-out, with a small speed from the first frame, so a click shows at once.
const glide = (t: number) => 0.2 * t + 0.8 * inOutCubic(t)
import { CLOUD, SHOP, cog } from './road-bits'

type Label = { eyebrow: string; text: string }
const props = defineProps<{
  captions: string[] // one line per click, 0 to 7, under the headline
  stations: { data: Label; training: Label; mlflow: Label; release: Label; gate: Label; site: Label; browser: Label }
  who: { published: Label; teacher: Label; student: Label; int8: Label; other: Label; refused: Label }
  person: string[] // what the herder says on clicks 1, 2 and 3
  checks: { title: string; chip: string; rows: string[]; refused: string; passed: string }
  registry: string // the tag after a pass
  app: { host: string; eyebrow: string; install: string; download: string; size: string; verify: string; ready: string }
}>()

// ---------- the world: one long paper cut, the camera moves along it ----------
const GY = 392 // the ground line, in stage px (the stage starts 196 px down the slide)
const WORLD_W = 2900
const K = 1.7 // the cows and the herder, px per drawing unit
const CALF_W = 195 // PoyaIcon box for the calves, so the calf matches the teacher at K
const u = CALF_W / 160
const CALF_K = ((1.4 * 2.4) / 3.1) * u // as PoyaIcon draws its calf
const X = {
  hay: 36, // the hayloft's left edge (160 wide)
  cloud: 470, // the cloud's left edge
  shop: 1240, // the workshop's left edge (240 wide)
  gate: 2010, // the middle of the gate
  host: 2270, // the host's left edge (160 wide)
  browser: 2470, // the browser card's left edge (310 wide)
}
const CK = 2.6 // the cloud's scale
const cloudT = `translate(${X.cloud - 5 * CK} ${GY + 3 - 104 * CK}) scale(${CK})`
const CLOUD_MID = X.cloud + 76 * CK
const DOOR = X.shop + 120 // the middle of the workshop's doorway
const AT = { queue: 1690, gateStop: 1850, through: 2190, inHost: 2350, refusedBack: 1822 }
const SYMBOLS = pickSymbols(['manDrive', 'manLead', 'manStop', 'manStand', 'firA', 'firB', 'firC', 'firE'], 'mr')
const GROUND = meadow(0, WORLD_W, GY, 31)
const FIRS = [
  { n: 'firA', x: 12, k: 1.55 }, { n: 'firE', x: 30, k: 1.05 },
  { n: 'firC', x: 1530, k: 1.1 }, { n: 'firE', x: 1556, k: 0.85 },
  { n: 'firB', x: 2826, k: 1.35 }, { n: 'firE', x: 2862, k: 1 },
]
const WHEEL = cog(21)
const GPUS = [
  { x: X.cloud + 52, y: GY - 196, w: 150 },
  { x: X.cloud + 206, y: GY - 196, w: 150 },
  { x: X.cloud + 140, y: GY - 274, w: 112 },
]

// ---------- states ----------
const CAM = [0, 0, 0, 300, 1150, 1150, 1150, 1530]
function target(n: number): Channels {
  const c: Channels = {
    cam: CAM[n], hay: 1,
    hx: 446, hsig: 0, cx: 300, head: 0, ring: 0, fan: 0, book: 0,
    so: 0, sx: CLOUD_MID, ph: 0, shop: 0,
    xx: AT.gateStop, xred: 0, xface: 1, xo: 1,
    card: 0, judge: 0, r0: 0, r1: 0, r2: 0, r3: 0, no: 0, yes: 0, gate: 0, reg: 0,
    host: 0, curs: 0, parcel: 0, prog: 0, check: 0, ready: 0,
  }
  if (n >= 1) Object.assign(c, { hsig: 1, cx: 968, ring: 1, fan: 2, book: 1 })
  if (n >= 2) Object.assign(c, { fan: 4, so: 1, sx: 1140, head: 8 })
  if (n >= 3) Object.assign(c, { hx: 1226, sx: DOOR, ph: 1, shop: 2, head: 0 })
  if (n >= 4) Object.assign(c, { sx: AT.queue, card: 1, hsig: 0 })
  if (n >= 5) Object.assign(c, { judge: 1, r0: 1, r1: 1, r2: 1, r3: 1, no: 1, xred: 1, xface: -1, xx: AT.refusedBack })
  if (n >= 6) Object.assign(c, { judge: 2, no: 0, yes: 1, gate: 1, sx: AT.through, reg: 1, xo: 0 })
  if (n >= 7) Object.assign(c, { sx: AT.inHost, so: 0, host: 1, curs: 1, parcel: 1, prog: 1, check: 1, ready: 1 })
  return c
}
const tickRows = (at: number, step: number): Seg[] => ['r0', 'r1', 'r2', 'r3'].map((k, i) => ({ k, to: 1, at: at + i * step, dur: step, ease: linear }))
const beats: Record<number, Seg[]> = {
  1: [
    { k: 'hsig', to: 1, at: 0, dur: 120, ease: linear },
    { k: 'cx', to: 968, at: 0, dur: 2200, ease: glide },
    { k: 'fan', to: 2, at: 0, dur: 2300, ease: linear },
    { k: 'book', to: 1, at: 1500, dur: 700, ease: inOutCubic },
    { k: 'ring', to: 1, at: 1900, dur: 600, ease: linear },
  ],
  2: [
    { k: 'fan', to: 4, at: 0, dur: 1700, ease: linear },
    { k: 'so', to: 1, at: 0, dur: 1, ease: linear },
    { k: 'sx', to: 1140, at: 200, dur: 1500, ease: glide },
    { k: 'head', to: 8, at: 900, dur: 700, ease: inOutCubic },
    { k: 'book', to: 0.2, at: 0, dur: 350, ease: inOutCubic },
    { k: 'book', to: 1, at: 700, dur: 600, ease: inOutCubic },
  ],
  3: [
    { k: 'cam', to: 300, at: 0, dur: 1100, ease: glide },
    { k: 'hsig', to: 0, at: 0, dur: 1, ease: linear },
    { k: 'hx', to: 1226, at: 0, dur: 1900, ease: glide },
    { k: 'hsig', to: 1, at: 1900, dur: 150, ease: linear },
    { k: 'head', to: 0, at: 0, dur: 500, ease: inOutCubic },
    { k: 'sx', to: DOOR, at: 100, dur: 900, ease: glide },
    { k: 'shop', to: 2, at: 0, dur: 2400, ease: linear },
    { k: 'ph', to: 1, at: 1000, dur: 1300, ease: linear },
  ],
  4: [
    { k: 'cam', to: 1150, at: 0, dur: 1300, ease: glide },
    { k: 'hsig', to: 0, at: 0, dur: 1, ease: linear },
    { k: 'sx', to: AT.queue, at: 100, dur: 1500, ease: glide },
    { k: 'card', to: 1, at: 900, dur: 600, ease: outCubic },
  ],
  5: [
    { k: 'judge', to: 1, at: 0, dur: 1, ease: linear },
    ...tickRows(0, 250),
    { k: 'xred', to: 1, at: 450, dur: 250, ease: linear },
    { k: 'no', to: 1, at: 1000, dur: 300, ease: outCubic },
    { k: 'xface', to: -1, at: 1200, dur: 400, ease: inOutCubic },
    { k: 'xx', to: AT.refusedBack, at: 1550, dur: 800, ease: glide },
  ],
  6: [
    { k: 'judge', to: 2, at: 0, dur: 1, ease: linear },
    { k: 'no', to: 0, at: 0, dur: 1, ease: linear },
    ...['r0', 'r1', 'r2', 'r3'].map((k) => ({ k, to: 0, at: 0, dur: 1, ease: linear })),
    { k: 'xo', to: 0, at: 0, dur: 350, ease: linear },
    { k: 'sx', to: AT.gateStop, at: 0, dur: 650, ease: glide },
    ...tickRows(350, 210),
    { k: 'yes', to: 1, at: 1150, dur: 300, ease: outCubic },
    { k: 'gate', to: 1, at: 1200, dur: 500, ease: inOutCubic },
    { k: 'sx', to: AT.through, at: 1450, dur: 1000, ease: glide },
    { k: 'reg', to: 1, at: 2000, dur: 450, ease: outCubic },
  ],
  7: [
    { k: 'cam', to: 1530, at: 0, dur: 900, ease: glide },
    { k: 'sx', to: AT.inHost, at: 0, dur: 800, ease: glide },
    { k: 'so', to: 0, at: 500, dur: 300, ease: linear },
    { k: 'host', to: 1, at: 500, dur: 700, ease: linear },
    { k: 'curs', to: 1, at: 650, dur: 350, ease: linear },
    { k: 'parcel', to: 1, at: 900, dur: 650, ease: inOutCubic },
    { k: 'prog', to: 1, at: 1000, dur: 900, ease: inOutCubic },
    { k: 'check', to: 1, at: 1900, dur: 300, ease: outCubic },
    { k: 'ready', to: 1, at: 2100, dur: 350, ease: outCubic },
  ],
}
const { ch, fade, clicks } = useBeats({
  target,
  beats,
  entry: {
    from: { hx: 300, cx: 150, hay: 0 },
    segs: [
      { k: 'hx', to: 446, at: 150, dur: 1400, ease: glide },
      { k: 'cx', to: 300, at: 150, dur: 1400, ease: glide },
      { k: 'hay', to: 1, at: 500, dur: 900, ease: inOutCubic },
    ],
  },
})
const end = computed(() => target(clicks.value))

// ---------- helpers ----------
const clamp01 = (v: number) => Math.max(0, Math.min(1, v))
const part = (v: number, a: number, b: number) => clamp01((v - a) / (b - a))
const vis = (v: number) => ({ opacity: v, visibility: v > 0.001 ? ('visible' as const) : ('hidden' as const) })
const f1 = (v: number) => v.toFixed(1)

// ---------- the herder ----------
const herder = computed(() => {
  const moving = Math.abs(ch.hx - end.value.hx) > 0.5
  const n = moving ? (Math.floor(ch.hx / 16) % 2 ? 'manDrive' : 'manLead') : ch.hsig > 0.5 ? 'manStop' : 'manStand'
  return { href: `#mr-${n}`, t: `translate(${f1(ch.hx - 12 * K)} ${GY}) scale(${K})` }
})
// what the herder says while his hand is up (clicks 1 to 3)
const say = computed(() => {
  const n = clicks.value
  const text = n >= 1 && n <= 3 ? props.person[n - 1] : ''
  return { text, style: { right: f1(WORLD_W - ch.hx - 30) + 'px', top: GY - 86 * K - 58 + 'px', ...vis(ch.hsig * (text ? 1 : 0)) } }
})

// ---------- the cow: the public model, then our teacher ----------
const LOOKS: Record<string, CowLook> = {}
function lookOf(teacher: boolean, stance: number): CowLook {
  const key = `${teacher}-${stance}`
  if (!LOOKS[key]) {
    LOOKS[key] = teacher
      ? { stance, patches: PATCHES[0], bell: 1.8 }
      : { stance, patches: [], bell: 0, collar: false, face: 'black' }
  }
  return LOOKS[key]
}
const cow = computed(() => {
  const moving = Math.abs(ch.cx - end.value.cx) > 0.5
  return { look: lookOf(ch.cx > CLOUD_MID, moving ? Math.floor(ch.cx / 15) % 4 : 4) }
})
const cowLabel = computed(() => {
  const teacher = ch.cx > CLOUD_MID
  const hidden = (ch.cx > X.cloud - 60 && ch.cx < X.cloud + 420) || clicks.value >= 3 || (clicks.value >= 1 && !teacher)
  return { l: teacher ? props.who.teacher : props.who.published, style: { left: f1(ch.cx - 150) + 'px', top: GY - 74 * K - 64 + 'px', ...vis(hidden ? 0 : 1) } }
})

// ---------- the calves: ours (PoyaIcon int8, from the smooth student to int8), the other one ----------
const calf = computed(() => {
  const moving = Math.abs(ch.sx - end.value.sx) > 0.5
  const bob = moving ? -Math.abs(Math.sin(ch.sx / 10)) * 3 : 0
  return { t: `translate(${f1(ch.sx - 80 * u)} ${f1(GY - 112 * u + bob)})` }
})
const calfLabel = computed(() => {
  const n = clicks.value
  const out = ch.sx > X.cloud + 400
  // at the gate (clicks 4 and 5) the label moves left, out of the other student's way
  const atGate = n >= 4
  const inShop = ch.sx > X.shop && ch.sx < X.shop + SHOP.W + 40
  const show = (n === 2 || n === 4 || n === 5) && out && ch.so > 0.5 && !inShop
  return { l: atGate ? props.who.int8 : props.who.student, style: { left: f1(ch.sx - (atGate ? 100 : 0) - 150) + 'px', top: GY - 80 * u - 64 + 'px', ...vis(show ? 1 : 0) } }
})
const OTHER_LOOKS: CowLook[] = [0, 1, 2, 3, 5].map((stance) => ({ kind: 'calf', stance, patches: PATCHES[2], bell: 0 }))
const other = computed(() => {
  const moving = Math.abs(ch.xx - end.value.xx) > 0.5
  const look = OTHER_LOOKS[moving ? Math.floor(ch.xx / 12) % 4 : 4]
  const face = Math.abs(ch.xface) < 0.05 ? 0.05 * Math.sign(ch.xface || 1) : ch.xface
  return { look, t: `translate(${f1(ch.xx)} 0) scale(${face.toFixed(3)} 1) translate(${f1(-ch.xx)} 0)` }
})
const otherLabel = computed(() => ({
  l: ch.xred > 0.5 ? props.who.refused : props.who.other,
  style: { left: f1(ch.xx - 70 - 150) + 'px', top: GY - 80 * u - 64 + 'px', ...vis(ch.xo * (clicks.value >= 4 ? 1 : 0)) },
}))

// ---------- the gate's card: four checks, then the verdict ----------
const marks = computed(() => {
  const r = [ch.r0, ch.r1, ch.r2, ch.r3]
  return props.checks.rows.map((text, i) => {
    const v = r[i]
    const fail = ch.judge === 1 && i === 1
    return { text, v, fail, pop: v > 0 && v < 1 ? 1 + 0.25 * Math.sin(Math.PI * v) : 1, draw: outCubic(part(v, 0.2, 1)) }
  })
})

// ---------- the village: the parcel of model files from the site to the browser ----------
const PARCEL = { x0: X.host + 80, y0: GY - 130, x1: X.browser + 150, y1: 150 }
const parcel = computed(() => {
  const p = ch.parcel
  const x = PARCEL.x0 + (PARCEL.x1 - PARCEL.x0) * p
  const y = PARCEL.y0 + (PARCEL.y1 - PARCEL.y0) * p - 80 * Math.sin(Math.PI * p)
  return { t: `translate(${f1(x - 30)} ${f1(y - 24)})`, o: p > 0 && p < 1 ? 1 : 0 }
})
</script>

<template>
  <div class="model-road" :style="{ opacity: fade }">
    <Transition name="cap" mode="out-in">
      <p :key="clicks" class="cap">{{ captions[Math.min(clicks, captions.length - 1)] }}</p>
    </Transition>
    <div class="stage">
      <div class="world" :style="{ width: WORLD_W + 'px', transform: `translateX(${f1(-ch.cam)}px)` }">
        <svg class="art" :width="WORLD_W" height="480" :viewBox="`0 0 ${WORLD_W} 480`" role="img" aria-label="A paper cut: a herder takes a cow through a cloud of GPUs, it comes out as our teacher, a calf follows and becomes int8 in a workshop, passes a gate where another calf is refused, and reaches a browser">
          <defs v-html="SYMBOLS" />
          <use v-for="(f, i) in FIRS" :key="'f' + i" :href="`#mr-${f.n}`" :transform="`translate(${f.x} ${GY}) scale(${f.k})`" />
          <path :d="GROUND" class="ink" />

          <!-- the hayloft: DVC's data versions -->
          <g :transform="`translate(${X.hay} ${GY - 113})`">
            <PoyaIcon kind="data" :width="160" :phase="ch.hay" />
          </g>

          <!-- the workshop of the release workflow, its wheel turning in the gable -->
          <g :transform="`translate(${X.shop} ${GY - SHOP.G})`">
            <path :d="SHOP.ink" class="ink" />
            <path :d="SHOP.holes" class="hole" />
            <g :transform="`translate(${SHOP.window.x} ${SHOP.window.y}) rotate(${f1(ch.shop * 180)})`">
              <path :d="WHEEL.teeth" class="ink" />
              <path :d="WHEEL.notches" class="hole" />
              <circle r="7" class="hole" />
            </g>
          </g>

          <!-- the gate and the site -->
          <g :transform="`translate(${X.gate - 140} ${GY - 196})`">
            <PoyaIcon kind="gate" :width="280" :phase="ch.gate" />
          </g>
          <g :transform="`translate(${X.host} ${GY - 112})`">
            <PoyaIcon kind="host" :width="160" :phase="ch.host" />
          </g>

          <!-- the figures: the herder walks behind the animals -->
          <use :href="herder.href" :transform="herder.t" class="cut" :stroke-width="(2.6 / K).toFixed(2)" />
          <use :href="herder.href" :transform="herder.t" />
          <g :style="vis(ch.xo)" :class="['other', { refused: ch.xred > 0.5 }]">
            <g :transform="other.t">
              <PaperCow :look="other.look" :x="ch.xx" :y="GY" :k="CALF_K" />
            </g>
          </g>
          <g :transform="calf.t" :style="vis(ch.so)">
            <PoyaIcon kind="int8" :width="CALF_W" :phase="ch.ph" />
          </g>
          <PaperCow :look="cow.look" :x="ch.cx" :y="GY" :k="K" :head="ch.head" :ring="ch.ring" />

          <!-- the cloud of GPUs over them: whatever walks in is hidden -->
          <path :d="CLOUD" :transform="cloudT" class="ink" />
          <g v-for="(g, i) in GPUS" :key="'g' + i" :transform="`translate(${g.x} ${g.y})`" class="reverse">
            <PoyaIcon kind="gpu" :width="g.w" :phase="(ch.fan + i * 0.13) % 1" />
          </g>
          <g :transform="`translate(${X.cloud + 384} ${GY - 334})`">
            <PoyaIcon kind="book" :width="104" :phase="ch.book" />
          </g>

          <!-- the parcel of model files, from the site to the browser -->
          <g :transform="parcel.t" :style="{ opacity: parcel.o }">
            <PoyaIcon kind="release" :width="60" :phase="ch.parcel" />
          </g>
        </svg>

        <!-- the stations, named under the ground -->
        <div class="station" :style="{ left: X.hay + 80 - 110 + 'px' }"><span class="eyebrow">{{ stations.data.eyebrow }}</span><span>{{ stations.data.text }}</span></div>
        <div class="station" :style="{ left: CLOUD_MID - 110 + 'px' }"><span class="eyebrow">{{ stations.training.eyebrow }}</span><span>{{ stations.training.text }}</span></div>
        <div class="station" :style="{ left: DOOR - 110 + 'px' }"><span class="eyebrow">{{ stations.release.eyebrow }}</span><span>{{ stations.release.text }}</span></div>
        <div class="station" :style="{ left: X.gate - 110 + 'px' }"><span class="eyebrow">{{ stations.gate.eyebrow }}</span><span>{{ stations.gate.text }}</span></div>
        <div class="station" :style="{ left: X.host + 80 - 110 + 'px' }"><span class="eyebrow">{{ stations.site.eyebrow }}</span><span>{{ stations.site.text }}</span></div>
        <div class="station" :style="{ left: X.browser + 155 - 110 + 'px' }"><span class="eyebrow">{{ stations.browser.eyebrow }}</span><span>{{ stations.browser.text }}</span></div>
        <div class="station side" :style="{ left: X.cloud + 384 + 112 + 'px', top: GY - 334 + 22 + 'px' }"><span class="eyebrow">{{ stations.mlflow.eyebrow }}</span><span>{{ stations.mlflow.text }}</span></div>

        <!-- who is who -->
        <div class="who" :style="cowLabel.style"><b>{{ cowLabel.l.eyebrow }}</b><span>{{ cowLabel.l.text }}</span></div>
        <div class="who" :style="calfLabel.style"><b>{{ calfLabel.l.eyebrow }}</b><span>{{ calfLabel.l.text }}</span></div>
        <div class="who" :class="{ red: ch.xred > 0.5 }" :style="otherLabel.style"><b>{{ otherLabel.l.eyebrow }}</b><span>{{ otherLabel.l.text }}</span></div>
        <div class="say" :style="say.style">{{ say.text }}</div>

        <!-- the four checks over the gate -->
        <div class="checks" :style="{ left: X.gate - 250 + 'px', ...vis(ch.card), transform: `translateY(${f1((1 - ch.card) * 10)}px)` }">
          <div class="head"><span class="eyebrow ink">{{ checks.title }}</span><span class="chip figure-num">{{ checks.chip }}</span></div>
          <div v-for="(m, i) in marks" :key="i" class="row">
            <svg class="box" width="26" height="26" viewBox="-13 -13 26 26" :style="{ transform: `scale(${m.pop.toFixed(3)})` }">
              <rect x="-11" y="-11" width="22" height="22" rx="3" :class="{ fail: m.fail && m.v > 0 }" />
              <path v-if="!m.fail && m.v > 0" d="M-6 0.5 L-2 4.5 L6.2 -4.6" pathLength="1" class="tick" :style="{ strokeDashoffset: 1 - m.draw }" />
              <template v-if="m.fail && m.v > 0">
                <path d="M-5 -5 L5 5" pathLength="1" class="cross" :style="{ strokeDashoffset: 1 - part(m.draw, 0, 0.55) }" />
                <path d="M5 -5 L-5 5" pathLength="1" class="cross" :style="{ strokeDashoffset: 1 - part(m.draw, 0.45, 1) }" />
              </template>
            </svg>
            <span :class="{ red: m.fail && m.v > 0.5 }">{{ m.text }}</span>
          </div>
          <div class="verdict">
            <span class="red" :style="vis(ch.no)">{{ checks.refused }}</span>
            <span :style="vis(ch.yes)">{{ checks.passed }}</span>
          </div>
        </div>
        <div class="reg" :style="{ left: AT.through - 60 + 'px', top: GY - 178 + 'px', ...vis(ch.reg), transform: `translateY(${f1((1 - ch.reg) * 8)}px)` }">
          <PoyaIcon kind="book" :width="62" :phase="ch.reg" /><span>{{ registry }}</span>
        </div>

        <!-- the browser: you click Install, the files come down and are checked -->
        <div class="browser" :style="{ left: X.browser + 'px' }">
          <div class="bar"><span class="dots"><i /><i /><i /></span><span class="host">{{ app.host }}</span></div>
          <div class="page">
            <div class="eyebrow">{{ app.eyebrow }}</div>
            <div class="btn" :class="{ pressed: ch.curs > 0.45 && ch.curs < 0.85 }" :style="vis(1 - part(ch.prog, 0, 0.12))">{{ app.install }}</div>
            <svg class="cursor" width="22" height="28" viewBox="0 0 22 28" :style="{ ...vis(ch.curs > 0 && ch.prog < 0.12 ? 1 : 0), transform: `translate(${f1(230 - 70 * outCubic(part(ch.curs, 0, 0.5)))}px, ${f1(120 - 52 * outCubic(part(ch.curs, 0, 0.5)))}px)` }">
              <path d="M2 2 L2 22 L7.5 17 L11 25 L14.5 23.5 L11 15.6 L18.5 15.6 Z" />
            </svg>
            <div class="dl" :style="vis(part(ch.prog, 0.05, 0.2))">
              <div class="dl-line"><span>{{ app.download }}</span><span class="figure-num">{{ app.size }}</span></div>
              <div class="track"><div class="fill" :style="{ width: (ch.prog * 100).toFixed(1) + '%' }" /></div>
              <div class="dl-line check" :style="vis(ch.check)">
                <svg width="22" height="22" viewBox="-11 -11 22 22"><circle r="10" /><path d="M-5 0.3 L-1.6 3.7 L5.2 -3.9" pathLength="1" :style="{ strokeDashoffset: 1 - ch.check }" /></svg>
                <span>{{ app.verify }}</span>
              </div>
            </div>
            <div class="ready" :style="{ ...vis(ch.ready), transform: `translateY(${f1((1 - ch.ready) * 8)}px)` }">
              <PoyaIcon kind="int8" :width="132" />
              <span><i class="dot" />{{ app.ready }}</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.model-road {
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
.cut {
  stroke: var(--paper);
  stroke-linejoin: round;
}
.reverse {
  --ink: #f6f5f1;
  --paper: #161616;
}
.other.refused {
  --pa-ink: var(--red);
}
.station {
  position: absolute;
  top: 404px;
  width: 220px;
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
.station.side {
  align-items: flex-start;
  text-align: left;
}
.who {
  position: absolute;
  width: 300px;
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  line-height: 1.25;
}
.who b {
  font-weight: 500;
  font-size: 21px;
}
.who span {
  font-size: var(--fs-label);
  color: var(--muted);
}
.who.red b,
.who.red span {
  color: var(--red);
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
  right: 22px;
  bottom: -7px;
  width: 11px;
  height: 11px;
  background: var(--card);
  border-right: 1.5px solid var(--ink);
  border-bottom: 1.5px solid var(--ink);
  transform: rotate(45deg);
}
.checks {
  position: absolute;
  top: 2px;
  width: 500px;
  padding: 11px 18px 10px;
  background: var(--card);
  border: 1px solid var(--hair);
  border-radius: 10px;
  box-shadow: 0 1px 0 rgba(22, 22, 22, 0.04), 0 18px 36px -24px rgba(22, 22, 22, 0.4);
}
.checks .head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 3px;
}
.eyebrow.ink {
  color: var(--ink);
}
.chip {
  font-size: var(--fs-label);
  border: 1px solid var(--ink);
  border-radius: 5px;
  padding: 0 8px;
}
.row {
  display: flex;
  align-items: center;
  gap: 12px;
  font-size: 20px;
  line-height: 1.45;
}
.box {
  flex: none;
  overflow: visible;
}
.box rect {
  fill: var(--paper);
  stroke: var(--ink);
  stroke-width: 2;
}
.box rect.fail {
  stroke: var(--red);
}
.tick,
.cross {
  fill: none;
  stroke-width: 3;
  stroke-linecap: round;
  stroke-linejoin: round;
  stroke-dasharray: 1;
}
.tick {
  stroke: var(--ink);
}
.cross {
  stroke: var(--red);
}
.red {
  color: var(--red);
}
.verdict {
  display: grid;
  margin-top: 4px;
  padding-top: 5px;
  border-top: 1px solid var(--hair);
  font-size: 20px;
  font-weight: 500;
}
.verdict > span {
  grid-area: 1 / 1;
}
.reg {
  position: absolute;
  display: flex;
  align-items: center;
  gap: 8px;
  width: 260px;
  font-size: var(--fs-label);
  line-height: 1.25;
  color: var(--ink);
}
.reg :deep(.poya-icon) {
  flex: none;
}
.browser {
  position: absolute;
  top: 98px;
  width: 310px;
  height: 290px;
  background: var(--card);
  border: 1px solid var(--hair);
  border-radius: 10px;
  overflow: hidden;
  box-shadow: 0 1px 0 rgba(22, 22, 22, 0.04), 0 18px 36px -22px rgba(22, 22, 22, 0.38);
}
.browser .bar {
  display: flex;
  align-items: center;
  gap: 12px;
  height: 34px;
  padding: 0 12px;
  border-bottom: 1px solid var(--hair);
  background: #faf9f6;
}
.dots {
  display: flex;
  gap: 5px;
}
.dots i {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: rgba(22, 22, 22, 0.14);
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
  padding: 12px 16px;
  height: 256px;
}
.btn {
  position: absolute;
  left: 16px;
  right: 16px;
  top: 40px;
  padding: 9px 14px;
  font-size: var(--fs-label);
  line-height: 1.25;
  font-weight: 500;
  color: var(--paper);
  background: var(--ink);
  border-radius: 8px;
  transition: transform 90ms;
}
.btn.pressed {
  transform: scale(0.96);
}
.cursor {
  position: absolute;
  left: 0;
  top: 0;
  fill: var(--card);
  stroke: var(--ink);
  stroke-width: 1.6;
  stroke-linejoin: round;
}
.dl {
  position: absolute;
  left: 16px;
  right: 16px;
  top: 40px;
}
.dl-line {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: var(--fs-label);
}
.dl-line.check {
  justify-content: flex-start;
  margin-top: 9px;
}
.dl-line.check svg {
  flex: none;
}
.dl-line.check circle {
  fill: var(--ink);
}
.dl-line.check path {
  fill: none;
  stroke: var(--paper);
  stroke-width: 2.4;
  stroke-linecap: round;
  stroke-linejoin: round;
  stroke-dasharray: 1;
}
.track {
  height: 8px;
  margin-top: 6px;
  border-radius: 4px;
  background: var(--wash);
  overflow: hidden;
}
.fill {
  height: 100%;
  background: var(--ink);
}
.ready {
  position: absolute;
  left: 16px;
  right: 16px;
  top: 138px;
  display: flex;
  align-items: flex-end;
  gap: 6px;
  font-size: 20px;
  font-weight: 500;
}
.ready :deep(.poya-icon) {
  flex: none;
  margin: -20px 0 -10px -14px;
}
.ready > span {
  padding-bottom: 14px;
  white-space: nowrap;
}
.ready .dot {
  display: inline-block;
  width: 10px;
  height: 10px;
  margin-right: 8px;
  border-radius: 50%;
  background: var(--ink);
  vertical-align: 2px;
}
</style>
