---
part: 2
eyebrow: Step 1 of 3, fine-tuning
clicks: 3
---

# *Fine-tuning*: we keep training a model on our examples

The published model had gaps, so we fine-tuned it into our teacher.

<FineTuneScene />

<Bridge :at="3" :delay="2600" text="Our teacher is great, but big and heavy for a browser, so it taught a smaller student." />

<!--
Target time 0:50. [speaker] Block 2 continues.

GLiNER2-PII knew names, but it had no label for titles or ages. We needed a strong teacher.
[click] So we filled the gap with fine-tuning. We marked titles and ages in our training texts.
[click] Fine-tuning keeps what the model has learned and trains it further on our examples. A cloud GPU did the training. Your browser only runs the result.
[click] On our own 100 test texts, our teacher fully hid 91.8 percent of the personal values, up from 88.8. All its training runs together cost about 16 dollars. Our teacher is great, but big and heavy for a browser, so it taught a smaller student.

If asked
- What did the teacher cost? About USD 16 before credits, for every teacher training run on Google Cloud, from November 22 to December 2. On December 2 student jobs also ran, so we split that day by training time. The figure is an estimate, between USD 11.96 and 21.53. Education credits covered it.
- Which test texts? T2-dev: 100 texts we made ourselves with made-up data, such as prompts, e-mails and extracts from PDF, DOCX and CSV files, with 1,080 personal values. It is not a public dataset. We also used it during development, so its scores are a little optimistic. T2-final, the other half, stayed untouched until the end.
- What is a span? The exact stretch of text that a label covers. In our examples, including tables, we marked where each value starts and ends.
- Google Cloud cost USD 42.07 in total. Training cost USD 36.48. MLflow, storage and hosting cost USD 5.59 together. Education credits covered the bill from November 2 to December 12, 2026. Training included USD 28.43 for managed jobs and USD 8.05 for GPU machines. MLflow cost USD 4.43, storage USD 0.53 and hosting USD 0.63. The export rounds credits to about USD 42.08 and net cost to zero.
- The published list had 42 labels. It had no specific title or age label. Another label could still cover a value. On the separate OpenPII sample it hid 67 of 461 titles and 19 of 379 ages. Our teacher hid 460 titles and 356 ages. The row on screen illustrates the labels.
- We started from the published weights each time. GLiNER2 reads label names with the text. It scores possible spans for each label independently. A sigmoid turns the score into a probability. Binary cross-entropy measures the error. For a true span, the loss is minus the log of that probability. For a negative, use the probability of no match. The trainer randomly drops about half the negatives. It ignores invalid spans.
- Full fine-tuning lets gradients update the encoder and task heads. The encoder used a lower learning rate. Our first run used two passes over 40,000 sentences and 10,000 finance documents. It lost 165 values the published model found and gained 71, a net loss of 94. Tables held 20 percent of values and 74 of those 165 losses. The model also hid 11 new values in tables, so it lost 63 there overall.
- In the revised set we replaced 5,000 of 50,000 rows, including 500 short texts. We trained each row only on types its source marked, plus any added Swiss examples. An unmarked type had previously counted as a negative. We planned one pass and only considered the checkpoint at the end of that pass. We used 31 prompts at a cutoff of 0.40. Several changes could explain the gain.
- We counted each value once, only when the model alone hid all its non-space characters. Masking "Dr Marie" covers "Dr" for recall, even though it is the wrong span for the title. Masking ordinary text costs character precision. On the same 100 development texts (T2-dev), the published model hid 959 of 1,080 values (88.8 percent), our first attempt 865 (80.1 percent) and our chosen teacher 991 (91.8 percent). In tables, we went from 200 to 137 to 189 of 216. We still hid 11 fewer than the published model there. We saved T2-final for the end.

Sources
- data/build.ts, data/scenes.ts, data/testset.ts and data/cost.ts PROJECT_COST, TRAINING_COST_BY_DAY and TEACHER_COST (the method of the teacher's cost is in its comment). The billing export query is in slides/final/scripts/cost.sql, run December 12 at 10:40.
- Table counts from results/teacher-v2/diagnosis-swiss/breakdown.json lines 5272-5288 and results/teacher-v2/stage2-v2-run2/v2-promotion.md line 67.
- docs/baselines.md lines 75-90 and 122-126, docs/teacher.md lines 7-9, 52, 83, 124, 143-146, 241 and 249-264, docs/distillation.md lines 446-448, results/recall_per_type.csv rows 181, 198, 1811 and 1828.
- params.yaml training.runs.v2-aug, models/teacher-v2/training.json, src/pii_pseudonymizer/teacher_labels.py to_example and scripts/training/train.py lines 507-551. GLiNER2 2.1.0 (uv.lock), gliner2/models/span/model.py lines 366-380 and 667-715.
-->
