<script setup lang="ts">
// The architecture of our MLOps pipeline as a map: where each part runs (GitHub, the cloud, the
// device), and the four flows that link the parts. Words and sources: data/architecture.ts.
//
// Clicks (presenter):
//   0  the parts, in their places; no flow yet
//   1  train      2  promote a model      3  deploy code      4  a request
// Each click draws its flow in ink, with dots that move along its arrows; the flows already told
// stay as quiet grey lines. Parts outside the lit flow fade. The caption beside the legend says the
// flow in one or two sentences. When a lit arrow goes from GitHub into the cloud, the sign-in line
// between them lights too. The arrows are a map of connections, drawn in reading order: in the
// promote flow, the publication first, then what a client fetches when it asks. The real order of
// the web publication (register, deploy, check the live files, then move the label) is in the notes.
// Printed (the PDF) at the last click, the map shows the four flows together, all in ink with all
// their words.
//
// Online (a reader): a flow in the legend, a part or the sign-in note can be clicked, or reached
// with Tab and pressed with Enter or Space. A flow lights that flow; a part lights its arrows and
// the caption becomes its one-line card. The Clear button, Escape, a second press on the same
// thing or a click on the empty page clears it, and so does the next click of the deck. A mouse
// click hands the keys back to the deck at once (Slidev ignores its keys while a button has
// focus), so the arrow keys keep moving the slides.
//
// Motion: a click draws its lines at once, the dots move calmly and loop, nothing waits for them.
// Going back lands on the right state. Reduced motion: no drawing and no moving dots, only short
// fades. Print, the PDF, thumbnails and previews: the end state of the click, still.
//
// Red: only the "you are here" marker of the legend, and the made-up personal value that stays
// on the device in the request flow.
import { computed, onBeforeUnmount, ref, unref, watch } from 'vue'
import { onSlideLeave, useNav, useSlideContext } from '@slidev/client'
import { CHECKED, CLEAR, EDGES, EXAMPLE, FLOWS, INTRO, NODES, OVERVIEW, WIF, ZONES, type Edge, type FlowId, type NodeId } from '../data/architecture'

const { $clicks, $renderContext } = useSlideContext()
const { isPrintMode } = useNav()
const clicks = computed(() => Math.max(0, Math.min(FLOWS.length, Number(unref($clicks) ?? 0))))
const print = computed(() => !!unref(isPrintMode))
// the map can be picked and moves only on the slide itself and in the presenter view; thumbnails,
// the overview, the next-slide preview and print show a still map that lets clicks through
const live = computed(() => {
  const ctx = unref($renderContext)
  return (ctx === 'slide' || ctx === 'presenter') && !print.value
})
// the printed page at the last click: the four flows together, for a reader of the PDF
const overview = computed(() => print.value && clicks.value >= FLOWS.length)

// ---------- the grid, in slide pixels (1280 x 720) ----------
// Four columns of cards, right of a gutter that names the bands.
const COL = [176, 452, 728, 1004]
const W = 204
const cx = (c: number) => COL[c] + W / 2
const g12 = (COL[0] + W + COL[1]) / 2 // 416
const g23 = (COL[1] + W + COL[2]) / 2 // 692
const g34 = (COL[2] + W + COL[3]) / 2 // 968
// bands, top to bottom: GitHub, the cloud (two rows), the device
const GH = { y: 220, h: 64 }
const RA = { y: 336, h: 62 }
const RB = { y: 460, h: 74 }
const BT = { y: 574, h: 78 }
const LANE_DEP = 294 // the deploy trunk, under GitHub
const LANE_GH = 306 // the test set on its way up to the gate
const WIF_Y = 322 // the line GitHub Actions crosses into the cloud
const LANE_ASK = 412 // between the cloud rows: the app backend asks MLflow
const LANE_SITE = 419 // the site gets its model
const LANE_CODE = 438 // the code reaches the backends and the site
const MID_BT = (RB.y + RB.h + BT.y) / 2 + 3 // the words between the cloud and the device
const SITE_X = g34 - 10 // the model's way down to the site, clear of the sign-in note
type Box = { x: number; y: number; w: number; h: number }
const B: Record<NodeId, Box> = {
  pr: { x: COL[0], y: GH.y, w: 176, h: GH.h },
  ci: { x: 384, y: GH.y, w: 76, h: GH.h },
  deploy: { x: 492, y: GH.y, w: 172, h: GH.h },
  gate: { x: COL[2], y: GH.y, w: W + 14, h: GH.h },
  rollback: { x: 788, y: 288, w: 156, h: 24 },
  gcs: { x: COL[0], y: RA.y, w: W, h: RA.h },
  vertex: { x: COL[1], y: RA.y, w: W, h: RA.h },
  mlflow: { x: COL[2], y: RA.y, w: W, h: RA.h },
  runDemo: { x: COL[0], y: RB.y, w: W, h: RB.h },
  gemini: { x: COL[1], y: RB.y, w: W, h: 32 },
  sentry: { x: COL[1], y: RB.y + 42, w: W, h: 32 },
  runPublic: { x: COL[2], y: RB.y, w: W, h: RB.h },
  hosting: { x: COL[3], y: RB.y, w: W, h: RB.h },
  laptop: { x: COL[0], y: BT.y, w: W, h: BT.h },
  browser: { x: COL[3], y: BT.y, w: W, h: BT.h },
}
// the order the parts rise in when the slide opens: top to bottom, left to right
const ORDER: NodeId[] = ['pr', 'ci', 'deploy', 'gate', 'rollback', 'gcs', 'vertex', 'mlflow', 'runDemo', 'gemini', 'sentry', 'runPublic', 'hosting', 'laptop', 'browser']
const ON_GITHUB = new Set<NodeId>(['pr', 'ci', 'deploy', 'gate', 'rollback'])
const R = (b: Box) => b.x + b.w
const Bm = (b: Box) => b.y + b.h
const mid = (b: Box) => b.y + b.h / 2

// The route of each arrow: corner points from its start to its end (straight runs, rounded
// corners). Two arrows of one connection share a route: the laptop and the app backend (model
// link, then placeholders), the browser and Hosting (model files, then placeholders).
type P = [number, number]
const GUT = 156 // the left edge of the map: the model file goes straight from Cloud Storage to the laptop
const LAPTOP_X = 300
const laptopLink: P[] = [[LAPTOP_X, Bm(B.runDemo)], [LAPTOP_X, B.laptop.y]]
const BROWSER_X = cx(3) - 20
const browserLink: P[] = [[BROWSER_X, Bm(B.hosting)], [BROWSER_X, B.browser.y]]
const deployTrunk: P[] = [[600, Bm(B.deploy)], [600, LANE_DEP], [g23, LANE_DEP], [g23, LANE_CODE]]
const rev = (p: P[]) => p.slice().reverse() as P[]
const ROUTES: Record<string, P[]> = {
  // 1 train
  't-data': [[R(B.gcs), RA.y + 22], [B.vertex.x, RA.y + 22]],
  't-model': [[B.vertex.x, RA.y + 44], [R(B.gcs), RA.y + 44]],
  't-run': [[R(B.vertex), mid(B.vertex)], [B.mlflow.x, mid(B.mlflow)]],
  // 2 promote
  'p-test': [[cx(0) - 20, RA.y], [cx(0) - 20, LANE_GH], [744, LANE_GH], [744, Bm(B.gate)]],
  'p-alias': [[770, Bm(B.gate)], [770, B.mlflow.y]],
  'p-back': [[cx(2) + 30, Bm(B.rollback)], [cx(2) + 30, B.mlflow.y]],
  'p-ask': [[336, RB.y], [336, LANE_ASK], [768, LANE_ASK], [768, Bm(B.mlflow)]],
  'p-link': laptopLink,
  'p-file': [[B.gcs.x, mid(B.gcs)], [GUT, mid(B.gcs)], [GUT, mid(B.laptop)], [B.laptop.x, mid(B.laptop)]],
  'p-site': [[R(B.gate), mid(B.gate)], [SITE_X, mid(B.gate)], [SITE_X, LANE_SITE], [cx(3) - 20, LANE_SITE], [cx(3) - 20, RB.y]],
  'p-onnx': browserLink,
  // 3 deploy code
  'c-pr': [[R(B.pr), mid(B.pr)], [B.ci.x, mid(B.ci)]],
  'c-ci': [[R(B.ci), mid(B.ci)], [B.deploy.x, mid(B.deploy)]],
  'c-demo': [...deployTrunk, [356, LANE_CODE], [356, RB.y]],
  'c-public': [...deployTrunk, [cx(2) + 30, LANE_CODE], [cx(2) + 30, RB.y]],
  'c-site': [...deployTrunk, [cx(3) + 20, LANE_CODE], [cx(3) + 20, RB.y]],
  // 4 a request
  'u-app': rev(laptopLink),
  'u-llm-demo': [[R(B.runDemo), mid(B.gemini)], [B.gemini.x, mid(B.gemini)]],
  'u-page': rev(browserLink),
  'u-api': [[B.hosting.x, RB.y + 38], [R(B.runPublic), RB.y + 38]],
  'u-llm-public': [[B.runPublic.x, mid(B.gemini)], [R(B.gemini), mid(B.gemini)]],
  'u-times-app': [[R(B.laptop), mid(B.laptop)], [g12, mid(B.laptop)], [g12, mid(B.sentry)], [B.sentry.x, mid(B.sentry)]],
  'u-times-web': [[B.runPublic.x, mid(B.sentry)], [R(B.sentry), mid(B.sentry)]],
}
// The order in which a lit flow draws its arrows, so it reads as a story: stage 0 first, then 1, 2.
const STAGE: Record<string, number> = {
  't-data': 0, 't-model': 1, 't-run': 1,
  'p-test': 0, 'p-alias': 1, 'p-back': 1, 'p-site': 1, 'p-ask': 2, 'p-link': 2, 'p-file': 2, 'p-onnx': 2,
  'c-pr': 0, 'c-ci': 1, 'c-demo': 2, 'c-public': 2, 'c-site': 2,
  'u-app': 0, 'u-page': 0, 'u-llm-demo': 1, 'u-api': 1, 'u-llm-public': 2, 'u-times-app': 2, 'u-times-web': 2,
}
const STEP_S = 0.35 // seconds between two stages; the longest flow is drawn within about 1.4 s
// Where the words of each arrow sit: x, y and the side of the point they start from (c: centred).
type At = [number, number, 'c' | 'l' | 'r']
const LABEL_AT: Record<string, At> = {
  't-data': [g12, RA.y + 9, 'c'],
  't-model': [g12 + 2, RA.y + 59, 'c'],
  'p-test': [484, LANE_GH, 'c'],
  'p-ask': [552, LANE_ASK, 'c'],
  'p-link': [LAPTOP_X - 8, MID_BT, 'r'],
  'p-file': [GUT, (Bm(B.gcs) + RB.y) / 2, 'c'],
  'p-site': [SITE_X + 14, mid(B.mlflow) + 20, 'l'],
  'p-onnx': [BROWSER_X - 8, MID_BT, 'r'],
  'c-demo': [524, LANE_CODE, 'c'],
  'c-public': [(g23 + cx(2) + 30) / 2, LANE_CODE, 'c'],
  'c-site': [(cx(2) + cx(3)) / 2 + 34, LANE_CODE, 'c'],
  'u-app': [LAPTOP_X + 8, MID_BT, 'l'],
  'u-page': [BROWSER_X + 8, MID_BT, 'l'],
  'u-api': [g34, RB.y + 38, 'c'],
  'u-times-app': [g12 + 10, mid(B.laptop) - 23, 'l'],
  'u-times-web': [g23, RB.y + RB.h + 13, 'c'],
}

// ---------- paths ----------
const RADIUS = 9
function pathOf(pts: P[]) {
  let d = `M ${pts[0][0]} ${pts[0][1]}`
  for (let i = 1; i < pts.length; i++) {
    const [x, y] = pts[i]
    if (i === pts.length - 1) {
      d += ` L ${x} ${y}`
      break
    }
    const [px, py] = pts[i - 1]
    const [nx, ny] = pts[i + 1]
    const r = Math.min(RADIUS, Math.hypot(x - px, y - py) / 2, Math.hypot(nx - x, ny - y) / 2)
    const ax = x - Math.sign(x - px) * r, ay = y - Math.sign(y - py) * r
    const bx = x + Math.sign(nx - x) * r, by = y + Math.sign(ny - y) * r
    d += ` L ${ax} ${ay} Q ${x} ${y} ${bx} ${by}`
  }
  return d
}
// an arrowhead at one end of a route, pointing along its run
function headOf(pts: P[], atStart = false) {
  const [a, b] = atStart ? [pts[1], pts[0]] : [pts[pts.length - 2], pts[pts.length - 1]]
  const dx = Math.sign(b[0] - a[0]), dy = Math.sign(b[1] - a[1])
  const L = 10, H = 5.4
  const bx = b[0] - dx * L, by = b[1] - dy * L
  return `M ${b[0]} ${b[1]} L ${bx - dy * H} ${by + dx * H} L ${bx + dy * H} ${by - dx * H} Z`
}
// the dots run between the two arrowheads, never over them
function trimmed(pts: P[], start: number, end: number): P[] {
  const out = pts.map((p) => [...p] as P)
  const cut = (i: number, j: number, by: number) => {
    const [x, y] = out[i], [nx, ny] = out[j]
    const len = Math.hypot(nx - x, ny - y)
    const k = Math.min(by, len - 1) / len
    out[i] = [x + (nx - x) * k, y + (ny - y) * k]
  }
  if (start) cut(0, 1, start)
  if (end) cut(out.length - 1, out.length - 2, end)
  return out
}
const DRAWN = EDGES.map((e) => {
  const pts = ROUTES[e.id]
  return {
    ...e,
    d: pathOf(pts),
    run: pathOf(trimmed(pts, e.back ? 14 : 3, 14)),
    head: headOf(pts),
    tail: e.back ? headOf(pts, true) : '',
    at: LABEL_AT[e.id] as At | undefined,
    crosses: ON_GITHUB.has(e.from) !== ON_GITHUB.has(e.to),
  }
})

// ---------- what is lit ----------
type Sel = { kind: 'flow'; id: FlowId } | { kind: 'node'; id: NodeId } | { kind: 'wif' } | null
const sel = ref<Sel>(null)
watch(clicks, () => (sel.value = null))
onSlideLeave(() => (sel.value = null))

// the flow the click shows (none at click 0)
const clickFlow = computed<FlowId | null>(() => FLOWS.find((f) => f.n === clicks.value)?.id ?? null)
// the flow that is lit as a whole: the click's, or the one a reader picked
const litFlow = computed<FlowId | null>(() => {
  const s = sel.value
  if (s?.kind === 'flow') return s.id
  return s ? null : clickFlow.value
})
// flows drawn on the map: those told so far, or all of them once a reader picks something
const drawn = (f: FlowId) => !!sel.value || FLOWS.find((x) => x.id === f)!.n <= clicks.value
const edgeOn = (e: Edge) => {
  if (overview.value) return true
  const s = sel.value
  if (s?.kind === 'node') return e.from === s.id || e.to === s.id
  if (s?.kind === 'wif') return false
  return e.flow === litFlow.value
}
const litEdges = computed(() => DRAWN.filter((e) => edgeOn(e)))
// the sign-in line: lit when a lit arrow crosses it, or when a reader picks it
const wifLit = computed(() => sel.value?.kind === 'wif' || litEdges.value.some((e) => e.crosses))
const anyLit = computed(() => litEdges.value.length > 0 || sel.value?.kind === 'wif')
const nodeState = (n: NodeId) => {
  const s = sel.value
  if (s?.kind === 'node' && s.id === n) return 'picked'
  // the jobs that sign in to Google Cloud: not CI, which needs no Google sign-in
  if (s?.kind === 'wif') return n === 'deploy' || n === 'gate' || n === 'rollback' ? 'lit' : 'dim'
  if (overview.value || !anyLit.value) return 'rest'
  return litEdges.value.some((e) => e.from === n || e.to === n) ? 'lit' : 'dim'
}
// the flows a reader has seen lit, so the legend shows what is left to see
const seen = ref<Set<FlowId>>(new Set())
watch(litFlow, (f) => f && !seen.value.has(f) && (seen.value = new Set([...seen.value, f])), { immediate: true })
// the legend: done (told before, or seen), now (lit: the red "you are here"), todo (to come in the
// talk); after a reader's pick, the flows not seen yet are available (rest)
const legendState = (f: (typeof FLOWS)[number]) => {
  const s = sel.value
  if (s?.kind === 'flow') return s.id === f.id ? 'now' : seen.value.has(f.id) ? 'done' : 'rest'
  if (s) return 'rest'
  if (overview.value) return 'done'
  if (f.n === clicks.value) return 'now'
  return f.n < clicks.value ? 'done' : 'todo'
}
// a lit flow draws stage by stage; a part's arrows all at once
const delayOf = (e: Edge) => (litFlow.value && !overview.value && edgeOn(e) ? `${(STAGE[e.id] ?? 0) * STEP_S}s` : '0s')
// the caption: the part, the sign-in, the flow, or the opening line
const caption = computed(() => {
  const s = sel.value
  if (s?.kind === 'node') return { tag: NODES[s.id].title, text: NODES[s.id].card }
  if (s?.kind === 'wif') return { tag: WIF.tag, text: WIF.card }
  if (overview.value) return { tag: '', text: OVERVIEW }
  const f = FLOWS.find((x) => x.id === litFlow.value)
  return { tag: '', text: f ? f.caption : INTRO }
})
// the words on the lit arrows, one label per place: two arrows of one connection (the laptop link
// carries the model link and the masked text) share their place, and their words join
type Spot = { key: string; x: number; y: number; side: 'c' | 'l' | 'r'; ids: string[] }
const SPOTS: Spot[] = []
for (const e of DRAWN) {
  if (!e.label || !e.at) continue
  const key = `${e.at[0]},${e.at[1]}`
  const spot = SPOTS.find((x) => x.key === key)
  if (spot) spot.ids.push(e.id)
  else SPOTS.push({ key, x: e.at[0], y: e.at[1], side: e.at[2], ids: [e.id] })
}
const lastText = new Map<string, string>()
const spotText = (spot: Spot) => {
  const lit = DRAWN.filter((e) => spot.ids.includes(e.id) && edgeOn(e))
  const text = [...new Set(lit.map((e) => e.label))].join(', ')
  if (text) lastText.set(spot.key, text)
  return { on: !!text, text: text || lastText.get(spot.key) || '', d: lit.length ? delayOf(lit[0]) : '0s' }
}
const promoting = computed(() => overview.value || litFlow.value === 'promote')
const asking = computed(() => overview.value || litFlow.value === 'ask')
// the registry label matters while a model is promoted, or when a reader looks at MLflow
const chipOn = computed(() => promoting.value || (sel.value?.kind === 'node' && sel.value.id === 'mlflow'))

// ---------- picking (online) ----------
function pick(next: Exclude<Sel, null>, ev?: MouseEvent) {
  const s = sel.value
  const same = !!s && s.kind === next.kind && (s.kind === 'wif' || (s as { id: string }).id === (next as { id: string }).id)
  sel.value = same ? null : next
  // a mouse click gives the keys back to the deck; a key press keeps the focus where it is
  if (ev && ev.detail > 0) (ev.currentTarget as HTMLElement | null)?.blur()
}
function clear(ev?: MouseEvent) {
  sel.value = null
  ;(ev?.currentTarget as HTMLElement | null)?.blur()
}
function onKey(ev: KeyboardEvent) {
  if (ev.key === 'Escape') {
    sel.value = null
    ;(ev.currentTarget as HTMLElement | null)?.blur()
  }
}
// a click anywhere else on the page clears a pick (the map itself lets clicks through)
function clearOutside(ev: MouseEvent) {
  const t = ev.target as Element | null
  if (!t?.closest?.('.arch button')) sel.value = null
}
watch(sel, (s, o) => {
  if (typeof window === 'undefined') return
  if (s && !o) window.addEventListener('click', clearOutside)
  if (!s && o) window.removeEventListener('click', clearOutside)
})
onBeforeUnmount(() => typeof window !== 'undefined' && window.removeEventListener('click', clearOutside))
const pressed = (kind: string, id?: string) => {
  const s = sel.value
  return !!s && s.kind === kind && (!id || (s as { id: string }).id === id)
}
const reduced = typeof window !== 'undefined' && typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches
const moving = computed(() => live.value && !reduced)
const tab = computed(() => (live.value ? 0 : -1))
</script>

<template>
  <div class="arch" :class="{ still: !live }">
    <!-- the legend and the caption -->
    <div class="bar">
      <div class="legend" role="group" aria-label="The four flows">
        <button
          v-for="f in FLOWS"
          :key="f.id"
          type="button"
          :tabindex="tab"
          class="flow"
          :class="legendState(f)"
          :aria-pressed="pressed('flow', f.id)"
          :aria-label="`Flow ${f.n}, ${f.name}`"
          @click="pick({ kind: 'flow', id: f.id }, $event)"
          @keydown="onKey"
        >
          <span class="num mono">{{ f.n }}</span>
          <span class="name">{{ f.name }}</span>
        </button>
      </div>
      <p class="caption" aria-live="polite">
        <span v-if="caption.tag" class="ctag mono">{{ caption.tag }}</span>
        <span>{{ caption.text }}</span>
        <button v-if="sel" type="button" :tabindex="tab" class="clear" aria-label="Clear the selection" @click="clear($event)" @keydown="onKey">{{ CLEAR }}</button>
      </p>
    </div>

    <!-- the bands -->
    <div class="band-name eyebrow" :style="{ top: GH.y + GH.h / 2 + 'px' }">{{ ZONES.github }}</div>
    <div class="band-name eyebrow" :style="{ top: RA.y + RA.h / 2 + 'px' }">{{ ZONES.cloud }}</div>
    <div class="band-name eyebrow" :style="{ top: BT.y + BT.h / 2 + 'px' }">{{ ZONES.device }}</div>
    <div class="cloud-wash" :style="{ top: WIF_Y + 'px', height: RB.y + RB.h + 8 - WIF_Y + 'px' }" />

    <!-- the arrows -->
    <svg class="wires" width="1280" height="720" viewBox="0 0 1280 720" aria-hidden="true">
      <line x1="72" :y1="WIF_Y" x2="1000" :y2="WIF_Y" class="wif-rule" :class="{ on: wifLit }" />
      <g v-for="e in DRAWN" :key="e.id" class="edge" :class="{ shown: drawn(e.flow), on: edgeOn(e), human: e.human, ask: e.flow === 'ask' }" :style="{ '--d': delayOf(e) }">
        <path :d="e.d" class="base" :pathLength="e.human ? undefined : 1" />
        <path :d="e.head" class="head" />
        <path v-if="e.tail" :d="e.tail" class="head" />
        <path v-if="moving && edgeOn(e) && !e.human" :d="e.run" class="dots" />
      </g>
    </svg>

    <!-- the sign-in from GitHub to the cloud, on its line -->
    <button
      type="button"
      :tabindex="tab"
      class="wif"
      :class="{ on: wifLit, picked: pressed('wif') }"
      :style="{ top: WIF_Y + 'px' }"
      :aria-pressed="pressed('wif')"
      :aria-label="`${WIF.name}, ${WIF.line}`"
      @click="pick({ kind: 'wif' }, $event)"
      @keydown="onKey"
    >
      <span class="wif-name">{{ WIF.name }}</span>
      <span class="wif-line">{{ WIF.line }}</span>
    </button>

    <!-- the parts -->
    <button
      v-for="(n, i) in ORDER"
      :key="n"
      type="button"
      :tabindex="tab"
      class="part"
      :class="[nodeState(n), 'p-' + n]"
      :style="{ left: B[n].x + 'px', top: B[n].y + 'px', width: B[n].w + 'px', height: B[n].h + 'px', '--i': i }"
      :aria-pressed="pressed('node', n)"
      :aria-label="`${NODES[n].title}, ${NODES[n].sub}`"
      @click="pick({ kind: 'node', id: n }, $event)"
      @keydown="onKey"
    >
      <span v-if="n === 'rollback'" class="sub">{{ NODES[n].title }}, {{ NODES[n].sub }}</span>
      <template v-else>
        <span class="title">{{ NODES[n].title }}<span v-if="NODES[n].chip" class="chip mono" :class="{ on: chipOn }">{{ NODES[n].chip }}</span></span>
        <span class="sub">{{ NODES[n].sub }}</span>
      </template>
      <span v-if="n === 'laptop' || n === 'browser'" class="check" :class="{ on: promoting }">
        <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><path d="M2 7.6l3.3 3.2L12.2 3.4" /></svg>
        {{ CHECKED }}
      </span>
    </button>

    <!-- the words on the lit arrows -->
    <template v-for="spot in SPOTS" :key="spot.key">
      <span class="elabel" :class="[{ on: spotText(spot).on }, spot.side]" :style="{ left: spot.x + 'px', top: spot.y + 'px', '--d': spotText(spot).d }">{{ spotText(spot).text }}</span>
    </template>

    <!-- on the device: what stays and what is sent -->
    <div class="stay" :class="{ on: asking }" :style="{ left: COL[1] + 120 + 'px', top: BT.y + 'px', width: COL[2] + W - COL[1] - 120 + 'px', height: BT.h + 'px' }">
      <span class="eyebrow">{{ EXAMPLE.stay }}</span>
      <span class="swap">
        <span class="real">{{ EXAMPLE.value }}</span>
        <span class="word">{{ EXAMPLE.stays }}</span>
        <span class="ph">{{ EXAMPLE.placeholder }}</span>
        <span class="word">{{ EXAMPLE.sent }}</span>
      </span>
    </div>
  </div>
</template>

<style scoped>
.arch {
  position: absolute;
  inset: 0;
  pointer-events: none;
}
button {
  font: inherit;
  margin: 0;
}
.arch button {
  pointer-events: auto;
}
.arch.still button {
  pointer-events: none;
}
.mono {
  font-family: var(--mono);
}

/* ---------- the legend and the caption ---------- */
.bar {
  position: absolute;
  left: 72px;
  right: 72px;
  top: 152px;
  height: 54px;
  display: flex;
  align-items: center;
  gap: 26px;
}
.legend {
  display: flex;
  gap: 8px;
  flex: none;
}
.flow {
  display: inline-flex;
  align-items: center;
  gap: 9px;
  height: 38px;
  padding: 0 14px 0 6px;
  border-radius: 19px;
  border: 1px solid var(--hair);
  background: var(--card);
  font-family: var(--sans);
  font-size: 18px;
  color: var(--muted-2);
  cursor: pointer;
  transition:
    border-color var(--t-fast) var(--ease),
    color var(--t-fast) var(--ease);
}
.flow .num {
  display: grid;
  place-items: center;
  width: 26px;
  height: 26px;
  border-radius: 50%;
  font-size: 14px;
  color: var(--muted-2);
  border: 1.2px solid rgba(22, 22, 22, 0.32);
  background: var(--paper);
  transition:
    background-color var(--t-fast) var(--ease),
    border-color var(--t-fast) var(--ease),
    color var(--t-fast) var(--ease),
    box-shadow var(--t-fast) var(--ease);
}
.flow.done,
.flow.rest {
  color: var(--ink);
}
.flow.done .num {
  background: var(--ink);
  border-color: var(--ink);
  color: var(--paper);
}
.flow.rest .num {
  color: var(--ink);
  border-color: var(--ink);
}
.flow.now {
  color: var(--ink);
  border-color: var(--ink);
}
/* the one "you are here" marker */
.flow.now .num {
  background: var(--red);
  border-color: var(--red);
  color: #fff;
  box-shadow: 0 0 0 5px var(--red-soft);
}
.flow:hover,
.part:hover,
.wif:hover,
.clear:hover {
  border-color: rgba(22, 22, 22, 0.55);
}
.flow:focus-visible,
.part:focus-visible,
.wif:focus-visible,
.clear:focus-visible {
  outline: 2px solid var(--ink);
  outline-offset: 3px;
}
.caption {
  flex: 1;
  min-width: 0;
  font-size: 19px;
  line-height: 1.3;
  color: var(--ink);
}
.ctag {
  margin-right: 10px;
  font-size: 13px;
  letter-spacing: 0.12em;
  text-transform: uppercase;
  color: var(--muted-2);
}
.clear {
  margin-left: 10px;
  padding: 1px 10px 2px;
  border: 1px solid var(--hair);
  border-radius: 12px;
  background: var(--card);
  font-family: var(--sans);
  font-size: 15px;
  line-height: 1.3;
  color: var(--ink);
  cursor: pointer;
  vertical-align: 2px;
}

/* ---------- the bands ---------- */
.band-name {
  position: absolute;
  left: 72px;
  width: 74px;
  transform: translateY(-50%);
  line-height: 1.4;
  color: var(--ink);
}
.cloud-wash {
  position: absolute;
  left: 64px;
  right: 64px;
  background: rgba(22, 22, 22, 0.028);
  border-radius: 0 0 10px 10px;
}
/* the sign-in note sits on its line, at its right end */
.wif {
  position: absolute;
  right: 72px;
  transform: translateY(-50%);
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  padding: 4px 10px 5px;
  border: 1px dashed rgba(22, 22, 22, 0.4);
  border-radius: 6px;
  background: var(--paper);
  font-family: var(--sans);
  text-align: left;
  cursor: pointer;
  transition:
    border-color var(--t-fast) var(--ease),
    box-shadow var(--t-fast) var(--ease);
}
.wif-name {
  font-size: 16px;
  line-height: 1.2;
  color: var(--ink);
}
.wif-line {
  font-size: 15px;
  line-height: 1.2;
  color: var(--muted);
}
.wif.on {
  border-color: var(--ink);
}
.wif.picked {
  box-shadow: 0 0 0 1px var(--ink);
}

/* ---------- the arrows ---------- */
.wires {
  position: absolute;
  left: 0;
  top: 0;
  overflow: visible;
  pointer-events: none;
}
.wif-rule {
  stroke: rgba(22, 22, 22, 0.32);
  stroke-width: 1;
  stroke-dasharray: 4 5;
  transition: stroke var(--t-fast) var(--ease);
}
.wif-rule.on {
  stroke: var(--ink);
}
.edge .base {
  fill: none;
  opacity: 0;
  stroke: rgba(22, 22, 22, 0.15);
  stroke-width: 1.5;
  stroke-linecap: round;
  stroke-linejoin: round;
  stroke-dasharray: 1;
  stroke-dashoffset: 1;
  transition:
    stroke-dashoffset 0.5s var(--ease-out),
    stroke var(--t-fast) var(--ease),
    stroke-width var(--t-fast) var(--ease);
}
.edge.shown .base,
.edge.on .base {
  opacity: 1;
  stroke-dashoffset: 0;
}
.edge.on .base {
  stroke: var(--ink);
  stroke-width: 2;
  transition-delay: var(--d, 0s);
}
/* arrowheads only on the lit flow: the quiet lines are the map */
.edge .head {
  fill: var(--ink);
  opacity: 0;
  transition: opacity var(--t-fast) var(--ease);
}
.edge.on .head {
  opacity: 1;
  transition-delay: calc(var(--d, 0s) + 0.2s);
}
/* a step a person starts: dashed, it fades in instead of drawing */
.edge.human .base {
  stroke-dasharray: 4 4;
  stroke-dashoffset: 0;
  opacity: 0;
  transition:
    opacity var(--t-mid) var(--ease),
    stroke var(--t-fast) var(--ease);
}
.edge.human.shown .base,
.edge.human.on .base {
  opacity: 1;
}
/* the moving dots: a dashed copy of the lit route whose dashes travel, after the line is drawn */
.dots {
  fill: none;
  stroke: var(--ink);
  stroke-width: 5;
  stroke-linecap: round;
  stroke-dasharray: 0 28;
  animation:
    dots-in 0.4s var(--ease) calc(0.3s + var(--d, 0s)) both,
    march 1.2s linear infinite;
}
/* in the request flow, what travels looks like a placeholder chip */
.ask .dots {
  stroke-width: 6;
  stroke-linecap: butt;
  stroke-dasharray: 10 22;
  animation:
    dots-in 0.4s var(--ease) calc(0.3s + var(--d, 0s)) both,
    march-ph 1.4s linear infinite;
}
@keyframes dots-in {
  from {
    opacity: 0;
  }
  to {
    opacity: 1;
  }
}
@keyframes march {
  from {
    stroke-dashoffset: 28;
  }
  to {
    stroke-dashoffset: 0;
  }
}
@keyframes march-ph {
  from {
    stroke-dashoffset: 32;
  }
  to {
    stroke-dashoffset: 0;
  }
}

/* ---------- the parts ---------- */
@keyframes part-in {
  from {
    opacity: 0;
    transform: translateY(8px);
  }
}
.part {
  position: absolute;
  display: flex;
  flex-direction: column;
  justify-content: center;
  align-items: flex-start;
  gap: 1px;
  padding: 0 12px;
  text-align: left;
  background: var(--card);
  border: 1px solid var(--hair);
  border-radius: 8px;
  box-shadow:
    0 1px 0 rgba(22, 22, 22, 0.04),
    0 12px 24px -20px rgba(22, 22, 22, 0.4);
  font-family: var(--sans);
  color: var(--ink);
  cursor: pointer;
  animation: part-in 0.5s var(--ease-out) both;
  animation-delay: calc(0.25s + var(--i) * 0.035s);
  transition:
    opacity var(--t-mid) var(--ease),
    background-color var(--t-mid) var(--ease),
    color var(--t-mid) var(--ease),
    border-color var(--t-fast) var(--ease),
    box-shadow var(--t-fast) var(--ease);
}
.part .title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 19px;
  font-weight: 500;
  line-height: 1.15;
  white-space: nowrap;
}
.part .sub {
  font-size: 18px;
  line-height: 1.25;
  color: var(--muted-2);
  white-space: nowrap;
}
.part .chip {
  font-size: 15px;
  font-weight: 400;
  line-height: 1;
  color: var(--ink);
  background: var(--ui);
  border: 1px solid var(--hair);
  border-radius: 4px;
  padding: 3px 6px 4px;
  opacity: 0;
  transform: scale(0.9);
  transition:
    opacity var(--t-mid) var(--ease),
    transform var(--t-mid) var(--ease-out);
}
.part .chip.on {
  opacity: 1;
  transform: none;
}
.part.dim {
  opacity: 0.3;
}
.part.lit {
  border-color: rgba(22, 22, 22, 0.55);
}
.part.picked {
  border-color: var(--ink);
  box-shadow:
    0 0 0 1px var(--ink),
    0 12px 24px -20px rgba(22, 22, 22, 0.4);
}
/* Gemini and Sentry: two half-height cards, name and role on one line */
.p-gemini,
.p-sentry {
  flex-direction: row;
  align-items: baseline;
  justify-content: flex-start;
  gap: 10px;
  padding-top: 1px;
}
/* rollback: a small step that a person starts */
.p-rollback {
  flex-direction: row;
  align-items: center;
  justify-content: center;
  padding: 0 8px;
  border-style: dashed;
  border-color: rgba(22, 22, 22, 0.45);
  box-shadow: none;
}
.p-rollback .sub {
  font-size: 16px;
  color: var(--ink);
}
/* the two parts on the device: the line that real values do not cross */
.p-laptop,
.p-browser {
  border: 1.5px solid var(--ink);
}
.check {
  display: flex;
  align-items: center;
  gap: 5px;
  height: 0;
  margin-top: 0;
  overflow: hidden;
  font-size: 16px;
  line-height: 1.2;
  color: var(--ink);
  opacity: 0;
  transition:
    opacity var(--t-mid) var(--ease),
    height var(--t-mid) var(--ease),
    margin-top var(--t-mid) var(--ease);
}
.check.on {
  height: 20px;
  margin-top: 3px;
  opacity: 1;
  transition-delay: 0.75s; /* once the file has reached the device */
}
.check svg path {
  fill: none;
  stroke: var(--ink);
  stroke-width: 2;
  stroke-linecap: round;
  stroke-linejoin: round;
}

/* ---------- words on the arrows ---------- */
.elabel {
  position: absolute;
  transform: translate(-50%, -50%);
  padding: 1px 5px 2px;
  border-radius: 4px;
  background: var(--paper);
  font-size: 18px;
  line-height: 1.25;
  color: var(--ink);
  white-space: nowrap;
  opacity: 0;
  pointer-events: none;
  transition: opacity var(--t-fast) var(--ease);
}
.elabel.l {
  transform: translate(0, -50%);
}
.elabel.r {
  transform: translate(-100%, -50%);
}
.elabel.on {
  opacity: 1;
  transition-delay: calc(0.15s + var(--d, 0s));
}

/* ---------- on the device ---------- */
.stay {
  position: absolute;
  display: flex;
  flex-direction: column;
  justify-content: center;
  align-items: center;
  gap: 7px;
  pointer-events: none;
}
.stay .eyebrow {
  color: var(--ink);
}
.swap {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 18px;
  opacity: 0;
  transform: translateY(4px);
  transition:
    opacity var(--t-mid) var(--ease),
    transform var(--t-slow) var(--ease-out);
}
.stay.on .swap {
  opacity: 1;
  transform: none;
}
.swap .real {
  color: var(--red);
}
.swap .word {
  color: var(--muted);
}
.swap .ph {
  margin-left: 6px;
  font-family: var(--mono);
  font-size: 15px;
  color: var(--paper);
  background: var(--ink);
  border-radius: 3px;
  padding: 1px 6px 2px;
}

/* ---------- reduced motion ---------- */
@media (prefers-reduced-motion: reduce) {
  .part {
    animation-name: fade-in;
    animation-duration: 0.2s;
    animation-delay: 0s;
  }
  .edge .base,
  .edge.human .base {
    stroke-dashoffset: 0;
    opacity: 0;
    transition:
      opacity 0.2s linear,
      stroke 0.2s linear;
  }
  .edge.shown .base,
  .edge.on .base {
    opacity: 1;
  }
  .edge.on .base,
  .edge.on .head,
  .elabel.on,
  .check.on {
    transition-delay: 0s;
  }
  .swap,
  .check,
  .part .chip {
    transform: none;
    transition: opacity 0.2s linear;
  }
}
</style>
