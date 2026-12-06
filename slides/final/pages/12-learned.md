---
part: 5
band: 12
clicks: 2
---

# Three things we learned

<Lessons />

<!--
Target time 1:00. [speaker] Block 4 continues.

Three lessons. First: the same int8 file gave 954 on a Mac and 951 on a cloud runner. Int8 results depend on the CPU. So a fair gate must compare two models on the same machine, in the same run.
[click] Second: we missed our own floor by 5 values. We then changed the release rule to the champion rule. But we did not change the old goal. The miss stays in our report, and the reason for the new rule does not depend on which model wins.
[click] Third: distillation paid off where it matters. Before int8, the control found more. After int8, our student kept 954, and the control fell to 895.

If asked: do laptop users get the same protection as CI? Nearly. The counts move by a few values from one CPU to another. That is why we compare models on one machine.
If asked: is the champion rule lowering the bar? No. A new model must be at least as good as the one users have today, and the old miss stays reported.
-->
