---
part: 2
eyebrow: Step 1 of 3, fine-tuning
band: 4
clicks: 2
---

<script setup lang="ts">
// Numbers: data/build.ts (PUBLISHED, TEACHER_V1, TEACHER_V2, WHY_FINETUNE), each with its source line.
import { PUBLISHED, TEACHER_V1, TEACHER_V2, WHY_FINETUNE } from '../data/build'
import { T2_DEV } from '../data/testset'
import { pct } from '../data/util'

const P = (n: number) => pct({ n, of: T2_DEV.values })
const why = [
  { k: 'Titles', v: `The public model found only ${WHY_FINETUNE.titlesPct} %. It has no label for them.` },
  { k: 'Ages', v: `It found only ${WHY_FINETUNE.agesPct} %, for the same reason.` },
  { k: 'Swiss', v: `It hid ${pct(WHY_FINETUNE.swissPublished)} of our Swiss test values.` },
  { k: 'Teacher', v: 'The student can only copy a teacher that knows more.' },
]
const rows = [
  { label: 'Teacher v1', sub: 'public training rows', value: TEACHER_V1.t2dev.n, display: P(TEACHER_V1.t2dev.n), tone: 'soft', at: 1 },
  { label: 'Teacher v2', sub: '+ tables and document extracts', value: TEACHER_V2.t2dev.n, display: P(TEACHER_V2.t2dev.n), at: 2 },
]
</script>

# We fine-tuned *the teacher* to catch what was missed

One Vertex AI job on a T4 GPU, data versioned in DVC, every run tracked in MLflow.

<div class="build-cols">
  <HowItRan title="Why we fine-tuned" :rows="why" />
  <CountRows title="Our 1,080 test values, share hidden" :rows="rows" :max="T2_DEV.values" :marker="{ value: PUBLISHED.t2dev.n, label: `published model ${P(PUBLISHED.t2dev.n)}` }" :track="210" :label-width="230" />
</div>

<!--
Target time 0:45. [speaker] Block 2 starts here: a new speaker.

Step 1, the teacher. Why fine-tune at all? The public model misses values we must protect. It found only 15 percent of titles and 5 percent of ages, because it has no label for them. And it hid only 78.3 percent of our Swiss test values.
We also needed a strong teacher: the student can only copy a teacher that knows more.
Training runs as one Vertex AI job on a T4 GPU. The data is versioned with DVC, and MLflow records every run.
[click] Version 1 hid only 80.1 percent of our test values, less than the public model. Our public training rows did not look like real documents.
[click] So version 2 added tables and document extracts. It hid 91.8 percent, in one epoch instead of two.

Counts, of 1,080 test values: published model 959, teacher v1 865, teacher v2 991. Swiss test set, 5,614 values: published model 4,393, teacher v2 5,122 (91.2 percent).
If asked: titles and ages are from the public T1 sample (OpenPII-1M), where the published model found 15 and 5 percent.
If asked: version 2 added 3,000 tables, 1,500 document extracts and 500 short texts, replacing 5,000 of the 50,000 rows. Version 1 trained 2 hours 39 on the T4. It is MLflow run dae301b6 and cost 1.85 dollars before credits.

Sources: docs/baselines.md (lines 69, 70, 126, 179), docs/smart-goals.md (line 19), docs/teacher.md (v1 training, results, v2 run 2, line 55), docs/cloud-training.md (jobs and costs). Hidden: personal values fully masked in T2-dev, model alone.
-->
