---
part: 5
clicks: 2
---

# What we learned

<Lessons />

<!--
Target time 0:30. [speaker] Block 4 continues.

Three lessons. First, a big model can shrink 8 times and stay useful: 1,226 megabytes became 150, and it still hides 88.1 percent of the values, against 91.8 for the teacher.
[click] Second, we converted from PyTorch to ONNX so the model could run in the browser. Chrome found the same values as outside the browser in 105 of 105 texts.
[click] Third, getting a GPU took longer than using it: about 36 hours of waiting for 22 hours of training.

If asked: are 88.1 and 91.8 the same test? Yes: T2-dev, 1,080 values, both files in native ONNX Runtime. The web student hides 952, the teacher 991. On T2-final the student hid 80.7 percent, below the public model: that is the missed goal on the goals slide. "Useful" means most of the teacher's result at an eighth of the size, not that the goal was met.
If asked: what does "the same values" mean? Chrome and native ONNX Runtime marked the same spans in 105 texts: 100 of T2-dev and 5 made up. Agreement can include values both miss. The teacher's ONNX file also hid 991 of 1,080 values, exactly as in PyTorch.
If asked about the wait: cheaper Spot GPUs in another region ran our jobs. The wait was logged from November 23rd to December 3rd: 35.9 hours of waiting, 22.2 of computing. We retry a job that gets no GPU and log the wait apart.
If asked about the teacher's data: with tables and document extracts like our texts, teacher v2 hid 991 of 1,080 values on T2-dev, against 865 for v1. V2 also changed its supervision, learning-rate schedule and operating point, so this is an observed comparison, not one cause.
If asked: is the champion rule lowering the bar? For releases, the bar moved: from the published model to our own student. That is why O1 still reports the miss: the final verdict used the frozen rule on T2-final, and it says FAIL. Of 1,121 T2-final values: our student 905, the public model 951.
If asked about the gate: no model was installed without a passing gate. The two student installs in the laptop app's demo (both on v1) match a passing gate run, with public records in GitHub Actions. A new model reaches the web site only after a passing web gate.
Sources: data/lessons.ts names each file. Sizes and scores: data/web.ts (WEB_TEACHER_ONNX_BYTES, WEB_STUDENT_ONNX_BYTES, TEACHER_ONNX_T2DEV, results/browser/teacher-onnx-t2dev.json), data/gate.ts (WEB_DUEL, web-gate-evidence/web-gate.json). GPU time: docs/distillation.md (GPU wait log, lines 538 to 541). Teacher v1 and v2: docs/teacher.md (lines 7, 9, 52, 241). T2-final: results/t2-final/final-evaluation.json, docs/smart-goals.md (lines 97 to 114). Installs: NoeBerdoz/poyamask#67 (comment of December 6th), docs/model-registry.md.
-->
