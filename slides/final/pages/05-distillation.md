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
Target time 0:40. [speaker] Block 2 continues.

Did the teacher help? We trained a control student: same size, same data, but without the teacher. In 32-bit, the control finds more values, 992 against 954. But it masks too much: its precision fails our floor.
[click] Then int8. Our student keeps all 954. The control falls to 895, 97 fewer. So distillation paid off where it matters, in the model we ship.

If asked: precision is the share of masked characters that really are personal data. Masking everything would give perfect recall and bad precision.
If asked: we also tried quantization-aware training. It gave 936, worse than plain int8 with 954.
-->
