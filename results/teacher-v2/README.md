# Teacher v2 result archive

The [teacher search](../../docs/teacher-search.md) describes the experiments in date order and lists all data and checkpoint identities. Open the Markdown reports for the tables and the JSON files for exact machine-readable counts.

| Experiment | Records |
|---|---|
| V1 diagnostics and WiSE-FT | [Diagnostic report](diagnosis-v1/report.md), [E0–E5 outputs](diagnosis-v1/), [development grid](diagnosis-v1/wiseft_grid.json), [validation grid](diagnosis-v1/wiseft-validation.md) |
| Recipe, prompt and epoch screens | [Round 1](round1/), [Round 2](round2/), [Round 3](round3/) |
| Locked v1-fixed check and diagnosis | [Development check and reproduced report](t2-dev-check-v1-fixed/), [Swiss diagnosis and prediction offsets](diagnosis-swiss/) |
| Union M and P | [Reference verification](union-form-reference-check/), [Target form comparison](union-form/) |
| Augmented checkpoints | [V2 run 1](v2-run1-stage1/), [V2 run 2](v2-run2-stage1/), [V2 diagnosis](diagnosis-v2/), [V3](v3-stage1/) |
| Final decision | [Amendment 8 exception](amendment-8-exception/amendment-8-exception.json), [V2 run 2 stage 2](stage2-v2-run2/) |

The copies use repository-relative paths. Recorded hashes of inputs and original reports remain the hashes from the scoring run. In particular the stage 2 JSON records the digest of the original exception lock, before its paths were rewritten here. Use the [scoring instructions](../../docs/t2-val.md#augmented-teacher-v2) to create a fresh lock for a replay.

The development diagnostics store counts, labels and offsets without quoting dataset rows. The v2 diagnosis retains its masked tuning examples. The v1 source audit retains its counts and omits excerpts from training rows.
