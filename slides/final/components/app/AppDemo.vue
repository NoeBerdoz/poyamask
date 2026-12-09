<script setup lang="ts">
// The demo slide: our web app (https://poyamask.web.app), simulated in a browser window. The real
// app is the same page as the desktop app, run in the browser (web/live/browser-api.js).
//   0  the app is open in the browser, with our model already downloaded and stored in it (the
//      talk opens here, before the gate is explained)
//   1  the user types a prompt with a made-up name and AVS number and sends it: the app finds
//      both in the browser (the name by our student, the number by a rule)
//   2  the app replaces the values it detects with placeholders; this text goes to the cloud model
//   3  the answer comes back with placeholders; the app puts the real values back
// Each click starts at once and tweens (lib/beats.ts); going back or jumping lands on the end
// state of the click; print and the PDF show click 3.
// The page is laid out at 1031 x 411 and scaled to 1.1, so it fills the 72 px margins and the
// prompt and the answer (18.5 px in the layout) read at about 20 px on the slide.
// The app is an illustration: the prompt, its red values, the placeholders, the answer and a few
// labels are text; the rest of the interface is drawn as lines. It shows no masking time, CPU or
// memory figure (./sim.ts says why).
// Use: <AppDemo /> in a page with clicks: 3. Texts: ./sim.ts. The site: data/web.ts.
import { computed } from 'vue'
import { useBeats, linear, inOutCubic, outCubic, type Channels, type Seg } from '../lib/beats'
import AppBrowser from './AppBrowser.vue'
import AppSide from './AppSide.vue'
import AppChat from './AppChat.vue'
import AppPanel from './AppPanel.vue'
import { SITE } from '../../data/web'
import { ANSWER, PROMPT, PROMPT_TEXT, VALUES, clamp01, stagger } from './sim'

// ---------- clicks ----------

const REST: Channels = {
  typed: 0, spress: 0, sent: 0, stage: 0, scan: 0, found: 0, mask: 0, bot: 0, answer: 0, restore: 0, asSent: 0,
}
function target(n: number): Channels {
  // the talk opens on this slide, so the model is already in the browser at click 0
  const c = { ...REST }
  if (n >= 1) Object.assign(c, { typed: 1, sent: 1, stage: 1, scan: 1, found: 1 })
  if (n >= 2) Object.assign(c, { stage: 3, mask: 1, bot: 1, asSent: 1 })
  if (n >= 3) Object.assign(c, { stage: 0, answer: 1, restore: 1, asSent: 0 })
  return c
}
const at = (k: string, to: number, start: number, dur = 0, ease = linear): Seg => ({ k, to, at: start, dur, ease })
const beats: Record<number, Seg[]> = {
  // Type, Send, find: the first letter appears at once
  1: [
    at('typed', 1, 0, 1150),
    at('spress', 1, 1150, 80),
    at('spress', 0, 1260, 240),
    at('sent', 1, 1240, 460, linear),
    at('stage', 1, 1240),
    at('scan', 1, 1340, 560, inOutCubic),
    at('found', 1, 1800, 450),
  ],
  // Replace and send: the values fold into their placeholders, the answer is awaited
  2: [
    at('stage', 2, 0),
    at('mask', 1, 0, 760),
    at('asSent', 1, 420, 380, inOutCubic),
    at('stage', 3, 820),
    at('bot', 1, 820, 420, inOutCubic),
  ],
  // The answer: placeholders first, then the real values come back in the browser
  3: [
    at('answer', 1, 0, 420, linear),
    at('asSent', 0, 0, 340, inOutCubic),
    at('stage', 4, 0),
    at('restore', 1, 380, 1200),
    at('stage', 0, 1600),
  ],
}
const { ch, fade } = useBeats({ target, beats })

// ---------- what the app shows at this moment ----------

const N = VALUES.length

const chat = computed(() => {
  const sent = ch.sent > 0.001
  const stage = Math.round(ch.stage)
  const typed = sent ? '' : PROMPT_TEXT.slice(0, Math.round(ch.typed * PROMPT_TEXT.length))
  // the bubble comes back first, then the answer's placeholders turn into the values
  const rBubble = clamp01(ch.restore / 0.45)
  const rAnswer = clamp01((ch.restore - 0.4) / 0.6)
  return {
    hero: 1 - clamp01(ch.sent / 0.35),
    turn: outCubic(clamp01((ch.sent - 0.25) / 0.75)),
    prompt: PROMPT,
    bubbleCells: VALUES.map((_, i) => ({ f: stagger(ch.found, i, N), m: stagger(ch.mask, i, N), r: stagger(rBubble, i, N) })),
    scan: ch.scan,
    asSent: ch.asSent,
    bot: ch.bot,
    waiting: 1 - clamp01(ch.answer / 0.4),
    answer: clamp01((ch.answer - 0.3) / 0.7),
    answerParts: ANSWER,
    answerCells: VALUES.map((_, i) => ({ f: 0, m: 0, r: stagger(rAnswer, i, N) })),
    note: clamp01((ch.restore - 0.85) / 0.15),
    typed,
    caret: !sent && ch.typed > 0 && ch.typed < 1,
    send: { busy: stage > 0, enabled: stage === 0 && typed.length > 0, press: ch.spress },
  }
})

const panel = computed(() => ({
  rows: VALUES.map((val, i) => ({ val, show: stagger(ch.found, i, N), chip: stagger(ch.mask, i, N) })),
  empty: ch.found < 0.02,
  how: clamp01(ch.found * 2 - 1),
  byModel: VALUES.filter((v) => v.by === 'model').length,
  byRule: VALUES.filter((v) => v.by === 'rule').length,
}))
</script>

<template>
  <div class="ad-demo" :style="{ opacity: fade }">
    <AppBrowser :host="SITE.host" :w="1031" :h="411" :scale="1.1">
      <template #bar>
        <span class="ad-sim"><svg viewBox="0 0 12 12" aria-hidden="true"><path d="M3.2 1.8v8.4L10 6z" /></svg>Simulated replay</span>
      </template>
      <div class="ad-app">
        <AppSide />
        <AppChat :v="chat" />
        <AppPanel :v="panel" />
      </div>
    </AppBrowser>
  </div>
</template>

<style scoped>
.ad-demo {
  margin-top: 18px;
}
/* the one honesty marker: an ink label with a play mark and a hairline edge, so it is read at
   first sight but does not alarm (no red); the notes say what is illustrative (the lines). Two
   cold reads almost missed it in the bar's own grey and smaller type. */
.ad-sim {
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
.ad-sim svg {
  width: 12px;
  height: 12px;
  fill: var(--ink);
}
.ad-app {
  position: absolute;
  inset: 0;
  display: grid;
  grid-template-columns: 170px minmax(0, 1fr) 306px;
  font-family: var(--sans);
  font-size: 16px;
  line-height: 1.4;
  color: var(--ink);
  text-align: left;
}
</style>
