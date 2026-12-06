---
part: 5
band: 12
clicks: 2
---

# What we learned about building the model

<Lessons set="model" />

<!--
Target time 0:25. [speaker] Block 4 continues.

Three lessons about the model. First: distillation paid off after int8. Our student hid 954, the control 895.
[click] Second: real formats beat more training. Two epochs on synthetic rows gave 865 on our test texts. Adding tables and document extracts, with better labels, gave 991 in one epoch.
[click] Third: simple rounding won. Plain int8 kept 954, training with the rounding kept 936.
-->
