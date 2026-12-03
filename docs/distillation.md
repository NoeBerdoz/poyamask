# Distillation: the student

The student starts from teacher v1 ([teacher.md](teacher.md)) and learns from its mask and the published GLiNER2-PII mask. The architecture and candidate settings of NoeBerdoz/tsm-machledata-anonymizer#69 are in `distillation` in `params.yaml`. NoeBerdoz/tsm-machledata-anonymizer#70 trains the candidates and keeps one.

## Layers

The student keeps **6** of the teacher's 12 encoder layers. With half the layers, DistilBERT kept 97 % of BERT's score and ran 1.63 times as fast on CPU (Sanh et al., 2019). O3 needs the student to be at least 1.5 times faster than the teacher, and int8 alone gave 1.38 times on the published model ([smart-goals.md](smart-goals.md#o3-compression)), so fewer layers are what we count on for the speed-up. Everything else stays as in the teacher: the word and relative-position embeddings, the tokenizer and the task heads. So the untrained student already loads and runs, and it learns from the same span scores as the teacher.

## Candidates

We do not know in advance which starting weights and which vocabulary work best, so we build each combination and let NoeBerdoz/tsm-machledata-anonymizer#70 compare them after training.

**Starting weights.** Both copy layers of the teacher v1, never random weights.

- `every-other` keeps layers 0, 2, 4, 6, 8 and 10, as DistilBERT did. The student sees features from the bottom to the top of the teacher.
- `first` keeps layers 0 to 5. The layers stay in their original order, but the student starts without the teacher's top layers.

**Vocabulary.** Both prune the teacher's 250,112 tokens, as NoeBerdoz/tsm-machledata-anonymizer#71 does for the teacher.

- `data/train/teacher-v1-kept-tokens.json`: the 82,857 tokens of the training subset (#71).
- `data/train/teacher-v1-kept-tokens-min10.json`: the 43,382 of them counted at least 10 times, plus the special and prompt tokens. A token counts once per occurrence in the training texts and once per distinct word that uses it. A word that loses its token is cut into smaller tokens that remain, so the two lists must be compared on recall, not only on size.

**Sizes.** Measured on the built students with `o3_curve build`, which prunes the vocabulary and converts to int8 as the teacher's O3 points do. Both starting weights give the same sizes, since only the values differ. O3 allows at most 155,555,553 bytes, one eighth of the teacher.

| Vocabulary | Parameters | Pruned fp32 | int8 | Under the O3 limit | Smaller than the teacher |
|---|---|---|---|---|---|
| #71, 82,857 tokens | 136,119,573 | 549,692,586 B | 154,173,836 B | 1,381,717 B | 8.07 times |
| min10, 43,382 tokens | 105,802,773 | 425,963,850 B | 121,079,724 B | 34,475,829 B | 10.28 times |

With the full #71 vocabulary, the int8 student is only 1.4 MB under the limit, so growth of more than 1.4 MB in its files, such as new quantization metadata, would break O3. The min10 vocabulary leaves 34 MB.

## Union targets

For NoeBerdoz/tsm-machledata-anonymizer#68, form M was [chosen on T2-val and public validation by a rule fixed before scoring](#target-selection). Published GLiNER2-PII uses its 42 card prompts and teacher v1 uses the 35 ordered `TARGETS`. Each runs its own `detect()` at 0.50. Each non-whitespace character gets 0 if neither member covers it, 0.75 if one covers it, and 1 if both cover it.

`python -m pii_anonymizer.union_targets --teacher-dir teacher-v1 --teacher-archive models/teacher-v1/model.tar.gz` builds `data/train/teacher-v1-union-targets.sqlite` from the frozen 50,000 training rows. Set `HF_HUB_OFFLINE=1` to use a local copy of the pinned published snapshot. The cache stores each member's decoded `(start, end, label)` triples, including empty results, by row ID and text SHA-256. Offsets index the original Python string and ends are exclusive. Metadata records the subset MD5, checkpoint identities, prompt order, cutoff and GLiNER2 runtime version. Run the same command to resume, or add `--verify N` to recheck N evenly spaced cached rows. After the full build and verification, use `dvc add data/train/teacher-v1-union-targets.sqlite` and `dvc push data/train/teacher-v1-union-targets.sqlite.dvc` to version and publish the cache to the project's DVC remote.

### Target selection

The pre-scoring rule required floors for weighted T2-val strict recall and character precision, public strict recall, and weighted T2-val strict recall on CSV and plain text. It tested the decoded union (M) and a per-label probability blend (P), first at 0.50 and then over 0.40–0.65. Neither form met every floor, so the rule selected its fallback, M at 0.50. M reached weighted T2-val recall of 2,713/2,799 and public recall of 6,601/6,870. Its weighted T2-val character precision of 40,285/49,274 fell below the 18,173/21,949 floor.

## Loss

NoeBerdoz/tsm-machledata-anonymizer#70 will mix a character BCE against the union targets with the typed gold span BCE:

```text
L = alpha * BCE(student character scores, union targets) + (1 - alpha) * BCE(student span scores, gold labels)
```

- Score valid student spans for all 35 prompts. The score for each character is the maximum sigmoid score among those spans that cover it, or 0 if none covers it. Use `load_character_targets(cache, row_id, text)` from `pii_anonymizer.union_targets` to get the aligned targets. Omit whitespace (returned as `None`) and zero union targets on gold-positive characters from the mean character BCE.
- For the mean typed span BCE, use 0 or 1 gold targets and supervise the row's source-annotated types plus injected positives. See [teacher.md](teacher.md#schema-scoped-labels).
- With **alpha = 0**, the model learns from the gold labels only. This is the control student of O1, with the same architecture, data and budget, which answers "does distillation help?".
- The candidates are **alpha = 0.5**, an even mix, and **alpha = 0.7**, which leans on the teacher as DistilBERT did. They are fixed in `params.yaml` before any training.

## Build it

With the teacher v1 unpacked in `teacher-v1/` ([teacher.md](teacher.md#the-run)), build an untrained student and print its parameter count:

```sh
HF_HUB_OFFLINE=1 uv run python -m pii_anonymizer.student teacher-v1 student-every-other --init every-other
```

The count includes the teacher's full vocabulary: 264,571,413 parameters. Then measure its pruned and int8 points with each vocabulary:

```sh
HF_HUB_OFFLINE=1 uv run python -m pii_anonymizer.o3_curve build student-every-other points/student-every-other-min10 \
  --tokens data/train/teacher-v1-kept-tokens-min10.json
```

Freeze a vocabulary with a minimum count with `prune_gliner2 freeze --min-count 10`. With the default of 1, the command rebuilds the #71 list byte for byte.

## What #70 decides

NoeBerdoz/tsm-machledata-anonymizer#70 trains the 2 starting weights x 2 vocabularies x 2 alphas as 1-epoch screens, compares them on T2-val ([t2-val.md](t2-val.md)), then trains the chosen student and its alpha = 0 control in full. The choice and its numbers go in this file.

### Student selection

Fixed on 2 December 2026, before any screen was scored. Score the final `model.tar.gz` of each of the 8 screens at threshold 0.50 with the 35 training labels, model only, on T2-val with the row weights of [t2-val.md](t2-val.md#teacher-v2-selection). Keep the screen with the highest pooled weighted strict recall. Treat screens within 2 / 933 of that recall as tied, and prefer the higher weighted character precision, then the order of the profiles in `params.yaml`. The chosen init and vocabulary are then trained for 2 epochs with their alpha and with alpha = 0.

### Screen results

Each screen trained on the same 50,000 rows for 1 epoch on a T4, in 48 to 52 minutes. It skipped 15 or 16 of about 12,500 batches that did not fit in the T4's memory. `student-first-min10-a07` did not run: `europe-west4` had no T4 on 2 and 3 December, and its job waited 30 minutes each time without starting. We skipped it. It combines the two weaker choices of the other screens, and its alpha 0.5 sibling scored last.

Model only, 35 labels, threshold 0.50, scored with `candidate_report --report-only`:

| Screen | Weighted T2-val recall | Weighted character precision | Public recall |
|---|---|---|---|
| every-other-a07 | 93.60 % [(2620/3) / 933] | 82.91 % [13412 / 16177] | 92.17 % [6332 / 6870] |
| every-other-a05 | 93.07 % [(2605/3) / 933] | 83.11 % [(40118/3) / 16091] | 91.83 % [6309 / 6870] |
| every-other-min10-a07 | 92.85 % [(2599/3) / 933] | 82.67 % [13362 / (48490/3)] | 91.19 % [6265 / 6870] |
| every-other-min10-a05 | 92.57 % [(2591/3) / 933] | 82.30 % [13371 / (48739/3)] | 91.59 % [6292 / 6870] |
| first-a05 | 91.39 % [(2558/3) / 933] | 83.75 % [(39676/3) / (47375/3)] | 92.10 % [6327 / 6870] |
| first-a07 | 89.46 % [(2504/3) / 933] | 83.56 % [(39668/3) / (47470/3)] | 91.97 % [6318 / 6870] |
| first-min10-a05 | 88.92 % [(2489/3) / 933] | 83.59 % [13143 / (47170/3)] | 90.06 % [6187 / 6870] |
| Teacher v1 | 84.89 % [792 / 933] | 82.80 % [(36346/3) / (43898/3)] | 95.55 % [6564 / 6870] |

`every-other-a07` leads by 5 weighted entities, more than the 2-entity tie margin, so it is chosen: every-other layers, the #71 vocabulary and alpha 0.7. The profiles `student-final` and `student-control` (alpha 0) in `params.yaml` train it in full.
