---
part: 2
eyebrow: Step 1 of 3, fine-tuning
clicks: 2
---

<script setup lang="ts">
// Numbers: data/build.ts (PUBLISHED, TEACHER_V1, TEACHER_V2, V1_WRONG), each with its source line
// in docs/teacher.md. Left, how we fine-tuned: version 1, what was wrong, version 2, one group per
// click. Right, the three models on the same test texts (T2-dev, our 100 development texts,
// 1,080 values, data/testset.ts), one bar per click.
import { PUBLISHED, TEACHER_V1, TEACHER_V2 } from '../data/build'
import { T2_DEV } from '../data/testset'
import { pct } from '../data/util'

const P = (n: number) => pct({ n, of: T2_DEV.values })
const groups = [
  {
    head: 'Version 1',
    at: 0,
    lines: [
      { k: 'Data', v: `${TEACHER_V1.rows} public sentences and finance documents` },
      { k: 'Training', v: `${TEACHER_V1.epochs} epochs, ${TEACHER_V1.time} on Vertex AI` },
    ],
  },
  {
    head: 'What was wrong',
    at: 1,
    lines: [
      { k: 'Data', v: 'No tables and no Swiss dates, unlike our texts' },
      { k: 'Labels', v: 'A row said "none" for types its dataset skips' },
    ],
  },
  {
    head: 'Version 2',
    at: 2,
    lines: [
      { k: 'Data', v: `${TEACHER_V2.replaced} rows became tables and document extracts` },
      { k: 'Training', v: `Each row teaches only its own labels. ${TEACHER_V2.epochs} epoch.` },
    ],
  },
]
const rows = [
  { label: 'GLiNER2-PII', sub: 'as published', value: PUBLISHED.t2dev.n, display: P(PUBLISHED.t2dev.n), at: 0 },
  { label: 'Our version 1', sub: 'behind the public model', value: TEACHER_V1.t2dev.n, display: P(TEACHER_V1.t2dev.n), tone: 'soft' as const, at: 1 },
  { label: 'Our version 2', sub: 'ahead of the public model', value: TEACHER_V2.t2dev.n, display: P(TEACHER_V2.t2dev.n), at: 2 },
]
</script>

# We fine-tuned *the teacher* twice

Each run is a Vertex AI job on versioned data, tracked in MLflow.

<div class="ft-cols">
  <div class="ft-story">
    <div v-for="g in groups" :key="g.head" class="ft-group" :class="{ on: $clicks >= g.at }">
      <div class="eyebrow">{{ g.head }}</div>
      <div v-for="l in g.lines" :key="l.k + l.v" class="ft-line">
        <span class="k">{{ l.k }}</span>
        <span class="v">{{ l.v }}</span>
      </div>
    </div>
    <p class="ft-note" :class="{ on: $clicks >= 2 }">We changed several things at once, so we claim no single cause.</p>
  </div>
  <CountRows title="Same test texts for all three, share hidden" :rows="rows" :max="T2_DEV.values" :marker="{ value: PUBLISHED.t2dev.n, label: `public model ${P(PUBLISHED.t2dev.n)}`, at: 1 }" :track="150" :label-width="240" />
</div>

<style>
.ft-cols {
  display: grid;
  grid-template-columns: 560px minmax(0, 1fr);
  column-gap: 44px;
  align-items: start;
  margin-top: 24px;
}
.ft-story {
  border-top: 1px solid var(--ink);
}
.ft-group {
  padding: 10px 0 8px;
  border-bottom: 1px solid var(--hair);
  opacity: 0;
  transform: translateY(6px);
  transition:
    opacity var(--t-mid) var(--ease),
    transform var(--t-slow) var(--ease-out);
}
.ft-group .eyebrow {
  display: block;
  margin-bottom: 4px;
}
.ft-line {
  display: grid;
  grid-template-columns: 96px 1fr;
  align-items: baseline;
  padding: 3px 0;
}
.ft-line .k {
  font-family: var(--mono);
  font-size: 13px;
  letter-spacing: 0.12em;
  text-transform: uppercase;
  color: var(--muted-2);
}
.ft-line .v {
  font-size: 20px;
  line-height: 1.3;
}
.ft-note {
  margin: 12px 0 0;
  font-size: 18px;
  line-height: 1.3;
  color: var(--muted);
  opacity: 0;
  transition: opacity var(--t-mid) var(--ease);
}
.ft-group.on,
.ft-note.on {
  opacity: 1;
  transform: none;
}
</style>

<!--
Target time 0:40. [speaker] Block 2 starts here: a new speaker.

Step 1. The public model has no label for titles or ages, so we fine-tuned it. Version 1 learned from 50,000 public rows, two epochs.
[click] 80.1 percent, behind the public model. The rows had no tables and no Swiss dates, unlike our texts. And a row said "none" for types its dataset skips.
[click] Version 2 added tables and document extracts, trained each row on its own labels, one epoch: 91.8 percent, ahead. Several changes, so no single cause.

Counts, of 1,080 test values: published model 959, teacher v1 865, teacher v2 991. Same 100 test texts for all three (T2-dev, our development texts). The public model alone found 67 of 461 titles (14.5 percent) and 19 of 379 ages (5.0 percent) on T1 OpenPII-1M.
If asked about the data: version 1 had 40,000 OpenPII-1M sentences and 10,000 Gretel finance documents. Version 2 replaced 5,000 of them with 3,000 tables, 1,500 document extracts and 500 short texts. The rows are versioned with DVC, and each run logs its recipe and data hash to MLflow. Version 1 is MLflow run dae301b6.
If asked what was wrong in numbers: v1 lost 165 values that the public model found, 74 of them in CSV tables. None of its training dates had the Swiss form, like 01.01.2025, and only 121 of 50,000 rows had a Swiss IBAN. The longer it trained on public data, the more it forgot what the public model did well.
If asked what else changed: version 2 also used a learning rate that decays, and its operating point asks for 31 of the 35 labels at a cutoff of 0.40. So we report the comparison, not one cause.
If asked: these are the selected checkpoints, not every attempt. An earlier v1 job stopped at update 4,012, and v2 is its run 2.

Sources: docs/teacher.md (line 3 operating point, line 7 the v2 data, line 9 the v2 training, lines 143 to 144 the v1 data, line 213 the v1 run, line 241 results, lines 249 to 264 why v1 was below, line 52 v2 on T2-dev), results/recall_per_type.csv (lines 181, 198), docs/baselines.md (line 126). Hidden: personal values fully masked in T2-dev, our development texts, model alone.
-->
