---
part: 3
eyebrow: Step 3 of 3, quantization
clicks: 3
---

<script setup lang="ts">
import { WEB_WEIGHT } from '../data/scenes'
</script>

# *Quantization*: we store most weights in {{ WEB_WEIGHT.bits }} bits, not {{ WEB_WEIGHT.beforeBits }}

<ShrinkScene />

<Bridge :at="3" :delay="1400" text="Now it fits in a browser. How does a new model get there safely?" />

<!--
Target time 1:10. [speaker] Block 2 continues.

The student's file is still 541 megabytes, with 32 bits per weight. Rounding most weights after training is called quantization.
[click] Take this matrix weight, 0.823. The scale is like the distance between marks on a ruler. Here we divide by 0.01. That gives 82.3 steps.
[click] We round to the nearest whole step, 82. It fits in eight bits instead of 32, a quarter of the space. The file shrinks to 150 megabytes. We lose a little precision.
[click] Fewer layers also mean less work. At the 95th percentile, checks ran 2.6 times as fast in Chrome. We checked quality outside Chrome, in ONNX Runtime. The demo model fully hid 88.1 percent of values, below the teacher. Now it fits in a browser. How does a new model get there safely?

If asked
- Is the teacher's ONNX file as good as in PyTorch? Yes. In ONNX Runtime it scores exactly what it scored in PyTorch: 991 of 1,080 values fully hidden, and a character precision of 95.6 percent. The web student keeps 94.7 percent.
- Why does the scale change? Each output column of a matrix has its own scale, its own distance between ruler marks.
- On the last click, point to the Chrome time first, then the lower quality row for values fully hidden. The goals speaker covers the official PyTorch speed target.
- We round after training. For the web model, each output column of a matrix has its own scale. We divide by that scale, round and clamp to the signed int8 range, -128 to 127. The browser expands these weights to floats for the calculation. The word table uses unsigned 8-bit values with a scale and zero point per row. Some weights stay in floating point.
- The ruler uses an example scale. For the web matrices, zero maps to zero. The distance from -128 to 127 is 255. We divide the largest absolute weight by half that distance, 127.5. A maximum of 1.275 would give a scale of 0.01. Dividing 0.823 by that scale gives 82.3. We store 82 and recover 0.82. The code protects against division by zero.
- The model files alone are 1,226 MB for the teacher and 150 MB for the student. Under the calf, the ONNX student file shrinks from 541 to 150 MB on this step. With the tokenizer and labels the student download is about 155 MB. These are decimal megabytes. The page and runtime are extra.
- In Chrome on our reference laptop (Intel Core i5-1130G7), 95 percent of calls finished within 1,536 ms for the teacher and 587 ms for the student. We used the same 30 texts and 300 timed calls per model. This compares the whole path, including distillation and the smaller dictionary. It cannot tell us how much faster rounding alone made it.
- On T2-dev, the teacher fully hid 991 of 1,080 values (91.8 percent), in PyTorch and in ONNX Runtime alike. In PyTorch the student hid 954 (88.3 percent) both before and after rounding. The web file hid 952 (88.1 percent). Of the 12,688 characters it hid, 12,019 belonged to personal values (94.7 percent). Its release check ran in native ONNX Runtime with basic optimizations. Chrome agreed on all 105 texts, including the 100 development texts. The web file and PyTorch use different scales and input precision. Small score changes can move a prediction across the cutoff. These results cannot isolate the reason for each individual miss.
- Our PyTorch file uses dynamic post-training quantization (PTQ). Linear weights have one symmetric scale per matrix and zero point 0. The minimum scale is float32 epsilon. We convert once on the CPU. The inputs use 8 bits on the fly, with no calibration set. We calibrated the detection cutoff separately on validation data. Six feed-forward output projections keep 32-bit inputs because one outlier could erase small values. Biases, norms and relative-position weights stay 32-bit.
- Quantization-aware training (QAT) simulated rounding for one more epoch. The forward pass used rounded values. Rounding has zero derivative between steps. The straight-through estimator copies the gradient to the full-precision weights so they can still learn. We then exported and converted those weights. On T2-dev it kept 936 values (86.7 percent) against 954 for PTQ. It also missed the published floor of 959, so we kept PTQ. Across cloud CPUs the same file found 951 to 958 values. Our gate now compares both files on one machine in one run.
- In a separate PyTorch size comparison, the teacher used 1,244 MB. With the smaller dictionary it used 720 MB and with int8 it used 197 MB. The 6-layer int8 student used 154 MB, about 8 times smaller than the teacher. An int8 weight uses 1 byte and a 32-bit weight uses 4. The official O3 result was 1.7 times as fast at the 95th percentile in PyTorch, 304 ms against 519 ms. The web benchmark uses the same laptop. An int8 file moves fewer bytes, but expansion costs time. The browser still multiplies floats.

Sources
- data/web.ts TEACHER_ONNX_T2DEV (results/browser/teacher-onnx-t2dev.json; parity in results/browser/teacher-onnx-parity-i5-1130G7.json, NoeBerdoz/poyamask#203 and PR NoeBerdoz/poyamask#205).
- data/scenes.ts WEB_WEIGHT and data/build.ts INT8_EXAMPLE. See scripts/onnx/quantize_student.py lines 24-27 and 85-127, docs/browser-detection.md lines 241, 253, 279 and 434.
- data/web.ts WEB_STUDENT_FP32_ONNX_BYTES for the 32-bit web student (results/browser/onnx-export-fp32.json line 52, docs/browser-detection.md lines 39 and 342). data/web.ts WEB_TEACHER_ONNX_BYTES, WEB_STUDENT_ONNX_BYTES and MODEL_BYTES, data/latency.ts WEB_REFERENCE, REFERENCE_CPU, REFERENCE, REFERENCE_SPEEDUP and O3_SPEEDUP_GOAL, data/gate.ts WEB_DUEL and WEB_RELEASE, data/build.ts TEACHER_V2 and data/distillation.ts DISTILLED.
- data/size.ts SIZE_PATH, data/distillation.ts QAT_INT8 and data/champion.ts CLOUD_RANGE. See docs/distillation.md lines 218-234, 447-454, 487-505, 517-520 and 895-916, docs/baselines.md line 151, src/pii_pseudonymizer/quantization.py lines 182-185, student_qat.py lines 22-28, quantize_gliner2.py line 30 and NoeBerdoz/poyamask#154.
-->
