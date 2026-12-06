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

First, data and training. DVC versions our data, test sets and models. Git keeps a small pointer, the exact file sits in a cloud bucket.
[click] Training runs as a Vertex AI job, one GPU each. The teacher took 2 hours 39 on a T4, a student about an hour on a Spot L4. The student phase cost 7.36 dollars, paid by credits.
[click] The surprise: we waited longer for a GPU than we computed. So we retry, and log it apart.

If asked: Spot means a cheaper GPU that Google can take back. Our runs finished on their first Spot worker.
-->
