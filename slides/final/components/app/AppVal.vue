<script setup lang="ts">
// One personal value in running text, drawn the way our app draws it: the value and its
// placeholder share one cell, so the text around them never moves. The value turns red when the
// app finds it (f), folds away for its placeholder when the app replaces it (m), and unfolds
// again when the answer comes back (r). In the answer, a value arrives as its placeholder
// (start="chip") and only r runs. All three are 0 to 1, set by the slide's clicks.
import { computed } from 'vue'
import { flip, inkToRed, type Val } from './sim'

const props = withDefaults(
  defineProps<{ val: Val; f?: number; m?: number; r?: number; start?: 'value' | 'chip'; tag?: boolean }>(),
  { f: 0, m: 0, r: 0, start: 'value', tag: false },
)

const RED = 'var(--red)'
const SOFT = 'rgba(218, 41, 28, 0.09)'
const SHOWN = { opacity: 1, transform: 'none' }
const HIDDEN = { opacity: 0, transform: 'rotateX(-90deg)' }

const faces = computed(() => {
  const { f, m, r, start } = props
  if (start === 'chip' || r > 0) {
    if (r <= 0) return { value: HIDDEN, chip: SHOWN }
    const t = flip(r)
    return { value: { ...t.to, color: RED }, chip: t.from }
  }
  if (m > 0) {
    const t = flip(m)
    return { value: { ...t.from, color: RED, background: SOFT, boxShadow: `0 0 0 2px ${SOFT}` }, chip: t.to }
  }
  const soft = `rgba(218, 41, 28, ${(0.09 * f).toFixed(3)})`
  return { value: { ...SHOWN, color: inkToRed(f), background: soft, boxShadow: `0 0 0 2px ${soft}` }, chip: HIDDEN }
})

// the type the app writes above a value while it shows what it found
const tagStyle = computed(() => {
  const on = Math.max(0, Math.min(props.f, 1 - props.m * 4))
  return { opacity: props.r > 0 ? 0 : on, transform: `translateY(${((1 - props.f) * 3).toFixed(1)}px)` }
})
</script>

<template>
  <span class="ad-pii">
    <span class="ad-pii-v" :style="faces.value">{{ val.text }}</span>
    <span class="ad-pii-c" :style="faces.chip"><span class="ad-chip">{{ val.ph }}</span></span>
    <span v-if="tag" class="ad-pii-tag" :style="tagStyle">{{ val.type }}</span>
  </span>
</template>

<style scoped>
.ad-pii {
  display: inline-grid;
  position: relative;
  vertical-align: bottom;
  perspective: 400px;
}
.ad-pii > .ad-pii-v,
.ad-pii > .ad-pii-c {
  grid-area: 1 / 1;
  backface-visibility: hidden;
  transform-origin: 50% 55%;
}
.ad-pii-v {
  border-radius: 3px;
  white-space: nowrap;
}
.ad-pii-c {
  justify-self: stretch;
  align-self: center;
  line-height: 1;
}
.ad-chip {
  display: block;
  text-align: center;
  font-family: var(--mono);
  font-size: 0.8em;
  line-height: 1;
  letter-spacing: 0.01em;
  white-space: nowrap;
  color: var(--paper);
  background: var(--ink);
  border-radius: 4px;
  padding: 0.32em 0.5em 0.3em;
}
.ad-pii-tag {
  position: absolute;
  left: 0;
  bottom: calc(100% - 4px);
  font-family: var(--mono);
  font-size: 12.5px;
  line-height: 1;
  letter-spacing: 0.06em;
  color: var(--red);
  white-space: nowrap;
  pointer-events: none;
}
</style>
