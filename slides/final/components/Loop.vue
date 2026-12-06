<script setup lang="ts">
// Slide 3: our MLOps loop as one path of seven stations, from the data to the app.
//   0  the whole path, quiet: the audience sees where it goes
//   1  data, training and tracking light up
//   2  the quality gate lights up, with its one red branch: a model that fails stays up
//   3  approval, registry and the app light up; the count of installs without a pass
// The order follows the demonstration runs (issue #67 comment): gate PASS, then a person
// approves, then the version is published in the registry, then the app installs it.
import { computed, unref } from 'vue'
import { useSlideContext } from '@slidev/client'
import { INSTALLS_WITHOUT_PASS } from '../data/gate'

const { $clicks } = useSlideContext()
const c = computed(() => Number(unref($clicks) ?? 0))

const STATIONS = [
  { tool: 'DVC', name: 'Data', line: 'each version is saved', beat: 1 },
  { tool: 'Vertex AI', name: 'Training', line: 'on a cloud GPU', beat: 1 },
  { tool: 'MLflow', name: 'Tracking', line: 'every run and model', beat: 1 },
  { tool: 'GitHub Actions', name: 'Quality gate', line: 'tests it on 1,080 values', beat: 2, gate: true },
  { tool: 'GitHub', name: 'Approval', line: 'a person says yes', beat: 3 },
  { tool: 'MLflow', name: 'Registry', line: 'gives it a version', beat: 3 },
  { tool: 'Laptop', name: 'App', line: 'installs it, checks the hash', beat: 3 },
]
</script>

<template>
  <div class="loop">
    <div class="zones">
      <span class="zone cloud eyebrow">In the cloud</span>
      <span class="zone lap eyebrow">On the laptop</span>
    </div>
    <div class="path">
      <template v-for="(s, i) in STATIONS" :key="s.name">
        <div class="st" :class="{ lit: c >= s.beat, gate: s.gate }">
          <div class="no mono">{{ String(i + 1).padStart(2, '0') }}</div>
          <div class="tool mono">{{ s.tool }}</div>
          <div class="name">{{ s.name }}</div>
          <div class="line">{{ s.line }}</div>
        </div>
        <svg v-if="i < STATIONS.length - 1" class="link" :class="{ lit: c >= STATIONS[i + 1].beat }" width="18" height="16" viewBox="0 0 18 16" aria-hidden="true">
          <line x1="1" y1="8" x2="13" y2="8" /><path d="M9 3l6 5-6 5" />
        </svg>
      </template>
    </div>
    <div class="branch" :class="{ on: c >= 2 }">
      <svg width="24" height="76" viewBox="0 0 24 76" aria-hidden="true"><line x1="12" y1="0" x2="12" y2="66" /><path d="M5 60l7 9 7-9" /></svg>
      <span class="label">If it fails, it <b>stays in the cloud</b>.</span>
    </div>
    <div class="count beat" :class="{ on: c >= 3 }">
      <span class="n figure-num">{{ INSTALLS_WITHOUT_PASS.n }} of {{ INSTALLS_WITHOUT_PASS.of }}</span>
      <span class="label">installs without a passing gate, in our demo runs</span>
    </div>
  </div>
</template>

<style scoped>
.loop {
  position: relative;
  margin-top: 30px;
}
.zones {
  display: grid;
  grid-template-columns: 965px 1fr;
  margin-bottom: 10px;
}
.zone {
  padding-bottom: 6px;
  border-bottom: 1px solid var(--ink);
}
.zone.lap {
  margin-left: 16px;
}
.path {
  display: flex;
  align-items: stretch;
}
.st {
  width: 145px;
  flex: none;
  padding: 12px 12px 14px;
  border: 1px solid var(--hair);
  border-radius: 8px;
  background: transparent;
  color: var(--muted-2);
  transition:
    background var(--t-mid) var(--ease),
    border-color var(--t-mid) var(--ease),
    color var(--t-mid) var(--ease),
    box-shadow var(--t-mid) var(--ease);
}
.st.lit {
  background: var(--card);
  border-color: rgba(22, 22, 22, 0.35);
  color: var(--ink);
  box-shadow: 0 10px 24px -18px rgba(22, 22, 22, 0.5);
}
.st.gate.lit {
  border-color: var(--ink);
  box-shadow:
    inset 0 0 0 1px var(--ink),
    0 10px 24px -18px rgba(22, 22, 22, 0.5);
}
.no {
  font-size: 12px;
  letter-spacing: 0.12em;
  opacity: 0.7;
}
.tool {
  margin-top: 10px;
  font-size: 13px;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  line-height: 1.25;
  min-height: 2.5em;
}
.name {
  margin-top: 4px;
  font-size: 22px;
  font-weight: 500;
  line-height: 1.15;
}
.line {
  margin-top: 6px;
  font-size: 18px;
  line-height: 1.3;
}
.link {
  flex: none;
  align-self: center;
  stroke: var(--hair);
  stroke-width: 1.5;
  fill: none;
  transition: stroke var(--t-mid) var(--ease);
}
.link.lit {
  stroke: var(--ink);
}
/* the one red idea: the branch under the gate */
.branch {
  position: absolute;
  left: 491px;
  top: 236px;
  display: flex;
  align-items: flex-end;
  gap: 10px;
  opacity: 0;
  transform: translateY(-6px);
  transition:
    opacity var(--t-mid) var(--ease),
    transform var(--t-slow) var(--ease-out);
}
.branch.on {
  opacity: 1;
  transform: none;
}
.branch svg {
  stroke: var(--red);
  stroke-width: 2;
  fill: none;
}
.branch .label {
  color: var(--ink);
  padding-bottom: 2px;
}
.branch b {
  font-weight: 500;
  color: var(--red);
}
.count {
  position: absolute;
  right: 0;
  top: 262px;
  width: 290px;
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding-left: 18px;
  border-left: 3px solid var(--ink);
}
.count .n {
  font-size: 48px;
  line-height: 1;
}
</style>
