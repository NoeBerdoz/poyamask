// T2-dev, our development set: docs/test-set-decision.md:228-233.
// "t2-dev.jsonl | 100 | 60 | 1,080 | 84 | 72 | 104 | 17449f07..." : 100 snippets, 1,080 entities.
// Each half: 25 snippets per language, 60 planted and 40 realistic; by source 24 prompts,
// 20 e-mails, 16 PDF, 16 DOCX, 16 CSV, 8 plain texts. Frozen by v1 (30 November,
// docs/smart-goals.md:30 and 139); SHA-256 in params.yaml:162.
export const T2_DEV = { texts: 100, values: 1080, frozen: 'before any tuning', realistic: 40, planted: 60 }
