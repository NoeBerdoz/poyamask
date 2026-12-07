<script setup lang="ts">
// The middle column of the simulated app: the conversation and the composer, in the real app's
// wording (web/index.html #tTurn and the composer). Before the first message it shows the app's
// welcome art and lines; then the user's bubble, the trail of what the app did (found, replaced, sent,
// restored) and the answer of the cloud model. Pure display: AppDemo.vue passes the state.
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
  asSent: number
  trail: { text: string; on: boolean; cur: boolean }[]
  bot: number
  via: string
  waiting: number
  answer: number
  answerParts: Part[]
  answerCells: CellView[]
  note: number
  typed: string
  caret: boolean
  hint: string
  send: { label: string; busy: boolean; enabled: boolean; press: number }
}
defineProps<{ v: ChatView }>()

// index of a value among the values of a text, for its cell state
function cellIndex(parts: Part[], i: number) {
  return parts.slice(0, i).filter((p) => p.v).length
}
// the height of the line under the bubble once the values are replaced (two lines of text)
const AS_SENT_H = 38
const vis = (o: number) => ({ opacity: o, visibility: o > 0.001 ? ('visible' as const) : ('hidden' as const) })
const rise = (o: number, d = 8) => ({ ...vis(o), transform: `translateY(${((1 - o) * d).toFixed(1)}px)` })
</script>

<template>
  <section class="ad-chat" aria-label="Conversation">
    <header class="ad-head">
      <span class="eyebrow">Personal data is replaced on this laptop</span>
    </header>

    <div class="ad-scroll">
      <div class="ad-hero" :style="vis(v.hero)">
        <div class="ad-poya" role="img" aria-label="Paper-cut poya: the herd climbs to the alp" v-html="hero" />
        <h2>Ask the LLM anything. The personal data we detect is replaced on this laptop.</h2>
        <p>The LLM is the AI model that writes the answer. It receives your request with placeholders for what we detect.</p>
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
          <div class="ad-as-sent" :style="{ height: `${(AS_SENT_H * v.asSent).toFixed(1)}px`, opacity: v.asSent }">
            <p>Shown as the LLM will see it. Your values come back with the answer.</p>
          </div>
          <div class="ad-trail">
            <span v-for="s in v.trail" :key="s.text.slice(0, 4)" :class="{ 'ad-on': s.on || s.cur, 'ad-cur': s.cur }">{{ s.text }}</span>
          </div>
        </div>

        <div class="ad-bot" :style="rise(v.bot)">
          <div class="ad-avatar" aria-hidden="true">LLM</div>
          <div class="ad-bot-body">
            <div class="ad-who">{{ v.via }}</div>
            <div class="ad-answer">
              <div class="ad-wait" :style="vis(v.waiting)">
                <div class="ad-wait-line"><span class="ad-tick" />Waiting for the LLM</div>
                <div class="ad-skel" style="width: 92%" />
                <div class="ad-skel" style="width: 70%" />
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
              Values put back on this laptop
            </div>
          </div>
        </div>
      </article>
    </div>

    <div class="ad-composer">
      <div class="ad-ta" :class="{ 'ad-empty': !v.typed }">
        <template v-if="v.typed">{{ v.typed }}</template>
        <template v-else>Write a message</template>
        <span v-if="v.caret" class="ad-caret" />
      </div>
      <div class="ad-row">
        <span class="ad-hint">{{ v.hint }}</span>
        <div
          class="ad-send"
          :class="{ 'ad-off': !v.send.enabled }"
          :style="{ transform: `scale(${(1 - 0.04 * v.send.press).toFixed(3)})` }"
        >
          <span v-if="v.send.busy" class="ad-tick" />{{ v.send.label }}
        </div>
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
.ad-head {
  flex: none;
  padding: 8px 14px 7px;
  border-bottom: 1px solid rgba(22, 22, 22, 0.08);
}
.ad-head .eyebrow {
  display: block;
  font-size: 12px;
  letter-spacing: 0.08em;
  white-space: nowrap;
}
.ad-scroll {
  position: relative;
  flex: 1;
  min-height: 0;
  overflow: hidden;
}

/* before the first message: the app's welcome */
.ad-hero {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 9px;
  padding: 0 18px;
  text-align: center;
}
.ad-poya {
  width: 300px;
  max-width: 100%;
  margin-bottom: 4px;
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
.ad-hero h2 {
  margin: 0;
  font-size: 23px;
  line-height: 1.22;
  font-weight: 500;
  letter-spacing: -0.012em;
  text-wrap: balance;
}
.ad-hero p {
  margin: 0;
  font-size: 15px;
  line-height: 1.4;
  color: var(--muted);
  text-wrap: balance;
}

/* one turn: the user's message on the right, the answer below it */
.ad-turn {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 10px 14px 0;
}
.ad-me {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
}
.ad-bubble {
  position: relative;
  overflow: hidden;
  max-width: 100%;
  background: var(--ui);
  border-radius: 14px 14px 4px 14px;
  padding: 7px 12px;
  font-size: 18.5px;
  line-height: 1.7;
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
.ad-as-sent {
  overflow: hidden;
}
.ad-as-sent p {
  margin: 6px 0 0;
  font-size: 14px;
  line-height: 16px;
  color: var(--muted);
  text-align: right;
}
.ad-trail {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  align-items: center;
  gap: 5px;
  margin-top: 6px;
  font-family: var(--mono);
  font-size: 11.5px; /* the app's own size: at 12 px the four steps no longer fit one line */
  line-height: 1.3;
  color: var(--muted-2);
}
.ad-trail span {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  opacity: 0.35;
}
.ad-trail span + span::before {
  content: '/';
  color: var(--hair);
}
.ad-trail span.ad-on {
  opacity: 1;
  color: var(--ink);
}
/* the step the app is on; ink here, because on this slide red belongs to the personal values */
.ad-trail span.ad-cur::after {
  content: '';
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--ink);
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
  font-family: var(--mono);
  font-size: 13px;
  line-height: 1.35;
  color: var(--muted-2);
  margin: 1px 0 4px;
}
.ad-answer {
  position: relative;
}
.ad-wait {
  position: absolute;
  left: 0;
  right: 0;
  top: 0;
}
.ad-wait-line {
  display: flex;
  align-items: center;
  gap: 9px;
  font-size: 15px;
  line-height: 1.4;
  color: var(--muted);
  margin-bottom: 6px;
}
.ad-skel {
  height: 12px;
  margin: 5px 0;
  border-radius: 4px;
  background: rgba(22, 22, 22, 0.07);
}
.ad-text {
  font-size: 18.5px;
  line-height: 1.55;
}
.ad-note {
  display: flex;
  align-items: center;
  gap: 5px;
  margin-top: 3px;
  font-family: var(--mono);
  font-size: 13px;
  color: var(--ink);
}
.ad-note svg {
  width: 13px;
  height: 13px;
  fill: none;
  stroke: var(--ink);
  stroke-width: 1.8;
  stroke-linecap: round;
  stroke-linejoin: round;
}

/* the composer */
.ad-composer {
  flex: none;
  margin: 0 12px 10px;
  display: grid;
  gap: 6px;
  padding: 8px 8px 8px 12px;
  border: 1px solid var(--hair);
  border-radius: 14px;
  background: var(--card);
  box-shadow:
    0 1px 0 rgba(22, 22, 22, 0.04),
    0 8px 24px -12px rgba(22, 22, 22, 0.18);
}
.ad-ta {
  min-height: 27px;
  font-size: 17.5px;
  line-height: 1.55;
  color: var(--ink);
  overflow-wrap: anywhere;
}
.ad-ta.ad-empty {
  color: var(--muted-2);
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
.ad-row {
  display: flex;
  align-items: center;
  gap: 10px;
}
.ad-hint {
  flex: 1;
  min-width: 0;
  font-size: 14px;
  line-height: 1.3;
  color: var(--muted-2);
}
.ad-send {
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 9px;
  height: 34px;
  min-width: 96px;
  padding: 0 14px;
  border-radius: 8px;
  background: var(--ink);
  color: var(--paper);
  font-size: 15px;
  font-weight: 500;
  white-space: nowrap;
  transform-origin: 50% 50%;
}
.ad-send.ad-off {
  background: var(--ui);
  color: var(--muted);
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
