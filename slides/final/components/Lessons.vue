<script setup lang="ts">
// The lesson slides: <Lessons set="model" /> or <Lessons set="mlops" />. Three rows: the number, a short lead, one plain sentence.
// The first row is there when the slide opens; each click adds the next one.
// The one red idea is the miss we keep on record (lesson 2), so the headline's emphasis is
// only a slot: slide 12 drops it (see 12-learned.md).
// Words and numbers: data/lessons.ts.
import { computed, unref } from 'vue'
import { useSlideContext } from '@slidev/client'
import { MODEL_LESSONS, MLOPS_LESSONS } from '../data/lessons'

const { $clicks } = useSlideContext()
const c = computed(() => Number(unref($clicks) ?? 0))
const props = defineProps<{ set: 'model' | 'mlops' }>()
const LESSONS = computed(() => (props.set === 'model' ? MODEL_LESSONS : MLOPS_LESSONS))
</script>

<template>
  <div class="lessons">
    <div v-for="(l, i) in LESSONS" :key="l.lead" class="row beat" :class="{ on: c >= i, alert: l.alert }">
      <div class="no mono">{{ String(i + 1).padStart(2, '0') }}</div>
      <div class="num figure-num">{{ l.number }}</div>
      <div class="txt">
        <div class="lead">{{ l.lead }}</div>
        <div class="sent">{{ l.text }}</div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.lessons {
  margin-top: 26px;
  border-top: 1px solid var(--ink);
}
.row {
  display: grid;
  grid-template-columns: 56px 300px 1fr;
  align-items: baseline;
  padding: 14px 0 16px;
  border-bottom: 1px solid var(--hair);
}
.no {
  font-size: 13px;
  letter-spacing: 0.12em;
  color: var(--muted-2);
}
.num {
  font-size: 46px;
  line-height: 1;
  white-space: nowrap;
}
.row.alert .num {
  color: var(--red);
}
.lead {
  font-size: 24px;
  font-weight: 500;
  line-height: 1.2;
}
.sent {
  margin-top: 2px;
  font-size: 20px;
  line-height: 1.35;
  color: var(--muted);
}
</style>
