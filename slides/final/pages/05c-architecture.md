---
part: 4
eyebrow: Architecture
clicks: 4
---

<script setup lang="ts">
// The architecture of the MLOps pipeline as a map, an alternative to slide 7 (the workflow one
// step per click): keep one of the two in the main line. The figure is components/ArchMap.vue.
// Every part, every arrow and every sentence is in data/architecture.ts, each with its source
// file and line. The slide prints no number.
</script>

# Models and code are delivered by separate workflows

<ArchMap />

<!--
Target time 0:40. [speaker] Block 3. This slide and slide 7 tell the same block in two ways: keep one of them in the main line. This one takes about 30 seconds less.

Here is where each part runs. GitHub on top, the cloud in the middle, the device at the bottom.
[click] Train. A person starts the job. Vertex AI trains the model on one GPU. MLflow records the run, and the model file goes to Cloud Storage.
[click] Promote. GitHub Actions scores the new model and the champion, the model in use, in the same run. Only a winner moves the champion label in MLflow. The laptop gets a signed link to the file, the site gets the ONNX model, and both check the SHA-256. A rollback stays a person's choice.
[click] Deploy code. People review each pull request. After CI, GitHub Actions deploys the two backends, tested first, and the site, checked live. It signs in to Google Cloud without a stored key.
[click] A request. The device masks the personal values it finds. The backend and Gemini get placeholders. The device puts the real values back. Sentry only gets timings.

Who does what, if asked. This is the honest split:
- Automatic: CI on every pull request and every push to main. The code deployment after CI on main, with a test of each new backend before it gets traffic and a check of the live site. The gate verdict and, on a win, the publication and the move of the champion label, with no approval click. The backend checks the label on each request. The laptop app and the browser check the SHA-256 of the model files.
- By a person: reviewing and merging each pull request. Starting a training job (from a laptop, or the Train workflow). Starting a gate run (Actions, Run workflow). Triggering a rollback. Setting up the identities and permissions once, with the operator scripts. Choosing DEMO_REV, the code the gate runs.
- Not delivered by the pipeline: the laptop app's own code. A user installs it from the repository. Only its model arrives through the gate. What the headline calls delivered is the backends, the site and the models.
- Separate workflows, not separate machines: the site on Firebase Hosting gets its code from the code deployment (deploy.yml) and its model from the gate (demo-publish.yml). The code deployment never chooses a model: it keeps the model the site already serves (docs/gcp-setup.md, Code deployment from GitHub Actions).

If asked "no stored keys": GitHub Actions signs in to Google Cloud with Workload Identity Federation. GitHub gives a short-lived token, Google checks the repository, the branch and the workflow. No key file exists. Sources: docs/gcp-setup.md ("Nothing creates a key"), every workflow uses google-github-actions/auth with a workload identity provider.
If asked where the model file comes from: the app backend asks MLflow which version is the champion, and signs a link for that exact file in Cloud Storage, valid 15 minutes. The laptop downloads the file directly, checks its size and SHA-256, and test-loads it. The backend never handles the file. Source: docs/model-registry.md, Delivery.
If asked what "champion" is: an MLflow alias, one per channel. pii-student-demo is the laptop app's channel, pii-student-web the web site's. Only a gate win or a rollback moves it, and each move checks that nobody moved it in between. Source: docs/model-registry.md, The champion alias.
If asked why two backends: the backend for the app (pii-backend-demo) serves the laptop app, its model link and its requests, behind a token. The backend for the site (pii-backend-public) serves the web site through the /api rewrite of Firebase Hosting, and records the web timings for Sentry. Sources: web/firebase.json, src/pii_pseudonymizer/backend.py.
If asked about Gemini: Gemini 3.5 Flash-Lite, free tier, through its OpenAI-compatible API, with 3.1 Flash-Lite as a fallback on the public backend. A value the detector misses goes to Gemini too, so we only use made-up data. Source: docs/gcp-setup.md, The LLM.
If asked about Sentry: two timings per message, the masking and the full answer, and errors without their message. Never a prompt, a file text or a value. The browser sends its timings to the site backend, which records them. Source: docs/architecture.md, Monitoring.
If asked about review: main is not protected. The code deployment only runs for the merge of a pull request with green CI, or when the owner starts it. Source: docs/gcp-setup.md, What a run trusts.
If asked: MLflow runs on its own Compute Engine VM, with the model registry. Vertex AI is now called Agent Platform. Each training job gets one GPU (params.yaml, training.machines).

Online, a reader can click a flow in the legend, any box or the sign-in note: the map lights it and the line beside the legend explains it. The flows already seen turn black in the legend. Clear, Escape or a click on the empty page goes back.

Sources: docs/architecture.md, docs/gcp-setup.md, docs/demonstration.md, docs/model-registry.md, docs/browser-detection.md, .github/workflows/ (ci, training, demo-publish, deploy, rollback), params.yaml, web/firebase.json. Each arrow names its source in data/architecture.ts.
-->
