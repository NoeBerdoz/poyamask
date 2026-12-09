// The architecture map (pages/05c-architecture.md, an appendix page for questions): where each part
// of the demonstration setup runs, and the four flows that link the parts. Every box and every arrow
// below names its source in the repository. The slide prints no number, so nothing here is a
// measurement. The release backend pii-backend is deployed by hand and is not on the map
// (docs/gcp-setup.md:1209-1212).
//
// Where each part runs
//   GitHub         pull requests, and GitHub Actions: CI, the champion/challenger gate and its
//                  publication, the code deployment, the rollback
//   Google Cloud   Cloud Storage with DVC, Vertex AI, MLflow on its VM, two Cloud Run backends,
//                  Firebase Hosting, and the Gemini API (the LLM)
//   the device     the laptop app and the browser: each finds and masks the personal values
//   outside        Sentry (monitoring)
// The GitHub jobs that use Google Cloud (training, the gate and its publication, the rollback, the
// code deployment) sign in through Workload Identity Federation with google-github-actions/auth and
// a workload_identity_provider: short-lived Google credentials, no stored Google key for these jobs
// (.github/workflows/training.yml:69-72, demo-publish.yml:170-173, deploy.yml:180-185,
// docs/gcp-setup.md:904-912 and 1077-1084 "Nothing creates a key"). CI needs no Google sign-in
// (ci.yml:15-34). Other secrets exist and are not on the map: MLflow passwords, the Gemini key, and a
// legacy Google key whose retirement is a separate check (docs/gcp-setup.md:548-560).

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
    caption: 'In our runs a person starts the job. Vertex AI trains on one GPU. MLflow records it. Cloud Storage keeps the model.',
  },
  {
    id: 'promote',
    n: 2,
    name: 'Promote',
    caption: 'A person starts the gate. A model at least as good as the champion is published. Each channel decides on its own.',
  },
  {
    id: 'code',
    n: 3,
    name: 'Deploy code',
    caption: 'A person merges the pull request. After tests pass on main, GitHub deploys the parts that changed.',
  },
  {
    id: 'ask',
    n: 4,
    name: 'A request',
    caption: 'The device hides the values it finds. Gemini answers with placeholders. The device puts those values back.',
  },
]
export const INTRO = 'Four views of one map: how we train, promote a model, deploy code and answer a request.'
// The printed page and the PDF show the four flows together, with all their words.
export const OVERVIEW = 'The four flows together: train, promote a model, deploy code and a request.'

// The zones, as the slide names them.
// The cloud band holds Google Cloud and two outside services, Gemini and Sentry: "in the cloud".
export const ZONES = { github: 'GitHub', cloud: 'In the cloud', device: 'On the device' }
export const WIF = {
  name: 'Workload Identity Federation',
  tag: 'Workload Identity Federation',
  line: 'short-lived Google sign-in',
  card: 'GitHub jobs get short-lived Google credentials, no stored key. Set up once, by hand.',
}

// Each part: its name (the official tool name), one short line on the slide, and the one-line card
// a reader sees after clicking it. human: a step that a person does.
export const NODES: Record<NodeId, { title: string; sub: string; card: string; human?: string; chip?: string }> = {
  // .github/workflows/ci.yml:3-13 (CI on every pull request). main is not protected and GitHub does
  // not require a review (docs/gcp-setup.md:1252-1256): a person merges the pull request.
  pr: {
    title: 'Pull request',
    sub: 'a person merges it',
    card: 'A person merges each code change through a pull request. GitHub does not require a review.',
  },
  // .github/workflows/ci.yml:21-34: ruff check, ruff format --check, pytest.
  ci: { title: 'CI', sub: 'tests', card: 'Lints and tests every pull request and every push to main.' },
  // .github/workflows/deploy.yml:16-22 (after CI on main), jobs changes, backends, site (62, 237, 292).
  deploy: {
    title: 'Deploy code',
    sub: 'after CI on main',
    card: 'After CI passes on main, it deploys the backends and site files that changed, and checks each one.',
  },
  // .github/workflows/demo-publish.yml (workflow_dispatch only: a person starts it, lines 4-17),
  // jobs gate, web-gate, publish, publish-web; docs/demonstration.md:5-9.
  gate: {
    title: 'Gate, publish',
    sub: 'new model vs champion',
    card: 'A person starts it. A model at least as good as the champion is published. Each channel decides on its own.',
  },
  // .github/workflows/rollback.yml:1-30 (workflow_dispatch, a person chooses the channel and version);
  // a Sentry alert can prompt it (params.yaml:192-196: p95 masking time over 10 s in 10 minutes);
  // a web rollback redeploys the site before the alias moves (docs/demonstration.md:26).
  rollback: {
    title: 'Rollback',
    sub: 'by hand',
    human: 'by hand',
    card: 'A person can move one channel back to an older checked version, for example after a Sentry alert.',
  },
  // docs/architecture.md:73 (DVC remote is a Cloud Storage bucket), README.md:63 (data sets, test
  // sets and model archives in a bucket, Git keeps DVC pointers).
  gcs: {
    title: 'Cloud Storage',
    sub: 'files that DVC tracks',
    card: 'Keeps the data sets, test sets and model files. Git keeps a DVC pointer to each exact version.',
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
    card: 'The laptop app\'s backend. It signs the model link, passes masked text to Gemini, and reports errors.',
  },
  // docs/gcp-setup.md:1779-1782 (Gemini 3.5 Flash-Lite through the OpenAI-compatible endpoint);
  // docs/browser-detection.md:358-359 (the public service, with 3.1 Flash-Lite as fallback).
  // docs/gcp-setup.md:1792: a value that the detector misses goes with the masked text.
  gemini: { title: 'Gemini', sub: 'the LLM', card: 'The LLM. It answers the masked text. A value the device missed can reach it.' },
  // web/firebase.json:42-46 (rewrite /api/** to pii-backend-public); backend.py:209 and 251.
  runPublic: {
    title: 'Cloud Run',
    sub: 'backend for the site',
    card: 'The web site\'s backend. It gets masked text through /api, asks Gemini, and records web timings.',
  },
  // docs/browser-detection.md:347-359 (the page, the runtime and the model files on Hosting).
  hosting: {
    title: 'Firebase Hosting',
    sub: 'site, ONNX student',
    card: 'Serves the site and the ONNX student, and forwards /api calls. Each release checks the live files.',
  },
  // docs/architecture.md:19-37 (detection and replacement on the device), 124 (PyTorch CPU int8).
  laptop: {
    title: 'Laptop app',
    sub: 'PyTorch int8 student',
    card: 'Finds and masks personal values on the laptop with our int8 student, then puts the found values back.',
  },
  // docs/architecture.md:101 and 113 (two times per request, errors without messages, no content).
  // docs/architecture.md:101-115: timings and errors from the app and both backends, with the text removed.
  sentry: { title: 'Sentry', sub: 'monitoring', card: 'Monitoring. It gets timings and errors, never a prompt, an answer or a value.' },
  // docs/browser-detection.md:9-12 (ONNX Runtime Web), 379-381 (only the masked text leaves).
  browser: {
    title: 'Browser',
    sub: 'ONNX Runtime Web',
    card: 'Does the same masking in the web page, with the ONNX student. The values it finds stay in the tab.',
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
  { id: 'p-test', flow: 'promote', from: 'gcs', to: 'gate', label: 'test set, models' },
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
  { id: 'p-site', flow: 'promote', from: 'gate', to: 'hosting', label: 'ONNX model, files checked' },
  // The worker checks the SHA-256 of every model file before loading it: docs/browser-detection.md:395-396.
  { id: 'p-onnx', flow: 'promote', from: 'hosting', to: 'browser', label: 'model files' },
  // A person dispatches rollback.yml; it moves the alias back by compare-and-set: rollback.yml:1-30,
  // docs/demonstration.md:26.
  { id: 'p-back', flow: 'promote', from: 'rollback', to: 'mlflow', human: true },

  // 3 Deploy code
  // ci.yml runs on every pull request; a person merges it (no review required, main is not
  // protected): ci.yml:3-13, docs/gcp-setup.md:1252-1256.
  { id: 'c-pr', flow: 'code', from: 'pr', to: 'ci' },
  // deploy.yml starts when CI succeeds on main (workflow_run), for the merge of a pull request:
  // deploy.yml:16-22, docs/gcp-setup.md:1214-1252.
  { id: 'c-ci', flow: 'code', from: 'ci', to: 'deploy' },
  // Each backend gets a new revision with no traffic, a probe, and only then the traffic:
  // deploy.yml job backends (237); docs/gcp-setup.md:1262.
  { id: 'c-demo', flow: 'code', from: 'deploy', to: 'runDemo', label: 'tested before use' },
  { id: 'c-public', flow: 'code', from: 'deploy', to: 'runPublic', label: 'tested before use' },
  // The site job deploys and checks that the live site serves the staged files: deploy.yml job
  // site (292); docs/gcp-setup.md:1263.
  { id: 'c-site', flow: 'code', from: 'deploy', to: 'hosting', label: 'live files checked' },

  // 4 A request
  // The app sends the masked text to the backend on Cloud Run, which asks Gemini; the answer comes
  // back with its placeholders: README.md:131, backend.py:285-297, docs/architecture.md:46-48.
  { id: 'u-app', flow: 'ask', from: 'laptop', to: 'runDemo', label: 'masked text', back: true },
  // The demo service is deployed with the same Gemini settings as the release backend:
  // docs/gcp-setup.md:1603-1607 (LLM_BASE_URL, LLM_MODEL gemini-3.5-flash-lite, LLM_API_KEY) and 1617-1619.
  { id: 'u-llm-demo', flow: 'ask', from: 'runDemo', to: 'gemini', back: true },
  // Only POST /api/answer leaves the page with content; Hosting forwards it to the public service:
  // docs/browser-detection.md:354-356, web/firebase.json:42-46.
  { id: 'u-page', flow: 'ask', from: 'browser', to: 'hosting', label: 'masked text', back: true },
  { id: 'u-api', flow: 'ask', from: 'hosting', to: 'runPublic', label: '/api', back: true },
  // The public service calls Gemini 3.5 Flash-Lite: docs/browser-detection.md:358-359.
  { id: 'u-llm-public', flow: 'ask', from: 'runPublic', to: 'gemini', back: true },
  // The app sends its two timings (channel=desktop) and its errors, without their text, to Sentry:
  // docs/architecture.md:101 and 113.
  { id: 'u-times-app', flow: 'ask', from: 'laptop', to: 'sentry', label: 'timings, errors' },
  // The page posts its times to /api/timings; the backend records them (channel=web):
  // docs/architecture.md:103, backend.py:251-282.
  { id: 'u-times-web', flow: 'ask', from: 'runPublic', to: 'sentry', label: 'web timings' },
]

// In the request flow, a made-up value and its placeholder, as on the demo slide.
// stay: only the values the detector finds stay; a missed value goes with the masked text
// (docs/gcp-setup.md:1792). Marie Dupont is a detected name.
export const EXAMPLE = { value: 'Marie Dupont', placeholder: '<PERSON_1>', stay: 'Values it finds stay on the device', stays: 'stays,', sent: 'is sent' }
// The button that clears a reader's pick (online).
export const CLEAR = 'Clear'

// While a model is promoted, both devices check the file they get: the app its size and SHA-256
// (docs/model-registry.md:230), the page worker the SHA-256 of every file (docs/browser-detection.md:395).
export const CHECKED = 'SHA-256 checked'
