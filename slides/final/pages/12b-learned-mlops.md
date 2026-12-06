---
part: 5
band: 12.5
clicks: 2
---

# What we learned about running it

<Lessons set="mlops" />

<!--
Target time 0:30. [speaker] Block 4 continues.

Three lessons about MLOps. First: GPUs were the bottleneck. We waited 35.9 hours for a cloud GPU and computed 22.2. Cheaper Spot GPUs in another region ran our jobs.
[click] Second: a miss stays a miss. Our student hides 88.3 percent of our test values, the published model 88.8. That was our frozen target. We changed the release rule, not the old goal, so the miss stays in our report.
[click] Third: gate and approval run in GitHub Actions. Of our 2 installs, none came without a passing gate, and each one left a public record.

Counts, of 1,080 test values: our student 954, the published model 959.
If asked: the wait was logged from 23 November to 3 December. We retry a job that gets no GPU and log the wait apart.
If asked: is the champion rule lowering the bar? For releases, the bar moved: from the published model to our own student. That is why O1 still reports the miss, and the final verdict uses the frozen rule on T2-final. A new model must match or beat the champion on both recall and precision.
Sources: docs/distillation.md (GPU wait log, lines 538 to 541), docs/smart-goals.md (lines 97 to 114), NoeBerdoz/tsm-machledata-anonymizer#67 (comment of 6 December).
-->
