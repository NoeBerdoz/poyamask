// MLflow, for the MLOps workflow slide and the appendix. Experiments: params.yaml:1-6 (tracking.experiments: training
// tsm-training, gate tsm-gates). MLflow runs on an e2-medium VM, resized from a free-tier e2-micro
// on 8 December 2026; tracking and the registry share one database (docs/architecture.md:76).
// Registered models: docs/model-registry.md:21-25.
export const MLFLOW_PARTS = [
  {
    id: 'runs',
    title: 'Training runs',
    tool: 'experiment tsm-training',
    what: 'Every run with its settings, its scores and its model file.',
    // docs/teacher.md:213 teacher v1, MLflow run dae301b6953445f3b756dccfa1995ba6
    example: 'teacher v1: run dae301b6',
  },
  {
    id: 'gates',
    title: 'Gate verdicts',
    tool: 'experiment tsm-gates',
    what: 'Each PASS or FAIL, with the SHA-256 of the file it tested.',
    // NoeBerdoz/poyamask#67 comment of 6 December, scenario 3: PASS 954/1080, gate run 568776b2
    example: 'student: PASS, 954/1’080',
  },
  {
    id: 'registry',
    title: 'Model registry',
    tool: 'pii-student-web, pii-student-demo',
    what: "The numbered versions of each app's model.",
    // docs/model-registry.md:21-25: pii-student-web for the web site, pii-student-demo for the
    // laptop app. NoeBerdoz/poyamask#67 comment: published as pii-student-demo v1 (a450a8ca),
    // control as v2; run 48298624542 published pii-student-web v2 (data/gate.ts WEB_DUEL).
    example: 'v1, file a450a8ca',
  },
]
