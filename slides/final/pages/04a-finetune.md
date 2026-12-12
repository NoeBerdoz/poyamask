---
part: 2
eyebrow: Step 1 of 3, fine-tuning
clicks: 3
---

# We fine-tuned a published model to make *our teacher*

<FineTuneScene />

<!--
Target time 0:50. [speaker] Block 2 starts here. New speaker.

GLiNER2-PII could already find names. Its labels left out ages and titles like "Doctor".
[click] We added labels for titles and ages. Our training texts had no tables, so we added labelled tables too.
[click] We trained it on graphics cards in Google's cloud. Training compares guesses with labels and adjusts the weights, the numbers inside the model. Our teacher could now find titles too.
[click] We tested both models on our own texts. A full name counts as one value. After several runs, our teacher fully hid 91.8 percent of all personal values. That beat the published model. Choose examples and labels that match the texts users check.

If asked
- We compared the models alone on the same 100 T2-dev texts. Out of 1,080 values the published model hid 959, teacher v1 hid 865 (80.1 percent) and teacher v2 hid 991.
- On a separate public sample, T1 OpenPII-1M, GLiNER2-PII found 67 of 461 titles (14.5 percent) and 19 of 379 ages (5.0 percent). The teacher found 460 of 461 titles and 356 of 379 ages.
- These were selected checkpoints. An early v1 job stopped at update 4,012. The completed v1 run took 2 hours 39 minutes on Vertex AI. It made two passes over 50,000 rows, with 40,000 OpenPII-1M sentences and 10,000 Gretel finance documents. DVC tracked data versions. MLflow logged the recipe and data hash for each job. The v1 run was dae301b6.
- V1 lost 165 values the published model found. Of those, 74 were in CSV tables. Training had no tables, no Swiss dates like 01.01.2025 in the OpenPII sample and only 121 Swiss or Liechtenstein IBANs. Longer training erased more of what the model knew. It also treated missing labels as negative examples, even for types a dataset never marked.
- In v2 run 2 we replaced 5,000 rows with 3,000 tables, 1,500 document extracts and 500 short texts. Each row taught only the types its source marked. We trained for one pass at a decreasing learning rate and asked for 31 of 35 labels at a cutoff of 0.40. Several things changed together, so we cannot isolate one cause.

Sources
- data/build.ts PUBLISHED, WHY_FINETUNE, TEACHER_V1, V1_WRONG and TEACHER_V2. See docs/teacher.md lines 3-9, 52, 83, 124, 143-146, 195, 213, 241 and 249-264.
- data/testset.ts T2_DEV, docs/test-set-decision.md lines 43-51, docs/evaluation.md lines 128-130, results/recall_per_type.csv lines 181, 198, 1811 and 1828 and docs/baselines.md line 126.
-->
