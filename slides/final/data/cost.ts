// The total cost of the project on Google Cloud, shown once on the big picture slide.
// Source: Google Cloud billing export, queried 6 December 2026 (BigQuery dataset
// billing_export of the project, rows from 2 November to 6 December 2026, gross cost before
// credits, then the education credits applied). Vertex AI USD 28.43, Compute Engine USD 8.05
// and every other service under USD 1 together. Fully covered by the education credits, so
// the net cost was USD 0.
export const PROJECT_COST = {
  grossUsd: '37.45',
  from: 'November 2nd',
  to: 'December 6th, 2026',
  vertexUsd: '28.43',
  computeUsd: '8.05',
  coveredBy: 'education credits',
  netUsd: '0',
  source: 'Google Cloud billing export, queried December 6th, 2026',
}
