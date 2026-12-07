<script setup lang="ts">
// Results as rows of bars drawn to scale: a label, a bar, the number, and an optional status.
//   rows    { label, sub?, value, display, tone?, at?, status? }
//           tone    'ink' (default), 'soft' for a model we did not keep, 'red' for the alert
//           at      the click from which the row shows (0: when the slide opens)
//           status  { text, kind: 'pass' | 'fail' }, a short verdict under the number
//   max     the value of a full bar
//   marker  { value, label, at? }, a dashed reference line across the rows, shown from click at
// The bar grows from zero when its row appears (a CSS transition, so it starts at once).
import { computed, unref } from 'vue'
import { useSlideContext } from '@slidev/client'

type Row = { label: string; sub?: string; value: number; display: string; tone?: 'ink' | 'soft' | 'red'; at?: number; status?: { text: string; kind: 'pass' | 'fail' } }
const props = withDefaults(defineProps<{ title?: string; rows: Row[]; max: number; marker?: { value: number; label: string; at?: number }; track?: number; labelWidth?: number }>(), { track: 300, labelWidth: 220 })

const { $clicks } = useSlideContext()
const c = computed(() => Number(unref($clicks) ?? 0))
const on = (r: { at?: number }) => c.value >= (r.at ?? 0)
const w = (v: number) => (props.track * v) / props.max
const markerX = computed(() => (props.marker ? props.labelWidth + 20 + w(props.marker.value) : 0))
</script>

<template>
  <div class="counts">
    <div v-if="title" class="eyebrow head">{{ title }}</div>
    <div class="rows" :style="{ '--lw': labelWidth + 'px', '--tw': track + 'px' }">
      <div v-for="r in rows" :key="r.label" class="row" :class="[r.tone ?? 'ink', { on: on(r) }]">
        <div class="lab">
          <span class="l">{{ r.label }}</span>
          <span v-if="r.sub" class="s">{{ r.sub }}</span>
        </div>
        <div class="track"><div class="fill" :style="{ width: (on(r) ? w(r.value) : 0) + 'px' }" /></div>
        <div class="num">
          <span class="figure-num">{{ r.display }}</span>
          <span v-if="r.status" class="st" :class="r.status.kind">
            <svg v-if="r.status.kind === 'pass'" viewBox="0 0 12 12" aria-hidden="true"><path d="M2 6.4 4.8 9 10 3" /></svg>
            <svg v-else viewBox="0 0 12 12" aria-hidden="true"><path d="M3 3l6 6M9 3l-6 6" /></svg>
            {{ r.status.text }}
          </span>
        </div>
      </div>
      <div v-if="marker" class="marker" :class="{ on: on(marker) }" :style="{ left: markerX + 'px' }">
        <span class="ml">{{ marker.label }}</span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.counts {
  border-top: 1px solid var(--ink);
}
.head {
  display: block;
  padding: 10px 0 4px;
}
.rows {
  position: relative;
  padding-bottom: 30px;
}
.row {
  display: grid;
  grid-template-columns: var(--lw) var(--tw) 1fr;
  column-gap: 20px;
  align-items: center;
  padding: 12px 0;
  border-bottom: 1px solid var(--hair);
  opacity: 0;
  transform: translateY(6px);
  transition:
    opacity var(--t-mid) var(--ease),
    transform var(--t-slow) var(--ease-out);
}
.row.on {
  opacity: 1;
  transform: none;
}
.lab {
  display: flex;
  flex-direction: column;
}
.l {
  font-size: 21px;
  font-weight: 500;
  line-height: 1.2;
}
.s {
  font-size: 18px;
  line-height: 1.3;
  color: var(--muted);
}
.track {
  height: 18px;
  background: var(--wash);
}
.fill {
  height: 100%;
  background: var(--ink);
  transition: width 700ms var(--ease-out);
}
.soft .fill {
  background: color-mix(in srgb, var(--ink) 35%, var(--paper));
}
.soft .l,
.soft .figure-num {
  color: var(--muted);
}
.red .fill {
  background: var(--red);
}
.num {
  display: flex;
  flex-direction: column;
  white-space: nowrap;
}
.num .figure-num {
  font-size: 34px;
  line-height: 1;
}
.st {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-top: 4px;
  font-size: 18px;
}
.st svg {
  width: 13px;
  height: 13px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.8;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.st.fail {
  color: var(--red);
}
.marker {
  position: absolute;
  top: 0;
  bottom: 0;
  border-left: 1.5px dashed rgba(22, 22, 22, 0.55);
  opacity: 0;
  transition: opacity var(--t-mid) var(--ease);
}
.marker.on {
  opacity: 1;
}
.ml {
  position: absolute;
  bottom: 4px;
  right: 6px;
  font-family: var(--mono);
  font-size: 16px;
  letter-spacing: 0.04em;
  color: var(--muted);
  white-space: nowrap;
}
</style>
