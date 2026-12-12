<script setup lang="ts">
// The lesson slide: <Lessons />. Three rows, read from left to right: the lesson (a short lead
// and one plain sentence), then the number that carries it, against what it is compared with,
// with a reference that says what the number is, and at the far right a small paper-cut
// picture. The first row is there when the slide opens; each click adds the next one.
// Every number is ink: none of the three lessons is a refusal or a failure.
// Words and numbers: data/lessons.ts.
import { computed, unref } from 'vue'
import { useSlideContext } from '@slidev/client'
import { LESSONS } from '../data/lessons'
import LessonPicture from './LessonPicture.vue'

const { $clicks } = useSlideContext()
const c = computed(() => Number(unref($clicks) ?? 0))
// Keep each number with the word or unit after it, such as "8 bits", "150 MB" or "36 h".
const glue = (s: string) => s.replace(/(\d) (?=\S)/g, '$1\u00a0')
</script>

<template>
  <div class="lessons">
    <div v-for="(l, i) in LESSONS" :key="l.lead" class="row beat" :class="{ on: c >= i }">
      <div class="txt">
        <div class="lead">{{ l.lead }}</div>
        <div class="sent">{{ glue(l.text) }}</div>
      </div>
      <div class="fig">
        <div class="nums">
          <span class="figure-num main" :class="{ phrase: !l.ref }">{{ glue(l.main) }}</span>
          <template v-if="l.versus">
            <span class="vs">vs</span>
            <span class="figure-num versus">{{ glue(l.versus) }}</span>
          </template>
        </div>
        <div v-if="l.ref" class="ref">{{ l.ref }}</div>
      </div>
      <LessonPicture class="pic" :kind="l.pic" :width="150" />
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
  grid-template-columns: 1fr 300px 150px;
  column-gap: 40px;
  align-items: center;
  padding: 20px 0 21px;
  border-bottom: 1px solid var(--hair);
}
.pic {
  align-self: end;
}
.lead {
  font-size: 24px;
  font-weight: 500;
  line-height: 1.2;
}
.sent {
  margin-top: 6px;
  text-wrap: pretty;
  font-size: 20px;
  line-height: 1.35;
  color: var(--muted);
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
.main.phrase {
  font-size: 28px;
  line-height: 1.15;
  white-space: normal;
  text-wrap: balance;
}
.vs {
  font-size: 20px;
  color: var(--muted);
}
.versus {
  font-size: 30px;
  line-height: 1;
  color: var(--muted);
}
.ref {
  margin-top: 6px;
  text-wrap: balance;
  font-size: 18px;
  line-height: 1.3;
  color: var(--muted);
}
</style>
