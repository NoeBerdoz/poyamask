---
eyebrow: Appendix for readers
source: 'Sources: Hinton et al. (2015), Sanh et al. (2019), Jacob et al. (2018), Bondarenko et al. (2021), Bengio et al. (2013), our distillation and browser reports.'
---

<script setup>
// Every value: data/build.ts (DISTILL, DISTILL_RECIPE, PUBLISHED, INT8_FLOAT_INPUT_LAYERS),
// data/scenes.ts (WEB_WEIGHT: 127.5, -128 and 127) and data/champion.ts (CLOUD_RANGE), each with
// its source line.
import { DISTILL, DISTILL_RECIPE, PUBLISHED, INT8_FLOAT_INPUT_LAYERS } from '../data/build'
import { WEB_WEIGHT } from '../data/scenes'
import { CLOUD_RANGE } from '../data/champion'
import { pct } from '../data/util'
const low = pct({ n: CLOUD_RANGE.low, of: CLOUD_RANGE.of })
const high = pct({ n: CLOUD_RANGE.high, of: CLOUD_RANGE.of })
const LOSS = String.raw`L = \alpha\,\mathrm{BCE}(p_{\text{student}},\, p_{\text{teacher}}) + (1-\alpha)\,\mathrm{BCE}(z_{\text{student}},\, y)`
const ROUND = String.raw`s = \frac{\max |w|}{${WEB_WEIGHT.divisor}} \qquad q = \operatorname{round}(w / s) \in [${WEB_WEIGHT.min}, ${WEB_WEIGHT.max}] \qquad w \approx s\,q`
</script>

# The theory behind distillation and int8

<div class="appx cols theory">
<div>

### Distillation (Hinton et al., 2015)

**Where the student starts.** It copies the teacher's first {{ DISTILL.layers }} of {{ PUBLISHED.layers }} layers, so it starts close to the teacher. DistilBERT also halved BERT (Sanh et al., 2019). It keeps a third of the dictionary: the {{ DISTILL_RECIPE.vocabulary }} tokens of our training texts, out of {{ DISTILL_RECIPE.vocabularyFull }}.

**The soft target.** For each character and label, the teacher gives its highest score among the spans that cover the character. Characters work even when the two models cut words differently.

**The loss.**

<Tex display :e="LOSS" />

p: a probability per character. z: a score per span. y: the label, 0 or 1. Alpha: the teacher's share. BCE, binary cross-entropy, treats each label as its own yes-or-no question.

</div>
<div>

### int8 (Jacob et al., 2018)

**The rounding rule.** The largest weight of a group sets its scale s.

<Tex display :e="ROUND" />

**Laptop app.** One scale per weight matrix. Inputs are rounded on the fly, so we need no calibration texts.

**Browser.** One scale per output column. The weights turn back into <span class="nw">32-bit</span> numbers to compute, so there int8 saves space, not time.

**Kept in <span class="nw">32-bit</span>.** Biases, norms and the inputs of {{ INT8_FLOAT_INPUT_LAYERS }} layers, where one very large value would set the scale and erase the small ones (Bondarenko et al., 2021).

**QAT.** Rounding has no useful slope, so the gradient goes straight through to the <span class="nw">32-bit</span> weights (Bengio et al., 2013).

**The processor.** The same int8 file hid {{ low }} to {{ high }} of our test set on different cloud CPUs. So we compare two models on one machine.

</div>
</div>

<style>
.theory {
  margin-top: 20px;
  font-size: 18px;
  line-height: 1.36;
}
.slidev-layout .appx.theory {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}
.theory p + p {
  margin-top: 8px;
}
.theory .katex-display {
  margin: 6px 0 8px;
}
.theory .katex {
  font-size: 1.1em;
}
</style>

<!--
Appendix for readers, not presented. It answers the theory questions behind slides 13 to 16, without their numbers.

If asked
- Why copy the first 6 layers and not every other one, as DistilBERT did? We screened both on validation texts. With our teacher, every other layer masked too much text, so the locked student starts from layers 0 to 5.
- Why a smaller dictionary? Most of the teacher's 250,112 tokens never appear in our texts. Removing them shrinks the word table. A word that loses a token is cut into smaller tokens that remain.
- Why characters and not tokens? The two models may split a word into different pieces. Each character has the same position in both.
- What is the scale? The distance between two marks on a ruler. 127.5 is half the distance from -128 to 127, so the largest weight lands at the end of the ruler. Zero stays zero.
- Why do six layers keep 32-bit inputs? They are the feed-forward output projections. Their inputs have rare very large values. With one scale for the whole input, those values would push the small ones to zero.
- What does "on the fly" mean? Dynamic quantization: the inputs of each layer get their scale for each text while the model runs. The cutoff for masking was chosen apart, on validation texts.
- What changes with the processor? int8 runs on different kernels: QNNPACK on ARM laptops, oneDNN on x86. The same file found 951 to 958 of 1,080 values on cloud CPUs.

Sources (internal names)
- docs/distillation.md:9-29 (layers, vocabulary), 46-48 (soft targets), 84-98 (loss), 391-414 (screens using teacher v2: every-other cells missed the precision guard), params.yaml:142-149.
- src/pii_pseudonymizer/quantization.py:182-185, student_qat.py:22-28, quantize_gliner2.py:30, docs/baselines.md:151, docs/distillation.md:895-916 (QAT, straight-through estimator) and 203-216 (cloud CPUs; data/champion.ts CLOUD_RANGE).
- scripts/onnx/quantize_student.py:24-27 and 85-127, docs/browser-detection.md:237-290 (weight-only per-channel, float compute in ONNX Runtime Web).
-->
