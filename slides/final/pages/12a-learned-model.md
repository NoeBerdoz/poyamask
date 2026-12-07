---
part: 5
clicks: 2
---

# What we learned about building the model

<Lessons set="model" />

<!--
Target time 0:25. [speaker] Block 4 continues.

Three lessons about the model. First, on T2-dev: v2, with tables and document extracts, hid 91.8 percent, against 80.1 for v1.
[click] Second, on T2-final: distillation paid off, 80.7 against 75.3 percent for the control.
[click] Third, on T2-dev: rounding after training beat training with the rounding, 88.3 against 86.7.

If asked: v2 also changed its supervision, learning-rate schedule and operating point, so this is an observed comparison, not one cause.
Counts, of 1,080 T2-dev values: teacher v2 991, v1 865; rounding during training (QAT) 936 against 954. Of 1,121 T2-final values: our student 905, the control 844, both int8.
If asked: on T2-dev too, after int8 our student kept 954 of 1,080 and the control fell to 895 (it hid 992 before rounding, with too low a precision).
Sources: docs/teacher.md (lines 7, 9, 52, 241), docs/distillation.md (development recall and precision, quantization-aware training), results/t2-final/final-evaluation.json.
-->
