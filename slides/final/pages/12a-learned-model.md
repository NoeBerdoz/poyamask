---
part: 5
band: 12
clicks: 2
---

# What we learned about building the model

<Lessons set="model" />

<!--
Target time 0:30. [speaker] Block 4 continues.

Three lessons about the model, one per step. First: real document formats helped more than a second epoch. Teacher version 2 hid 91.8 percent of our test values, version 1 only 80.1.
[click] Second: the teacher's help showed after int8. After rounding, our student still hid 88.3 percent. The control, trained without the teacher, fell to 82.9.
[click] Third: simple rounding after training kept more than training with the rounding, 88.3 against 86.7 percent.

Counts, of 1,080 test values: teacher v2 991, v1 865; after int8 our student 954, the control 895 (it hid 992 before rounding); rounding during training (QAT) 936.
Sources: docs/teacher.md (lines 7, 9, 52, 241), docs/distillation.md (development recall and precision, quantization-aware training).
-->
