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
[click] Second: 954 hidden, target 959. We changed the release rule, not the old goal. The miss stays in our report.
[click] Third: gate and approval run in GitHub Actions, so every install has a passing gate on record.

If asked: the wait was logged from 23 November to 3 December. We retry a job that gets no GPU and log the wait apart.
If asked: is the champion rule lowering the bar? For releases, the bar moved: from the published model to our own student. That is why O1 still reports the miss, and the final verdict uses the frozen rule on T2-final. A new model must match or beat the champion on both recall and precision.
-->
