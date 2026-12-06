<script setup lang="ts">
// Slide 2: our project in one sentence, then the teacher and its student. Three states:
//   0  a prompt on the laptop, its personal values in red
//   1  the values turn into placeholders on the laptop; the cloud AI receives the placeholders
//   2  the model behind it: a big teacher taught a small student, which runs in our app
// Each click starts its CSS transition at once; going back reverses it; print shows state 2.
import { computed, unref } from 'vue'
import { useSlideContext } from '@slidev/client'
import Window from './Window.vue'
import { SIZE_PATH } from '../data/size'
import { mb } from '../data/util'

const { $clicks } = useSlideContext()
const c = computed(() => Number(unref($clicks) ?? 0))

type Part = { t: string; ph?: string }
// A made-up person and AVS number, as in the seminar talk. Nothing here is real data.
const PROMPT: Part[] = [
  { t: 'Write a contract reminder to ' },
  { t: 'Marie Dupont', ph: '<PERSON_1>' },
  { t: ', AVS ' },
  { t: '756.1234.5678.97', ph: '<AVS_1>' },
  { t: '.' },
]
const teacher = SIZE_PATH[0]
const student = SIZE_PATH[SIZE_PATH.length - 1]
</script>

<template>
  <div class="recap">
    <div class="trip">
      <Window class="laptop" title="Our app" tag="on the laptop">
        <p class="prompt">
          <template v-for="(p, i) in PROMPT" :key="i">
            <span v-if="!p.ph">{{ p.t }}</span>
            <span v-else class="swap" :class="{ on: c >= 1 }">
              <span class="val">{{ p.t }}</span>
              <span class="ph">{{ p.ph }}</span>
            </span>
          </template>
        </p>
        <p class="note label beat" :class="{ on: c >= 1 }">The real values stay here.</p>
      </Window>

      <svg class="arrow" :class="{ on: c >= 1 }" width="96" height="24" viewBox="0 0 96 24" aria-hidden="true">
        <line x1="4" y1="12" x2="84" y2="12" />
        <path d="M78 5l9 7-9 7" />
      </svg>

      <Window class="cloud" title="Cloud AI" tone="dark" icon="cloud">
        <p class="prompt dark beat" :class="{ on: c >= 1 }">
          <template v-for="(p, i) in PROMPT" :key="i">
            <span v-if="!p.ph">{{ p.t }}</span>
            <span v-else class="ph">{{ p.ph }}</span>
          </template>
        </p>
        <p class="note label dark-note beat" :class="{ on: c >= 1 }">It sees only placeholders.</p>
      </Window>
    </div>

    <div class="model beat" :class="{ on: c >= 2 }">
      <div class="who">
        <div class="layers t" aria-hidden="true"><i v-for="i in teacher.layers" :key="i" /></div>
        <div>
          <div class="eyebrow">Teacher</div>
          <div class="fig figure-num">{{ Math.round(+mb(teacher.bytes, 0)).toLocaleString('en-US') }} MB</div>
          <div class="label muted">{{ teacher.layers }} layers, fine-tuned in the cloud</div>
        </div>
      </div>
      <div class="taught">
        <span class="label">taught</span>
        <svg width="120" height="16" viewBox="0 0 120 16" aria-hidden="true"><line x1="2" y1="8" x2="110" y2="8" /><path d="M104 2l8 6-8 6" /></svg>
      </div>
      <div class="who">
        <div class="layers s" aria-hidden="true"><i v-for="i in student.layers" :key="i" /></div>
        <div>
          <div class="eyebrow">Student</div>
          <div class="fig figure-num">{{ Math.round(+mb(student.bytes, 0)) }} MB</div>
          <div class="label muted">{{ student.layers }} layers, runs in our app</div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.recap {
  margin-top: 28px;
}
.trip {
  display: grid;
  grid-template-columns: 1fr 96px 1fr;
  align-items: center;
  column-gap: 12px;
}
.laptop,
.cloud {
  height: 176px;
}
.prompt {
  padding: 18px 22px 0;
  font-size: 22px;
  line-height: 1.5;
  color: var(--ink);
}
.prompt.dark {
  color: var(--on-dark);
}
.note {
  padding: 10px 22px 0;
  color: var(--muted-2);
}
.dark-note {
  color: var(--on-dark-2);
}
/* A value and its placeholder share one slot: the value narrows away while the chip opens,
   so the sentence closes up with no gap */
.swap > * {
  display: inline-block;
  overflow: hidden;
  white-space: nowrap;
  vertical-align: bottom;
  transition:
    max-width var(--t-slow) var(--ease),
    opacity var(--t-mid) var(--ease),
    padding var(--t-slow) var(--ease);
}
.swap .val {
  max-width: 12em;
  color: var(--red);
}
.swap .ph {
  max-width: 0;
  opacity: 0;
  padding-left: 0;
  padding-right: 0;
}
.swap.on .val {
  max-width: 0;
  opacity: 0;
}
.swap.on .ph {
  max-width: 9em;
  opacity: 1;
  padding-left: 0.36em;
  padding-right: 0.36em;
}
.ph {
  font-family: var(--mono);
  font-size: 0.8em;
  line-height: 1.3;
  color: var(--paper);
  background: var(--ink);
  border-radius: 3px;
  padding: 0.06em 0.36em 0.08em;
  white-space: nowrap;
}
.prompt.dark .ph {
  background: #0d0d0d;
  color: var(--on-dark);
  box-shadow: inset 0 0 0 1px rgba(237, 236, 232, 0.35);
}
.arrow {
  justify-self: center;
  stroke: var(--hair);
  stroke-width: 2;
  fill: none;
  transition: stroke var(--t-mid) var(--ease);
}
.arrow.on {
  stroke: var(--ink);
}
.model {
  margin-top: 36px;
  display: flex;
  align-items: center;
  gap: 40px;
}
.who {
  display: flex;
  align-items: flex-end;
  gap: 20px;
}
.fig {
  font-size: 44px;
  line-height: 1;
  margin: 6px 0 6px;
}
.layers {
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.layers i {
  display: block;
  height: 5px;
  border-radius: 1px;
  background: var(--ink);
}
.layers.t i {
  width: 120px;
}
.layers.s i {
  width: 120px;
  opacity: 0.85;
}
.taught {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
  color: var(--muted-2);
}
.taught svg {
  stroke: var(--ink);
  stroke-width: 1.5;
  fill: none;
}
</style>
