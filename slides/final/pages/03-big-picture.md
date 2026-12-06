---
part: 2
eyebrow: The big picture
band: 3
clicks: 4
---

# Three steps took our model *from the cloud to the laptop*

<ModelChain />

<!--
Target time 0:45. [speaker] Block 1 continues.

Here is the whole path. We started from GLiNER2-PII, a public model. It hides 88.8 percent of our 1,080 test values.
[click] Step 1, we fine-tuned it on a cloud GPU. This is our teacher. Version 2 hides 91.8 percent.
[click] Step 2, the teacher taught a student with 6 layers instead of 12. It hides 88.3 percent.
[click] Step 3, we stored most weights in 1 byte instead of 4. The student now weighs 154 megabytes, 8 times smaller than the teacher, and it still hides 88.3 percent. This is the model in our app.
[click] And the whole project cost 37 dollars 45 on Google Cloud, all paid by education credits.

Counts behind the percentages, of 1,080 test values: published model 959, teacher v1 865, teacher v2 991, student 954 before and after int8.
If asked: the cost is gross, from 2 November to 6 December. Vertex AI 28.43 dollars, Compute Engine 8.05, the rest under 1 dollar.
If asked: the model must run on a normal laptop CPU. Our reference laptop has an Intel Core i5-1130G7, 4 cores and 16 GB of memory.

Sources: Hidden: personal values fully masked in T2-dev, our development texts, model alone. Cost: Google Cloud billing export, queried 6 December 2026.
-->
