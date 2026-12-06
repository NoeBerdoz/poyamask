---
part: 5
band: 12
clicks: 2
---

# Three things we learned

<Lessons />

<!--
Target time 0:50. [speaker] Block 4 continues.

Three lessons. First: across cloud runs, the same int8 file found 951 to 958 values. With the runtime fixed, one CPU gave 958 twice, another 957, a third 956. So our gate now scores the champion and the new model in the same run, on the same machine.
[click] Second: we hid 954 values, and our own target was 959. We changed the rule for releases. We did not change the old goal. The miss stays in our report.
[click] Third: distillation paid off where it matters. Before int8, the control found more. After int8, our student hid 954, and the control 895.

If asked: do laptop users get the same protection as CI? These tests counted values on our development set. Protection for one single prompt can still vary from one CPU to another.
If asked: is the champion rule lowering the bar? For releases, yes, the bar moved: from the published model to our own student. That is why O1 still reports the miss, and the final verdict uses the frozen rule on T2-final. A new model must match or beat the champion on both recall and precision.
If asked: why did the rule change? A fixed count is not fair when the same file scores differently on each CPU.
-->
