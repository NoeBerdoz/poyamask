# Distillation: the student

How we build the student that learns from the teacher v1 ([teacher.md](teacher.md)): its layers, its starting weights, its vocabulary and its loss (NoeBerdoz/tsm-machledata-anonymizer#69). The settings are in `distillation` in `params.yaml`. NoeBerdoz/tsm-machledata-anonymizer#70 trains the candidates and keeps one.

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

## Loss

GLiNER2 scores every candidate span against every label with a sigmoid. The student's loss mixes two binary cross-entropies over these scores:

```text
L = alpha * BCE(student scores, teacher probabilities) + (1 - alpha) * BCE(student scores, gold labels)
```

- The teacher probabilities are the soft labels of NoeBerdoz/tsm-machledata-anonymizer#68: the teacher's sigmoid output for the same spans and labels, computed once on the training subset.
- The gold labels are the 0 or 1 targets the teacher trained on ([teacher.md](teacher.md)).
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
