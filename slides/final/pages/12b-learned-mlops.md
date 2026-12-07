---
part: 5
clicks: 2
---

# What we learned about running it

<Lessons set="mlops" />

<!--
Target time 0:25. [speaker] Block 4 continues.

Three lessons about MLOps. First: GPUs were the bottleneck. We waited 35.9 hours for a GPU and computed 22.2.
[click] Second: a miss stays a miss. We froze our goals before T2-final and kept the frozen scoring rules.
[click] Third: the gate and approval have public records in GitHub Actions, and both installs matched a passing gate.

If asked: cheaper Spot GPUs in another region ran our jobs.
Counts, of 1,121 T2-final values: our student 905, the public model 951. On T2-dev, of 1,080: 954 and 959, already a miss.
If asked: the wait was logged from 23 November to 3 December. We retry a job that gets no GPU and log the wait apart.
If asked: is the champion rule lowering the bar? For releases, the bar moved: from the published model to our own student. That is why O1 still reports the miss: the final verdict used the frozen rule on T2-final, and it says FAIL. A new model must match or beat the champion on both recall and precision.
Sources: docs/distillation.md (GPU wait log, lines 538 to 541), docs/smart-goals.md (lines 97 to 114), results/t2-final/final-evaluation.json (rules), NoeBerdoz/tsm-machledata-anonymizer#67 (comment of 6 December), docs/model-registry.md (install history).
-->
