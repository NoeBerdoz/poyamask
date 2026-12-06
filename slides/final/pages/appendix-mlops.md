---
eyebrow: Appendix for readers
source: 'docs/cloud-training.md, docs/teacher.md, docs/distillation.md (Results, Operations and costs), docs/architecture.md, docs/model-registry.md.'
---

# Training, tracking and delivery, every number

<script setup>
import { GPU_RUNS, GPU_TIME, STUDENT_PHASE_BILL, PLACEMENT, CREDITS, DVC_EXAMPLE } from '../data/cloud'
import { MLFLOW_PARTS } from '../data/mlflow'
import { T2_DEV } from '../data/testset'
const MLFLOW_TEXT = MLFLOW_PARTS.map((p) => `${p.title} (${p.tool}): ${p.what}`).join(' ')
</script>

<div class="appx cols">
<div>

### Data and training
- DVC versions the data, the test sets and the models. Git keeps a small pointer file, such as {{ DVC_EXAMPLE.pointer }}. The exact file sits in a Cloud Storage bucket.
- Training runs as a Vertex AI custom job with one GPU. {{ GPU_RUNS[0].what }} on a {{ GPU_RUNS[0].gpu }}: {{ GPU_RUNS[0].time }}, {{ GPU_RUNS[0].cost }} before credits. {{ GPU_RUNS[1].what }} on an {{ GPU_RUNS[1].gpu }}: {{ GPU_RUNS[1].time }} of training.
- From {{ GPU_TIME.from }} to {{ GPU_TIME.to }}: {{ GPU_TIME.computeH }} h computing, {{ GPU_TIME.waitH }} h waiting for a GPU, {{ GPU_TIME.idleWaitH }} h of it with no job computing at all.
- A job that gets no GPU is a placement failure. It uses one of {{ PLACEMENT.maxSubmissions }} submissions per run, and at most {{ PLACEMENT.maxWorkerStarts }} may start a worker. One screen needed {{ PLACEMENT.worstCase }} placements.
- Student phase, 2 to 3 December: {{ STUDENT_PHASE_BILL.gross }} gross, {{ STUDENT_PHASE_BILL.net }} after education credits ({{ CREDITS }} in total).

</div>
<div>

### Tracking and delivery
- MLflow runs on a free-tier e2-micro machine. {{ MLFLOW_TEXT }}
- The gate counts the {{ T2_DEV.values.toLocaleString('en-US') }} values of T2-dev, {{ T2_DEV.texts }} texts ({{ T2_DEV.realistic }} realistic, {{ T2_DEV.planted }} with planted Swiss values), frozen {{ T2_DEV.frozen }}. Its SHA-256 is in `params.yaml`.
- Publication waits for a person's approval in the GitHub environment `demo-publish`.
- The backend offers a version only with a PASS for the same archive SHA-256. Its download link is signed and valid 15 minutes. The app checks size and SHA-256, checks that the model loads, and keeps the last good version.

</div>
</div>

<!--
Appendix for readers, not presented. Numbers from data/cloud.ts, data/mlflow.ts and data/testset.ts.
-->
