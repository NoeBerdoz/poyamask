---
part: 5
clicks: 2
---

# What we learned

<Lessons />

<!--
Target time 0:30. [speaker] Block 4 continues.

Three lessons. First, a big model can shrink 8 times and stay useful: 1,226 megabytes became 150, and it still hides 88.1 percent of the values, against 91.8 for the teacher.
[click] Second, we converted our student from PyTorch to ONNX so it runs in your browser. It cost almost nothing: on the same laptop, it hides 88.1 percent of the values, against 88.3 in PyTorch. That is 2 values out of 1,080.
[click] Third, getting a GPU took longer than using it: about 36 hours of waiting for 22 hours of GPU work.

If asked: are 88.1 and 91.8 the same test? Yes: T2-dev, 1,080 values, both files in native ONNX Runtime. The web student hides 952, the teacher 991. On T2-final the student hid 80.7 percent, below the public model: that is the missed goal on the goals slide. "Useful" means most of the teacher's result at an eighth of the size, not that the goal was met.
If asked: why 2 values fewer? Another runtime runs the int8 weights. The same PyTorch file itself finds between 951 and 958 of the 1,080 values depending on the machine, so 2 values are within what the CPU alone moves. Character precision: 94.6 percent in ONNX, 94.7 in PyTorch. Both scored in one run on one laptop (docs/browser-detection.md, Step 8).
If asked: is the browser as good as ONNX on a server? Yes: Chrome and native ONNX Runtime marked the same spans in 105 of 105 texts, 100 of our test set and 5 made up. Agreement can include values both miss. Only the speed differs.
If asked about the wait: cheaper Spot GPUs in another region ran our jobs. The wait was logged from November 23rd to December 3rd: 35.9 hours of waiting, 22.2 of computing. We retry a job that gets no GPU and log the wait apart.
If asked about the teacher's data: with tables and document extracts like our texts, teacher v2 hid 991 of 1,080 values on T2-dev, against 865 for v1. V2 also changed its supervision, learning-rate schedule and operating point, so this is an observed comparison, not one cause.
If asked: is the champion rule lowering the bar? For releases, the bar moved: from the published model to our own student. That is why O1 still reports the miss: the final verdict used the frozen rule on T2-final, and it says FAIL. Of 1,121 T2-final values: our student 905, the public model 951.
If asked about the gate: all six rehearsal installs had a passing gate: four teacher and two student. Both student installs used v1. A new model reaches the web site only after a passing web gate.
Sources: data/lessons.ts names each file. Sizes and scores: data/web.ts (WEB_TEACHER_ONNX_BYTES, WEB_STUDENT_ONNX_BYTES, TEACHER_ONNX_T2DEV, results/browser/teacher-onnx-t2dev.json), data/gate.ts (WEB_DUEL, web-gate-evidence/web-gate.json). GPU time: docs/distillation.md (GPU wait log, lines 557 to 560). Teacher v1 and v2: docs/teacher.md (lines 7, 9, 52, 241). T2-final: results/t2-final/final-evaluation.json, docs/smart-goals.md (lines 97 to 114). Installs: NoeBerdoz/poyamask#67 (comments of December 4th, 6th and 7th), docs/model-registry.md.
-->
