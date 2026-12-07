---
theme: default
title: Keeping personal data on the laptop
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
  block 1  cover, recap, the big picture                                about 1:05
  block 2  how we built the model: fine-tune, the calf learns from the
           cow (distillation, with its loss), the big cow becomes small
           (quantization, with how int8 works, PTQ against QAT)          about 2:25
  block 3  the MLOps workflow one step per click, our app (the demo)    about 1:40
  block 4  T2-final, goals, the two lesson slides, questions            about 2:15
Targets: 0:10, 0:20, 0:35 / 0:40, 1:00, 0:45 / 1:10, 0:30 / 0:40, 0:40, 0:25, 0:25, 0:05.
Total 7:25, the demo slide included. The simulation on the demo slide is the demo inside the
talk. The real app is shown only in the questions.
Spoken words in the notes (without the "If asked", "Counts", "Sources", "How it ran", "The
recipe", "The theory" and "Facts" lines, the lines that start with a dash, and the demo's stage
direction; whitespace-separated words, click markers excluded): 21, 46, 76 / 78, 96, 74 /
120, 69 / 88, 88, 48, 55, 13, so 872 words (841 before revision 6, which moved the teacher's
v1 to v2 story from the big picture to the fine-tuning slide, gave T2-final its frame and
said on the demo slide that its memory figures are measured;
839 before the December 7 fix round; its
qualifiers, such as "on T2-dev", "it detects" and "at p95 on our reference laptop", were paid
for with shorter sentences on the same slides, not with faster speech). At 120 to 130 words a
minute that is 6:42 to 7:16, which leaves about 9 to 43 seconds for the animations within
7:25. The targets sum to 7:25, so the buffer before the 7:30 limit is 5 seconds. Time one real read-through aloud, with the clicks, and write
it here:
measured read-through: [to measure].
The order tells one story: what we built, the big picture, how we built the model step by step
(each step as MLOps: versioned data, a cloud job, MLflow, a check), how a model reaches the
laptop through the gate, and what came out.
Every number comes from data/*.ts, which names the source file and line of each one.
The pages after Questions are a reader appendix: not presented.
-->

---
src: ./pages/02-recap.md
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
src: ./pages/09-demo.md
---

---
src: ./pages/10-t2final.md
---

---
src: ./pages/11-goals.md
---

---
src: ./pages/12a-learned-model.md
---

---
src: ./pages/12b-learned-mlops.md
---

---
src: ./pages/13-questions.md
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
