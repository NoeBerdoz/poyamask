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
// a number and its unit stay on one line (a no-break space, written as an escape)
const nb = (s: string) => s.replace(' ', '\u00a0')
// in a sentence, a number stays with the word after it: "8 bits", "150 MB", "3 December"
const glue = (s: string) => s.replace(/(\d) (?=\S)/g, '$1\u00a0')
// a name with a hyphen, such as T2-dev, stays on one line
const parts = (s: string) => s.split(/(\S+-\S+)/).filter(Boolean).map((t) => ({ t, keep: /\S-\S/.test(t) }))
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
          <span class="figure-num main">{{ nb(l.main) }}</span>
          <template v-if="l.versus">
            <span class="vs">vs</span>
            <span class="figure-num versus">{{ nb(l.versus) }}</span>
          </template>
        </div>
        <div class="ref"><span v-for="(p, k) in parts(l.ref)" :key="k" :class="{ keep: p.keep }">{{ p.t }}</span></div>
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
.vs {
  font-size: 20px;
  color: var(--muted);
}
.versus {
  font-size: 30px;
  line-height: 1;
  color: var(--muted);
}
.keep {
  white-space: nowrap;
}
.ref {
  margin-top: 6px;
  text-wrap: balance;
  font-size: 18px;
  line-height: 1.3;
  color: var(--muted);
}
</style>
