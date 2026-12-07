---
eyebrow: Appendix for readers
source: 'docs/test-set-decision.md (T2-dev), params.yaml (quality_gate), .github/workflows/demo-publish.yml, docs/model-registry.md (Delivery).'
---

# The gate and delivery, in words

<script setup>
import { T2_DEV } from '../data/testset'
</script>

<div class="appx cols">
<div>

### What the gate counts
- The gate counts the {{ T2_DEV.values.toLocaleString('en-US') }} values of T2-dev, {{ T2_DEV.texts }} texts ({{ T2_DEV.realistic }} realistic, {{ T2_DEV.planted }} with planted Swiss values), frozen {{ T2_DEV.frozen }}. Its SHA-256 is in `params.yaml`.
- A test value is one name or number in a test text. It counts as hidden only if every character is masked: two digits left is a leak.
- Why our own texts: public data looks different from what users send and has almost no Swiss numbers, so we wrote T2 ourselves.

</div>
<div>

### From a PASS to the laptop
- Publication waits for a person's approval in the GitHub environment `demo-publish`. A test cannot see everything, so someone checks the result and the file before anything reaches users.
- The backend offers a version only with a PASS for the same archive SHA-256. Its download link is signed and valid 15 minutes. The app checks size and SHA-256, checks that the model loads, and keeps the last good version.

</div>
</div>

<!--
Appendix for readers, not presented. Numbers from data/testset.ts. The facts of the former gate-rules and registry slides.
-->
