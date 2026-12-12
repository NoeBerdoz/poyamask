---
part: 4
eyebrow: MLOps workflow / the whole map
---

<script setup lang="ts">
// Slide 7, the closing map after the two roads (mlops3-model.md, mlops3-code.md): every step of
// both roads and of production on one trail map, the steps a person starts told apart from the
// ones that run by themselves. Who starts what, as on the two road pages: a person adds the data
// versions to DVC, launches each Vertex AI job (docs/cloud-training.md, cloud_training),
// dispatches the publish workflow (.github/workflows/demo-publish.yml), merges each pull request
// and dispatches a rollback (rollback.yml, or deploy.yml with an older commit); a visitor clicks
// Install in the app. CI (ci.yml), Deploy code (deploy.yml), the gate, the registration in
// MLflow, the site's deploy and Sentry's alert run by themselves. The gate again runs only when a
// merge changes the code that runs the model in the browser (data/release-roads.ts RUNTIME_GATE).
import MlopsMap from '../../components/proposals/mlops3/MlopsMap.vue'

const rows = [
  {
    label: 'The model',
    stops: [
      { name: 'Data', note: 'DVC', kind: 'person' },
      { name: 'Teacher', note: 'Fine-tuned on Vertex AI', kind: 'person' },
      { name: 'Student', note: 'Vertex AI', kind: 'person' },
      { name: 'int8 file', note: 'Publish workflow', kind: 'person' },
      { name: 'Gate', note: 'Four checks', kind: 'gate' },
      { name: 'Registry', note: 'MLflow', kind: 'auto' },
    ],
  },
  {
    label: 'The code',
    stops: [
      { name: 'Checks', note: 'Style, format, tests', kind: 'auto' },
      { name: 'Merge', note: 'Pull request', kind: 'person' },
      { name: 'Deploy', note: 'Deploy code', kind: 'auto' },
      { name: 'Gate again', note: 'Only for new in-browser code', kind: 'gate' },
    ],
  },
  {
    label: 'In production',
    stops: [
      { name: 'Your browser', note: 'You click Install', kind: 'person' },
      { name: 'Sentry', note: 'Times, never the text', kind: 'auto' },
      { name: 'Alert', note: 'Sentry e-mails us', kind: 'alert' },
      { name: 'Rollback', note: 'Earlier model or code', kind: 'person' },
    ],
  },
] as const
const site = { name: 'Site', note: 'Firebase' }
const legend = { person: 'A person starts it', auto: 'Runs by itself', gate: 'The gate checks the model', alert: 'Alert', back: 'A rollback puts the site back' }
</script>

# Two roads, and checks on both

People start the jobs and merge code. The gate, not a person, approves a model.

<MlopsMap :rows="rows" :site="site" :legend="legend" />

<!--
Target time 0:12. [speaker] Same speaker.

The whole map: two roads with checks, meeting at the site. A hat means a person starts the step. The gate, not a person, approves a model.
-->
