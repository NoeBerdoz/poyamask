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
  { label: 'Teacher v1', sub: 'public rows, no tables', value: TEACHER_V1.t2dev.n, display: P(TEACHER_V1.t2dev.n), tone: 'soft', at: 1 },
  { label: 'Teacher v2', sub: '+ tables and document extracts', value: TEACHER_V2.t2dev.n, display: P(TEACHER_V2.t2dev.n), at: 2 },
]
</script>

# We fine-tuned *the teacher* to catch what was missed

Vertex AI runs on versioned data, tracked in MLflow. The selected v1 and v2:

<div class="build-cols">
  <HowItRan title="Why we fine-tuned, published model alone" :rows="why" />
  <CountRows title="T2-dev, 1,080 values, share hidden" :rows="rows" :max="T2_DEV.values" :marker="{ value: PUBLISHED.t2dev.n, label: `published model ${P(PUBLISHED.t2dev.n)}` }" :track="210" :label-width="230" />
</div>

<!--
Target time 0:35. [speaker] Block 2 starts here: a new speaker.

Step 1, the teacher. Why fine-tune? The public model misses values we must protect. It found 14.5 percent of titles and 5 percent of ages: it has no label for them. A better teacher also gives the student better targets. We trained in Vertex AI and tracked the runs in MLflow.
[click] Version 1 hid 80.1 percent, less than the public model.
[click] Version 2 added tables and document extracts: 91.8 percent.

Counts, of 1,080 test values: published model 959, teacher v1 865, teacher v2 991. T1-Swiss, all entity types, 5,614 values: published model 4,393, teacher v2 5,122 (91.2 percent). T1 OpenPII-1M: titles 67 of 461, ages 19 of 379, published model alone.
If asked: version 2 changed more than the data: its supervision, its learning-rate schedule, one epoch instead of two, and its operating point. So we report the comparison, not one cause.
If asked: version 2 added 3,000 tables, 1,500 document extracts and 500 short texts, replacing 5,000 of the 50,000 rows. The rows are versioned with DVC, and each run logs its recipe and data hash to MLflow. Version 1 is MLflow run dae301b6. These are the selected checkpoints, not every attempt: an earlier v1 job stopped at update 4,012, and v2 is its run 2.

Sources: results/recall_per_type.csv (lines 181, 198), docs/baselines.md (lines 69, 70, 126, 179), docs/smart-goals.md (line 19), docs/teacher.md (v1 training, results, why v1 was below, v2 run 2, line 55), docs/cloud-training.md (jobs). Hidden: personal values fully masked in T2-dev, model alone.
-->
