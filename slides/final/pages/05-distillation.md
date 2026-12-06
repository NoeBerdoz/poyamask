---
part: 3
band: 5
clicks: 1
source: 'Values fully hidden, of the 1,080 in T2-dev, model alone. Precision floor: 92.29 %, the published model before tuning.'
---

# Learning from the teacher paid off after int8

Two students, same size, same data. The control learned from the labels only.

<DistillBars />

<!--
Target time 0:35. [speaker] Block 2 continues.

Did the teacher help? Our control student has the same size and data, but no teacher. In 32-bit, it finds more, 992 against 954. But it masks too much: its precision fails our floor.
[click] After int8, our student keeps all 954. The control falls to 895. Distillation paid off in the model we ship.

If asked: precision is the share of masked characters that really are personal data. Masking everything would give perfect recall and bad precision.
If asked: we also tried quantization-aware training. It gave 936, worse than plain int8 with 954.
-->
