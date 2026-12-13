<script setup lang="ts">
import { useId } from 'vue'
import { meadow, pickSymbols } from './scene-bits'
import { part, rise } from './journey'
import { outCubic } from '../lib/beats'

const props = defineProps<{ ground: number; beat: number; fade: number; captions?: string[] }>()
const id = useId()
const cuts = pickSymbols(['firA', 'firB', 'firC', 'firE'], id)
const grass = meadow(0, 1280, props.ground, 11)
const firs = [
  ['firA', 26, 1.75], ['firC', 65, 1.24], ['firE', 92, 0.85],
  ['firE', 1198, 0.95], ['firB', 1230, 1.45], ['firC', 1267, 1.15],
]
function caption(i: number) {
  const t = props.beat - i
  return rise(outCubic(part(t, -0.8, -0.34)) * (1 - part(t, 0, 0.19)))
}
</script>

<template>
  <div class="journey-scene">
    <div :style="{ opacity: fade }">
      <svg class="pasture" width="1280" height="720" aria-hidden="true">
        <defs v-html="cuts" />
        <use v-for="[tree, x, k] in firs" :key="x" :href="`#${id}-${tree}`" :transform="`translate(${x} ${ground}) scale(${k})`" />
        <path :d="grass" fill="var(--ink)" />
        <slot name="herd" />
      </svg>
      <slot />
      <div v-for="(line, i) in captions" :key="i" class="journey-caption" :style="caption(i)">{{ line }}</div>
    </div>
  </div>
</template>

<style scoped>
.journey-scene {
  position: absolute;
  inset: 0;
  pointer-events: none;
  --pa-ink: var(--ink);
  --pa-hole: var(--paper);
}
.pasture {
  position: absolute;
  inset: 0;
}
.journey-caption {
  position: absolute;
  top: 608px;
  left: var(--margin);
  right: var(--margin);
  text-align: center;
  font-size: 27px;
  line-height: 1.25;
  letter-spacing: -0.01em;
}
</style>
