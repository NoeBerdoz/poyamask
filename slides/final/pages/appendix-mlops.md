---
eyebrow: Appendix for readers
source: 'docs/cloud-training.md, docs/teacher.md, docs/distillation.md, docs/architecture.md. Cost: Google Cloud billing export, queried 6 December 2026.'
---

# Training, tracking and cost, every number

<script setup>
import { GPU_RUNS, GPU_TIME, STUDENT_PHASE_BILL, PLACEMENT, CREDITS, DVC_EXAMPLE } from '../data/cloud'
import { MLFLOW_PARTS } from '../data/mlflow'
import { T2_DEV } from '../data/testset'
import { PROJECT_COST } from '../data/cost'
const MLFLOW_TEXT = MLFLOW_PARTS.map((p) => `${p.title} (${p.tool}): ${p.what}`).join(' ')
</script>

<div class="appx cols">
<div>

### Data and training
- DVC versions the data, the test sets and the models. Git keeps a small pointer file, such as {{ DVC_EXAMPLE.pointer }}. The exact file sits in a Cloud Storage bucket.
- Training runs as a Vertex AI custom job with one GPU. {{ GPU_RUNS[0].what }} on a {{ GPU_RUNS[0].gpu }}: {{ GPU_RUNS[0].time }}, {{ GPU_RUNS[0].cost }} before credits. {{ GPU_RUNS[1].what }} on an {{ GPU_RUNS[1].gpu }}: {{ GPU_RUNS[1].time }} of training.
- From {{ GPU_TIME.from }} to {{ GPU_TIME.to }}: {{ GPU_TIME.computeH }} h computing, {{ GPU_TIME.waitH }} h waiting for a GPU, {{ GPU_TIME.idleWaitH }} h of it with no job computing at all.
- A job that gets no GPU is a placement failure. It uses one of {{ PLACEMENT.maxSubmissions }} submissions per run, and at most {{ PLACEMENT.maxWorkerStarts }} may start a worker. One screen needed {{ PLACEMENT.worstCase }} placements.

</div>
<div>

### Tracking and cost
- MLflow runs on a free-tier e2-micro machine. {{ MLFLOW_TEXT }}
- Student phase, 2 to 3 December: {{ STUDENT_PHASE_BILL.gross }} gross, {{ STUDENT_PHASE_BILL.net }} after education credits ({{ CREDITS }} in total).
- The whole project, {{ PROJECT_COST.from }} to {{ PROJECT_COST.to }}: USD {{ PROJECT_COST.grossUsd }} gross on Google Cloud (Vertex AI {{ PROJECT_COST.vertexUsd }}, Compute Engine {{ PROJECT_COST.computeUsd }}, the rest under 1), fully covered by {{ PROJECT_COST.coveredBy }}.

</div>
</div>

<!--
Appendix for readers, not presented. Numbers from data/cloud.ts, data/mlflow.ts and data/cost.ts.
-->
