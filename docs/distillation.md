# Distillation: the student

The student starts from v2 run 2 and learns from its targets at the promoted operating point, ordered `POLICY31` at 0.40. The architecture and candidate settings of NoeBerdoz/tsm-machledata-anonymizer#69 are in `distillation` in `params.yaml`. NoeBerdoz/tsm-machledata-anonymizer#70 trains the candidates and keeps one. [Teacher selection](teacher.md)

## Layers

The student keeps **6** of the teacher's 12 encoder layers. With half the layers, DistilBERT kept 97 % of BERT's score and ran 1.63 times as fast on CPU (Sanh et al., 2019). O3 needs the student to be at least 1.5 times faster than the teacher, and int8 alone gave 1.38 times on the published model ([smart-goals.md](smart-goals.md#o3-compression)), so fewer layers are what we count on for the speed-up. Everything else stays as in the teacher: the word and relative-position embeddings, the tokenizer and the task heads. So the untrained student already loads and runs, and it learns from the same span scores as the teacher.

## Candidates

We do not know in advance which starting weights and which vocabulary work best, so we build each combination and let NoeBerdoz/tsm-machledata-anonymizer#70 compare them after training.

**Starting weights.** Both copy layers of v2 run 2.

- `every-other` keeps layers 0, 2, 4, 6, 8 and 10, as DistilBERT did. The student sees features from the bottom to the top of the teacher.
- `first` keeps layers 0 to 5. The layers stay in their original order, but the student starts without the teacher's top layers.

**Vocabulary.** The two original candidates pruned the 250,112-token vocabulary with lists built on the v1 subset, as in NoeBerdoz/tsm-machledata-anonymizer#71.

- `data/train/teacher-v1-kept-tokens.json` holds the 82,857 tokens of the v1 training subset.
- `data/train/teacher-v1-kept-tokens-min10.json`: the 43,382 of them counted at least 10 times, plus the special and prompt tokens. A token counts once per occurrence in the training texts and once per distinct word that uses it. A word that loses its token is cut into smaller tokens that remain, so the two lists must be compared on recall, not only on size.

**Sizes.** Measured on the v1 student builds with `o3_curve build`, which prunes the vocabulary and converts to int8 as the teacher's O3 points do. Both starting weights give the same sizes, since only the values differ. O3 allows at most 155,555,553 bytes, one eighth of the teacher.

| Vocabulary | Parameters | Pruned fp32 | int8 | Under the O3 limit | Smaller than the teacher |
|---|---|---|---|---|---|
| Original list, 82,857 tokens | 136,119,573 | 549,692,586 B | 154,173,836 B | 1,381,717 B | 8.07 times |
| min10, 43,382 tokens | 105,802,773 | 425,963,850 B | 121,079,724 B | 34,475,829 B | 10.28 times |

With the full kept-token list, the int8 student is only 1.4 MB under the limit, so growth of more than 1.4 MB in its files, such as new quantization metadata, would break O3. The min10 vocabulary leaves 34 MB.

## Promoted teacher targets

The distilled student and its control train on the same 50,000 examples in
`data/train/teacher-v2-aug.jsonl` (MD5 `4a131158bdd933649e08f663bb65650b`).
The cache at `data/train/teacher-v2-targets.sqlite` uses the promoted v2 run 2
archive, verified against the extracted model files and the versioned operating
point mapping. The cache records the archive and file SHA-256 digests, mapping
version and digest, ordered prompts, cutoff, training file and MD5, row counts,
code revision, runtime versions and device, and start and end times.

Each training ID and text SHA-256 has two targets from one teacher inference pass.

- A float32 probability per Python character offset and per ordered `POLICY31`
  label. It is the maximum sigmoid score over valid spans of that label covering
  the character, across all inference windows, with zero where no span covers it.
  Interior whitespace takes the probability of spans covering it. The cache
  stores these values losslessly as compressed SQLite blobs.
- The teacher's decoded `(start, end, label)` spans at 0.40, with exclusive ends.
  These are the fallback targets. Rows without decoded spans also have entries.

Open the cache with `open_training_cache()` from `pii_anonymizer.teacher_targets`
to validate the complete row set and text hashes against the frozen JSONL. The
loader also validates every row's SHA-256 binding its key, spans and probability
payload before opening the cache for training. Use
`load_character_targets(cache, row_id, text)` for the character-by-label array
and `load_spans(cache, row_id, text)` for the decoded fallback.

On spaced sample rows, the builder checks the stored spans against a fresh
`detect()` and replays decoding at 0.40 from the captured span scores. It checks
the loaded probabilities against the fresh projection and compares their
thresholded coverage with the pre-decoding candidates. The maximum over spans
discards their boundaries and overlaps. Thresholded character coverage can
therefore differ from the coverage of the final spans after suppression.

See [the cache build instructions](cloud-training.md#build-the-promoted-teacher-target-cache).

## Union targets

The union M cache remains a historical comparison. A rule fixed before scoring selected M as the fallback on T2-val and public validation. Published GLiNER2-PII uses its 42 card prompts and teacher v1 uses the 35 ordered `TARGETS`. Each runs its own `detect()` at 0.50. Each non-whitespace character gets 0 if neither member covers it, 0.75 if one covers it, and 1 if both cover it.

`python -m pii_anonymizer.union_targets --teacher-dir teacher-v1 --teacher-archive models/teacher-v1/model.tar.gz` builds `data/train/teacher-v1-union-targets.sqlite` from the frozen 50,000 training rows. Set `HF_HUB_OFFLINE=1` to use a local copy of the pinned published snapshot. The cache stores each member's decoded `(start, end, label)` triples, including empty results, by row ID and text SHA-256. Offsets index the original Python string and ends are exclusive. Metadata records the subset MD5, checkpoint identities, prompt order, cutoff and GLiNER2 runtime version. Run the same command to resume, or add `--verify N` to recheck N evenly spaced cached rows. After the full build and verification, use `dvc add data/train/teacher-v1-union-targets.sqlite` and `dvc push data/train/teacher-v1-union-targets.sqlite.dvc` to version and publish the cache to the project's DVC remote.

### Target selection

The pre-scoring rule required floors for weighted T2-val strict recall and character precision, public strict recall, and weighted T2-val strict recall on CSV and plain text. It tested the decoded union (M) and a per-label probability blend (P), first at 0.50 and then over 0.40–0.65. Neither form met every floor, so the rule selected its fallback, M at 0.50. M reached weighted T2-val recall of 2,713/2,799 and public recall of 6,601/6,870. Its weighted T2-val character precision of 40,285/49,274 fell below the 18,173/21,949 floor.

## Loss

NoeBerdoz/tsm-machledata-anonymizer#70 mixes a character BCE against the v2
teacher probabilities with a typed gold span BCE.

```text
L = alpha * BCE(student character probabilities, teacher character probabilities)
  + (1 - alpha) * BCE(student span probabilities, gold span labels)
```

- Project each student's valid span scores to character probabilities using the
  same per-label maximum over ordered `POLICY31`. The decoded spans are available
  as fallback targets and can be projected to binary coverage by label.
- Compute typed gold span BCE over the retained prompts using gold targets of
  zero or one. Supervise each row's source-annotated types plus injected positives.
  Keep every gold entity in evaluation denominators. [Schema-scoped labels](teacher.md#schema-scoped-labels)
- Train the candidates at **alpha = 0.5** and **alpha = 0.7**. Use **alpha = 0**
  for the gold-only control, with the same starting weights, prompts, training
  rows and budget as the selected distilled run.

## Build it

With the teacher v1 unpacked in `teacher-v1/`, reproduce the earlier untrained student build and print its parameter count. [Teacher v1 archive](teacher.md#the-run)

```sh
HF_HUB_OFFLINE=1 uv run python -m pii_anonymizer.student teacher-v1 student-every-other --init every-other
```

The count includes the teacher's full vocabulary: 264,571,413 parameters. Then measure its pruned and int8 points with each vocabulary:

```sh
HF_HUB_OFFLINE=1 uv run python -m pii_anonymizer.o3_curve build student-every-other points/student-every-other-min10 \
  --tokens data/train/teacher-v1-kept-tokens-min10.json
```

Freeze a vocabulary with a minimum count with `prune_gliner2 freeze --min-count 10`. With the default of 1, the command rebuilds the original list byte for byte.

## Student selection

NoeBerdoz/tsm-machledata-anonymizer#70 trains the 2 starting weights x 2 vocabularies x 2 alphas as 1-epoch screens, compares them on T2-val ([t2-val.md](t2-val.md)), then trains the chosen student and its alpha = 0 control in full. The choice and its numbers go in this file.
