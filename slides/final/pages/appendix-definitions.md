---
eyebrow: Appendix for readers
source: 'docs/smart-goals.md, docs/evaluation.md, docs/benchmark-protocol.md, docs/distillation.md.'
---

# The words behind the slides

<div class="appx cols defs">
<div>

### Recall
The share of true personal values that are fully hidden. A value counts only if every character except spaces is masked, so a half-masked IBAN is a leak. One minus recall is the leak rate.

### Character precision
The share of masked characters that belong to a true personal value. It catches a model that masks too much.

### p95
The time that 95 of 100 calls stay under. An average would hide the slow calls.

### Teacher, student, control
The teacher is our fine-tuned GLiNER2-PII, 12 layers. The student has 6 layers and learns from the teacher's scores and the labels (distillation). The control has the same 6 layers, data and start, but learns from the labels only.

</div>
<div>

### int8, PTQ, QAT
int8 stores most weights in 1 byte instead of 4. Norms stay in floating point. PTQ rounds a trained model, with no new training. QAT trains with the rounding simulated, so the model can adapt.

### T1, T2-dev, T2-final
T1: 1’000 public texts in four languages. T2: our own snippets of what users send. T2-dev helps us develop and runs in the gate. T2-final is read once, at the end.

### Quality gate, champion
The gate is the CI job that tests a model before it can be published. The champion is the model in use today, one for the web app and one for the laptop app. A new model must be at least as good.

### DVC, Vertex AI, MLflow
DVC versions the data and models. Vertex AI trains them on cloud GPUs. MLflow records every run and holds the registry of published versions.

</div>
</div>

<style>
.defs {
  font-size: 17px;
}
.defs p {
  margin-bottom: 4px;
}
</style>

<!--
Appendix for readers, not presented.
-->
