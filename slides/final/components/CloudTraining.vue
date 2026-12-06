<script setup lang="ts">
// MLOps slide: data and training in the cloud. Three states:
//   0  DVC: a version in Git points to one exact file in the bucket
//   1  Vertex AI custom jobs: the GPUs we used, how long, what it cost
//   2  the surprise: we waited longer for a GPU than we computed on it; placement retries
// Numbers: data/cloud.ts.
import { computed, unref } from 'vue'
import { useSlideContext } from '@slidev/client'
import { DVC_EXAMPLE, GPU_RUNS, GPU_TIME, STUDENT_PHASE_BILL, PLACEMENT } from '../data/cloud'

const { $clicks } = useSlideContext()
const c = computed(() => Number(unref($clicks) ?? 0))
const W = 520
const total = GPU_TIME.computeH + GPU_TIME.waitH
const cw = (W * GPU_TIME.computeH) / total
</script>

<template>
  <div class="ct">
    <div class="col">
      <div class="gh eyebrow">DVC / every version, one exact file</div>
      <div class="dvc">
        <div class="box">
          <div class="mono k">Git</div>
          <div class="mono f">{{ DVC_EXAMPLE.pointer }}</div>
          <div class="label muted">a small pointer file</div>
        </div>
        <svg width="54" height="16" viewBox="0 0 54 16" aria-hidden="true"><line x1="2" y1="8" x2="44" y2="8" /><path d="M38 2l8 6-8 6" /></svg>
        <div class="box">
          <div class="mono k">Cloud Storage</div>
          <div class="mono f">sha256 {{ DVC_EXAMPLE.sha256Short }}...</div>
          <div class="label muted">the exact data or model</div>
        </div>
      </div>
      <p class="label note">Data, test sets and models: each version can be fetched again, byte for byte.</p>
    </div>

    <div class="col">
      <div class="gh eyebrow">Vertex AI / one GPU per training job</div>
      <div class="beat" :class="{ on: c >= 1 }">
        <div v-for="r in GPU_RUNS" :key="r.gpu" class="gpu">
          <span class="g mono">{{ r.gpu }}</span>
          <span class="w">{{ r.what }}</span>
          <span class="t figure-num">{{ r.time }}</span>
        </div>
        <p class="label note">Two days of student runs: {{ STUDENT_PHASE_BILL.gross }}, paid by education credits.</p>
      </div>
      <div class="beat wait" :class="{ on: c >= 2 }">
        <div class="bar">
          <div class="cmp" :style="{ width: cw + 'px' }" />
          <div class="wt" :style="{ width: W - cw + 'px' }" />
        </div>
        <div class="legend">
          <span><b class="figure-num">{{ GPU_TIME.computeH }} h</b> computing</span>
          <span><b class="figure-num">{{ GPU_TIME.waitH }} h</b> waiting for a GPU</span>
        </div>
        <p class="label note">No GPU free? The job is retried, up to {{ PLACEMENT.maxSubmissions }} times, and logged apart from real failures.</p>
      </div>
    </div>
  </div>
</template>

<style scoped>
.ct {
  margin-top: 18px;
  display: grid;
  grid-template-columns: 1fr 1fr;
  column-gap: 56px;
}
.gh {
  color: var(--ink);
  padding-bottom: 6px;
  border-bottom: 1px solid var(--ink);
  margin-bottom: 14px;
}
.dvc {
  display: flex;
  align-items: center;
  gap: 8px;
}
.box {
  flex: 1;
  background: var(--card);
  border: 1px solid var(--hair);
  border-radius: 8px;
  padding: 10px 12px;
}
.box .k {
  font-size: 13px;
  letter-spacing: 0.12em;
  text-transform: uppercase;
  color: var(--muted-2);
}
.box .f {
  margin: 4px 0 2px;
  font-size: 15px;
  color: var(--ink);
}
.dvc svg {
  flex: none;
  stroke: var(--ink);
  stroke-width: 1.5;
  fill: none;
}
.note {
  margin-top: 10px;
  color: var(--muted);
}
.gpu {
  display: grid;
  grid-template-columns: 96px 1fr auto;
  align-items: baseline;
  padding: 7px 0;
  border-bottom: 1px solid var(--hair);
}
.gpu .g {
  font-size: 15px;
  color: var(--ink);
}
.gpu .w {
  font-size: 20px;
}
.gpu .t {
  font-size: 28px;
}
.wait {
  margin-top: 16px;
}
.bar {
  display: flex;
  height: 16px;
}
.cmp {
  background: var(--ink);
}
.wt {
  background: repeating-linear-gradient(135deg, rgba(22, 22, 22, 0.28) 0 3px, transparent 3px 7px);
  border: 1px solid rgba(22, 22, 22, 0.28);
}
.legend {
  display: flex;
  justify-content: space-between;
  margin-top: 6px;
  font-size: 18px;
}
.legend b {
  font-size: 24px;
  font-weight: 500;
}
</style>
