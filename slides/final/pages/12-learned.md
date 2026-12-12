---
part: 5
clicks: 2
---

# What we learned

<Lessons />

<!--
Target time 0:30. [speaker] Block 4 continues.

Three lessons. First, data like our texts mattered: with tables and document extracts, teacher v2 hid 91.8 percent on T2-dev, against 80.1 for v1.
[click] Second: GPUs were the bottleneck. We waited 35.9 hours for a cloud GPU and computed 22.2.
[click] Third: a miss stays a miss. We froze our goals before T2-final and kept the frozen scoring rules.

If asked: v2 also changed its supervision, learning-rate schedule and operating point, so this is an observed comparison, not one cause.
If asked: cheaper Spot GPUs in another region ran our jobs. The wait was logged from November 23rd to December 3rd. We retry a job that gets no GPU and log the wait apart.
If asked: is the champion rule lowering the bar? For releases, the bar moved: from the published model to our own student. That is why O1 still reports the miss: the final verdict used the frozen rule on T2-final, and it says FAIL. A new model must match or beat the champion on both recall and precision.
If asked about the gate: no model was installed without a passing gate. The two student installs in the laptop app's demo (both on v1) match a passing gate run, with public records in GitHub Actions. A new model reaches the web site only after a passing web gate.
Counts: of 1,080 T2-dev values, teacher v2 991, v1 865. Of 1,121 T2-final values: our student 905, the public model 951. On T2-dev, of 1,080: 954 and 959, already a miss.
Sources: docs/teacher.md (lines 7, 9, 52, 241), docs/distillation.md (GPU wait log, lines 538 to 541), docs/smart-goals.md (lines 97 to 114), results/t2-final/final-evaluation.json (rules), NoeBerdoz/poyamask#67 (comment of December 6th), docs/model-registry.md (install history).
-->
