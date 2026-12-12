// Google Cloud billing export, queried 12 December 2026 at 10:40.
// GPU VMs include L4 and A100 (DWS and Spot, 2-3 December). Other Compute Engine
// and Networking charges cover MLflow (VM, external IP and network). Storage is
// the DVC remote. The MLflow VM adds about USD 0.80/day since 8 December.
// Rounded credits by purpose differ from the approximate export total by one cent.
// Rerun scripts/cost.sql for the next snapshot. Allocation rules and SQL:
/*
-- Google Cloud billing export, USD. Set the last usage date for the next snapshot.
WITH charges AS (
  SELECT
    CASE
      WHEN service.description = 'Vertex AI' THEN 'Vertex AI training'
      WHEN service.description = 'Compute Engine'
        AND REGEXP_CONTAINS(sku.description, r'(?i)GPU|G2|A100|DWS|Spot') THEN 'GPU VM training'
      WHEN service.description IN ('Compute Engine', 'Networking') THEN 'MLflow'
      WHEN service.description IN ('Firebase Hosting', 'Cloud Run', 'Artifact Registry', 'Cloud Build') THEN 'Hosting'
      WHEN service.description = 'Cloud Storage' THEN 'Storage'
      ELSE 'Unclassified'
    END AS purpose,
    CAST(cost AS NUMERIC) AS gross,
    COALESCE((SELECT SUM(CAST(c.amount AS NUMERIC)) FROM UNNEST(credits) AS c), 0) AS credit
  FROM `tsmmachledata-projet.billing_export.gcp_billing_export_v1_01FE24_7664CE_7D86A8`
  WHERE DATE(usage_start_time) BETWEEN DATE '2026-11-02' AND DATE '2026-12-12'
)
SELECT COALESCE(purpose, 'Total') AS purpose,
  ROUND(SUM(gross), 2) AS gross_usd,
  ROUND(SUM(credit), 2) AS credits_usd,
  ROUND(SUM(gross + credit), 2) AS net_usd
FROM charges
GROUP BY ROLLUP(purpose)
ORDER BY purpose;
*/
export const PROJECT_COST = {
  queriedAt: '2026-12-12 10:40',
  from: 'November 2nd',
  to: 'December 12th, 2026',
  vertex: { grossUsd: '28.43', creditsUsd: '-28.25' },
  gpuVms: { grossUsd: '8.05', creditsUsd: '-7.96' },
  mlflow: { grossUsd: '4.43', creditsUsd: '-4.77' },
  hosting: { grossUsd: '0.63', creditsUsd: '-0.63' },
  storage: { grossUsd: '0.53', creditsUsd: '-0.46' },
  trainingUsd: '36.48',
  nonTrainingUsd: '5.59', // MLflow 4.43 + storage 0.53 + hosting 0.63
  trainingPercent: 87,
  grossUsd: '42.07',
  approxCreditsUsd: '-42.08',
  approxNetUsd: '0',
  coveredBy: 'education credits',
}

// Training cost per usage day, before credits: Vertex AI and GPU VM training (the two training
// purposes of the query above), grouped by DATE(usage_start_time), billing export queried
// 12 December 2026. Days with no training cost are left out. The days sum to 36.46; the total
// above, 36.48, rounds once instead of per day.
export const TRAINING_COST_BY_DAY: [string, number][] = [
  ['2026-11-09', 0.2], ['2026-11-21', 0.1], ['2026-11-22', 0.18], ['2026-11-23', 0.16],
  ['2026-11-28', 2.49], ['2026-11-30', 9.13], ['2026-12-02', 9.57], ['2026-12-03', 8.54],
  ['2026-12-04', 6.09],
]

// What it cost to make our teacher: every teacher training run, before credits.
// Teacher days only, USD 11.96:
//   22 and 23 Nov, 0.18 and 0.16: the two trial jobs (docs/cloud-training.md:204-205);
//   28 Nov, 2.49: the full run stopped by an out-of-memory error and teacher v1
//     (docs/cloud-training.md:206-207, 0.64 + 1.85);
//   30 Nov, 9.13: four one-epoch screens and three two-epoch runs, all on L4
//     (docs/teacher-search.md, Rounds 1 and 3; results/teacher-v2/round1 and round3).
// 2 Dec, USD 9.57, mixes teacher and student jobs: the last three teacher runs (v2 run 1,
// v2 run 2 and v3, docs/teacher-search.md, 2 December) with the teacher's target cache for the
// students (docs/cloud-training.md:275-289) and the student screens with teacher v1 on T4
// (docs/distillation.md:372-374). We split it by training time. The three teacher runs trained
// 12,023 s (train_seconds in results/teacher-v2/v2-run1-stage1/training.json 5,945.5,
// models/teacher-v2/training.json 3,039.1 and results/teacher-v2/v3-stage1/training.json 3,038.6).
// 30 Nov, a teacher-only L4 day, paid 9.13 for 30,117 s of training (train_seconds in the seven
// training-*.json of round1 and round3): 1.09 per training hour, setup included. So the teacher's
// share of 2 Dec is about 3.34 h x 1.09 = 3.64, and the teacher about 11.96 + 3.64 = 15.60,
// shown as "about $16". Bounds: 11.96 without 2 Dec, 21.53 with all of it.
// Not counted, as pipeline tests rather than teacher runs: the 9 Nov smoke test, 0.20
// (docs/cloud-training.md:7 and 186), and 21 Nov, 0.10, a day with no teacher job on record (the
// first trial is 22 Nov). With them: 15.90. The days after 2 Dec are student jobs (distillation,
// QAT; docs/distillation.md:370-575).
export const TEACHER_COST = {
  approxUsd: '16',
  estimateUsd: '15.60',
  firstDay: '22 November',
  lastDay: '2 December',
  boundsUsd: ['11.96', '21.53'],
}
