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
