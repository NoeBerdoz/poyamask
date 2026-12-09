---
eyebrow: For questions / Architecture
source: 'docs/architecture.md, docs/gcp-setup.md, docs/model-registry.md, docs/browser-detection.md, .github/workflows/, web/firebase.json. Each arrow: data/architecture.ts.'
clicks: 4
---

<script setup lang="ts">
// The architecture map of the demonstration setup, an appendix page right after Questions: the
// answer slide for "where does each part run", "how is code deployed" and "what reaches Gemini".
// The figure is components/ArchMap.vue. Every part, every arrow and every sentence is in
// data/architecture.ts, each with its source file and line. The slide prints no number.
</script>

# Code ships after CI, models only through the gate

<ArchMap />

<!--
Appendix, for questions. Show it when someone asks where each part runs, how code is deployed, or what reaches Gemini. [speaker] Whoever takes the question.

This map shows our demonstration setup. GitHub on top, the cloud in the middle, the device at the bottom.
[click] We train on one cloud GPU. DVC tracks the files and MLflow records the run.
[click] We start the gate. It compares each new model with the one in use. If the checks pass, that channel publishes.
[click] Code has its own tests. After CI on main, the changed backends are tested before use, and the site files are checked live.
[click] On the device, a name we find becomes a placeholder. A name we miss can reach Gemini.

Step through the four views with the arrow keys. A click on a button changes only the screen you click on.

What the map claims, if asked:
- Scope: the demonstration setup. The laptop app has its own backend on Cloud Run, the web site another. The release backend, pii-backend, is deployed by hand and is not on the map.
- Automatic: CI on every pull request and every push to main. After CI on main, the code deployment deploys the backends and site files that changed: each new backend is probed before traffic moves to it, and the live site files are checked. The gate verdict and, when the checks pass, the publication and the move of that channel's champion label, with no approval click. The laptop app and the browser check the SHA-256 of the model files.
- By a person: merging each pull request (main is not protected, so GitHub does not require a review). Starting a training job, in our runs. Starting a gate run. Triggering a rollback. Setting up the identities and permissions once. Choosing DEMO_REV, the code the gate runs.
- Not delivered by the pipeline: the laptop app's own code. A user installs it from the repository. Only its model arrives through the gate.
- Code and models: the code deployment never chooses a model. A web publication stages the site with the code of DEMO_REV and the new model. Then the code deployment puts the newest main code back, with the same champion.
- Order: a web publication registers the model, deploys the site, checks the live files, and only then moves the label. The arrows are connections, not a timeline. The laptop and the browser fetch a model when they ask.

If asked "no stored keys": the GitHub jobs that use Google Cloud sign in with Workload Identity Federation. GitHub gives a short-lived token, and Google checks the repository, the branch and the workflow, so these jobs need no stored Google key. Other secrets still exist, such as the MLflow passwords and the Gemini key. Source: docs/gcp-setup.md ("Nothing creates a key").
If asked where the model file comes from: when the laptop asks, the app backend asks MLflow which version is the champion, and signs a link to that exact file in Cloud Storage, valid 15 minutes. The laptop downloads the file directly, checks its size and SHA-256, and test-loads it. Source: docs/model-registry.md, Delivery.
If asked what "champion" is: an MLflow alias, one per channel: pii-student-demo for the app, pii-student-web for the site. A model at least as good as the champion, with its other checks passed, is published. Each channel decides on its own. Source: docs/model-registry.md, The champion alias.
If asked about rollback: a person can move one channel back to an older checked version, for example after the Sentry alert (p95 masking time over 10 seconds in 10 minutes). A web rollback redeploys the site first, then moves the label. An app that already has a newer model keeps it. Source: docs/demonstration.md, Rollback.
If asked about Gemini: Gemini 3.5 Flash-Lite through its OpenAI-compatible API, with 3.1 Flash-Lite as a fallback on the site backend. A value the detector misses goes to Gemini with the masked text, so we only use made-up data. Source: docs/gcp-setup.md, The LLM.
If asked about Sentry: timings (masking and full answer) and errors, never a prompt, an answer or a value. The laptop app sends its own. The browser sends its timings to the site backend, which records them. Both backends report errors with the text removed. Source: docs/architecture.md, Monitoring.
If asked: MLflow runs on its own Compute Engine VM, with the model registry. Vertex AI is now called Agent Platform. Each training job gets one GPU (params.yaml, training.machines).

Sources: docs/architecture.md, docs/gcp-setup.md, docs/demonstration.md, docs/model-registry.md, docs/browser-detection.md, .github/workflows/ (ci, training, demo-publish, deploy, rollback), params.yaml, web/firebase.json. Each arrow names its source in data/architecture.ts.
-->
