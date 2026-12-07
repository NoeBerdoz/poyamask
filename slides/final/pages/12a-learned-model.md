---
part: 5
clicks: 2
---

# What we learned about building the model

<Lessons set="model" />

<!--
Target time 0:30. [speaker] Block 4 continues.

Three lessons about the model. First: the one-epoch v2 recipe, with tables and document extracts, hid 91.8 percent. The two-epoch v1 recipe hid 80.1.
[click] Second: after int8, our student still hid 88.3 percent. The control, trained without the teacher, fell to 82.9.
[click] Third: rounding after training kept more than training with the rounding, 88.3 against 86.7.

If asked: v2 also changed its supervision, learning-rate schedule and operating point, so this is an observed comparison, not one cause.
Counts, of 1,080 test values: teacher v2 991, v1 865; after int8 our student 954, the control 895 (it hid 992 before rounding); rounding during training (QAT) 936.
Sources: docs/teacher.md (lines 7, 9, 52, 241), docs/distillation.md (development recall and precision, quantization-aware training).
-->
