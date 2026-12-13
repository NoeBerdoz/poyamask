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
