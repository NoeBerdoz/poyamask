<script setup lang="ts">
// The middle column of the simulated web app, drawn as an illustration of the real one
// (web/index.html #tTurn and the composer). What the room must read stays as text: the prompt
// with its red values, the placeholders that replace them, the line that says this is what the
// cloud AI receives, the cloud AI's answer and the values put back, in the browser version's own
// words ("Values put back on this device", web/live/browser-api.js). The rest of the interface
// is drawn as abstract lines: the header, the welcome under the app's art, the empty composer and
// the Send button (an arrow).
// Pure display: AppDemo.vue passes the state.
import AppVal from './AppVal.vue'
import hero from './app-hero.svg?raw'
import type { Part } from './sim'

export type CellView = { f: number; m: number; r: number }
export type ChatView = {
  hero: number
  turn: number
  prompt: Part[]
  bubbleCells: CellView[]
  scan: number
  // the line under the bubble while it shows what the cloud AI receives
  asSent: number
  bot: number
  waiting: number
  answer: number
  answerParts: Part[]
  answerCells: CellView[]
  note: number
  typed: string
  caret: boolean
  send: { busy: boolean; enabled: boolean; press: number }
}
defineProps<{ v: ChatView }>()

// index of a value among the values of a text, for its cell state
function cellIndex(parts: Part[], i: number) {
  return parts.slice(0, i).filter((p) => p.v).length
}
const vis = (o: number) => ({ opacity: o, visibility: o > 0.001 ? ('visible' as const) : ('hidden' as const) })
const rise = (o: number, d = 8) => ({ ...vis(o), transform: `translateY(${((1 - o) * d).toFixed(1)}px)` })
</script>

<template>
  <section class="ad-chat" aria-label="Conversation">
    <header class="ad-head" aria-hidden="true">
      <span class="ad-line" style="width: 150px" />
    </header>

    <div class="ad-scroll">
      <div class="ad-hero" :style="vis(v.hero)" aria-hidden="true">
        <div class="ad-poya" v-html="hero" />
        <span class="ad-line ad-dark ad-h" style="width: 64%" />
        <span class="ad-line ad-dark ad-h" style="width: 46%" />
        <span class="ad-line" style="width: 54%; margin-top: 6px" />
      </div>

      <article class="ad-turn" :style="rise(v.turn, 12)">
        <div class="ad-me">
          <div class="ad-bubble">
            <span class="ad-scan" :style="{ opacity: Math.sin(Math.PI * v.scan).toFixed(3), transform: `translateX(${(v.scan * 400 - 70).toFixed(1)}px)` }" />
            <span class="ad-tx">
              <template v-for="(p, i) in v.prompt" :key="i">
                <AppVal v-if="p.v" :val="p.v" v-bind="v.bubbleCells[cellIndex(v.prompt, i)]" tag />
                <template v-else>{{ p.t }}</template>
              </template>
            </span>
          </div>
          <div class="ad-sent" :style="{ height: `${(30 * v.asSent).toFixed(1)}px`, opacity: v.asSent }">
            <span><svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 13V3.5M3.8 7.6L8 3.4l4.2 4.2" /></svg>Sent to the cloud AI</span>
          </div>
        </div>

        <div class="ad-bot" :style="rise(v.bot)">
          <div class="ad-avatar" aria-hidden="true">LLM</div>
          <div class="ad-bot-body">
            <div class="ad-who">Cloud AI</div>
            <div class="ad-answer">
              <div class="ad-wait" :style="vis(v.waiting)" aria-hidden="true">
                <span class="ad-tick" />
                <span class="ad-line" style="width: 88%" />
                <span class="ad-line" style="width: 64%" />
              </div>
              <div class="ad-text" :style="vis(v.answer)">
                <template v-for="(p, i) in v.answerParts" :key="i">
                  <AppVal v-if="p.v" :val="p.v" start="chip" v-bind="v.answerCells[cellIndex(v.answerParts, i)]" />
                  <template v-else>{{ p.t }}</template>
                </template>
              </div>
            </div>
            <div class="ad-note" :style="vis(v.note)">
              <svg viewBox="0 0 14 14" aria-hidden="true"><path d="M2.5 7.4l3 3 6-6.6" /></svg>
              Values put back on this device
            </div>
          </div>
        </div>
      </article>
    </div>

    <div class="ad-composer">
      <div class="ad-ta">
        <template v-if="v.typed">{{ v.typed }}<span v-if="v.caret" class="ad-caret" /></template>
        <span v-else class="ad-line" style="width: 38%; margin-top: 10px" aria-hidden="true" />
      </div>
      <div
        class="ad-send"
        :class="{ 'ad-off': !v.send.enabled && !v.send.busy }"
        :style="{ transform: `scale(${(1 - 0.06 * v.send.press).toFixed(3)})` }"
        aria-label="Send"
      >
        <span v-if="v.send.busy" class="ad-tick ad-on-ink" />
        <svg v-else viewBox="0 0 16 16" aria-hidden="true"><path d="M8 13V3.5M3.8 7.6L8 3.4l4.2 4.2" /></svg>
      </div>
    </div>
  </section>
</template>

<style scoped>
.ad-chat {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  background: var(--paper);
}
/* an abstract line of interface text */
.ad-line {
  display: block;
  height: 6px;
  border-radius: 3px;
  background: rgba(22, 22, 22, 0.1);
}
.ad-line.ad-dark {
  background: rgba(22, 22, 22, 0.3);
}
.ad-head {
  flex: none;
  padding: 12px 16px 11px;
  border-bottom: 1px solid rgba(22, 22, 22, 0.08);
}
.ad-scroll {
  position: relative;
  flex: 1;
  min-height: 0;
  overflow: hidden;
}

/* before the first message: the app's welcome, its words drawn as lines */
.ad-hero {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 9px;
  padding: 0 24px 10px;
}
.ad-poya {
  width: 300px;
  max-width: 100%;
  margin-bottom: 10px;
  --pa-ink: var(--ink);
  --pa-hole: var(--paper);
  --pa-red: var(--ink);
  --pa-brass: var(--ink);
}
.ad-poya :deep(svg) {
  display: block;
  width: 100%;
  height: auto;
  overflow: visible;
}
.ad-hero .ad-h {
  height: 9px;
  border-radius: 4.5px;
}

/* one turn: the user's message on the right, the answer below it */
.ad-turn {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 16px 16px 0;
}
.ad-me {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
}
/* The prompt keeps the same two lines with its values and with its placeholders, so the bubble
   never jumps while the values fold into their narrower chips (AppVal.vue). At 456 px the first
   line holds "...to Marie Dupont, AVS" (about 405 px of text) but not the AVS chip after it (the
   masked line runs about 495 px). */
.ad-bubble {
  position: relative;
  overflow: hidden;
  max-width: min(100%, 456px);
  background: var(--ui);
  border-radius: 14px 14px 4px 14px;
  padding: 11px 12px 8px;
  font-size: 18.5px;
  line-height: 1.85;
}
.ad-tx {
  position: relative;
}
/* the app's reading line: a soft band with an ink edge that sweeps over the text */
.ad-scan {
  position: absolute;
  top: 0;
  bottom: 0;
  left: 0;
  width: 70px;
  background: linear-gradient(90deg, transparent, rgba(22, 22, 22, 0.08) 70%, var(--ink) 70%, var(--ink) calc(70% + 1.5px), transparent calc(70% + 1.5px));
  pointer-events: none;
}
/* under the bubble while it shows the placeholders: this is what leaves the device */
.ad-sent {
  overflow: hidden;
}
.ad-sent span {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 8px;
  font-size: 17px;
  line-height: 22px;
  font-weight: 500;
  color: var(--ink);
  white-space: nowrap;
}
.ad-sent svg {
  width: 14px;
  height: 14px;
  fill: none;
  stroke: var(--ink);
  stroke-width: 1.9;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.ad-bot {
  display: grid;
  grid-template-columns: 26px minmax(0, 1fr);
  gap: 10px;
  align-items: start;
}
.ad-avatar {
  width: 26px;
  height: 26px;
  border-radius: 6px;
  background: var(--charcoal);
  color: var(--on-dark);
  display: grid;
  place-items: center;
  font-family: var(--mono);
  font-size: 9.5px;
}
.ad-who {
  margin: 3px 0 5px;
  font-size: 15px;
  line-height: 1.3;
  font-weight: 500;
  color: var(--ink);
}
.ad-answer {
  position: relative;
}
.ad-wait {
  position: absolute;
  left: 0;
  right: 0;
  top: 0;
  display: grid;
  gap: 9px;
  padding-top: 2px;
}
.ad-text {
  font-size: 18.5px;
  line-height: 1.55;
}
.ad-note {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 6px;
  font-size: 17px;
  line-height: 1.3;
  font-weight: 500;
  color: var(--ink);
}
.ad-note svg {
  flex: none;
  width: 14px;
  height: 14px;
  fill: none;
  stroke: var(--ink);
  stroke-width: 1.8;
  stroke-linecap: round;
  stroke-linejoin: round;
}

/* the composer: the typed prompt is real text, the empty field a line */
.ad-composer {
  flex: none;
  margin: 0 14px 12px;
  display: flex;
  align-items: flex-end;
  gap: 10px;
  padding: 8px 8px 8px 12px;
  border: 1px solid var(--hair);
  border-radius: 14px;
  background: var(--card);
  box-shadow:
    0 1px 0 rgba(22, 22, 22, 0.04),
    0 8px 24px -12px rgba(22, 22, 22, 0.18);
}
.ad-ta {
  flex: 1;
  min-width: 0;
  min-height: 34px;
  font-size: 17.5px;
  line-height: 1.55;
  color: var(--ink);
  overflow-wrap: anywhere;
}
.ad-caret {
  display: inline-block;
  width: 1.5px;
  height: 1.1em;
  margin-left: 1px;
  vertical-align: -0.18em;
  background: var(--ink);
  animation: ad-blink 1s steps(1) infinite;
}
@keyframes ad-blink {
  50% {
    opacity: 0;
  }
}
.ad-send {
  flex: none;
  display: grid;
  place-items: center;
  width: 34px;
  height: 34px;
  border-radius: 9px;
  background: var(--ink);
  transform-origin: 50% 50%;
}
.ad-send svg {
  width: 16px;
  height: 16px;
  fill: none;
  stroke: var(--paper);
  stroke-width: 1.9;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.ad-send.ad-off {
  background: var(--ui);
}
.ad-send.ad-off svg {
  stroke: var(--muted-2);
}

.ad-tick {
  flex: none;
  position: relative;
  display: inline-block;
  width: 14px;
  height: 14px;
  border-radius: 50%;
  border: 1.6px solid var(--hair);
}
.ad-tick::after {
  content: '';
  position: absolute;
  left: 50%;
  top: 1px;
  width: 1.6px;
  height: 5px;
  margin-left: -0.8px;
  background: var(--ink);
  border-radius: 1px;
  transform-origin: 50% 4.5px;
  animation: ad-sweep 1s steps(60) infinite;
}
.ad-tick.ad-on-ink {
  border-color: rgba(246, 245, 241, 0.35);
}
.ad-tick.ad-on-ink::after {
  background: var(--paper);
}
@keyframes ad-sweep {
  to {
    transform: rotate(360deg);
  }
}
@media (prefers-reduced-motion: reduce) {
  .ad-tick::after {
    animation-duration: 4s;
  }
  .ad-caret {
    animation: none;
  }
}
</style>
