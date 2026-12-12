// Numbers of the MLOps road pages (pages/06-mlops-model.md, 07-mlops-code.md and
// 08-mlops-overview.md) that the other data files do not hold yet.

// The browser runtime check before a code deploy, merged on 12 December 2026 in
// NoeBerdoz/poyamask#215 (issue NoeBerdoz/poyamask#214). When a merge on main changes the browser engine
// (web/browser/src/, worker.js, the npm manifest and lock, tokenizer_config.json), the site job of
// Deploy code (.github/workflows/deploy.yml, step "Compare the browser runtime with the registered
// web gate") starts Demo gate and publish in check-web-runtime mode on the model the site serves,
// waits for that exact run ("Run the web gate on the champion and wait for this exact run"), and
// only on its PASS runs "Stage, deploy and check the site" (docs/demonstration.md, "Code and
// models are delivered separately"; docs/browser-detection.md, "A browser runtime change on
// main"). The gate scores the served archive on T2-dev on both sides of the comparison, checks its
// size, compares Chrome with native ONNX Runtime on 105 texts, and loads the model through the
// page in a fresh Chrome profile to mask one invented prompt with the new worker.
// First real run, 12 December 2026, for the merge of NoeBerdoz/poyamask#213 (main edb6bd5):
//   Deploy code, Actions run 48997635762 (16:27 to 16:35 UTC): job site 7 min 5 s, PASS, site
//   published; job backends skipped (no backend change);
//   Demo gate and publish (check-web-runtime), Actions run 48997736112 (16:28 to 16:34 UTC):
//   job web-gate 5 min 27 s, success; no new version, no alias move.
export const RUNTIME_GATE = {
  date: 'December 12th',
  pr: 213,
  deployRun: '48997635762',
  gateRun: '48997736112',
  verdict: 'PASS',
  siteJobMinutes: 7, // 7 min 5 s, the wait for the gate included
  gateJobMinutes: 5, // 5 min 27 s
  parityTexts: 105,
}

// The cost of the whole project on Google Cloud. Google Cloud billing export, queried
// 12 December 2026 10:40, slides/final/scripts/cost.sql (rows from 2 November to 12 December
// 2026, gross cost before credits): training USD 36.48 (Vertex AI 28.43 and GPU VMs 8.05),
// MLflow 4.43, storage 0.53 and hosting 0.63, together USD 5.59 besides training; total USD
// 42.07. The education credits covered it all: net about USD 0. The same values as PROJECT_COST
// on the branches that update data/cost.ts.
export const CLOUD_COST = { totalUsd: '42.07', trainingUsd: '36.48', otherUsd: '5.59', coveredBy: 'education credits' }
