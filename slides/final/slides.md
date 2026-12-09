---
theme: default
title: Keeping personal data on your device
info: Final talk, TSM_MachLeData, December 2026. 8 minutes plus 3 minutes of questions, the four of us presenting.
exportFilename: final
canvasWidth: 1280
aspectRatio: 16/9
colorSchema: light
fonts:
  provider: none
transition: page-fade
defaults:
  layout: doc
layout: cover
src: ./pages/01-cover.md
---

<!--
The talk in four speaker blocks (who speaks is not decided yet, [speaker] in the notes):
  block 1  cover, our app in the browser (the demo), the big picture   about 1:20
  block 2  how we built the model: fine-tune, the calf learns from the
           cow (distillation, with its loss), the big cow becomes small
           (quantization, with how int8 works, PTQ against QAT)          about 2:25
  block 3  the MLOps workflow one step per click                         about 1:10
  block 4  T2-final, goals, the lesson slide, questions                  about 1:55
Targets: 0:10, 0:35, 0:35 / 0:40, 1:00, 0:45 / 1:10 / 0:40, 0:40, 0:30, 0:05.
Total 6:50, the demo slide included, against an 8:00 limit: about 1:10 left for the animations
and pauses. The simulation on the demo slide is the demo inside the talk: our web app,
https://poyamask.web.app, in a browser window. The real web app is shown only in the questions,
and the QR code on the closing slide opens it.
December 9th: the talk presents the web app, not the laptop app. Where data stays is "your
device" or "the browser". Numbers measured with the PyTorch student on a laptop (the speed of
goal O3, the T2-final run, the O4 leak test) stay laptop numbers and say so.
December 7th cut: the demo replaced the recap as slide 2 (it shows the same prompt trip, so the
recap went), and the two lesson slides became one with three lessons.
Time one real read-through aloud, with the clicks, and write it here:
measured read-through: [to measure].
The order tells one story: what we built, the big picture, how we built the model step by step
(each step as MLOps: versioned data, a cloud job, MLflow, a check), how a model reaches the
browser through the gate, and what came out. The app comes first, so the audience sees what we
built before how.
Every number comes from data/*.ts, which names the source file and line of each one.
The pages after Questions are a reader appendix: not presented.
-->

---
src: ./pages/02-demo.md
---

---
src: ./pages/03-big-picture.md
---

---
src: ./pages/04a-finetune.md
---

---
src: ./pages/05a-distill-scene.md
---

---
src: ./pages/05b-quantize-scene.md
---

---
src: ./pages/05-workflow.md
---

---
src: ./pages/10-t2final.md
---

---
src: ./pages/11-goals.md
---

---
src: ./pages/12-learned.md
---

---
src: ./pages/13-questions.md
---

---
src: ./pages/appendix-architecture.md
---

---
src: ./pages/appendix-backup-app.md
---

---
src: ./pages/appendix-mlops.md
---

---
src: ./pages/appendix-gate-delivery.md
---

---
src: ./pages/appendix-web.md
---

---
src: ./pages/appendix-size-latency.md
---

---
src: ./pages/appendix-distillation.md
---

---
src: ./pages/appendix-theory.md
---

---
src: ./pages/appendix-release.md
---

---
src: ./pages/appendix-t2final.md
---

---
src: ./pages/appendix-t2final-rules.md
---

---
src: ./pages/appendix-goals.md
---

---
src: ./pages/appendix-definitions.md
---

---
src: ./pages/appendix-references.md
---
