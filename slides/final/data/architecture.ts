// The architecture slide (pages/05c-architecture.md): where each part of the pipeline runs, and
// the four flows that link the parts. Every box and every arrow below names its source in the
// repository. The slide prints no number, so nothing here is a measurement.
//
// Where each part runs
//   GitHub         pull requests, and GitHub Actions: CI, the champion/challenger gate and its
//                  publication, the code deployment, the rollback
//   Google Cloud   Cloud Storage with DVC, Vertex AI, MLflow on its VM, two Cloud Run backends,
//                  Firebase Hosting, and the Gemini API (the LLM)
//   the device     the laptop app and the browser: each finds and masks the personal values
//   outside        Sentry (monitoring)
// GitHub Actions reaches Google Cloud through Workload Identity Federation: every workflow signs in
// with google-github-actions/auth and a workload_identity_provider, never a stored key
// (.github/workflows/training.yml:69-72, demo-publish.yml:170-173, deploy.yml:180-185,
// docs/gcp-setup.md:904-912 and 1077-1084 "Nothing creates a key").

export type FlowId = 'train' | 'promote' | 'code' | 'ask'
export type NodeId =
  | 'pr'
  | 'ci'
  | 'deploy'
  | 'gate'
  | 'rollback'
  | 'gcs'
  | 'vertex'
  | 'mlflow'
  | 'runDemo'
  | 'gemini'
  | 'runPublic'
  | 'hosting'
  | 'laptop'
  | 'sentry'
  | 'browser'

// The four flows, in the order of the clicks. name: the legend; caption: the line under it while
// the flow is shown (simple English, about 20 words).
export const FLOWS: { id: FlowId; n: number; name: string; caption: string }[] = [
  {
    id: 'train',
    n: 1,
    name: 'Train',
    caption: 'A person starts the job. Vertex AI trains on one GPU. MLflow records the run. Cloud Storage keeps the model.',
  },
  {
    id: 'promote',
    n: 2,
    name: 'Promote',
    caption: 'The gate in GitHub tests the new model against the champion, the model in use. A winner becomes the champion.',
  },
  {
    id: 'code',
    n: 3,
    name: 'Deploy code',
    caption: 'People review the code. After CI, GitHub deploys each backend, tested first, and the site, checked live.',
  },
  {
    id: 'ask',
    n: 4,
    name: 'A request',
    caption: 'The device hides the values it finds. Gemini answers with placeholders. The device puts the real values back.',
  },
]
export const INTRO = 'Four flows link GitHub, the cloud and the device. Each button lights one of them.'

// The zones, as the slide names them.
// The cloud band holds Google Cloud and two outside services, Gemini and Sentry: "in the cloud".
export const ZONES = { github: 'GitHub', cloud: 'In the cloud', device: 'On the device' }
export const WIF = {
  name: 'Workload Identity Federation',
  tag: 'Workload Identity Federation',
  line: 'GitHub signs in, no stored keys',
  card: 'GitHub signs in with short-lived tokens. No key is stored. Set up once, by hand.',
}

// Each part: its name (the official tool name), one short line on the slide, and the one-line card
// a reader sees after clicking it. human: a step that a person does.
export const NODES: Record<NodeId, { title: string; sub: string; card: string; human?: string; chip?: string }> = {
  // .github/workflows/ci.yml:3-13 (CI on every pull request); docs/demonstration.md:5 ("Code is
  // reviewed by people in pull requests").
  pr: {
    title: 'Pull request',
    sub: 'people review it',
    card: 'People review every code change in a pull request before it merges.',
  },
  // .github/workflows/ci.yml:21-34: ruff check, ruff format --check, pytest.
  ci: { title: 'CI', sub: 'tests', card: 'Lints and tests every pull request and every push to main.' },
  // .github/workflows/deploy.yml:16-22 (after CI on main), jobs changes, backends, site (62, 237, 292).
  deploy: {
    title: 'Deploy code',
    sub: 'after CI on main',
    card: 'After CI passes on main, it deploys the two backends and the site, and checks each one.',
  },
  // .github/workflows/demo-publish.yml (workflow_dispatch only: a person starts it, lines 4-17),
  // jobs gate, web-gate, publish, publish-web; docs/demonstration.md:5-9.
  gate: {
    title: 'Gate, publish',
    sub: 'new model vs champion',
    card: 'A workflow that a person starts. It scores the new model and the champion, and publishes only a win.',
  },
  // .github/workflows/rollback.yml:1-30 (workflow_dispatch, a person chooses the channel and version).
  rollback: {
    title: 'Rollback',
    sub: 'by hand',
    human: 'by hand',
    card: 'A person can move the champion label back to an older version that passed its gate.',
  },
  // docs/architecture.md:73 (DVC remote is a Cloud Storage bucket), README.md:63 (data sets, test
  // sets and model archives in a bucket, Git keeps DVC pointers).
  gcs: {
    title: 'Cloud Storage',
    sub: 'data, tests, models',
    card: 'Keeps every data set, test set and model file. DVC pins each exact version from Git.',
  },
  // docs/teacher.md:163-193 (one Agent Platform job per run), params.yaml:19-27 (acceleratorCount: 1).
  vertex: {
    title: 'Vertex AI',
    sub: 'training on one GPU',
    card: 'Runs each training job on one cloud GPU, then stops. Google now calls it Agent Platform.',
  },
  // docs/architecture.md:76 (MLflow on a Debian VM), docs/model-registry.md:36-43 (alias champion
  // per channel: pii-student-demo for the app, pii-student-web for the site).
  mlflow: {
    title: 'MLflow',
    sub: 'runs and registry',
    chip: 'champion',
    card: 'Runs on its own VM. Records each run and gate verdict. Its registry names the champion.',
  },
  // src/pii_pseudonymizer/backend.py:285-317 (/answer and /models/{channel}/latest);
  // docs/model-registry.md:196-226 (Delivery); docs/demonstration.md:141 (the app uses pii-backend-demo).
  runDemo: {
    title: 'Cloud Run',
    sub: 'backend for the app',
    card: 'The backend of the laptop app. It signs a link to the champion file, and passes the placeholders to Gemini.',
  },
  // docs/gcp-setup.md:1779-1782 (Gemini 3.5 Flash-Lite through the OpenAI-compatible endpoint);
  // docs/browser-detection.md:358-359 (the public service, with 3.1 Flash-Lite as fallback).
  gemini: { title: 'Gemini', sub: 'the LLM', card: 'The LLM. It answers each request, and sees placeholders where the device found values.' },
  // web/firebase.json:42-46 (rewrite /api/** to pii-backend-public); backend.py:209 and 251.
  runPublic: {
    title: 'Cloud Run',
    sub: 'backend for the site',
    card: 'The backend of the web site. It gets the placeholders through /api, asks Gemini, and records web timings.',
  },
  // docs/browser-detection.md:347-359 (the page, the runtime and the model files on Hosting).
  hosting: {
    title: 'Firebase Hosting',
    sub: 'site, ONNX student',
    card: 'Serves the site and the ONNX student, and forwards /api calls. Each release is checked live.',
  },
  // docs/architecture.md:19-37 (detection and replacement on the device), 124 (PyTorch CPU int8).
  laptop: {
    title: 'Laptop app',
    sub: 'PyTorch int8 student',
    card: 'Finds and masks the personal values on the laptop with our int8 student, then puts them back.',
  },
  // docs/architecture.md:101 and 113 (two times per request, errors without messages, no content).
  sentry: { title: 'Sentry', sub: 'monitoring', card: 'Monitoring. It gets two timings per message and errors without their text. Never a prompt or a value.' },
  // docs/browser-detection.md:9-12 (ONNX Runtime Web), 379-381 (only the masked text leaves).
  browser: {
    title: 'Browser',
    sub: 'ONNX Runtime Web',
    card: 'Does the same masking in the web page, with the ONNX student. The values stay in the tab.',
  },
}

// The arrows. from and to are parts; label: the words on the arrow, shown while its flow is lit;
// back: the arrow also carries an answer back; human: a person starts it. Each line names its source.
export type Edge = { id: string; flow: FlowId; from: NodeId; to: NodeId; label?: string; back?: boolean; human?: boolean }
export const EDGES: Edge[] = [
  // 1 Train
  // The launcher stages the DVC-pinned data in the training bucket and the job reads it from
  // /gcs/<bucket>/pipeline/inputs/<id>: docs/teacher.md:193, src/pii_pseudonymizer/cloud_training.py:298 and 652.
  { id: 't-data', flow: 'train', from: 'gcs', to: 'vertex', label: 'data' },
  // The job writes its archives to /gcs/<bucket>/pipeline/outputs/<id> (cloud_training.py:653);
  // docs/architecture.md:78 ("Training jobs upload model files directly to a private ... bucket").
  { id: 't-model', flow: 'train', from: 'vertex', to: 'gcs', label: 'model' },
  // The worker logs the recipe, the scores and the archive SHA-256 to MLflow: docs/teacher.md:195, README.md:65.
  { id: 't-run', flow: 'train', from: 'vertex', to: 'mlflow', label: 'run' },

  // 2 Promote a model
  // The gate pulls T2-dev, the challenger and the champion by their DVC pointers:
  // .github/workflows/demo-publish.yml:183 ("Fetch T2-dev, the selected archive, the champion and teacher v1").
  { id: 'p-test', flow: 'promote', from: 'gcs', to: 'gate', label: 'test set, both models' },
  // The gate reads the champion with a read-only login, and on PASS the publish job moves the alias
  // by compare-and-set: demo-publish.yml:175, 397 and 558; docs/model-registry.md:36-58.
  { id: 'p-alias', flow: 'promote', from: 'gate', to: 'mlflow' },
  // Before it signs an offer, the backend asks MLflow for the alias on every request: docs/model-registry.md:205-212.
  { id: 'p-ask', flow: 'promote', from: 'runDemo', to: 'mlflow', label: 'asks for the champion' },
  // GET /models/demo/latest answers with a download_url valid 15 minutes: docs/model-registry.md:222-226, backend.py:300.
  { id: 'p-link', flow: 'promote', from: 'runDemo', to: 'laptop', label: 'signed link' },
  // The laptop downloads the bytes directly from Cloud Storage and checks size and SHA-256:
  // docs/model-registry.md:225 and 230.
  { id: 'p-file', flow: 'promote', from: 'gcs', to: 'laptop', label: 'file, via the link' },
  // publish-web registers the ONNX archive, deploys the site from it and checks the live files:
  // demo-publish.yml:479 and 536; docs/browser-detection.md:326-333.
  { id: 'p-site', flow: 'promote', from: 'gate', to: 'hosting', label: 'ONNX model, live check' },
  // The worker checks the SHA-256 of every model file before loading it: docs/browser-detection.md:395-396.
  { id: 'p-onnx', flow: 'promote', from: 'hosting', to: 'browser', label: 'model files' },
  // A person dispatches rollback.yml; it moves the alias back by compare-and-set: rollback.yml:1-30,
  // docs/demonstration.md:26.
  { id: 'p-back', flow: 'promote', from: 'rollback', to: 'mlflow', human: true },

  // 3 Deploy code
  // ci.yml runs on every pull request; people review and merge it: ci.yml:3-13, docs/demonstration.md:5.
  { id: 'c-pr', flow: 'code', from: 'pr', to: 'ci' },
  // deploy.yml starts when CI succeeds on main (workflow_run), for the merge of a pull request:
  // deploy.yml:16-22, docs/gcp-setup.md:1214-1252.
  { id: 'c-ci', flow: 'code', from: 'ci', to: 'deploy' },
  // Each backend gets a new revision with no traffic, a probe, and only then the traffic:
  // deploy.yml job backends (237); docs/gcp-setup.md:1262.
  { id: 'c-demo', flow: 'code', from: 'deploy', to: 'runDemo', label: 'tested first' },
  { id: 'c-public', flow: 'code', from: 'deploy', to: 'runPublic', label: 'tested first' },
  // The site job deploys and checks that the live site serves the staged files: deploy.yml job
  // site (292); docs/gcp-setup.md:1263.
  { id: 'c-site', flow: 'code', from: 'deploy', to: 'hosting', label: 'site, live check' },

  // 4 A request
  // The app sends the masked text to the backend on Cloud Run, which asks Gemini; the answer comes
  // back with its placeholders: README.md:131, backend.py:285-297, docs/architecture.md:46-48.
  { id: 'u-app', flow: 'ask', from: 'laptop', to: 'runDemo', label: 'placeholders', back: true },
  // The demo service is deployed with the same Gemini settings as the release backend:
  // docs/gcp-setup.md:1603-1607 (LLM_BASE_URL, LLM_MODEL gemini-3.5-flash-lite, LLM_API_KEY) and 1617-1619.
  { id: 'u-llm-demo', flow: 'ask', from: 'runDemo', to: 'gemini', back: true },
  // Only POST /api/answer leaves the page with content; Hosting forwards it to the public service:
  // docs/browser-detection.md:354-356, web/firebase.json:42-46.
  { id: 'u-page', flow: 'ask', from: 'browser', to: 'hosting', label: 'placeholders', back: true },
  { id: 'u-api', flow: 'ask', from: 'hosting', to: 'runPublic', label: '/api', back: true },
  // The public service calls Gemini 3.5 Flash-Lite: docs/browser-detection.md:358-359.
  { id: 'u-llm-public', flow: 'ask', from: 'runPublic', to: 'gemini', back: true },
  // The app sends its two times (channel=desktop) to Sentry: docs/architecture.md:101.
  { id: 'u-times-app', flow: 'ask', from: 'laptop', to: 'sentry', label: 'timings' },
  // The page posts its times to /api/timings; the backend records them (channel=web):
  // docs/architecture.md:103, backend.py:251-282.
  { id: 'u-times-web', flow: 'ask', from: 'runPublic', to: 'sentry' },
]

// In the request flow, a made-up value and its placeholder, as on the demo slide.
export const EXAMPLE = { value: 'Marie Dupont', placeholder: '<PERSON_1>', stay: 'Real values stay on the device', stays: 'stays,', sent: 'is sent' }
// The button that clears a reader's pick (online).
export const CLEAR = 'Clear'

// While a model is promoted, both devices check the file they get: the app its size and SHA-256
// (docs/model-registry.md:230), the page worker the SHA-256 of every file (docs/browser-detection.md:395).
export const CHECKED = 'SHA-256 checked'
