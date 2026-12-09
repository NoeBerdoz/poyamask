---
eyebrow: Appendix for readers
source: 'docs/baselines.md, docs/cloud-training.md, docs/teacher.md, docs/distillation.md, docs/architecture.md. Cost: Google Cloud billing export, queried December 6th, 2026.'
---

# Training, tracking and cost, every number

<script setup>
import { GPU_RUNS, GPU_TIME, STUDENT_PHASE_BILL, PLACEMENT, CREDITS, DVC_EXAMPLE } from '../data/cloud'
import { MLFLOW_PARTS } from '../data/mlflow'
import { T2_DEV } from '../data/testset'
import { PROJECT_COST } from '../data/cost'
import { PUBLISHED, TEACHER_V1, TEACHER_V2, V1_WRONG, WHY_FINETUNE } from '../data/build'
import { fmtCount, pct } from '../data/util'
const MLFLOW_TEXT = MLFLOW_PARTS.map((p) => `${p.title} (${p.tool}): ${p.what}`).join(' ')
</script>

<div class="appx cols">
<div>

### Data and training
- Why we fine-tuned: on the {{ WHY_FINETUNE.sample }} sample the published GLiNER2-PII alone found {{ fmtCount(WHY_FINETUNE.titles) }} titles ({{ pct(WHY_FINETUNE.titles) }}) and {{ fmtCount(WHY_FINETUNE.ages) }} ages ({{ pct(WHY_FINETUNE.ages) }}): it has no label for them. On T1-Swiss, all entity types, it found {{ fmtCount(WHY_FINETUNE.swissPublished) }} ({{ pct(WHY_FINETUNE.swissPublished) }}). Teacher v2 found {{ fmtCount(WHY_FINETUNE.swissTeacherV2) }} ({{ pct(WHY_FINETUNE.swissTeacherV2) }}). On T2-dev: published {{ fmtCount(PUBLISHED.t2dev) }}, teacher v1 {{ fmtCount(TEACHER_V1.t2dev) }}, teacher v2 {{ fmtCount(TEACHER_V2.t2dev) }}.
- DVC versions the data, the test sets and the models. Git keeps a small pointer file, such as {{ DVC_EXAMPLE.pointer }}. The exact file sits in a Cloud Storage bucket.
- Training runs as a Vertex AI custom job with one GPU. {{ GPU_RUNS[0].what }} on a {{ GPU_RUNS[0].gpu }}: {{ GPU_RUNS[0].time }}, {{ GPU_RUNS[0].cost }} before credits. {{ GPU_RUNS[1].what }} on an {{ GPU_RUNS[1].gpu }}: {{ GPU_RUNS[1].time }} of training.
- From {{ GPU_TIME.from }} to {{ GPU_TIME.to }}: {{ GPU_TIME.computeH }} h computing, {{ GPU_TIME.waitH }} h waiting for a GPU, {{ GPU_TIME.idleWaitH }} h of it with no job computing at all.
- For student screens and full runs, a job that gets no GPU is a placement failure: it uses one of {{ PLACEMENT.maxSubmissions }} submissions, and at most {{ PLACEMENT.maxWorkerStarts }} may start a worker. One screen needed {{ PLACEMENT.worstCase }} placements.

</div>
<div>

### Teacher v1 to v2
- V1: {{ TEACHER_V1.rows }} public rows, {{ TEACHER_V1.epochs }} epochs. It lost {{ V1_WRONG.lost }} values the published model found, {{ V1_WRONG.lostInTables }} in CSV tables. V2: {{ TEACHER_V2.replaced }} replacements, including tables and extracts, each row trains only its source's labels, {{ TEACHER_V2.epochs }} epoch, {{ TEACHER_V2.labels }} labels at {{ TEACHER_V2.cutoff }}. No single cause claimed.

### Tracking and cost
- MLflow runs on an e2-medium machine since December 8th. {{ MLFLOW_TEXT }}
- Student phase, December 2nd 20:00 to 3rd 17:00 UTC: {{ STUDENT_PHASE_BILL.gross }} gross, {{ STUDENT_PHASE_BILL.net }} after credits ({{ CREDITS }} in total).
- The project, {{ PROJECT_COST.from }} to {{ PROJECT_COST.to }}: {{ '$' + PROJECT_COST.grossUsd }} gross on Google Cloud (Vertex AI {{ PROJECT_COST.vertexUsd }}, Compute Engine {{ PROJECT_COST.computeUsd }}, the rest under 1), fully covered by {{ PROJECT_COST.coveredBy }}.

</div>
</div>

<!--
Appendix for readers, not presented. Numbers from data/cloud.ts, data/mlflow.ts, data/cost.ts and data/build.ts.
The student-phase bill covers 2 December 20:00 to 3 December 17:00 UTC; the evening QAT run was not billed yet when we queried it (docs/distillation.md). The 5,000 replacement examples of teacher v2 are 3,000 tables, 1,500 extracts and 500 short prose examples (docs/teacher.md:7). The MLflow machine: an e2-medium (2 shared vCPUs, 4 GB of memory) since December 8th. It started as a free-tier e2-micro and was resized because version searches took about 9 s while gate runs used it (docs/architecture.md).
-->
