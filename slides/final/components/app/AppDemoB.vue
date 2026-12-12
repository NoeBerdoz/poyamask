<script setup lang="ts">
// Demo slide B: our web app (https://poyamask.web.app), replayed in a browser window.
//   0  the app alone, nothing framed
//   1  the frame comes in on the address: it runs in desktop and mobile browsers
//   2  a prompt with a made-up name and AVS number is typed, framed while it is typed, and sent;
//      the frame follows the message
//   3  the app finds both on the device (the name by our model, the number by a rule) and
//      replaces them with placeholders; only this text goes to the cloud AI
//   4  the answer comes back with placeholders; the browser puts the real values back
//   5  the Pilot: the model engine's memory, measured live
//   6  thumbs down: the app asks what went wrong, with its reasons; the comment is masked in the
//      browser before the preview, and the browser version says that it saves nothing
// One ink frame follows the action from click to click, with a short label in plain words: the
// only text on the slide that is not the app's own. It is measured on the page as it moves, so it
// keeps hold of what it frames. It lives over the whole window, so it can reach the address bar.
// Each click starts at once and tweens (lib/beats.ts); going back or jumping lands on the end
// state of the click; print and the PDF show the end of each click.
// The page is laid out at 1031 x 411 and scaled to 1.1, as on the current demo slide.
// Use: <AppDemoB /> in a page with clicks: 6; <AppDemoB :cpu="true" /> draws the old CPU card.
// Texts: ./sim.ts and ./sim-b.ts. Memory: data/web-memory.ts. The site: data/web.ts.
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useBeats, linear, inOutCubic, outCubic, type Channels, type Seg } from '../lib/beats'
import AppBrowser from './AppBrowser.vue'
import AppSide from './AppSide.vue'
import AppChatB from './AppChatB.vue'
import AppPanelB from './AppPanelB.vue'
import { SITE } from '../../data/web'
import { ANSWER, PROMPT, PROMPT_TEXT, clamp01, stagger } from './sim'
import { COMMENT, COMMENT_TEXT, CPU, MEMORY, PRIVACY, REASONS, REASON_PICKED, SHOW_CPU, TRAIL, VALUES_B } from './sim-b'

const props = withDefaults(defineProps<{ cpu?: boolean }>(), { cpu: SHOW_CPU })

// ---------- clicks ----------

const REST: Channels = {
  typed: 0, spress: 0, sent: 0, stage: 0, scan: 0, found: 0, mask: 0, bot: 0, answer: 0, restore: 0,
  asSent: 0, trail: 0, actions: 0, down: 0, fb: 0, pick: 0, ctyped: 0, prev: 0, scroll: 0, focus: 0,
}
function target(n: number): Channels {
  const c = { ...REST }
  if (n >= 1) Object.assign(c, { focus: 1 })
  if (n >= 2) Object.assign(c, { typed: 1, sent: 1, stage: 1, scan: 1, focus: 3 })
  if (n >= 3) Object.assign(c, { found: 1, stage: 3, mask: 1, bot: 1, asSent: 1, trail: 3, focus: 4 })
  if (n >= 4) Object.assign(c, { stage: 0, answer: 1, restore: 1, asSent: 0, trail: 4, actions: 1, focus: 5 })
  if (n >= 5) Object.assign(c, { focus: 6 })
  if (n >= 6) Object.assign(c, { down: 1, fb: 1, pick: 1, ctyped: 1, prev: 1, scroll: 1, focus: 7 })
  return c
}
const at = (k: string, to: number, start: number, dur = 0, ease = linear): Seg => ({ k, to, at: start, dur, ease })
const beats: Record<number, Seg[]> = {
  // The frame comes in on the address bar
  1: [at('focus', 1, 0, 420, outCubic)],
  // Type and send: the frame moves to the prompt as the first letters appear, holds it while
  // it is typed, then follows the message
  2: [
    at('focus', 2, 0, 420, inOutCubic),
    at('typed', 1, 0, 1500),
    at('spress', 1, 1500, 80),
    at('spress', 0, 1600, 240),
    at('sent', 1, 1580, 460, linear),
    at('stage', 1, 1580),
    at('focus', 3, 1580, 560, inOutCubic),
    at('scan', 1, 1800, 560, inOutCubic),
  ],
  // Find, then replace and send: red values, the Masking panel, then the placeholders
  3: [
    at('found', 1, 0, 450),
    at('focus', 4, 0, 520, inOutCubic),
    at('trail', 1, 200, 300, outCubic),
    at('stage', 2, 700),
    at('mask', 1, 700, 760),
    at('trail', 2, 950, 260, outCubic),
    at('asSent', 1, 1100, 380, inOutCubic),
    at('trail', 3, 1450, 260, outCubic),
    at('stage', 3, 1500),
    at('bot', 1, 1500, 420, inOutCubic),
  ],
  // The answer: placeholders first, then the real values come back in the browser
  4: [
    at('answer', 1, 0, 420, linear),
    at('asSent', 0, 0, 340, inOutCubic),
    at('stage', 4, 0),
    at('focus', 5, 0, 520, inOutCubic),
    at('restore', 1, 380, 1200),
    at('trail', 4, 1450, 300, outCubic),
    at('stage', 0, 1600),
    at('actions', 1, 1500, 300, outCubic),
  ],
  // The Pilot: the frame moves to the memory card
  5: [at('focus', 6, 0, 560, inOutCubic)],
  // Thumbs down: the form opens, a reason is ticked, the comment is typed and masked
  6: [
    at('down', 1, 0, 260, linear),
    at('fb', 1, 120, 520, inOutCubic),
    at('scroll', 1, 120, 560, inOutCubic),
    at('focus', 7, 160, 560, inOutCubic),
    at('pick', 1, 700, 260, linear),
    at('ctyped', 1, 900, 800, linear),
    at('prev', 1, 1800, 320, outCubic),
  ],
}
const { ch, fade } = useBeats({ target, beats })

// ---------- what the app shows at this moment ----------

const N = VALUES_B.length

const chat = computed(() => {
  const sent = ch.sent > 0.001
  const stage = Math.round(ch.stage)
  const typed = sent ? '' : PROMPT_TEXT.slice(0, Math.round(ch.typed * PROMPT_TEXT.length))
  const rBubble = clamp01(ch.restore / 0.45)
  const rAnswer = clamp01((ch.restore - 0.4) / 0.6)
  const comment = COMMENT_TEXT.slice(0, Math.round(ch.ctyped * COMMENT_TEXT.length))
  return {
    hero: 1 - clamp01(ch.sent / 0.35),
    turn: outCubic(clamp01((ch.sent - 0.25) / 0.75)),
    prompt: PROMPT,
    bubbleCells: VALUES_B.map((_, i) => ({ f: stagger(ch.found, i, N), m: stagger(ch.mask, i, N), r: stagger(rBubble, i, N) })),
    scan: ch.scan,
    trail: ch.trail,
    trailTexts: TRAIL,
    asSent: ch.asSent,
    bot: ch.bot,
    waiting: 1 - clamp01(ch.answer / 0.4),
    answer: clamp01((ch.answer - 0.3) / 0.7),
    answerParts: ANSWER,
    answerCells: VALUES_B.map((_, i) => ({ f: 0, m: 0, r: stagger(rAnswer, i, N) })),
    note: clamp01((ch.restore - 0.85) / 0.15),
    actions: ch.actions,
    down: ch.down,
    fb: ch.fb,
    reasons: REASONS,
    picked: REASON_PICKED,
    pick: ch.pick,
    comment,
    commentCaret: ch.ctyped > 0 && ch.ctyped < 1,
    privacy: PRIVACY,
    prev: ch.prev,
    commentParts: COMMENT,
    scroll: ch.scroll,
    typed,
    caret: !sent && ch.typed > 0 && ch.typed < 1,
    send: { busy: stage > 0, enabled: stage === 0 && typed.length > 0, press: ch.spress },
  }
})

const panel = computed(() => ({
  rows: VALUES_B.map((val, i) => ({ val, show: stagger(ch.found, i, N), chip: stagger(ch.mask, i, N) })),
  empty: ch.found < 0.02,
  how: clamp01(ch.found * 2 - 1),
  byModel: VALUES_B.filter((v) => v.by === 'model').length,
  byRule: VALUES_B.filter((v) => v.by === 'rule').length,
  cpu: props.cpu,
  cpuCard: CPU,
  memCard: MEMORY,
}))

// ---------- the frame that follows the action ----------

// Where the frame goes at each click, and its label: on the frame's edge, where it hides nothing
// the room must read. A target is a data-focus name in the app, or a selector (the address field
// of the browser bar). Stop 0 frames nothing: the opening shows the app alone, and click 1
// fades the frame in on the address. The prompt being typed has no label: its own words are
// inside the frame. Click 4 has no label: the app's own line, "Values put back on this
// device", is inside the frame.
type Tab = 'top-left' | 'top-right' | 'bottom-left' | 'bottom-right' | 'side-right'
type Stop = { on: string[]; label: string; tab: Tab }
const STOPS: Stop[] = [
  { on: [], label: '', tab: 'top-right' },
  { on: ['.br-address'], label: 'Our app, in desktop and mobile browsers', tab: 'side-right' },
  { on: ['composer'], label: '', tab: 'top-right' },
  { on: ['bubble'], label: 'A made-up name and AVS number', tab: 'top-right' },
  { on: ['masking'], label: 'Found and masked on this device', tab: 'bottom-left' },
  { on: ['who', 'answer'], label: '', tab: 'top-right' },
  { on: ['memory'], label: 'Measured live', tab: 'top-left' },
  { on: ['feedback'], label: 'Comment masked here, not saved', tab: 'top-right' },
]
const PAD = 7 // the frame's distance from what it frames, in slide pixels
const INSET = 3 // a frame on the page stays this far inside the window's page area

const root = ref<HTMLElement | null>(null)
type Box = { x: number; y: number; w: number; h: number }
function boxOf(names: string[]): Box | null {
  const el = root.value
  if (!el) return null
  const r0 = el.getBoundingClientRect()
  if (!r0.width) return null
  const k = el.offsetWidth / r0.width // screen pixels to slide pixels
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity
  let lim: DOMRect | null = null
  for (const name of names) {
    const node = el.querySelector(name.startsWith('.') ? name : `[data-focus="${name}"]`)
    if (!node) continue
    const r = node.getBoundingClientRect()
    // what sits in a scrolled column is framed only where it shows
    const clip = node.closest('[data-clip]')?.getBoundingClientRect()
    const pad = PAD / k
    const top = clip ? Math.max(r.top, clip.top + pad + 1) : r.top
    const bottom = clip ? Math.min(r.bottom, clip.bottom - pad - 1) : r.bottom
    x0 = Math.min(x0, (r.left - r0.left) * k)
    y0 = Math.min(y0, (top - r0.top) * k)
    x1 = Math.max(x1, (r.right - r0.left) * k)
    y1 = Math.max(y1, (bottom - r0.top) * k)
    lim = node.closest('.br-view')?.getBoundingClientRect() ?? lim
  }
  if (x0 === Infinity) return null
  // a frame on the page stays inside the page area, under the browser bar
  const L = lim
    ? { x0: (lim.left - r0.left) * k + INSET, y0: (lim.top - r0.top) * k + INSET, x1: (lim.right - r0.left) * k - INSET, y1: (lim.bottom - r0.top) * k - INSET }
    : { x0: 0, y0: 0, x1: Infinity, y1: Infinity }
  const x = Math.max(L.x0, x0 - PAD)
  const y = Math.max(L.y0, y0 - PAD)
  return { x, y, w: Math.min(L.x1, x1 + PAD) - x, h: Math.min(L.y1, y1 + PAD) - y }
}
const frame = ref<{ box: Box; label: string; tab: Tab; o: number; fo: number } | null>(null)
let raf = 0
function follow() {
  const f = Math.max(0, Math.min(STOPS.length - 1, ch.focus))
  if (f < 1) {
    // the frame comes in on the first stop: it fades in and closes in from a little wider
    const b = boxOf(STOPS[1].on)
    const g = 12 * (1 - f)
    frame.value = b && f > 0.001
      ? { box: { x: b.x - g, y: b.y - g, w: b.w + 2 * g, h: b.h + 2 * g }, label: STOPS[1].label, tab: STOPS[1].tab, o: f, fo: f }
      : null
    raf = requestAnimationFrame(follow)
    return
  }
  const i = Math.floor(f)
  const j = Math.min(STOPS.length - 1, i + 1)
  const t = f - i
  const a = boxOf(STOPS[i].on)
  const b = boxOf(STOPS[j].on)
  if (a && b) {
    const mix = (p: number, q: number) => p + (q - p) * t
    const near = t < 0.5 ? STOPS[i] : STOPS[j]
    frame.value = {
      box: { x: mix(a.x, b.x), y: mix(a.y, b.y), w: mix(a.w, b.w), h: mix(a.h, b.h) },
      label: near.label,
      tab: near.tab,
      o: Math.min(1, Math.abs(t - 0.5) * 2.4),
      fo: 1,
    }
  }
  raf = requestAnimationFrame(follow)
}
onMounted(() => {
  raf = requestAnimationFrame(follow)
})
onBeforeUnmount(() => cancelAnimationFrame(raf))
const frameStyle = computed(() => {
  const b = frame.value?.box
  return b ? { transform: `translate(${b.x.toFixed(1)}px, ${b.y.toFixed(1)}px)`, width: `${b.w.toFixed(1)}px`, height: `${b.h.toFixed(1)}px`, opacity: frame.value?.fo ?? 1 } : { display: 'none' }
})
</script>

<template>
  <div ref="root" class="bd-demo" :style="{ opacity: fade }">
    <AppBrowser :host="SITE.host" :w="1031" :h="411" :scale="1.1">
      <div class="bd-app">
        <AppSide />
        <AppChatB :v="chat" />
        <AppPanelB :v="panel" />
      </div>
    </AppBrowser>
    <div v-if="frame" class="bd-frame" :style="frameStyle" aria-hidden="true">
      <span v-if="frame.label" class="bd-tab" :class="frame.tab.split('-').map((c) => 'bd-' + c)" :style="{ opacity: frame.o }">{{ frame.label }}</span>
    </div>
  </div>
</template>

<style scoped>
.bd-demo {
  position: relative;
  margin-top: 18px;
}
.bd-app {
  position: absolute;
  inset: 0;
  display: grid;
  grid-template-columns: 156px minmax(0, 1fr) 300px;
  font-family: var(--sans);
  font-size: 16px;
  line-height: 1.4;
  color: var(--ink);
  text-align: left;
}
/* the frame: an ink outline around what the speaker talks about, and its label on its edge */
.bd-frame {
  position: absolute;
  left: 0;
  top: 0;
  z-index: 5;
  box-sizing: border-box;
  border: 2px solid var(--ink);
  border-radius: 12px;
  pointer-events: none;
}
/* the label hangs on the frame's edge like a folder tab: sans, not mono, so it never reads as a
   placeholder chip */
.bd-tab {
  position: absolute;
  display: inline-flex;
  align-items: center;
  height: 30px;
  padding: 0 12px;
  background: var(--ink);
  color: var(--paper);
  font-size: 18px;
  font-weight: 500;
  line-height: 1;
  white-space: nowrap;
}
.bd-top {
  bottom: 100%;
  margin-bottom: -2px;
  border-radius: 7px 7px 0 0;
}
.bd-bottom {
  top: 100%;
  margin-top: -2px;
  border-radius: 0 0 7px 7px;
}
.bd-left {
  left: 13px;
}
.bd-right {
  right: 13px;
}
/* beside the frame, centred on it: for the address field, whose right side is free */
.bd-side.bd-right {
  right: auto;
  left: 100%;
  top: 50%;
  margin-left: -2px;
  transform: translateY(-50%);
  border-radius: 0 7px 7px 0;
}
</style>
