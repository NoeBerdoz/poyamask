<script setup lang="ts">
// Slide 3: where the model runs and how we made it small. Three states:
//   0  a normal laptop: the model runs on its CPU, before every request
//   1  the teacher: big and accurate, fine-tuned in the cloud
//   2  it taught a small student, 8 times smaller, which runs in our app
// Numbers: data/laptop.ts and data/size.ts.
import { computed, unref } from 'vue'
import { useSlideContext } from '@slidev/client'
import { REFERENCE_LAPTOP } from '../data/laptop'
import { SIZE_PATH, STUDENT_TIMES_SMALLER } from '../data/size'
import { mb } from '../data/util'

const { $clicks } = useSlideContext()
const c = computed(() => Number(unref($clicks) ?? 0))
const teacher = SIZE_PATH[0]
const student = SIZE_PATH[SIZE_PATH.length - 1]
const MB = (b: number) => Math.round(+mb(b, 0)).toLocaleString('en-US')
</script>

<template>
  <div class="lm">
    <div class="laptop">
      <div class="eyebrow">Our reference laptop</div>
      <svg class="pc" width="220" height="130" viewBox="0 0 220 130" aria-hidden="true">
        <rect x="30" y="8" width="160" height="100" rx="6" class="screen" />
        <rect x="40" y="18" width="140" height="80" rx="2" class="glass" />
        <path d="M8 114h204l-10 10H18z" class="base" />
        <rect x="88" y="44" width="44" height="28" rx="3" class="chipbox" />
        <text x="110" y="62" text-anchor="middle" class="chiptxt">CPU</text>
      </svg>
      <div class="spec figure-num">{{ REFERENCE_LAPTOP.cpu }}</div>
      <div class="label muted">{{ REFERENCE_LAPTOP.cores }} cores, {{ REFERENCE_LAPTOP.ramGb }} GB of memory. The model runs on the CPU before every request.</div>
    </div>

    <div class="model">
      <div class="who beat" :class="{ on: c >= 1 }">
        <div class="layers t" aria-hidden="true"><i v-for="i in teacher.layers" :key="i" /></div>
        <div>
          <div class="eyebrow">Teacher</div>
          <div class="fig figure-num">{{ MB(teacher.bytes) }} MB</div>
          <div class="label muted">{{ teacher.layers }} layers, fine-tuned in the cloud</div>
        </div>
      </div>
      <div class="taught beat" :class="{ on: c >= 2 }">
        <svg width="28" height="56" viewBox="0 0 28 56" aria-hidden="true"><line x1="14" y1="2" x2="14" y2="46" /><path d="M7 40l7 9 7-9" /></svg>
        <span class="label">taught</span>
      </div>
      <div class="who beat" :class="{ on: c >= 2 }">
        <div class="layers s" aria-hidden="true"><i v-for="i in student.layers" :key="i" /></div>
        <div>
          <div class="eyebrow">Student, in our app</div>
          <div class="fig figure-num">{{ MB(student.bytes) }} MB</div>
          <div class="label muted">{{ student.layers }} layers, int8, {{ STUDENT_TIMES_SMALLER }} times smaller</div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.lm {
  margin-top: 30px;
  display: grid;
  grid-template-columns: 420px 1fr;
  column-gap: 80px;
}
.laptop .eyebrow,
.model .eyebrow {
  color: var(--muted-2);
}
.pc {
  display: block;
  margin: 18px 0 14px;
}
.screen {
  fill: var(--card);
  stroke: var(--ink);
  stroke-width: 2;
}
.glass {
  fill: var(--ui);
}
.base {
  fill: var(--ink);
}
.chipbox {
  fill: var(--ink);
}
.chiptxt {
  font-family: var(--mono);
  font-size: 12px;
  fill: var(--paper);
  letter-spacing: 0.1em;
}
.spec {
  font-size: 30px;
  line-height: 1.1;
  margin-bottom: 6px;
}
.model {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.who {
  display: flex;
  align-items: flex-end;
  gap: 22px;
}
.fig {
  font-size: 44px;
  line-height: 1;
  margin: 6px 0;
}
.layers {
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.layers i {
  display: block;
  width: 120px;
  height: 5px;
  border-radius: 1px;
  background: var(--ink);
}
.taught {
  display: flex;
  align-items: center;
  gap: 10px;
  padding-left: 46px;
  color: var(--muted-2);
}
.taught svg {
  stroke: var(--ink);
  stroke-width: 1.5;
  fill: none;
}
</style>
