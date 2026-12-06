---
part: 5
band: 12
clicks: 2
---

# Three things we learned

<Lessons />

<!--
Target time 0:50. [speaker] Block 4 continues.

Three lessons. First: the same int8 file found between 951 and 958 values, depending on the cloud CPU. The same CPU always gave the same count. So our gate now scores the champion and the new model in the same run, on the same machine.
[click] Second: we missed our own floor by 5 values. We changed the rule for releases. We did not change the old goal. The miss stays in our report.
[click] Third: distillation paid off where it matters. Before int8, the control found more. After int8, our student kept 954, and the control fell to 895.

If asked: do laptop users get the same protection as CI? Nearly. The counts move by a few values from one CPU to another. That is why we compare models on one machine.
If asked: is the champion rule lowering the bar? For releases, yes, the bar moved: from the published model to our own student. That is why O1 still reports the miss, and the final verdict uses the frozen rule on T2-final. And a new model must now beat the one in the app.
If asked: why did the rule change? The reason does not depend on which model wins: a fixed count is not fair when the same file scores differently on each CPU.
-->
