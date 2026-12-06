---
part: 2
eyebrow: Data and training
band: 4
clicks: 2
source: 'docs/architecture.md, docs/teacher.md, docs/distillation.md (Operations and costs), 23 November to 3 December.'
---

# We train on a cloud GPU, from *versioned data*

DVC gives each data set and model a version. Vertex AI runs the training.

<MlopsTrail :at="1" />

<CloudTraining />

<!--
Target time 0:40. [speaker] Block 1 continues.

First, data and training. DVC versions our data, our test sets and our models. Git keeps a small pointer, and the exact file sits in a cloud bucket. So every version can come back, byte for byte.
[click] Training runs as a Vertex AI job, one GPU per job. The teacher took 2 hours 39 minutes on a T4. A student took about an hour on a Spot L4. Two days of student runs cost 7.36 dollars, paid by our education credits.
[click] The surprise: we waited longer for a free GPU than we computed. So a job that gets no GPU is retried, and logged apart from real failures.

If asked: Spot means a cheaper GPU that Google can take back. Our runs finished on their first Spot worker.
-->
