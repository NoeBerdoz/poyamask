<script setup lang="ts">
// The middle column of demo slide B: the conversation of our web app (web/index.html #tTurn and
// the composer), drawn as an illustration of the real one. What the room must read is text, in
// the app's own words: the prompt with its red values, the placeholders, the trail under the
// message ("Found 2 values in this message / Replaced / Sent 53 characters / Restored on this
// device"), the answer with the values put back, and the thumbs-down form with the reasons the
// app offers and the preview of the comment, masked in the browser. The rest of the interface is
// drawn as lines.
// The column scrolls like the app when the form opens: the form comes into view, its buttons
// stay below the fold. Pure display: AppDemoB.vue passes the state.
import { computed, nextTick, ref } from 'vue'
import { onSlideEnter } from '@slidev/client'
import AppVal from './AppVal.vue'
import hero from './app-hero.svg?raw'
import type { Part } from './sim'

export type CellView = { f: number; m: number; r: number }
export type ChatViewB = {
  hero: number
  turn: number
  prompt: Part[]
  bubbleCells: CellView[]
  scan: number
  trail: number // steps reached, 0 to 4; the step being done carries the red dot
  trailTexts: string[]
  asSent: number
  bot: number
  waiting: number
  answer: number
  answerParts: Part[]
  answerCells: CellView[]
  note: number
  actions: number
  down: number // the thumbs down pressed, 0 to 1
  fb: number // the form open, 0 to 1
  reasons: string[]
  picked: number // index of the ticked reason
  pick: number // the tick, 0 to 1
  comment: string // what is typed in the comment field
  commentCaret: boolean
  privacy: string
  prev: number // the preview of the masked comment, 0 to 1
  commentParts: Part[]
  scroll: number // 0 to 1: the column scrolled to the form
  typed: string
  caret: boolean
  send: { busy: boolean; enabled: boolean; press: number }
}
const props = defineProps<{ v: ChatViewB }>()

function cellIndex(parts: Part[], i: number) {
  return parts.slice(0, i).filter((p) => p.v).length
}
const vis = (o: number) => ({ opacity: o, visibility: o > 0.001 ? ('visible' as const) : ('hidden' as const) })
const rise = (o: number, d = 8) => ({ ...vis(o), transform: `translateY(${((1 - o) * d).toFixed(1)}px)` })

// the trail: a step shows once reached (the app shows the others dimmed; two cold reads found them
// unreadable from the back); the step being done has the red dot, as in the app
const steps = computed(() =>
  props.v.trailTexts.map((t, i) => {
    const on = Math.max(0, Math.min(1, props.v.trail - i))
    const cur = props.v.trail < 4 && on > 0.5 && props.v.trail - i < 1.5
    return { t, style: { opacity: on.toFixed(3) }, cur }
  }),
)

// the form's natural height and the scroll that brings it into view, measured once the fonts are in
const turnEl = ref<HTMLElement | null>(null)
const actEl = ref<HTMLElement | null>(null)
const sentEl = ref<HTMLElement | null>(null)
const fbInner = ref<HTMLElement | null>(null)
const fbH = ref(260)
const scrollPx = ref(200)
function measure() {
  if (fbInner.value) fbH.value = fbInner.value.offsetHeight
  if (actEl.value && turnEl.value) {
    // both rects carry the same scale and the same transform, so their gap is the layout gap;
    // the as-sent line is folded away when the form opens, so its height does not count
    const a = actEl.value.getBoundingClientRect()
    const t = turnEl.value.getBoundingClientRect()
    const k = turnEl.value.offsetWidth / (t.width || 1)
    const sent = sentEl.value?.offsetHeight ?? 0
    scrollPx.value = Math.max(0, (a.top - t.top) * k - sent - 8)
  }
}
// Slidev mounts the next slide while it is hidden, when all widths and heights are zero.
onSlideEnter(async () => {
  await nextTick()
  await document.fonts.ready
  measure()
})
const turnStyle = computed(() => ({
  ...rise(props.v.turn, 12),
  transform: `translateY(${((1 - props.v.turn) * 12 - props.v.scroll * scrollPx.value).toFixed(1)}px)`,
}))
const press = (p: number) => ({ transform: `scale(${(1 - 0.12 * Math.sin(Math.PI * Math.min(1, p * 1.6))).toFixed(3)})` })
</script>

<template>
  <section class="cb-chat" aria-label="Conversation">
    <header class="cb-head" aria-hidden="true">
      <span class="cb-line" style="width: 150px" />
    </header>

    <div class="cb-scroll" data-clip>
      <div class="cb-hero" :style="vis(v.hero)" aria-hidden="true">
        <div class="cb-poya" v-html="hero" />
        <span class="cb-line cb-dark cb-h" style="width: 64%" />
        <span class="cb-line cb-dark cb-h" style="width: 46%" />
        <span class="cb-line" style="width: 54%; margin-top: 6px" />
      </div>

      <article ref="turnEl" class="cb-turn" :style="turnStyle">
        <div class="cb-me">
          <div class="cb-bubble" data-focus="bubble">
            <span class="cb-scan" :style="{ opacity: Math.sin(Math.PI * v.scan).toFixed(3), transform: `translateX(${(v.scan * 400 - 70).toFixed(1)}px)` }" />
            <span class="cb-tx">
              <template v-for="(p, i) in v.prompt" :key="i">
                <AppVal v-if="p.v" :val="p.v" v-bind="v.bubbleCells[cellIndex(v.prompt, i)]" tag />
                <template v-else>{{ p.t }}</template>
              </template>
            </span>
          </div>
          <div ref="sentEl" class="cb-as-sent" :style="{ height: `${(28 * v.asSent).toFixed(1)}px`, opacity: v.asSent }">
            <span>Shown as the LLM will see it.</span>
          </div>
          <p class="cb-trail" data-focus="trail" :style="vis(Math.min(1, v.trail * 3))">
            <span v-for="(s, i) in steps" :key="i" :style="s.style" :class="{ 'cb-cur': s.cur }">
              <span v-if="i" class="cb-sep" aria-hidden="true">/</span>{{ s.t }}<i v-if="s.cur" class="cb-dot" />
            </span>
          </p>
        </div>

        <div class="cb-bot" :style="rise(v.bot)">
          <div class="cb-avatar" aria-hidden="true">LLM</div>
          <div class="cb-bot-body">
            <div class="cb-who" data-focus="who">
              <span>Cloud AI</span>
              <span class="cb-note" :style="vis(v.note)">
                <svg viewBox="0 0 14 14" aria-hidden="true"><path d="M2.5 7.4l3 3 6-6.6" /></svg>
                Values put back on this device
              </span>
            </div>
            <div class="cb-answer" data-focus="answer">
              <div class="cb-wait" :style="vis(v.waiting)" aria-hidden="true">
                <span class="cb-tick" />
                <span class="cb-line" style="width: 88%" />
                <span class="cb-line" style="width: 64%" />
              </div>
              <div class="cb-text" :style="vis(v.answer)">
                <template v-for="(p, i) in v.answerParts" :key="i">
                  <AppVal v-if="p.v" :val="p.v" start="chip" v-bind="v.answerCells[cellIndex(v.answerParts, i)]" />
                  <template v-else>{{ p.t }}</template>
                </template>
              </div>
            </div>

            <div ref="actEl" class="cb-actions" :style="vis(v.actions)" role="group" aria-label="This answer">
              <span class="cb-act" aria-label="Copy the answer">
                <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="8" y="8" width="12" height="12" rx="2" /><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2" /></svg>
              </span>
              <span class="cb-act" aria-label="Good answer">
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 10v12" /><path d="M15 5.88 14 10h5.83a2 2 0 0 1 1.92 2.56l-2.33 8A2 2 0 0 1 17.5 22H4a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2h2.76a2 2 0 0 0 1.79-1.11L12 2a3.13 3.13 0 0 1 3 3.88Z" /></svg>
              </span>
              <span class="cb-act cb-down" :class="{ 'cb-pressed': v.down > 0.5 }" aria-label="Bad answer" :style="press(v.down)">
                <svg viewBox="0 0 24 24" aria-hidden="true"><g transform="rotate(180 12 12)"><path d="M7 10v12" /><path d="M15 5.88 14 10h5.83a2 2 0 0 1 1.92 2.56l-2.33 8A2 2 0 0 1 17.5 22H4a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2h2.76a2 2 0 0 0 1.79-1.11L12 2a3.13 3.13 0 0 1 3 3.88Z" /></g></svg>
              </span>
            </div>

            <!-- the thumbs-down form: its height opens from 0, as the app's .fb does -->
            <div class="cb-fb" :style="{ height: `${(fbH * v.fb).toFixed(1)}px`, opacity: Math.min(1, v.fb * 1.6) }">
              <form ref="fbInner" class="cb-fb-card" data-focus="feedback" aria-label="What went wrong" @submit.prevent>
                <p class="cb-q">What went wrong? <span>Tick all that apply</span></p>
                <div class="cb-reasons">
                  <span v-for="(r, i) in v.reasons" :key="r" class="cb-reason" :class="{ 'cb-on': i === v.picked && v.pick > 0.5 }">
                    <i :style="i === v.picked ? { transform: `scale(${(1 + 0.25 * Math.sin(Math.PI * v.pick)).toFixed(3)})` } : undefined" />{{ r }}
                  </span>
                </div>
                <div class="cb-ta2">
                  <template v-if="v.comment">{{ v.comment }}<span v-if="v.commentCaret" class="cb-caret" /></template>
                  <span v-else class="cb-ph">For example: the letter forgets my address.</span>
                </div>
                <p class="cb-priv">
                  <span>
                    <svg viewBox="0 0 14 14" aria-hidden="true"><path d="M2.5 7.4l3 3 6-6.6" /></svg>
                    {{ v.privacy }}
                  </span>
                  <span class="cb-prev" :style="rise(v.prev, 4)">
                    <template v-for="(p, i) in v.commentParts" :key="i">
                      <span v-if="p.v" class="cb-chip">{{ p.v.ph }}</span>
                      <template v-else>{{ p.t }}</template>
                    </template>
                  </span>
                </p>
                <!-- the buttons, below the fold of the scrolled column -->
                <div class="cb-fb-row" aria-hidden="true"><span class="cb-btn cb-btn-ink" /><span class="cb-btn" /></div>
              </form>
            </div>
          </div>
        </div>
      </article>
    </div>

    <div class="cb-composer" data-focus="composer">
      <div class="cb-ta">
        <template v-if="v.typed">{{ v.typed }}<span v-if="v.caret" class="cb-caret" /></template>
        <span v-else class="cb-line" style="width: 38%; margin-top: 10px" aria-hidden="true" />
      </div>
      <div
        class="cb-send"
        :class="{ 'cb-off': !v.send.enabled && !v.send.busy }"
        :style="{ transform: `scale(${(1 - 0.06 * v.send.press).toFixed(3)})` }"
        aria-label="Send"
      >
        <span v-if="v.send.busy" class="cb-tick cb-on-ink" />
        <svg v-else viewBox="0 0 16 16" aria-hidden="true"><path d="M8 13V3.5M3.8 7.6L8 3.4l4.2 4.2" /></svg>
      </div>
    </div>
  </section>
</template>

<style scoped>
.cb-chat {
  position: relative;
  z-index: 1;
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  background: var(--paper);
}
.cb-line {
  display: block;
  height: 6px;
  border-radius: 3px;
  background: rgba(22, 22, 22, 0.1);
}
.cb-line.cb-dark {
  background: rgba(22, 22, 22, 0.3);
}
.cb-head {
  flex: none;
  padding: 12px 16px 11px;
  border-bottom: 1px solid rgba(22, 22, 22, 0.08);
}
.cb-scroll {
  position: relative;
  flex: 1;
  min-height: 0;
  overflow: hidden;
}
.cb-hero {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 9px;
  padding: 0 24px 10px;
}
.cb-poya {
  width: 300px;
  max-width: 100%;
  margin-bottom: 10px;
  --pa-ink: var(--ink);
  --pa-hole: var(--paper);
  --pa-red: var(--ink);
  --pa-brass: var(--ink);
}
.cb-poya :deep(svg) {
  display: block;
  width: 100%;
  height: auto;
  overflow: visible;
}
.cb-hero .cb-h {
  height: 9px;
  border-radius: 4.5px;
}

.cb-turn {
  position: absolute;
  inset: 0 0 auto;
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 16px 16px 0;
}
.cb-me {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
}
.cb-bubble {
  position: relative;
  overflow: hidden;
  max-width: min(100%, 456px);
  background: var(--ui);
  border-radius: 14px 14px 4px 14px;
  padding: 11px 12px 8px;
  font-size: 18.5px;
  line-height: 1.85;
}
.cb-tx {
  position: relative;
}
.cb-scan {
  position: absolute;
  top: 0;
  bottom: 0;
  left: 0;
  width: 70px;
  background: linear-gradient(90deg, transparent, rgba(22, 22, 22, 0.08) 70%, var(--ink) 70%, var(--ink) calc(70% + 1.5px), transparent calc(70% + 1.5px));
  pointer-events: none;
}
/* the app's line under the masked message: what the LLM sees */
.cb-as-sent {
  overflow: hidden;
}
.cb-as-sent span {
  display: block;
  margin-top: 6px;
  font-size: 16.5px;
  line-height: 22px;
  color: var(--muted);
  text-align: right;
  white-space: nowrap;
}
/* the app's trail, in its mono voice, set larger so it reads from the back of the room */
.cb-trail {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 2px 0;
  max-width: 500px;
  margin: 6px 0 0;
  font-family: var(--mono);
  font-size: 16px;
  line-height: 1.45;
  color: var(--ink);
  text-align: right;
}
.cb-trail > span {
  display: inline-flex;
  align-items: center;
  white-space: nowrap;
}
.cb-sep {
  margin: 0 8px;
  color: rgba(22, 22, 22, 0.3);
}
.cb-dot {
  width: 7px;
  height: 7px;
  margin-left: 7px;
  border-radius: 50%;
  background: var(--red);
}

.cb-bot {
  display: grid;
  grid-template-columns: 26px minmax(0, 1fr);
  gap: 10px;
  align-items: start;
}
.cb-avatar {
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
.cb-who {
  display: flex;
  align-items: center;
  gap: 14px;
  margin: 3px 0 4px;
  font-size: 15px;
  line-height: 1.3;
  font-weight: 500;
  color: var(--ink);
  white-space: nowrap;
}
.cb-note {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 16.5px;
  font-weight: 500;
}
.cb-note svg,
.cb-priv svg {
  flex: none;
  width: 14px;
  height: 14px;
  fill: none;
  stroke: var(--ink);
  stroke-width: 1.8;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.cb-answer {
  position: relative;
}
.cb-wait {
  position: absolute;
  left: 0;
  right: 0;
  top: 0;
  display: grid;
  gap: 9px;
  padding-top: 2px;
}
.cb-text {
  font-size: 18.5px;
  line-height: 1.55;
}

/* the answer's actions: copy, thumbs up, thumbs down (Lucide's thumb, as the app) */
.cb-actions {
  display: flex;
  gap: 4px;
  margin-top: 6px;
  margin-left: -8px;
}
.cb-act {
  display: inline-grid;
  place-items: center;
  width: 34px;
  height: 34px;
  border-radius: 7px;
  color: var(--muted);
}
.cb-act svg {
  width: 19px;
  height: 19px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.7;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.cb-act.cb-pressed {
  color: var(--ink);
  background: var(--ui);
}
.cb-act.cb-pressed svg {
  fill: currentColor;
  stroke: var(--ui);
}

.cb-fb {
  overflow: hidden;
}
.cb-fb-card {
  display: grid;
  gap: 9px;
  margin: 4px 0 0;
  padding: 11px 13px 13px;
  border: 1px solid var(--hair);
  border-radius: 12px;
  background: var(--card);
}
.cb-q {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  margin: 0;
  font-size: 16.5px;
  font-weight: 500;
  line-height: 1.3;
}
.cb-q span {
  font-size: 14.5px;
  font-weight: 400;
  color: var(--muted-2);
}
.cb-reasons {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
}
.cb-reason {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 30px;
  padding: 0 9px;
  border: 1px solid var(--hair);
  border-radius: 15px;
  font-size: 14.5px;
  line-height: 1;
  white-space: nowrap;
  color: var(--ink);
}
.cb-reason i {
  position: relative;
  flex: none;
  width: 12px;
  height: 12px;
  border: 1.3px solid var(--muted-2);
  border-radius: 3px;
}
.cb-reason.cb-on {
  border-color: var(--ink);
  background: var(--ui);
}
.cb-reason.cb-on i {
  background: var(--ink);
  border-color: var(--ink);
}
.cb-reason.cb-on i::after {
  content: '';
  position: absolute;
  left: 3px;
  top: 0.5px;
  width: 3.5px;
  height: 7px;
  border: solid var(--paper);
  border-width: 0 1.5px 1.5px 0;
  transform: rotate(45deg);
}
.cb-ta2 {
  min-height: 36px;
  padding: 6px 10px;
  border: 1px solid var(--ink);
  border-radius: 8px;
  background: var(--paper);
  font-size: 16.5px;
  line-height: 1.45;
  color: var(--ink);
}
.cb-ph {
  color: var(--muted-2);
}
.cb-priv {
  display: grid;
  gap: 4px;
  margin: 0;
  font-size: 15px;
  line-height: 1.35;
  color: var(--muted);
}
.cb-priv > span:first-child svg {
  display: inline-block;
  vertical-align: -1px;
  margin-right: 4px;
}
.cb-prev {
  font-size: 16.5px;
  line-height: 1.6;
  color: var(--ink);
}
.cb-chip {
  display: inline-block;
  font-family: var(--mono);
  font-size: 0.8em;
  line-height: 1;
  letter-spacing: 0.01em;
  white-space: nowrap;
  color: var(--paper);
  background: var(--ink);
  border-radius: 4px;
  padding: 0.32em 0.5em 0.3em;
  vertical-align: 0.08em;
}
.cb-fb-row {
  display: flex;
  gap: 8px;
}
.cb-btn {
  width: 96px;
  height: 32px;
  border-radius: 8px;
  border: 1px solid var(--hair);
}
.cb-btn-ink {
  width: 130px;
  border-color: rgba(22, 22, 22, 0.32);
  background: rgba(22, 22, 22, 0.32);
}

.cb-composer {
  position: relative;
  z-index: 2;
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
.cb-ta {
  flex: 1;
  min-width: 0;
  min-height: 34px;
  font-size: 17.5px;
  line-height: 1.55;
  color: var(--ink);
  overflow-wrap: anywhere;
}
.cb-caret {
  display: inline-block;
  width: 1.5px;
  height: 1.1em;
  margin-left: 1px;
  vertical-align: -0.18em;
  background: var(--ink);
  animation: cb-blink 1s steps(1) infinite;
}
@keyframes cb-blink {
  50% {
    opacity: 0;
  }
}
.cb-send {
  flex: none;
  display: grid;
  place-items: center;
  width: 34px;
  height: 34px;
  border-radius: 9px;
  background: var(--ink);
  transform-origin: 50% 50%;
}
.cb-send svg {
  width: 16px;
  height: 16px;
  fill: none;
  stroke: var(--paper);
  stroke-width: 1.9;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.cb-send.cb-off {
  background: var(--ui);
}
.cb-send.cb-off svg {
  stroke: var(--muted-2);
}
.cb-tick {
  flex: none;
  position: relative;
  display: inline-block;
  width: 14px;
  height: 14px;
  border-radius: 50%;
  border: 1.6px solid var(--hair);
}
.cb-tick::after {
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
  animation: cb-sweep 1s steps(60) infinite;
}
.cb-tick.cb-on-ink {
  border-color: rgba(246, 245, 241, 0.35);
}
.cb-tick.cb-on-ink::after {
  background: var(--paper);
}
@keyframes cb-sweep {
  to {
    transform: rotate(360deg);
  }
}
@media (prefers-reduced-motion: reduce) {
  .cb-tick::after {
    animation-duration: 4s;
  }
  .cb-caret {
    animation: none;
  }
}
</style>
