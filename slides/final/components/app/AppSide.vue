<script setup lang="ts">
// The left column of the simulated app: the brand and the model card, bottom left, as in the
// real app (web/index.html #modelCard). The card offers the approved model, follows its install
// step by step (download with size, speed and time left, verify, extract, load) and then says
// the model is ready. Pure display: AppDemo.vue passes the state of the moment.
import cow from './brand-cow.svg?raw'

export type StepView = { name: string; state: 'done' | 'current' | 'todo'; bold: boolean }
export type SideView = {
  label: string
  busy: boolean
  transfer: { size: string; frac: number; speed: string; left: string; done: string } | null
  steps: StepView[] | null
  message: string
  button: { text: string; primary: boolean; disabled: boolean; press: number }
}
defineProps<{ v: SideView }>()
</script>

<template>
  <aside class="ad-side">
    <div class="ad-brand">
      <strong>PII anonymizer</strong>
      <span class="ad-cow" aria-hidden="true" v-html="cow" />
    </div>

    <section class="ad-card" aria-label="Detection model">
      <div class="ad-st">
        <span v-if="v.busy" class="ad-tick" />
        <span v-else class="ad-dot" />
        <span>{{ v.label }}</span>
      </div>

      <div v-if="v.transfer" class="ad-transfer">
        <div class="ad-size mono">{{ v.transfer.size }}</div>
        <div class="ad-track"><span :style="{ transform: `scaleX(${v.transfer.frac.toFixed(4)})` }" /></div>
        <dl v-if="!v.transfer.done" class="ad-stats">
          <div><dt>Download speed</dt><dd class="mono">{{ v.transfer.speed }}</dd></div>
          <div><dt>Download time left</dt><dd class="mono">{{ v.transfer.left }}</dd></div>
        </dl>
        <p v-else class="ad-stats ad-done">{{ v.transfer.done }}</p>
      </div>

      <ol v-if="v.steps" class="ad-steps" :class="{ 'ad-ruled': v.transfer }">
        <li v-for="s in v.steps" :key="s.name" :class="['ad-s-' + s.state, { 'ad-here': s.bold }]">
          <svg v-if="s.state === 'done'" class="ad-mark" viewBox="0 0 14 14" aria-hidden="true"><path d="M2.5 7.4l3 3 6-6.6" /></svg>
          <span v-else class="ad-mark" :class="'ad-s-' + s.state" aria-hidden="true" />
          <span>{{ s.name }}</span>
        </li>
      </ol>

      <p v-if="v.message" class="ad-msg">{{ v.message }}</p>

      <div
        class="ad-btn"
        :class="{ 'ad-primary': v.button.primary, 'ad-off': v.button.disabled }"
        :style="{ transform: `scale(${(1 - 0.04 * v.button.press).toFixed(3)})`, filter: `brightness(${(1 - 0.25 * v.button.press).toFixed(3)})` }"
      >
        {{ v.button.text }}
      </div>
    </section>
  </aside>
</template>

<style scoped>
.ad-side {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 13px 8px 8px;
  min-height: 0;
  background: var(--paper);
  border-right: 1px solid var(--hair);
}
.ad-brand {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 0 3px;
}
.ad-brand strong {
  font-weight: 500;
  font-size: 17px;
  white-space: nowrap;
  letter-spacing: -0.01em;
}
.ad-cow {
  flex: none;
  display: inline-block;
  width: 27px;
  --pa-ink: var(--ink);
  --pa-hole: var(--paper);
  --pa-red: var(--ink);
  --pa-brass: var(--ink);
}
.ad-cow :deep(svg) {
  display: block;
  width: 100%;
  height: auto;
  overflow: visible;
}

.ad-card {
  margin-top: auto;
  display: grid;
  gap: 8px;
  padding: 10px 9px;
  border: 1px solid var(--hair);
  border-radius: 10px;
  background: var(--card);
}
.ad-st {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 16px;
  line-height: 1.3;
  color: var(--ink);
}
.ad-dot {
  flex: none;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--ink);
  box-shadow: 0 0 0 3px rgba(22, 22, 22, 0.08);
  margin: 0 3px;
}
/* the app's busy mark: a dial with one hand going round */
.ad-tick {
  flex: none;
  position: relative;
  width: 15px;
  height: 15px;
  border-radius: 50%;
  border: 1.6px solid var(--hair);
}
.ad-tick::after {
  content: '';
  position: absolute;
  left: 50%;
  top: 1.5px;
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

.ad-transfer {
  display: grid;
  gap: 7px;
  padding-top: 8px;
  border-top: 1px solid var(--hair);
}
.ad-size {
  font-size: 15px;
  line-height: 1.3;
  white-space: nowrap;
}
.ad-track {
  height: 7px;
  background: var(--ui);
  box-shadow: inset 0 0 0 1px var(--hair);
  border-radius: 2px;
  overflow: hidden;
}
/* ink, not red: on this slide red belongs to the personal values */
.ad-track span {
  display: block;
  height: 100%;
  background: var(--ink);
  transform-origin: left;
}
.ad-stats {
  display: grid;
  gap: 2px;
  margin: 0;
  font-size: 13px;
  line-height: 1.4;
  color: var(--muted);
  min-height: 37px;
}
.ad-stats div {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 6px;
}
.ad-stats dt {
  min-width: 0;
}
.ad-stats dd {
  margin: 0;
  color: var(--ink);
  white-space: nowrap;
}
.ad-done {
  align-content: start;
}

.ad-steps {
  display: grid;
  gap: 2px;
  list-style: none;
  margin: 0;
  padding: 0;
}
.ad-steps.ad-ruled {
  padding-top: 7px;
  border-top: 1px solid var(--hair);
}
.ad-steps li {
  display: grid;
  grid-template-columns: 14px minmax(0, 1fr);
  align-items: center;
  gap: 8px;
  margin: 0;
  font-size: 15px;
  line-height: 1.38;
  color: var(--muted);
}
.ad-steps li.ad-here {
  color: var(--ink);
  font-weight: 600;
}
.ad-mark {
  width: 14px;
  height: 14px;
}
svg.ad-mark {
  fill: none;
  stroke: var(--ink);
  stroke-width: 1.8;
  stroke-linecap: round;
  stroke-linejoin: round;
}
span.ad-mark {
  box-sizing: border-box;
  border-radius: 50%;
  border: 1.4px solid var(--muted-2);
  transform: scale(0.82);
}
span.ad-mark.ad-s-current {
  border: none;
  background: var(--ink);
}

.ad-msg {
  margin: 0;
  font-size: 14px;
  line-height: 1.4;
  color: var(--muted);
}
.ad-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 32px;
  padding: 6px 10px;
  border-radius: 8px;
  border: 1px solid var(--hair);
  background: var(--paper);
  font-size: 14px;
  line-height: 1.3;
  font-weight: 500;
  text-align: center;
  color: var(--ink);
  transform-origin: 50% 50%;
}
.ad-btn.ad-primary {
  background: var(--ink);
  border-color: var(--ink);
  color: var(--paper);
}
.ad-btn.ad-off {
  background: var(--ui);
  border-color: var(--ui);
  color: var(--muted);
}
@media (prefers-reduced-motion: reduce) {
  .ad-tick::after {
    animation-duration: 4s;
  }
}
</style>
