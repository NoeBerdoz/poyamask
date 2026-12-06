<script setup lang="ts">
// Slide 4: what compression bought. One row per step, from the fine-tuned teacher to the
// int8 student: a size bar drawn to scale, how many times smaller, and the recall it kept.
//   0  the teacher alone
//   1  the smaller dictionary and int8: each new bar starts at the size of the row above
//      and shrinks to its own, so the eye follows the size going down
//   2  the student, under the goal line, and its 8.07 times
// Numbers: data/size.ts (docs/distillation.md lines 433 to 436).
import { computed, unref } from 'vue'
import { useSlideContext } from '@slidev/client'
import { SIZE_PATH, O3_LIMIT_BYTES, STUDENT_TIMES_SMALLER } from '../data/size'
import { mb, times } from '../data/util'

const { $clicks } = useSlideContext()
const c = computed(() => Number(unref($clicks) ?? 0))

const MAXW = 470 // px for the teacher's bytes
const ref0 = SIZE_PATH[0].bytes
const w = (bytes: number) => (MAXW * bytes) / ref0
const BEAT = [0, 1, 1, 2] // the click at which each row appears
const rows = computed(() =>
  SIZE_PATH.map((s, i) => {
    const shown = c.value >= BEAT[i]
    const prev = i > 0 ? SIZE_PATH[i - 1].bytes : s.bytes
    return {
      ...s,
      shown,
      width: shown ? w(s.bytes) : w(prev),
      mbText: Math.round(+mb(s.bytes, 0)).toLocaleString('en-US'),
      x: i === 0 ? '1' : times(ref0, s.bytes),
      student: i === SIZE_PATH.length - 1,
    }
  }),
)
const limitX = w(O3_LIMIT_BYTES)
</script>

<template>
  <div class="size">
    <div class="head caption">
      <span>Step</span><span>Size on disk</span><span class="r">Smaller</span><span class="r">Recall kept</span>
    </div>
    <div v-for="r in rows" :key="r.id" class="row" :class="{ on: r.shown, student: r.student }">
      <div class="stepcell">
        <div class="lbl">{{ r.label }}</div>
        <div class="det">{{ r.detail }}</div>
      </div>
      <div class="barcell">
        <div class="bar" :style="{ width: r.width + 'px' }" />
        <span class="mbv figure-num">{{ r.mbText }} MB</span>
      </div>
      <div class="r xv figure-num">{{ r.student ? STUDENT_TIMES_SMALLER : r.x }}x</div>
      <div class="r rec">
        <span class="figure-num">{{ r.t2dev.n }}</span><span class="of"> of {{ r.t2dev.of.toLocaleString('en-US') }}</span>
      </div>
    </div>
    <div class="limit" :class="{ on: c >= 2 }" :style="{ left: 300 + limitX + 'px' }">
      <span class="eyebrow">Goal: 8x smaller</span>
    </div>
  </div>
</template>

<style scoped>
.size {
  position: relative;
  margin-top: 30px;
  --cols: 300px 560px 1fr 170px;
}
.head,
.row {
  display: grid;
  grid-template-columns: var(--cols);
  align-items: center;
}
.head {
  font-family: var(--mono);
  font-size: var(--fs-eyebrow);
  letter-spacing: 0.16em;
  text-transform: uppercase;
  padding-bottom: 8px;
  border-bottom: 1px solid var(--ink);
}
.r {
  text-align: right;
}
.row {
  height: 74px;
  border-bottom: 1px solid var(--hair);
  opacity: 0;
  transition: opacity var(--t-mid) var(--ease);
}
.row.on {
  opacity: 1;
}
.lbl {
  font-size: 22px;
  font-weight: 500;
  line-height: 1.2;
}
.det {
  font-size: 18px;
  color: var(--muted-2);
  line-height: 1.25;
}
.barcell {
  display: flex;
  align-items: center;
  gap: 12px;
}
.bar {
  height: 22px;
  background: var(--ink);
  border-radius: 1px;
  transition: width 700ms var(--ease-out);
}
.mbv {
  font-size: 22px;
  white-space: nowrap;
}
.xv {
  font-size: 30px;
}
.rec .figure-num {
  font-size: 30px;
}
.of {
  font-size: 18px;
  color: var(--muted-2);
}
.row.student .lbl,
.row.student .xv {
  color: var(--ink);
}
.row.student .xv {
  font-size: 40px;
}
.limit {
  position: absolute;
  top: 34px;
  bottom: -30px;
  border-left: 1.5px dashed var(--ink);
  opacity: 0;
  transition: opacity var(--t-mid) var(--ease);
}
.limit.on {
  opacity: 1;
}
.limit .eyebrow {
  position: absolute;
  bottom: -2px;
  left: 8px;
  white-space: nowrap;
  color: var(--ink);
}
</style>
