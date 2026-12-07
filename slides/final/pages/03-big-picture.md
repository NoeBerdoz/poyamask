---
part: 2
eyebrow: The big picture
clicks: 4
---

# Three steps took our model *from the cloud to the laptop*

<ModelChain />

<!--
Target time 0:40. [speaker] Block 1 continues.

Here is the whole path. We started from GLiNER2-PII, a public model. On T2-dev, our development texts, it hides 88.8 percent.
[click] Step 1, we fine-tuned it on our data. Version 1 had no tables and hid less. Version 2 added tables: 91.8 percent.
[click] Step 2, the teacher taught a student with half the layers: 88.3 percent.
[click] Step 3, smaller numbers for the weights: 8 times lighter than the teacher, still 88.3.
[click] Through 6 December: 37 dollars 45 gross on Google Cloud, covered by education credits.

Counts behind the percentages, of 1,080 test values: published model 959, teacher v1 865, teacher v2 991, student 954 before and after int8.
If asked: the cost is gross, from 2 November to 6 December. Vertex AI 28.43 dollars, Compute Engine 8.05, the rest under 1 dollar. The billing export is not in the repository.
If asked about step 3: int8 stores most weights in 1 byte instead of 4. Norms and a few other parts stay in floating point. With half the layers and a smaller dictionary, 1,244 megabytes become 154.
If asked why v2: v1 was 8.7 points below the public model on our test texts. 74 of its 165 lost values were in CSV tables, and it had no tables in training. V2 also changed its supervision, schedule and operating point, so we report the comparison, not one cause.
If asked: the model must run on a normal laptop CPU. Our reference laptop has an Intel Core i5-1130G7, 4 cores and 16 GB of memory.

Sources: docs/teacher.md (results, "Why the teacher is below GLiNER2-PII on T2-dev", v2 run 2). Hidden: personal values fully masked in T2-dev, our development texts, model alone. Cost: Google Cloud billing export, queried 6 December 2026.
-->
