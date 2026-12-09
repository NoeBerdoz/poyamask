// Data and training in the cloud, for the appendix.
// DVC: Git holds a small pointer file per version; the exact file sits in a Cloud Storage
// bucket (docs/architecture.md:58 and 73). Example: T2-dev, frozen and tracked by DVC, its
// SHA-256 written in params.yaml (docs/test-set-decision.md:210 and 230-233, params.yaml:162).
export const DVC_EXAMPLE = {
  pointer: 'data/test/t2-dev.jsonl.dvc',
  sha256Short: '17449f07', // params.yaml:162 t2_dev_sha256 17449f078944...
}

// Training: Vertex AI custom jobs (shown as "Agent Platform" in the docs), one GPU per job.
export const GPU_RUNS = [
  // docs/teacher.md:213 "50,000 rows, 2 epochs, 12,359 updates in 2 h 39";
  // docs/cloud-training.md:207 "the teacher v1 | 2026-11-28 | 165.4 min | ... | USD 1.85" (before credits).
  { gpu: 'T4', what: 'Teacher v1, 50’000 rows', time: '2 h 39', cost: '$1.85' },
  // docs/distillation.md:399-408: the distilled run and the control each completed on their first
  // placement, an L4 Spot worker in us-central1; distilled training 3,694.1 s (61.6 min).
  { gpu: 'L4, Spot', what: 'Student, 50’000 rows', time: '61.6 min', cost: null as string | null },
]

// docs/distillation.md:538-541: from 23 November to 3 December (13:30 UTC), the Vertex GPU wait
// log recorded 35.9 h of waiting, 22.2 h of computing and 27.6 h of waiting with no GPU job computing.
export const GPU_TIME = { computeH: 22.2, waitH: 35.9, idleWaitH: 27.6, from: '23 Nov', to: '3 Dec' }

// docs/distillation.md:562-567: billing export queried on 3 December at 23:31 UTC, for 2 December
// 20:00 to 3 December 17:00 UTC: USD 7.36 gross, USD 0 net after education credits. Billing for
// the evening QAT run was still pending then.
export const STUDENT_PHASE_BILL = { gross: '$7.36', net: '$0' }

// docs/distillation.md:531-534: for screens and full runs, a placement failure (no GPU before the
// worker starts) uses one submission; 12 submissions at most per run, of which 3 may start a
// worker. Only QAT counts placement failures and worker attempts separately. One screen needed
// six placements, the sixth on Spot (docs/distillation.md:388).
export const PLACEMENT = { maxSubmissions: 12, maxWorkerStarts: 3, worstCase: 6 }

// The education credits: USD 50 (docs/smart-goals.md:23, docs/cloud-training.md:192).
export const CREDITS = '$50'
