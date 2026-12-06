<script setup lang="ts">
// MLOps slide: what MLflow keeps for us. One panel per click: training runs, gate verdicts,
// the model registry. Words and examples: data/mlflow.ts.
import { computed, unref } from 'vue'
import { useSlideContext } from '@slidev/client'
import { MLFLOW_PARTS } from '../data/mlflow'

const { $clicks } = useSlideContext()
const c = computed(() => Number(unref($clicks) ?? 0))
</script>

<template>
  <div class="mf">
    <div v-for="(p, i) in MLFLOW_PARTS" :key="p.id" class="panel beat" :class="{ on: c >= i }">
      <div class="no mono">{{ String(i + 1).padStart(2, '0') }}</div>
      <div class="title">{{ p.title }}</div>
      <div class="tool mono">{{ p.tool }}</div>
      <div class="what">{{ p.what }}</div>
      <div class="ex mono">{{ p.example }}</div>
    </div>
    <svg class="links" width="1136" height="20" aria-hidden="true">
      <g v-for="i in 2" :key="i" :class="{ on: c >= i }">
        <line :x1="i * 384 - 24" y1="10" :x2="i * 384 - 4" y2="10" />
        <path :d="`M${i * 384 - 10} 4l6 6-6 6`" />
      </g>
    </svg>
  </div>
</template>

<style scoped>
.mf {
  position: relative;
  margin-top: 22px;
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  column-gap: 32px;
}
.panel {
  background: var(--card);
  border: 1px solid var(--hair);
  border-radius: 10px;
  padding: 16px 18px 18px;
  box-shadow: 0 14px 28px -22px rgba(22, 22, 22, 0.45);
}
.no {
  font-size: 12px;
  letter-spacing: 0.12em;
  color: var(--muted-2);
}
.title {
  margin-top: 8px;
  font-size: 26px;
  font-weight: 500;
}
.tool {
  margin-top: 2px;
  font-size: 13px;
  letter-spacing: 0.08em;
  color: var(--muted-2);
}
.what {
  margin-top: 12px;
  font-size: 20px;
  line-height: 1.35;
  min-height: 3.9em;
}
.ex {
  margin-top: 12px;
  display: inline-block;
  font-size: 14px;
  color: var(--paper);
  background: var(--ink);
  border-radius: 3px;
  padding: 3px 8px;
}
.links {
  position: absolute;
  left: 0;
  top: 50%;
  pointer-events: none;
}
.links g {
  stroke: var(--hair);
  stroke-width: 1.5;
  fill: none;
  transition: stroke var(--t-mid) var(--ease);
}
.links g.on {
  stroke: var(--ink);
}
</style>
