---
part: 3
eyebrow: Step 3 of 3, quantization
clicks: 4
---

<script setup lang="ts">
import { WEB_WEIGHT } from '../data/scenes'
</script>

# We store most weights in *{{ WEB_WEIGHT.bits }} bits*

<ShrinkScene />

<!--
Target time 1:10. [speaker] Block 2 continues.

Our calf has fewer layers and a smaller dictionary. Its weights still take a lot of space. This example uses a made-up scale.
[click] Think of a ruler. The distance between marks is the scale. We choose it to fit the largest weight in the group. We divide each weight by that scale.
[click] Watch the calf snap into steps. We round each result to the nearest whole number. We store this integer in a single byte.
[click] The browser multiplies by the scale. It gets back almost the same weight.
[click] After both steps, the file is smaller. We timed both models in Chrome on the same laptop. For slow checks, the student was about 2.6 times as fast as the teacher. It hid fewer values. Most of the loss came before rounding. In PyTorch we also round most layer inputs. The browser keeps those at full precision. We tested both.

If asked
- We round after training. For the web model, each output column of a matrix has its own scale. We divide by that scale, round and clamp to the signed int8 range, -128 to 127. The browser expands these weights to floats for the calculation. The word table uses unsigned 8-bit values with a scale and zero point per row. Some weights stay in floating point.
- The illustration uses a convenient scale, not measured weights. With a scale of 0.01, dividing 0.823 gives 82.3. We store 82 and recover 0.82. The full example also has -0.314, 0.052 and -1.27, which give -31, 5 and -127. The real scale uses the largest absolute weight in a group divided by 127.5, with protection against zero.
- The model files alone are 1,226 MB for the teacher and 150 MB for the student. With the tokenizer and labels the student download is about 155 MB. These are decimal megabytes. The page and runtime are extra.
- In Chrome on our reference laptop, 95 percent of calls finished within 1,536 ms for the teacher and 587 ms for the student. We used the same 30 texts and 300 timed calls per model. This compares the whole path, including distillation and the smaller dictionary. It cannot tell us how much faster rounding alone made it.
- On T2-dev, the teacher fully hid 991 of 1,080 values (91.8 percent). In PyTorch the student hid 954 (88.3 percent) both before and after rounding. The web file hid 952 (88.1 percent). Its release check ran in native ONNX Runtime with basic optimizations. Chrome agreed on all 105 texts, including the 100 development texts. The web file and PyTorch use different scales and input precision. Small score changes can move a prediction across the cutoff. These results cannot isolate the reason for each individual miss.
- Our PyTorch file uses dynamic post-training quantization (PTQ). Linear weights have one symmetric scale per matrix and zero point 0. The minimum scale is float32 epsilon. We convert once on the CPU. The inputs use 8 bits on the fly, with no calibration set. We calibrated the detection cutoff separately on validation data. Six feed-forward output projections keep 32-bit inputs because one outlier could erase small values. Biases, norms and relative-position weights stay 32-bit.
- Quantization-aware training (QAT) simulated rounding for one more epoch. On T2-dev it kept 936 values (86.7 percent) against 954 for PTQ. It also missed the published floor of 959, so we kept PTQ. Across cloud CPUs the same file found 951 to 958 values. Our gate now compares both files on one machine in one run.
- In a separate PyTorch size comparison, the teacher used 1,244 MB. With the smaller dictionary it used 720 MB and with int8 it used 197 MB. The 6-layer int8 student used 154 MB, about 8 times smaller than the teacher. An int8 weight uses 1 byte and a 32-bit weight uses 4. The official laptop speed result was 1.7 times as fast at p95 in PyTorch.

Sources
- data/scenes.ts WEB_WEIGHT and data/build.ts INT8_EXAMPLE. See scripts/onnx/quantize_student.py lines 24-27 and 85-100, docs/browser-detection.md lines 241, 253, 279 and 434.
- data/web.ts WEB_TEACHER_ONNX_BYTES, WEB_STUDENT_ONNX_BYTES and MODEL_BYTES, data/latency.ts WEB_REFERENCE and REFERENCE, data/gate.ts WEB_DUEL and WEB_RELEASE, data/build.ts TEACHER_V2 and data/distillation.ts DISTILLED.
- data/size.ts SIZE_PATH, data/distillation.ts QAT_INT8 and data/champion.ts CLOUD_RANGE. See docs/distillation.md lines 218-234, 430-453, 517-520 and 895-916, docs/baselines.md line 151, src/pii_pseudonymizer/quantization.py lines 182-185, student_qat.py lines 22-28, quantize_gliner2.py line 30 and NoeBerdoz/poyamask#154.
-->
