<script setup lang="ts">
// MLOps slide: from the registry to the app. Four checks in a row, then what happens when a
// download fails. States:
//   0  the registry version and the backend's check
//   1  the signed link, the app's checks, the install
//   2  a failed download keeps the last good version (demo scenario 4)
// Words: data/delivery.ts.
import { computed, unref } from 'vue'
import { useSlideContext } from '@slidev/client'
import { DELIVERY_STEPS, KEEPS_LAST_GOOD } from '../data/delivery'

const { $clicks } = useSlideContext()
const c = computed(() => Number(unref($clicks) ?? 0))
const BEAT = [0, 1, 1, 1]
</script>

<template>
  <div class="dl">
    <div class="row">
      <div class="reg">
        <div class="mono k">MLflow registry</div>
        <div class="name">pii-student-demo</div>
        <div class="mono v">v1</div>
      </div>
      <template v-for="(s, i) in DELIVERY_STEPS" :key="s.title">
        <svg class="arr" :class="{ on: c >= BEAT[i] }" width="26" height="16" viewBox="0 0 26 16" aria-hidden="true"><line x1="2" y1="8" x2="18" y2="8" /><path d="M13 3l6 5-6 5" /></svg>
        <div class="st beat" :class="{ on: c >= BEAT[i] }">
          <div class="no mono">{{ String(i + 1).padStart(2, '0') }}</div>
          <div class="t">{{ s.title }}</div>
          <div class="l">{{ s.line }}</div>
        </div>
      </template>
    </div>
    <div class="fail beat" :class="{ on: c >= 2 }">
      <div class="eyebrow">If the download fails</div>
      <p>The app keeps the last good version. In our demo, the {{ KEEPS_LAST_GOOD.failed }} download was blocked on purpose: the app kept {{ KEEPS_LAST_GOOD.kept }} and still masked with it.</p>
    </div>
  </div>
</template>

<style scoped>
.dl {
  margin-top: 22px;
}
.row {
  display: flex;
  align-items: stretch;
}
.reg,
.st {
  flex: 1;
  border-radius: 8px;
  padding: 12px 12px 14px;
}
.reg {
  flex: 0 0 170px;
  background: var(--ink);
  color: var(--paper);
}
.reg .k {
  font-size: 12px;
  letter-spacing: 0.1em;
  text-transform: uppercase;
  opacity: 0.7;
}
.reg .name {
  margin-top: 10px;
  font-size: 20px;
  font-weight: 500;
}
.reg .v {
  margin-top: 4px;
  font-size: 15px;
}
.st {
  background: var(--card);
  border: 1px solid var(--hair);
}
.no {
  font-size: 12px;
  letter-spacing: 0.12em;
  color: var(--muted-2);
}
.t {
  margin-top: 8px;
  font-size: 22px;
  font-weight: 500;
}
.l {
  margin-top: 6px;
  font-size: 18px;
  line-height: 1.3;
}
.arr {
  flex: none;
  align-self: center;
  stroke: var(--hair);
  stroke-width: 1.5;
  fill: none;
}
.arr.on {
  stroke: var(--ink);
}
.fail {
  margin-top: 26px;
  max-width: 820px;
  border-left: 3px solid var(--ink);
  padding-left: 18px;
}
.fail .eyebrow {
  color: var(--ink);
}
.fail p {
  margin-top: 6px;
  font-size: 22px;
  line-height: 1.35;
}
</style>
