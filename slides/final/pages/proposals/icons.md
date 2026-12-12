---
theme: default
title: Poya paper cuts
canvasWidth: 1280
aspectRatio: 16/9
colorSchema: light
fonts:
  provider: none
layout: none
chrome: false
---

<script setup lang="ts">
import '../../style.css'
import PoyaIcon from '../../components/art/PoyaIcon.vue'
import { meadow, pickSymbols } from '../../components/art/scene-bits'

const models = [
  ['teacher', 'Teacher cow'],
  ['calf', 'Student calf'],
  ['int8', 'Quantized student'],
] as const
const pipeline = [
  ['data', 'DVC data versions'],
  ['gpu', 'GPU card'],
  ['training', 'Vertex AI training job'],
  ['book', 'MLflow record book'],
  ['gate', 'Quality gate'],
  ['ci', 'CI check'],
  ['release', 'Model release'],
  ['host', 'Firebase Hosting'],
  ['browser', 'Browser window'],
  ['alert', 'Sentry alert'],
] as const
const cuts = pickSymbols(['firA', 'firB', 'firE', 'bu'], 'sheet')
// Keep the flowers clear of the small bell.
const ground = meadow(0, 1020, 206, 11) + meadow(1020, 1280, 206, 17)
</script>

<div class="slidev-layout icon-sheet">
  <svg class="sheet-band" viewBox="0 0 1280 720" aria-hidden="true">
    <defs v-html="cuts" />
    <path :d="ground" fill="var(--ink)" />
    <use href="#sheet-firB" transform="translate(12 206) scale(1.36)" />
    <use href="#sheet-firE" transform="translate(39 206)" />
    <use href="#sheet-firE" transform="translate(323 206) scale(1.2)" />
    <use href="#sheet-firA" transform="translate(361 206) scale(1.6)" />
    <use href="#sheet-firB" transform="translate(397 206) scale(.98)" />
    <use href="#sheet-firE" transform="translate(1180 206)" />
    <use href="#sheet-firB" transform="translate(1211 206) scale(1.25)" />
    <use href="#sheet-firA" transform="translate(1257 206) scale(1.9)" />
    <use v-for="i in 7" :key="i" href="#sheet-bu" :x="(i - 1) * 192 - 32" y="682" />
  </svg>
  <header>
    <h1>Poya icons</h1>
    <div class="mono">&lt;PoyaIcon kind="int8"<br>&nbsp; :phase="1" /&gt;</div>
    <p>For int8, phase 0 is smooth.<br>Phase 1 gives stepped edges.</p>
  </header>
  <div v-for="(group, row) in [models, pipeline]" :key="row" :class="row === 0 ? 'sheet-herd' : 'sheet-pipeline'">
    <figure v-for="[kind, name] in group" :key="kind">
      <PoyaIcon :kind="kind" :width="row === 0 ? 240 : 160" />
      <figcaption>{{ name }}<span class="mono">"{{ kind }}"</span></figcaption>
    </figure>
  </div>
  <footer class="mono">In each page under slides/final/pages/ &nbsp; import PoyaIcon from '../components/art/PoyaIcon.vue'</footer>
</div>

<style scoped>
.icon-sheet {
  position: relative;
  width: 1280px;
  height: 720px;
  padding: 0;
}
.sheet-band {
  position: absolute;
  inset: 0;
  --pa-red: var(--ink);
}
.icon-sheet header {
  position: absolute;
  left: var(--margin);
  top: 26px;
}
.icon-sheet h1 {
  margin: 0 0 8px;
  font-size: 48px;
  line-height: 1.05;
}
.icon-sheet header .mono {
  font-size: 17px;
}
.icon-sheet header p {
  margin-top: 8px;
  font-size: var(--fs-label);
  color: var(--muted);
}
.sheet-herd, .sheet-pipeline {
  position: absolute;
  display: grid;
}
.sheet-herd {
  top: 38px;
  left: 416px;
  grid-template-columns: repeat(3, 262px);
}
.sheet-pipeline {
  inset: 282px 50px auto;
  grid-template-columns: repeat(5, 1fr);
  row-gap: 26px;
}
.icon-sheet figure {
  display: flex;
  flex-direction: column;
  align-items: center;
  margin: 0;
  gap: 6px;
  font-size: var(--fs-text);
  line-height: 1.3;
}
.sheet-herd figure {
  font-weight: 500;
  gap: 1px;
}
.icon-sheet figcaption {
  text-align: center;
}
.icon-sheet figcaption span {
  display: block;
  margin-top: 2px;
  font-size: var(--fs-caption);
  color: var(--muted-2);
}
.icon-sheet footer {
  position: absolute;
  left: 50%;
  transform: translateX(-50%);
  bottom: 3px;
  white-space: nowrap;
  padding: 7px 24px;
  font-size: var(--fs-label);
  color: var(--ink);
  background: var(--paper);
}
</style>
