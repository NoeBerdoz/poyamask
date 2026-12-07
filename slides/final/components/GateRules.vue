<script setup lang="ts">
// MLOps slide: how the gate is made. Three states:
//   0  what a test value is, with a made-up example: fully masked is hidden, partly masked is a leak
//   1  the test set and the job: 100 texts, 1,080 values, frozen; a CPU runner, thresholds
//      written before scoring, exact counts
//   2  a person approves before anything is published
// Numbers: data/testset.ts.
import { computed, unref } from 'vue'
import { useSlideContext } from '@slidev/client'
import { T2_DEV } from '../data/testset'

const { $clicks } = useSlideContext()
const c = computed(() => Number(unref($clicks) ?? 0))
</script>

<template>
  <div class="gr">
    <div class="col">
      <div class="gh eyebrow">One test value</div>
      <div class="snip">
        <div class="mono k">A text like ours, made up</div>
        <p>Bonjour, je suis <span class="v">Léa Fontannaz</span>. Mon AVS est <span class="v">756.4821.9375.09</span>.</p>
      </div>
      <div class="res">
        <div class="r ok"><span class="ph">&lt;PERSON_1&gt;</span><span>all masked: hidden</span><svg viewBox="0 0 14 14"><path d="M2 7.6l3.3 3.2L12.2 3.4" /></svg></div>
        <div class="r bad"><span class="ph">&lt;AVS_1&gt;</span><span class="mono part">.09</span><span>two digits left: a leak</span></div>
      </div>
    </div>

    <div class="col beat" :class="{ on: c >= 1 }">
      <div class="gh eyebrow">Our development set, T2-dev</div>
      <div class="big"><span class="figure-num n">{{ T2_DEV.values.toLocaleString('de-CH') }}</span><span class="u">values in {{ T2_DEV.texts }} texts</span></div>
      <p class="label"><b>Why our own set:</b> public data does not look like what users send, and has almost no Swiss numbers. Frozen {{ T2_DEV.frozen }}.</p>
      <p class="label">A GitHub Actions job counts them on a CPU. The bar is in our settings file before the run.</p>
    </div>

    <div class="col beat" :class="{ on: c >= 2 }">
      <div class="gh eyebrow">Then a person</div>
      <div class="approve">
        <div class="mono k">demo-publish</div>
        <p>Review the gate result</p>
        <span class="btn">Approve and deploy</span>
      </div>
      <p class="label"><b>Why a person:</b> a test cannot see everything. Someone checks the result and the file before anything reaches users. GitHub logs who approved.</p>
    </div>
  </div>
</template>

<style scoped>
.gr {
  margin-top: 18px;
  display: grid;
  grid-template-columns: 1.15fr 1fr 1fr;
  column-gap: 40px;
}
.gh {
  color: var(--ink);
  padding-bottom: 6px;
  border-bottom: 1px solid var(--ink);
  margin-bottom: 12px;
}
.snip,
.approve {
  background: var(--card);
  border: 1px solid var(--hair);
  border-radius: 8px;
  padding: 10px 14px 12px;
}
.k {
  font-size: 12px;
  letter-spacing: 0.1em;
  text-transform: uppercase;
  color: var(--muted-2);
}
.snip p {
  margin-top: 6px;
  font-size: 20px;
  line-height: 1.4;
}
.v {
  color: var(--red);
}
.res {
  margin-top: 10px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.r {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 18px;
}
.r svg {
  width: 14px;
  height: 14px;
  fill: none;
  stroke: var(--ink);
  stroke-width: 2;
}
.r.bad span:last-child {
  color: var(--red);
}
.part {
  color: var(--red);
  font-size: 16px;
  margin-left: -6px;
}
.ph {
  font-family: var(--mono);
  font-size: 15px;
  color: var(--paper);
  background: var(--ink);
  border-radius: 3px;
  padding: 1px 6px 2px;
}
.big {
  display: flex;
  align-items: baseline;
  gap: 10px;
  margin-bottom: 8px;
}
.big .n {
  font-size: 64px;
  line-height: 1;
}
.big .u {
  font-size: 20px;
}
.label + .label {
  margin-top: 8px;
}
.approve p {
  margin: 6px 0 10px;
  font-size: 20px;
}
.btn {
  display: inline-block;
  font-size: 16px;
  color: var(--paper);
  background: var(--ink);
  border-radius: 6px;
  padding: 5px 12px;
}
.approve + .label {
  margin-top: 10px;
}
.col b {
  font-weight: 500;
}
</style>
