---
part: 2
eyebrow: Step 1 of 3, fine-tuning
clicks: 2
---

<script setup lang="ts">
// Numbers: data/build.ts (PUBLISHED, TEACHER_V1, TEACHER_V2, WHY_FINETUNE), each with its source line.
import { PUBLISHED, TEACHER_V1, TEACHER_V2, WHY_FINETUNE } from '../data/build'
import { T2_DEV } from '../data/testset'
import { pct } from '../data/util'

const P = (n: number) => pct({ n, of: T2_DEV.values })
const why = [
  { k: 'Titles', v: `Found ${pct(WHY_FINETUNE.titles)} on the ${WHY_FINETUNE.sample} sample. It has no label for them.` },
  { k: 'Ages', v: `Found ${pct(WHY_FINETUNE.ages)} on the same sample, for the same reason.` },
  { k: 'Swiss', v: `Hid ${pct(WHY_FINETUNE.swissPublished)} on T1-Swiss, all entity types.` },
  { k: 'Targets', v: 'A better teacher gives the student better training targets.' },
]
const rows = [
  { label: 'Teacher v1', sub: 'public training rows', value: TEACHER_V1.t2dev.n, display: P(TEACHER_V1.t2dev.n), tone: 'soft', at: 1 },
  { label: 'Teacher v2', sub: '+ tables and document extracts', value: TEACHER_V2.t2dev.n, display: P(TEACHER_V2.t2dev.n), at: 2 },
]
</script>

# We fine-tuned *the teacher* to catch what was missed

One cloud GPU per job, a T4 for v1 and an L4 for v2, every run tracked in MLflow.

<div class="build-cols">
  <HowItRan title="Why we fine-tuned, published model alone" :rows="why" />
  <CountRows title="T2-dev, 1,080 values, share hidden" :rows="rows" :max="T2_DEV.values" :marker="{ value: PUBLISHED.t2dev.n, label: `published model ${P(PUBLISHED.t2dev.n)}` }" :track="210" :label-width="230" />
</div>

<!--
Target time 0:45. [speaker] Block 2 starts here: a new speaker.

Step 1, the teacher. Why fine-tune? The public model misses values we must protect. On a public sample it found 14.5 percent of titles and 5 percent of ages: it has no label for them. On our Swiss set it hid 78.3 percent.
We fine-tuned the teacher to give the student better training targets.
[click] Version 1 hid 80.1 percent of our test values, less than the public model.
[click] Version 2 used a new recipe, with tables and document extracts. It hid 91.8 percent.

Counts, of 1,080 test values: published model 959, teacher v1 865, teacher v2 991. T1-Swiss, all entity types, 5,614 values: published model 4,393, teacher v2 5,122 (91.2 percent). T1 OpenPII-1M: titles 67 of 461, ages 19 of 379, published model alone.
If asked: version 2 changed more than the data: its supervision, its learning-rate schedule, one epoch instead of two, and its operating point. So we report the comparison, not one cause.
If asked: version 2 added 3,000 tables, 1,500 document extracts and 500 short texts, replacing 5,000 of the 50,000 rows. Version 1 trained 2 hours 39 on a T4, version 2 on an L4. Version 1 is MLflow run dae301b6 and cost 1.85 dollars before credits.

Sources: results/recall_per_type.csv (lines 181, 198), models/teacher-v2/training.json (machine), docs/baselines.md (lines 69, 70, 126, 179), docs/smart-goals.md (line 19), docs/teacher.md (v1 training, results, v2 run 2, line 55), docs/cloud-training.md (jobs and costs). Hidden: personal values fully masked in T2-dev, model alone.
-->
