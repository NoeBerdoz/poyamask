<script setup lang="ts">
// One personal value in running text, drawn the way our app draws it: the value and its
// placeholder share one cell. The value turns red when the app finds it (f), folds away for its
// placeholder when the app replaces it (m), and unfolds again when the answer comes back (r). In
// the answer, a value arrives as its placeholder (start="chip") and only r runs. All three are
// 0 to 1, set by the slide's clicks.
// The cell takes the width of the face it shows, so the chip fits its own text, as in the text the
// app sends. Between the two widths it tweens, while the narrower face is the one in view, so the
// text around it closes up smoothly and nothing overlaps. Both widths are measured once the
// fonts are in; until then the cell keeps the widest face, as before.
import { computed, nextTick, ref } from 'vue'
import { onSlideEnter } from '@slidev/client'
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

// the cell's width: the value's (0) or the chip's (1). Masking shrinks it while the chip unfolds
// (flip: the new face shows from 0.36); restoring widens it while the chip folds away, before
// the value unfolds.
const vEl = ref<HTMLElement | null>(null)
const cEl = ref<HTMLElement | null>(null)
const wv = ref(0)
const wc = ref(0)
function measure() {
  wv.value = vEl.value?.offsetWidth ?? 0
  wc.value = cEl.value?.offsetWidth ?? 0
}
// Slidev mounts the next slide while it is hidden, when all widths and heights are zero.
onSlideEnter(async () => {
  await nextTick()
  await document.fonts.ready
  measure()
})
const clamp = (x: number) => Math.max(0, Math.min(1, x))
const smooth = (t: number) => t * t * (3 - 2 * t)
const chipShare = computed(() => {
  const { m, r, start } = props
  if (start === 'chip' || r > 0) return 1 - smooth(clamp(r / 0.36))
  return smooth(clamp((m - 0.36) / 0.64))
})
const cell = computed(() => (wv.value && wc.value ? { width: `${(wv.value + (wc.value - wv.value) * chipShare.value).toFixed(2)}px` } : undefined))

// the type the app writes above a value while it shows what it found
const tagStyle = computed(() => {
  const on = Math.max(0, Math.min(props.f, 1 - props.m * 4))
  return { opacity: props.r > 0 ? 0 : on, transform: `translateY(${((1 - props.f) * 3).toFixed(1)}px)` }
})
</script>

<template>
  <span class="ad-pii" :style="cell">
    <span ref="vEl" class="ad-pii-v" :style="faces.value">{{ val.text }}</span>
    <span ref="cEl" class="ad-pii-c" :style="faces.chip"><span class="ad-chip">{{ val.ph }}</span></span>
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
/* each face keeps its own width, at the start of the cell, so both can be measured */
.ad-pii-v {
  justify-self: start;
  border-radius: 3px;
  white-space: nowrap;
}
.ad-pii-c {
  justify-self: start;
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
