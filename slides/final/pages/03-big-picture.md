---
part: 2
eyebrow: The big picture
clicks: 3
---

# How did we make our model *fit in your browser*?

<ModelChain />

<!--
Target time 0:40. [speaker] Block 1 continues.

You just saw the app hide a name. The model that found it runs locally, in your browser. How did we fit it in? Follow the cow.
[click] First, we fine-tuned a published model in the cloud. We taught it what to hide in our texts.
[click] Then we used distillation. A smaller model, the calf, learned to copy that teacher.
[click] Finally, we used quantization. We stored the numbers inside the calf with fewer bits. That made the download smaller.

If asked
- Google Cloud recorded USD 42.07 gross from November 2 to December 12, 2026. Training was USD 36.48 (87 percent), including USD 28.43 for Vertex AI and USD 8.05 for GPU machines. Hosting cost USD 0.63, MLflow USD 4.43 and storage USD 0.53. Education credits covered the cost. The export shows about USD 42.08 in credits and a net cost of USD 0. The rounded credit amounts differ by a cent. The billing export is outside the repository.
- On T2-dev, we counted a personal value only if the model alone hid it completely. We wrote and froze these 100 development texts before tuning. There are 1,080 values. We kept T2-final separate until the end.
- GLiNER2-PII hid 959 (88.8 percent). Our teacher hid 991 (91.8 percent). The student had half the layers and a smaller dictionary. It hid 954 (88.3 percent) in PyTorch both before and after int8.
- With most weights down from 4 bytes to 1, the whole path took us from 1,244 MB to 154 MB in PyTorch, about 8 times smaller. Some parts, like norms, kept full precision.
- Our laptop app uses PyTorch. The browser uses an ONNX export, about 155 MB including its dictionary and labels. It hid 952 values (88.1 percent). Each version has its own release check. Our reference laptop has an Intel Core i5-1130G7 with 4 cores and 16 GB of memory. Detection needs no graphics card.

Sources
- data/build.ts, data/size.ts, data/distillation.ts and data/testset.ts. See docs/distillation.md lines 446-450 and 517-520 and docs/test-set-decision.md lines 228-233.
- data/web.ts MODEL_BYTES, data/gate.ts WEB_DUEL and WEB_RELEASE, data/laptop.ts REFERENCE_LAPTOP and data/cost.ts PROJECT_COST (Google Cloud billing export, December 12, 2026 at 10:40, scripts/cost.sql).
-->
