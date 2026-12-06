<script setup lang="ts">
// The lesson slides: <Lessons set="model" /> or <Lessons set="mlops" />. Three rows, each with a
// small paper-cut picture, the number that carries the lesson against what it is compared with,
// a reference that says what both numbers are, a short lead and one plain sentence.
// The first row is there when the slide opens; each click adds the next one.
// The one red idea is the miss we keep on record (the second MLOps lesson).
// Words and numbers: data/lessons.ts.
import { computed, unref } from 'vue'
import { useSlideContext } from '@slidev/client'
import { MODEL_LESSONS, MLOPS_LESSONS } from '../data/lessons'
import LessonPicture from './LessonPicture.vue'

const { $clicks } = useSlideContext()
const c = computed(() => Number(unref($clicks) ?? 0))
const props = defineProps<{ set: 'model' | 'mlops' }>()
const LESSONS = computed(() => (props.set === 'model' ? MODEL_LESSONS : MLOPS_LESSONS))
</script>

<template>
  <div class="lessons">
    <div v-for="l in LESSONS" :key="l.lead" class="row beat" :class="{ on: c >= LESSONS.indexOf(l), alert: l.alert }">
      <LessonPicture class="pic" :kind="l.pic" :width="150" />
      <div class="fig">
        <div class="nums">
          <span class="figure-num main">{{ l.main.replace(' ', ' ') }}</span>
          <template v-if="l.versus">
            <span class="vs">vs</span>
            <span class="figure-num versus">{{ l.versus.replace(' ', ' ') }}</span>
          </template>
        </div>
        <div class="ref">{{ l.ref }}</div>
      </div>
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
  grid-template-columns: 150px 400px 1fr;
  column-gap: 32px;
  align-items: center;
  padding: 14px 0 15px;
  border-bottom: 1px solid var(--hair);
}
.pic {
  align-self: end;
}
.nums {
  display: flex;
  align-items: baseline;
  gap: 12px;
  white-space: nowrap;
}
.main {
  font-size: 44px;
  line-height: 1;
}
.vs {
  font-size: 18px;
  color: var(--muted-2);
}
.versus {
  font-size: 30px;
  line-height: 1;
  color: var(--muted);
}
.row.alert .main {
  color: var(--red);
}
.ref {
  margin-top: 6px;
  font-size: 18px;
  line-height: 1.3;
  color: var(--muted);
}
.lead {
  font-size: 24px;
  font-weight: 500;
  line-height: 1.2;
}
.sent {
  margin-top: 4px;
  font-size: 20px;
  line-height: 1.35;
  color: var(--muted);
}
</style>
