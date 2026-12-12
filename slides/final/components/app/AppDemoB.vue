<script setup lang="ts">
// Demo slide B: our web app (https://poyamask.web.app), simulated in a browser window.
//   0  the app is open, the model stored in the browser; the Pilot shows the page's memory,
//      measured by Chrome (no CPU card: a page has no honest CPU figure, PR #213)
//   1  a prompt with a made-up name and AVS number is typed and sent; the app finds both on the
//      device, the name by our model and the number by a rule
//   2  the values become placeholders; the trail says what was sent: only this text
//   3  the answer comes back with placeholders; the browser puts the real values back
//   4  thumbs down: the app asks what went wrong, with its reasons; the comment is masked in the
//      browser before the preview, and the browser version says that it saves nothing
// One ink frame follows the action from click to click, with a short label in plain words: the
// only text on the slide that is not the app's own. It is measured on the page as it moves, so it
// keeps hold of what it frames.
// Each click starts at once and tweens (lib/beats.ts); going back or jumping lands on the end
// state of the click; print and the PDF show the end of each click.
// The page is laid out at 1031 x 411 and scaled to 1.1, as on the current demo slide.
// Use: <AppDemoB /> in a page with clicks: 4; <AppDemoB :cpu="true" /> draws the old CPU card.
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
  if (n >= 1) Object.assign(c, { typed: 1, sent: 1, stage: 1, scan: 1, found: 1, trail: 1, focus: 1 })
  if (n >= 2) Object.assign(c, { stage: 3, mask: 1, bot: 1, asSent: 1, trail: 3, focus: 2 })
  if (n >= 3) Object.assign(c, { stage: 0, answer: 1, restore: 1, asSent: 0, trail: 4, actions: 1, focus: 3 })
  if (n >= 4) Object.assign(c, { down: 1, fb: 1, pick: 1, ctyped: 1, prev: 1, scroll: 1, focus: 4 })
  return c
}
const at = (k: string, to: number, start: number, dur = 0, ease = linear): Seg => ({ k, to, at: start, dur, ease })
const beats: Record<number, Seg[]> = {
  // Type, Send, find: the first letter appears at once; the frame moves to the Masking panel
  1: [
    at('typed', 1, 0, 1000),
    at('spress', 1, 1000, 80),
    at('spress', 0, 1100, 240),
    at('sent', 1, 1080, 460, linear),
    at('stage', 1, 1080),
    at('scan', 1, 1180, 560, inOutCubic),
    at('found', 1, 1640, 450),
    at('trail', 1, 1700, 300, outCubic),
    at('focus', 1, 1640, 560, inOutCubic),
  ],
  // Replace and send: the values fold into their placeholders, the trail reaches "Sent"
  2: [
    at('stage', 2, 0),
    at('mask', 1, 0, 760),
    at('focus', 2, 0, 520, inOutCubic),
    at('trail', 2, 260, 260, outCubic),
    at('asSent', 1, 420, 380, inOutCubic),
    at('trail', 3, 760, 260, outCubic),
    at('stage', 3, 820),
    at('bot', 1, 820, 420, inOutCubic),
  ],
  // The answer: placeholders first, then the real values come back in the browser
  3: [
    at('answer', 1, 0, 420, linear),
    at('asSent', 0, 0, 340, inOutCubic),
    at('stage', 4, 0),
    at('focus', 3, 0, 520, inOutCubic),
    at('restore', 1, 380, 1200),
    at('trail', 4, 1450, 300, outCubic),
    at('stage', 0, 1600),
    at('actions', 1, 1500, 300, outCubic),
  ],
  // Thumbs down: the form opens, a reason is ticked, the comment is typed and masked
  4: [
    at('down', 1, 0, 260, linear),
    at('fb', 1, 120, 520, inOutCubic),
    at('scroll', 1, 120, 560, inOutCubic),
    at('focus', 4, 160, 560, inOutCubic),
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

// Where the frame goes at each click, and its label: on the frame's top or bottom edge, at its
// left or right end, where it hides nothing the room must read. Click 3 has no label: the app's
// own line, "Values put back on this device", is inside the frame.
type Tab = 'top-left' | 'top-right' | 'bottom-left' | 'bottom-right'
type Stop = { on: string[]; label: string; tab: Tab }
const STOPS: Stop[] = [
  { on: ['cpu', 'memory'], label: 'Measured live by Chrome', tab: 'top-right' },
  { on: ['masking'], label: 'Found on this device', tab: 'bottom-left' },
  { on: ['bubble', 'trail'], label: 'Only this text is sent', tab: 'top-right' },
  { on: ['who', 'answer'], label: '', tab: 'top-right' },
  { on: ['feedback'], label: 'Comment masked here, not saved', tab: 'top-right' },
]
const PAD = 6
const W = 1031
const H = 411
const EDGE = 3 // the frame stays inside the page, so the window never cuts it

const root = ref<HTMLElement | null>(null)
type Box = { x: number; y: number; w: number; h: number }
function boxOf(names: string[]): Box | null {
  const el = root.value
  if (!el) return null
  const r0 = el.getBoundingClientRect()
  if (!r0.width) return null
  const k = W / r0.width
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity
  for (const name of names) {
    const node = el.querySelector(`[data-focus="${name}"]`)
    if (!node) continue
    const r = node.getBoundingClientRect()
    // what sits in a scrolled column is framed only where it shows
    const clip = node.closest('[data-clip]')?.getBoundingClientRect()
    const top = clip ? Math.max(r.top, clip.top + PAD + 1) : r.top
    const bottom = clip ? Math.min(r.bottom, clip.bottom - PAD - 1) : r.bottom
    x0 = Math.min(x0, (r.left - r0.left) * k)
    y0 = Math.min(y0, (top - r0.top) * k)
    x1 = Math.max(x1, (r.right - r0.left) * k)
    y1 = Math.max(y1, (bottom - r0.top) * k)
  }
  if (x0 === Infinity) return null
  const x = Math.max(EDGE, x0 - PAD)
  const y = Math.max(EDGE, y0 - PAD)
  return { x, y, w: Math.min(W - EDGE, x1 + PAD) - x, h: Math.min(H - EDGE, y1 + PAD) - y }
}
const frame = ref<{ box: Box; label: string; tab: Tab; o: number } | null>(null)
let raf = 0
function follow() {
  const f = Math.max(0, Math.min(STOPS.length - 1, ch.focus))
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
  return b ? { transform: `translate(${b.x.toFixed(1)}px, ${b.y.toFixed(1)}px)`, width: `${b.w.toFixed(1)}px`, height: `${b.h.toFixed(1)}px` } : { display: 'none' }
})
</script>

<template>
  <div class="bd-demo" :style="{ opacity: fade }">
    <AppBrowser :host="SITE.host" :w="1031" :h="411" :scale="1.1">
      <template #bar>
        <span class="bd-sim"><svg viewBox="0 0 12 12" aria-hidden="true"><path d="M3.2 1.8v8.4L10 6z" /></svg>Simulated replay</span>
      </template>
      <div ref="root" class="bd-app">
        <AppSide />
        <AppChatB :v="chat" />
        <AppPanelB :v="panel" />
        <div v-if="frame" class="bd-frame" :style="frameStyle" aria-hidden="true">
          <span v-if="frame.label" class="bd-tab" :class="frame.tab.split('-').map((c) => 'bd-' + c)" :style="{ opacity: frame.o }">{{ frame.label }}</span>
        </div>
      </div>
    </AppBrowser>
  </div>
</template>

<style scoped>
.bd-demo {
  margin-top: 18px;
}
.bd-sim {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  height: 32px;
  padding: 0 15px 0 12px;
  border: 1.5px solid var(--ink);
  border-radius: 16px;
  font-size: 17px;
  font-weight: 500;
  line-height: 1;
  color: var(--ink);
  white-space: nowrap;
}
.bd-sim svg {
  width: 12px;
  height: 12px;
  fill: var(--ink);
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
  height: 27px;
  padding: 0 11px;
  background: var(--ink);
  color: var(--paper);
  font-size: 16.5px;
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
  left: 12px;
}
.bd-right {
  right: 12px;
}
</style>
