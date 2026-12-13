---
eyebrow: Appendix for readers
---

# References

<div class="refs label refs-two">

**Models** / Zaratiana, U. et al. (2025). GLiNER2. arXiv:2507.18546. Zaratiana, U. et al. (2026). GLiNER2-PII. arXiv:2605.09973. Model at huggingface.co/fastino/gliner2-privacy-filter-PII-multi.

**Training data** / Ai4Privacy. OpenPII-1M. Watson, A. et al. (2024). Gretel financial documents. Hugging Face datasets ai4privacy/pii-masking-openpii-1m and gretelai/synthetic_pii_finance_multilingual.

**Distillation** / Hinton, G., Vinyals, O. and Dean, J. (2015). Distilling the knowledge in a neural network. arXiv:1503.02531. Sanh, V. et al. (2019). DistilBERT. arXiv:1910.01108.

**Vocabulary** / Abdaoui, A. et al. (2020). Load what you need. ACL Anthology 2020.sustainlp-1.16.

**Quantization** / Jacob, B. et al. (2018). Integer-only inference. CVPR, arXiv:1712.05877. Nagel, M. et al. (2021). A white paper on neural network quantization. arXiv:2106.08295.

**Outliers and rounding** / Bondarenko, Y. et al. (2021). Transformer quantization. ACL Anthology 2021.emnlp-main.627. Bengio, Y. et al. (2013). Straight-through estimator. arXiv:1308.3432.

**Personal data** / GDPR, Article 4(5) and Recital 26. Centrale de compensation (2026). AVS number, zas.admin.ch/fr/numero-avs-identificateur. ISO 13616-1:2020, IBAN structure.

**Our tests** / github.com/NoeBerdoz/poyamask: our test set, the new texts of the final evaluation, our goals and how we measured speed, in the docs/ folder.

**Results** / The same repository: every score and timing on these slides, with the file it comes from, in docs/ and results/.

**Demonstration** / The same repository: how a model reaches the web app, step by step, with the GitHub Actions runs that did it.

**Training and delivery** / Debian, Python, PyTorch (pytorch.org), QNNPACK, oneDNN, Git, DVC (dvc.org), MLflow (mlflow.org), GitHub Actions (google-github-actions/auth), Ruff, pytest and Sentry (sentry.io).

**Google Cloud** / Vertex AI, Compute Engine, Networking, Cloud Storage, Cloud Run, Cloud Build, Artifact Registry and Workload Identity Federation. Billing export in BigQuery (slides/final/scripts/cost.sql).

**Web app** / poyamask.web.app. Firebase Hosting (firebase.google.com), Gemini (ai.google.dev), ONNX Runtime and ONNX Runtime Web (onnxruntime.ai), JavaScript, WebAssembly, Chrome (Chromium) and PDF.js.

**Slides** / Slidev (sli.dev).

</div>

<style>
.slidev-layout .refs-two {
  max-width: none;
  columns: 2;
  column-gap: 48px;
  margin-top: 18px;
}
.slidev-layout .refs-two p {
  break-inside: avoid;
  font-size: 16px;
  line-height: 1.28;
  padding: 6px 0;
  overflow-wrap: anywhere;
}
</style>

<!--
Appendix for readers, not presented.
-->
