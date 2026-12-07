<script setup lang="ts">
// The live demo slide: our client app, simulated, as a preview and a backup of the live demo.
//   0  the app runs on the laptop and has no model yet
//   1  Install: the approved student downloads (size, speed, time left), the app checks the
//      file against the approved model, unpacks it and loads it; CPU and memory move
//   2  the user types a prompt with a made-up name and AVS number and sends it: the app finds
//      both on the laptop (the name by our student, the number by a rule)
//   3  the app replaces the values it detects with placeholders; this request goes to the cloud model
//   4  the answer comes back with placeholders; the app puts the real values back
// Each click starts at once and tweens (lib/beats.ts); going back or jumping lands on the end
// state of the click; print and the PDF show click 4.
// The window sits in a laptop with a 16:10 screen (./AppLaptop.vue): it is laid out at 800 x 500
// and scaled to 0.88, and the prompt and the answer are set at 18.5 px so they stay above 16 px
// on the slide.
// Use: <AppDemo /> in a page with clicks: 4. Texts and curves: ./sim.ts. Numbers: data/app.ts.
import { computed } from 'vue'
import { useBeats, linear, inOutCubic, outCubic, type Channels, type Seg } from '../lib/beats'
import Window from '../Window.vue'
import AppLaptop from './AppLaptop.vue'
import AppSide from './AppSide.vue'
import AppChat from './AppChat.vue'
import AppPanel from './AppPanel.vue'
import { MASKING_CPU, MASKING_MS } from '../../data/app'
import {
  ANSWER, ARCHIVE_MB, PILOT_VERSION, PROMPT, PROMPT_TEXT, SENT_TEXT, STEPS, T, VALUES, VERSION_LABEL,
  clamp01, cpuNow, cpuSample, minSec, ramNow, ramSample, receivedAt, spark, speedAt, stagger, stepAt,
} from './sim'

// ---------- clicks ----------

const REST: Channels = {
  press: 0, go: 0, clock: 0, typed: 0, spress: 0, sent: 0, stage: 0, scan: 0, found: 0, trail: 0, ms: 0,
  mask: 0, bot: 0, answer: 0, restore: 0, asSent: 0,
}
function target(n: number): Channels {
  const c = { ...REST }
  if (n >= 1) Object.assign(c, { go: 1, clock: T.installed })
  if (n >= 2) Object.assign(c, { clock: T.detected, typed: 1, sent: 1, stage: 1, scan: 1, found: 1, trail: 1, ms: 1 })
  if (n >= 3) Object.assign(c, { clock: T.waiting, stage: 3, trail: 3, mask: 1, bot: 1, asSent: 1 })
  if (n >= 4) Object.assign(c, { clock: T.done, stage: 0, trail: 4, answer: 1, restore: 1, asSent: 0 })
  return c
}
const at = (k: string, to: number, start: number, dur = 0, ease = linear): Seg => ({ k, to, at: start, dur, ease })
const beats: Record<number, Seg[]> = {
  // Install: the button goes down at once and the card turns into the install panel 40 ms
  // later. The download runs in real time (T.dlEnd app seconds over as many seconds), so its
  // speed and time left match the screen; verify, extract and load are shortened.
  1: [
    at('press', 1, 0, 60),
    at('press', 0, 90, 220),
    at('go', 1, 40),
    at('clock', T.dlEnd, 40, T.dlEnd * 1000),
    at('clock', T.verifyEnd, 1540, 240),
    at('clock', T.extractEnd, 1780, 180),
    at('clock', T.ready, 1960, 360),
    at('clock', T.installed, 2320, 160),
  ],
  // Type, Send, find: the first letter appears at once
  2: [
    at('typed', 1, 0, 1150),
    at('clock', T.typed, 0, 1150),
    at('spress', 1, 1150, 80),
    at('spress', 0, 1260, 240),
    at('sent', 1, 1240, 460, linear),
    at('stage', 1, 1240),
    at('scan', 1, 1340, 560, inOutCubic),
    at('clock', T.detected, 1240, 1060),
    at('found', 1, 1800, 450),
    at('trail', 1, 1800),
    at('ms', 1, 1800, 600, outCubic),
  ],
  // Replace and send: the values fold into their placeholders, the answer is awaited
  3: [
    at('stage', 2, 0),
    at('trail', 2, 0),
    at('mask', 1, 0, 760),
    at('asSent', 1, 420, 380, inOutCubic),
    at('clock', T.waiting, 0, 1500),
    at('trail', 3, 820),
    at('stage', 3, 820),
    at('bot', 1, 820, 420, inOutCubic),
  ],
  // The answer: placeholders first, then the real values come back on the laptop
  4: [
    at('answer', 1, 0, 420, linear),
    at('asSent', 0, 0, 340, inOutCubic),
    at('stage', 4, 0),
    at('clock', T.done, 0, 1650),
    at('restore', 1, 380, 1200),
    at('trail', 4, 1480),
    at('stage', 0, 1600),
  ],
}
const { ch, fade } = useBeats({ target, beats })

// ---------- what the app shows at this moment ----------

const fmt = new Intl.NumberFormat('en-US', { maximumFractionDigits: 2 })
const STAGES = ['Send', 'Checking on this laptop', 'Sending placeholders', 'Waiting for the LLM', 'Checking the answer on this laptop']
const N = VALUES.length

const side = computed(() => {
  const t = ch.clock
  const started = ch.go > 0.5
  const step = stepAt(t, started)
  const ready = step === 5
  const installing = started && !ready
  const received = receivedAt(t)
  const speed = speedAt(t)
  return {
    label: !started ? 'No working model yet' : ready ? 'Model ready' : 'Installing the approved model',
    busy: installing,
    transfer: installing
      ? {
          size: `${Math.round(received)} MB of ${Math.round(ARCHIVE_MB)} MB`,
          frac: received / ARCHIVE_MB,
          speed: `${fmt.format(speed)} MB/s`,
          left: minSec((ARCHIVE_MB - received) / speed),
          done: step === 1 ? '' : step === 2 ? 'Download complete. Checking the file...' : 'Download complete',
        }
      : null,
    steps: started
      ? STEPS.map((name, i) => ({
          name,
          state: (ready || i + 1 < step ? 'done' : i + 1 === step ? 'current' : 'todo') as 'done' | 'current' | 'todo',
          bold: ready ? i === STEPS.length - 1 : i + 1 === step,
        }))
      : null,
    message: !started
      ? 'The latest approved demo model will find personal details on this device.'
      : ready
        ? `Installed ${VERSION_LABEL}. Enter a prompt or attach files to try it.`
        : '',
    button: {
      text: !started ? 'Install latest approved detection model' : ready ? 'Install any available model update' : 'Installing...',
      primary: !started,
      disabled: installing,
      press: ch.press,
    },
  }
})

const chat = computed(() => {
  const ready = stepAt(ch.clock, ch.go > 0.5) === 5
  const sent = ch.sent > 0.001
  const stage = Math.round(ch.stage)
  const typed = sent ? '' : PROMPT_TEXT.slice(0, Math.round(ch.typed * PROMPT_TEXT.length))
  const trail = Math.round(ch.trail)
  const found = Math.round(clamp01(ch.found) * N)
  const steps = [`Found ${found} ${found === 1 ? 'value' : 'values'}`, 'Replaced', `Sent ${trail >= 2 ? SENT_TEXT.length : 0} characters`, 'Restored on this laptop']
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
    trail: steps.map((text, i) => ({ text, on: i < trail - 1 || trail >= 4, cur: trail < 4 && i === trail - 1 })),
    bot: ch.bot,
    via: 'The cloud AI writes the answer from this request.',
    waiting: 1 - clamp01(ch.answer / 0.4),
    answer: clamp01((ch.answer - 0.3) / 0.7),
    answerParts: ANSWER,
    answerCells: VALUES.map((_, i) => ({ f: 0, m: 0, r: stagger(rAnswer, i, N) })),
    note: clamp01((ch.restore - 0.85) / 0.15),
    typed,
    caret: !sent && ch.typed > 0 && ch.typed < 1,
    hint: ch.go < 0.5
      ? 'Sending needs a working model: see the card on the left.'
      : !ready
        ? 'You can write now. Send unlocks when the model is installed.'
        : sent || stage > 0
          ? ''
          : 'Checked on this laptop before anything is sent.',
    send: { label: STAGES[stage] ?? 'Send', busy: stage > 0, enabled: ready && stage === 0 && typed.length > 0, press: ch.spress },
  }
})

const panel = computed(() => {
  const t = ch.clock
  const started = ch.go > 0.5
  const step = stepAt(t, started)
  const ready = step === 5
  const sent = ch.sent > 0.001
  const cpu = cpuNow(t)
  const masking = t >= T.typed && t < T.checked
  const cpuSpark = spark(cpuSample, t, 100)
  const ramSpark = spark(ramSample, t, 2.2)
  return {
    aux: !sent ? 'Nothing found yet' : ch.found < 0.02 ? 'Looking...' : `${N} values in the last message`,
    empty: ch.found < 0.02 ? 'Values appear here, by type, as they are found.' : '',
    rows: VALUES.map((val, i) => ({ val, show: stagger(ch.found, i, N), chip: stagger(ch.mask, i, N) })),
    how: clamp01(ch.found * 2 - 1),
    byModel: VALUES.filter((v) => v.by === 'model').length,
    byRule: VALUES.filter((v) => v.by === 'rule').length,
    version: !started ? 'no model installed' : ready ? PILOT_VERSION : 'installing...',
    live: ready,
    ms: ch.ms > 0.001 ? String(Math.round(ch.ms * MASKING_MS)) : '-',
    msNote: ch.ms > 0.001 ? `Our student's median, ${MASKING_CPU}.` : 'Appears after the first message.',
    gauges: [
      {
        label: 'CPU, this app',
        now: String(Math.round(cpu)),
        unit: '%',
        ...cpuSpark,
        cap: step === 4 ? 'high while the model loads' : masking ? 'high while it checks your text' : cpu < 20 ? 'quiet, last 30 s' : 'last 30 s',
      },
      { label: 'Memory, this app', now: ramNow(t).toFixed(2), unit: 'GB', ...ramSpark, cap: 'last 30 s' },
    ],
  }
})
</script>

<template>
  <div class="ad-demo" :style="{ opacity: fade }">
    <AppLaptop :w="800" :h="500" :scale="0.88">
      <Window class="ad-win" title="127.0.0.1:8501">
        <template #bar><span class="ad-sim">Simulated replay</span></template>
        <div class="ad-app">
          <AppSide :v="side" />
          <AppChat :v="chat" />
          <AppPanel :v="panel" />
        </div>
      </Window>
    </AppLaptop>
  </div>
</template>

<style scoped>
.ad-demo {
  margin-top: 10px;
}
/* the browser window fills the laptop screen: no corners, border or shadow of its own */
.ad-win {
  --win-bar: 30px;
  height: 500px;
  border: 0;
  border-radius: 0;
  box-shadow: none;
}
/* the one honesty marker: quiet, in the bar's own grey, so it is read but does not alarm;
   the notes say what is illustrative (speed, CPU and memory) */
.ad-sim {
  font-size: 14px;
  color: var(--muted);
  white-space: nowrap;
}
.ad-app {
  position: absolute;
  inset: 0;
  display: grid;
  grid-template-columns: 186px minmax(0, 1fr) 244px;
  font-family: var(--sans);
  font-size: 16px;
  line-height: 1.4;
  color: var(--ink);
  text-align: left;
}
</style>
