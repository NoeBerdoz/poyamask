---
part: 2
eyebrow: The big picture
clicks: 4
---

# Three steps took our model *from the cloud to your device*

<ModelChain />

<!--
Target time 0:35. [speaker] Block 1 continues.

Here is the whole path. We started from GLiNER2-PII, a public model. On our test texts, it hides 88.8 percent.
[click] Step 1, we fine-tuned it on our data. This is our teacher: 91.8 percent.
[click] Step 2, the teacher taught a student with half the layers: 88.3 percent.
[click] Step 3, smaller numbers for the weights: 8 times lighter than the teacher, still 88.3. In the browser, an ONNX copy of it hides 88.1. Our app also runs on a laptop, with this PyTorch file. Some of our tests used that version.
[click] Google Cloud charged us 42 dollars and 7 cents. Education credits covered the bill.

Counts behind the percentages, of 1,080 test values: published model 959, teacher v2 991, student 954 before and after int8.
If asked which test texts: our 100 development texts (T2-dev), 1,080 personal values, written by us and frozen before tuning. The final test texts, never used before, come later in the talk.
If asked: the cost is gross, from November 2nd to December 12th. Training cost 36.48 dollars, or 87 percent. Vertex AI cost 28.43 and GPU machines cost 8.05. MLflow cost 4.43 and storage cost 53 cents. Hosting cost only 63 cents because the model runs in the browser. The billing export is not in the repository.
If asked about step 3: int8 stores most weights in 1 byte instead of 4. Norms and a few other parts stay in floating point. With half the layers and a smaller dictionary, 1,244 megabytes become 154.
If asked about the ONNX copy: it is the same student, exported for the browser, about 155 megabytes. It hides 952 of the 1,080 values, the PyTorch file 954. Each version has its own gate.
If asked: the model must run on a normal CPU, with no GPU. We time it on our reference laptop, an Intel Core i5-1130G7 with 4 cores and 16 GB of memory.

Sources: docs/teacher.md (v2 run 2, line 52 "T2-dev strict recall | 991/1,080"; results table line 241 for GLiNER2-PII 959), docs/distillation.md lines 498 to 501. Hidden: personal values fully masked in T2-dev, our 100 development texts (docs/test-set-decision.md lines 228 to 233), model alone. Cost: Google Cloud billing export, queried December 12th, 2026 at 10:40 (scripts/cost.sql). The browser's file: data/web.ts (MODEL_BYTES) and data/gate.ts (WEB_DUEL, run 48298624542; WEB_RELEASE, run 48651436770, the same model file).
-->
