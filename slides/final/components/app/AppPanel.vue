<script setup lang="ts">
// The right column of the simulated web app, drawn as an illustration of the real one
// (web/index.html, Masking and Pilot). What stays as text: each value found, in red, and the
// placeholder sent in its place, and how it was found (model or rule). The titles and the whole
// Pilot section are abstract lines: the replay shows no masking time, CPU or memory figure,
// because we have no browser measurement of the model file the site serves (./sim.ts).
// Pure display: AppDemo.vue passes the state.
import type { Val } from './sim'

export type RowView = { val: Val; show: number; chip: number }
export type PanelView = {
  rows: RowView[]
  empty: boolean
  how: number
  byModel: number
  byRule: number
}
defineProps<{ v: PanelView }>()

const vis = (o: number) => ({ opacity: o, visibility: o > 0.001 ? ('visible' as const) : ('hidden' as const) })
// the placeholder flaps in like a station board once the app has replaced the value
const flap = (p: number) => ({
  opacity: p > 0 ? 1 : 0,
  transform: p >= 1 ? 'none' : `rotateX(${(-90 + (1 - Math.pow(1 - p, 3)) * 90).toFixed(1)}deg)`,
})
</script>

<template>
  <aside class="ad-panel">
    <section class="ad-sec" aria-label="Masking">
      <div class="ad-sec-h" aria-hidden="true">
        <span class="ad-line ad-dark" style="width: 84px" />
        <span class="ad-line ad-aux" style="width: 120px" />
      </div>
      <ul class="ad-ledger">
        <li v-if="v.empty" class="ad-ghost" aria-hidden="true"><span class="ad-line" style="width: 62%" /><span class="ad-skel" /></li>
        <li v-if="v.empty" class="ad-ghost" aria-hidden="true"><span class="ad-line" style="width: 74%" /><span class="ad-skel" /></li>
        <template v-else>
          <li v-for="r in v.rows" :key="r.val.ph" :style="{ ...vis(r.show), transform: `translateY(${((1 - r.show) * 5).toFixed(1)}px)` }">
            <span class="ad-src" :class="'ad-src-' + r.val.by" :aria-label="'found by ' + (r.val.by === 'model' ? 'the model' : 'a rule')" />
            <span class="ad-v">{{ r.val.text }}</span>
            <span class="ad-slot">
              <span class="ad-skel" :style="{ opacity: 1 - r.chip }" />
              <span class="ad-chip" :style="flap(r.chip)">{{ r.val.ph }}</span>
            </span>
          </li>
        </template>
      </ul>
      <div class="ad-how" :style="vis(v.how)">
        <span><span class="ad-src ad-src-model" />{{ v.byModel }} by the model</span>
        <span><span class="ad-src ad-src-rule" />{{ v.byRule }} by a rule</span>
      </div>
    </section>

    <!-- the Pilot, abstract: its figures are the real app's own measurements, not shown here -->
    <section class="ad-sec ad-pilot" aria-hidden="true">
      <div class="ad-sec-h">
        <span class="ad-line ad-dark" style="width: 54px" />
        <span class="ad-pulse" />
        <span class="ad-line ad-ver" style="width: 110px" />
      </div>
      <div class="ad-row"><span class="ad-line" style="width: 128px" /><span class="ad-line ad-dark" style="width: 44px" /></div>
      <div class="ad-row"><span class="ad-line" style="width: 150px" /><span class="ad-line" style="width: 20px" /></div>
      <div class="ad-row"><span class="ad-line" style="width: 96px" /><span class="ad-line" style="width: 20px" /></div>
    </section>
  </aside>
</template>

<style scoped>
.ad-panel {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  background: var(--card);
  border-left: 1px solid var(--hair);
}
.ad-sec {
  padding: 16px 16px 14px;
}
.ad-sec + .ad-sec {
  border-top: 1px solid var(--hair);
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
.ad-sec-h {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
}
.ad-sec-h .ad-line.ad-dark {
  height: 9px;
  border-radius: 4.5px;
}
.ad-aux,
.ad-ver {
  margin-left: auto;
}
.ad-pulse {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--ink);
}

.ad-chip {
  display: inline-block;
  font-family: var(--mono);
  font-size: 13.5px;
  line-height: 1;
  letter-spacing: 0.01em;
  white-space: nowrap;
  color: var(--paper);
  background: var(--ink);
  border-radius: 4px;
  padding: 0.32em 0.5em 0.3em;
}
.ad-ledger {
  list-style: none;
  margin: 0;
  padding: 0;
}
.ad-ledger li {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: 9px;
  height: 40px;
  margin: 0;
  line-height: 1.3;
  border-top: 1px solid rgba(22, 22, 22, 0.08);
}
.ad-ledger li.ad-ghost {
  grid-template-columns: minmax(0, 1fr) 72px;
}
/* how a value was found: a full square for our model, an empty one for a rule */
.ad-src {
  flex: none;
  display: inline-block;
  width: 12px;
  height: 12px;
  box-sizing: border-box;
  border: 1.6px solid var(--ink);
  border-radius: 1.5px;
}
.ad-src-model {
  background: var(--ink);
}
.ad-v {
  font-size: 19px;
  color: var(--red);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.ad-slot {
  display: grid;
  justify-items: end;
  perspective: 400px;
}
.ad-slot > * {
  grid-area: 1 / 1;
}
.ad-skel {
  justify-self: stretch;
  min-width: 72px;
  height: 22px;
  border-radius: 4px;
  background: rgba(22, 22, 22, 0.07);
}
.ad-slot .ad-chip {
  transform-origin: 50% 55%;
  backface-visibility: hidden;
}
.ad-how {
  display: flex;
  gap: 18px;
  margin-top: 10px;
  font-size: 16px;
  color: var(--ink);
}
.ad-how > span {
  display: inline-flex;
  align-items: center;
  gap: 7px;
}

.ad-pilot {
  margin-top: auto;
  display: grid;
  gap: 16px;
  align-content: start;
}
.ad-pilot .ad-sec-h {
  margin-bottom: 0;
}
.ad-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
</style>
