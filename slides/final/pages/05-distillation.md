---
part: 3
band: 5
clicks: 1
source: 'Values fully hidden, of the 1,080 in T2-dev, model alone. Precision floor: 92.29 %, the published model before tuning.'
---

# Learning from the teacher paid off after int8

Both start from the teacher. Only our student also learns from its scores.

<DistillBars />

<!--
Target time 0:35. [speaker] Block 2 continues.

Did the teacher help? Both students start from the teacher's layers, with the same size and data. Only our student also learns from the teacher's scores. In 32-bit, the control finds more, 992 against 954. But it masks too much: its precision fails our floor.
[click] After int8, our student still hides 954 of 1,080. The control falls to 895. Distillation paid off in the model we use in the demo.

If asked: precision is the share of masked characters that really are personal data. Masking everything would give perfect recall and bad precision.
If asked: we also tried quantization-aware training. It gave 936, worse than plain int8 with 954.
-->
