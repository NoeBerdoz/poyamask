---
part: 2
eyebrow: Step 1 of 3, fine-tuning
band: 4
clicks: 2
source: 'docs/teacher.md (v1 training, results, v2 run 2), docs/cloud-training.md (jobs and costs). Hidden: personal values fully masked in T2-dev, model alone.'
---

<script setup lang="ts">
// Numbers: data/build.ts (PUBLISHED, TEACHER_V1, TEACHER_V2), each with its source line.
import { PUBLISHED, TEACHER_V1, TEACHER_V2 } from '../data/build'
import { T2_DEV } from '../data/testset'

const OF = T2_DEV.values.toLocaleString('en-US')
const ran = [
  { k: 'Data', v: `${TEACHER_V1.rows} labelled rows, one exact version in DVC` },
  { k: 'Training', v: `A Vertex AI job on one ${TEACHER_V1.gpu} GPU, ${TEACHER_V1.time.replace(/ /g, '\u00a0')} for v1` },
  { k: 'Tracking', v: 'MLflow keeps its settings, scores and model file' },
  { k: 'Check', v: `T2-dev, our ${OF} test values` },
]
const rows = [
  { label: 'Teacher v1', sub: 'public training rows, 2 epochs', value: TEACHER_V1.t2dev.n, display: String(TEACHER_V1.t2dev.n), tone: 'soft', at: 1 },
  { label: 'Teacher v2', sub: `+ ${TEACHER_V2.tables} tables, ${TEACHER_V2.extracts} document extracts`, value: TEACHER_V2.t2dev.n, display: String(TEACHER_V2.t2dev.n), at: 2 },
]
</script>

# We fine-tuned *the teacher* on a cloud GPU

Every data set and model has a version in DVC, so each run uses one exact file.

<div class="build-cols">
  <HowItRan title="How it ran" :rows="ran" />
  <CountRows :title="`Test values hidden, of ${OF}`" :rows="rows" :max="T2_DEV.values" :marker="{ value: PUBLISHED.t2dev.n, label: `published model ${PUBLISHED.t2dev.n}` }" :track="210" :label-width="230" />
</div>

<!--
Target time 0:45. [speaker] Block 2 starts here: a new speaker.

Step 1, the teacher. Our training data is versioned with DVC, so we always know which exact file a model saw.
Training runs as a Vertex AI job on one cloud GPU. The first teacher took 2 hours 39 on a T4. MLflow records every run, and we check each teacher on our 1,080 test values.
[click] Version 1 hid only 865, fewer than the public model. Our public training rows did not look like real documents.
[click] So version 2 added tables and document extracts. It hid 991, in one epoch instead of two.

If asked: version 2 also added 500 short texts, and replaced 5,000 of the 50,000 rows in total.
If asked: version 1 is MLflow run dae301b6. It cost 1.85 dollars before credits.
-->
