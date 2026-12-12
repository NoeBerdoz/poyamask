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
const cuts = pickSymbols(['firB', 'firE', 'bu'], 'sheet')
const ground = meadow(0, 320, 266, 11) + 'M320 265H700V268H320Z' + meadow(700, 786, 266, 17)
</script>

<div class="slidev-layout icon-sheet">
  <svg class="sheet-band" viewBox="0 0 1280 720" aria-hidden="true">
    <defs v-html="cuts" />
    <path :d="ground" fill="var(--ink)" />
    <use href="#sheet-firB" transform="translate(10 266) scale(1.36)" />
    <use href="#sheet-firE" transform="translate(39 266)" />
    <use href="#sheet-firE" transform="translate(737 266)" />
    <use href="#sheet-firB" transform="translate(767 266) scale(1.25)" />
    <use v-for="i in 7" :key="i" href="#sheet-bu" :x="(i - 1) * 192 - 32" y="682" />
  </svg>
  <header>
    <h1>Poya icons</h1>
    <div>
      <div class="mono">&lt;PoyaIcon kind="int8" /&gt;</div>
      <p>Set <span class="mono">:phase="0"</span> for the smooth student calf.<br>At 1 (default), an 8 replaces the bell’s flower.</p>
    </div>
  </header>
  <figure class="sheet-zoom">
    <figcaption>Int8 at 4×</figcaption>
    <PoyaIcon kind="int8" :width="800" />
  </figure>
  <div v-for="(group, row) in [models, pipeline]" :key="row" :class="row === 0 ? 'sheet-herd' : 'sheet-pipeline'">
    <figure v-for="[kind, name] in group" :key="kind">
      <PoyaIcon :kind="kind" :width="row === 0 ? 200 : 132" />
      <figcaption>{{ name }}<span class="mono">kind="{{ kind }}"</span></figcaption>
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
  left: 54px;
  top: 44px;
  display: flex;
  align-items: center;
  gap: 48px;
}
.icon-sheet h1 {
  margin: 0;
  font-size: 48px;
  line-height: 1.05;
}
.icon-sheet header .mono {
  font-size: 17px;
  line-height: 1.2;
}
.icon-sheet header p {
  margin-top: 8px;
  font-size: var(--fs-label);
  line-height: 1.25;
  color: var(--muted);
}
.sheet-herd, .sheet-pipeline {
  position: absolute;
  display: grid;
}
.sheet-herd {
  top: 126px;
  left: 60px;
  grid-template-columns: repeat(3, 220px);
}
.sheet-zoom {
  position: absolute;
  left: 810px;
  top: 18px;
  width: 420px;
  height: 320px;
  overflow: hidden;
}
.sheet-zoom figcaption {
  position: absolute;
  left: 22px;
  top: 0;
  color: var(--muted);
}
.sheet-zoom .poya-icon {
  /* The 800 px frame puts the grid at y = 240 and the hooves at y = 560. */
  flex: none;
  margin-top: -240px;
  max-width: none;
}
.sheet-pipeline {
  inset: 356px 50px auto;
  grid-template-columns: repeat(5, 1fr);
  row-gap: 13px;
}
.icon-sheet figure {
  display: flex;
  flex-direction: column;
  align-items: center;
  margin: 0;
  gap: 2px;
  font-size: var(--fs-text);
  line-height: 1.3;
}
.sheet-herd figure {
  font-weight: 500;
  gap: 1px;
  justify-self: center;
}
.icon-sheet figcaption {
  text-align: center;
}
.icon-sheet figcaption span {
  display: block;
  white-space: nowrap;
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
