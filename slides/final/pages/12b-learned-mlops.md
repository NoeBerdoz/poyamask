---
part: 5
band: 12.5
clicks: 2
---

# What we learned about running it

<Lessons set="mlops" />

<!--
Target time 0:30. [speaker] Block 4 continues.

Three lessons about MLOps. First: the same int8 file found 951 to 958 values on different cloud CPUs. So the gate scores both models in the same run, on one machine.
[click] Second: 954 hidden, target 959. We changed the release rule, not the old goal. The miss stays in our report.
[click] Third: gate and approval run in GitHub Actions, so every install has a passing gate on record.

If asked: do laptop users get the same protection as CI? These tests counted values on our development set. Protection for one single prompt can still vary from one CPU to another.
If asked: is the champion rule lowering the bar? For releases, yes, the bar moved: from the published model to our own student. That is why O1 still reports the miss, and the final verdict uses the frozen rule on T2-final. A new model must match or beat the champion on both recall and precision.
-->
