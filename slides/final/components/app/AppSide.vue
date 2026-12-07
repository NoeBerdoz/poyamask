<script setup lang="ts">
// The left column of the simulated app, drawn as an illustration of the real one
// (web/index.html, the sidebar and #modelCard): the brand mark, the list of conversations as
// abstract lines, and the model card at the bottom. The card keeps only what the room needs to
// read: the state of the model in two words, the size of the download, and the install steps
// as a segmented bar (download, verify, extract, load, installed). The rest of the app's text is
// drawn as lines. Pure display: AppDemo.vue passes the state of the moment.
import cow from './brand-cow.svg?raw'

export type SideView = {
  label: string
  busy: boolean
  ready: boolean
  // one value per install step, 0 to 1; null before the install starts
  steps: number[] | null
  // the download, while it runs: "84 of 126 MB"
  size: string
  button: { text: string; primary: boolean; disabled: boolean; press: number }
}
defineProps<{ v: SideView }>()
</script>

<template>
  <aside class="ad-side">
    <div class="ad-brand" aria-label="PII pseudonymizer">
      <span class="ad-cow" aria-hidden="true" v-html="cow" />
      <span>PII pseudonymizer</span>
    </div>

    <ul class="ad-nav" aria-hidden="true">
      <li class="ad-cur"><span class="ad-line ad-dark" style="width: 70%" /></li>
      <li><span class="ad-line" style="width: 84%" /></li>
      <li><span class="ad-line" style="width: 58%" /></li>
    </ul>

    <section class="ad-card" aria-label="Detection model">
      <div class="ad-st">
        <span v-if="v.busy" class="ad-tick" />
        <span v-else class="ad-dot" :class="{ 'ad-off': !v.ready }" />
        <span>{{ v.label }}</span>
      </div>

      <div v-if="v.steps" class="ad-meter" aria-hidden="true">
        <span v-for="(p, i) in v.steps" :key="i"><i :style="{ transform: `scaleX(${p.toFixed(4)})` }" /></span>
      </div>
      <div v-if="v.steps" class="ad-size mono">{{ v.size }}</div>
      <div v-else class="ad-lines" aria-hidden="true">
        <span class="ad-line" style="width: 92%" />
        <span class="ad-line" style="width: 64%" />
      </div>

      <div
        class="ad-btn"
        :class="{ 'ad-primary': v.button.primary, 'ad-disabled': v.button.disabled }"
        :style="{ transform: `scale(${(1 - 0.04 * v.button.press).toFixed(3)})`, filter: `brightness(${(1 - 0.25 * v.button.press).toFixed(3)})` }"
      >
        <span v-if="v.button.disabled" class="ad-tick ad-small" />
        <template v-else-if="v.button.text">{{ v.button.text }}</template>
        <span v-else class="ad-line" style="width: 56%" />
      </div>
    </section>
  </aside>
</template>

<style scoped>
.ad-side {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 14px 9px 9px;
  min-height: 0;
  background: var(--paper);
  border-right: 1px solid var(--hair);
}
/* an abstract line of interface text */
.ad-line {
  display: block;
  height: 6px;
  border-radius: 3px;
  background: rgba(22, 22, 22, 0.1);
}
.ad-line.ad-dark {
  background: rgba(22, 22, 22, 0.32);
}
.ad-brand {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 3px;
  font-size: 12px;
}
.ad-cow {
  flex: none;
  display: inline-block;
  width: 26px;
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
.ad-nav {
  display: grid;
  gap: 4px;
  list-style: none;
  margin: 0;
  padding: 0;
}
.ad-nav li {
  margin: 0;
  padding: 8px 7px;
  border-radius: 6px;
}
.ad-nav li.ad-cur {
  background: var(--ui);
}

.ad-card {
  margin-top: auto;
  display: grid;
  gap: 9px;
  padding: 10px 9px 9px;
  border: 1px solid var(--hair);
  border-radius: 10px;
  background: var(--card);
}
.ad-st {
  display: flex;
  align-items: center;
  gap: 7px;
  font-size: 15px;
  line-height: 1.25;
  font-weight: 500;
  color: var(--ink);
  white-space: nowrap;
}
.ad-dot {
  flex: none;
  width: 8px;
  height: 8px;
  margin: 0 2px;
  border-radius: 50%;
  background: var(--ink);
  box-shadow: 0 0 0 3px rgba(22, 22, 22, 0.08);
}
.ad-dot.ad-off {
  background: transparent;
  box-shadow: inset 0 0 0 1.5px var(--muted-2);
}
/* the install steps: five segments, each fills as its step ends; ink, not red, because on this
   slide red belongs to the personal values */
.ad-meter {
  display: grid;
  grid-template-columns: 2.4fr repeat(4, 1fr);
  gap: 3px;
}
.ad-meter span {
  height: 6px;
  border-radius: 2px;
  background: var(--ui);
  box-shadow: inset 0 0 0 1px var(--hair);
  overflow: hidden;
}
.ad-meter i {
  display: block;
  height: 100%;
  background: var(--ink);
  transform-origin: left;
}
.ad-size {
  margin-top: -3px;
  font-size: 13px;
  line-height: 1.2;
  color: var(--muted);
  white-space: nowrap;
}
.ad-lines {
  display: grid;
  gap: 6px;
}
.ad-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 32px;
  border-radius: 8px;
  border: 1px solid var(--hair);
  background: var(--paper);
  font-size: 15px;
  line-height: 1;
  font-weight: 500;
  color: var(--ink);
  transform-origin: 50% 50%;
}
.ad-btn.ad-primary {
  background: var(--ink);
  border-color: var(--ink);
  color: var(--paper);
}
.ad-btn.ad-disabled {
  background: var(--ui);
  border-color: var(--ui);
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
.ad-tick.ad-small {
  width: 13px;
  height: 13px;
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
.ad-tick.ad-small::after {
  top: 1px;
  height: 4px;
  transform-origin: 50% 3.9px;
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
}
</style>
