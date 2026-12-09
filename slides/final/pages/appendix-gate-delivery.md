---
eyebrow: Appendix for readers
source: 'docs/test-set-decision.md (T2-dev), docs/demonstration.md (9 December 2026), docs/model-registry.md (The champion alias, Delivery), demo-publish.yml, rollback.yml.'
---

# The gate and delivery, in words

<script setup>
import { T2_DEV } from '../data/testset'
import { CHAMPION_RUN, DESKTOP_DUEL } from '../data/gate'
import { fmtCount } from '../data/util'
</script>

<div class="appx cols">
<div>

### What the gate counts
- The gate counts the {{ T2_DEV.values.toLocaleString('de-CH') }} values of T2-dev, {{ T2_DEV.texts }} texts ({{ T2_DEV.realistic }} realistic, {{ T2_DEV.planted }} with planted Swiss values), frozen {{ T2_DEV.frozen }}. Its SHA-256 is in `params.yaml`.
- A test value is one name or number in a test text. It counts as hidden only if every character is masked: two digits left is a leak.
- Why our own texts: public data looks different from what users send and has almost no Swiss numbers, so we wrote T2 ourselves.

</div>
<div>

### From a PASS to the users
- Since December 9th, no person approves a model. In one run, the gate scores the new model and the champion, the model in use. The new model needs recall and character precision each at least the champion's. A tie passes.
- On a PASS, MLflow's alias `champion` moves to the new version. Each channel has its own champion: `pii-student-demo` for the app, `pii-student-web` for the web. First run: {{ CHAMPION_RUN }}, {{ fmtCount(DESKTOP_DUEL.challenger) }} against {{ fmtCount(DESKTOP_DUEL.champion) }}.
- People review the code in pull requests. If something goes wrong, a person starts the rollback workflow, which moves the alias back to an earlier version.
- The backend offers only the version the alias names. Its download link is signed and valid 15 minutes. The app checks size and SHA-256 and that the model loads, and keeps the last good version.

</div>
</div>

<!--
Appendix for readers, not presented. Numbers from data/testset.ts and data/gate.ts. The facts of the former gate-rules and registry slides. Until December 9th a person approved each publication in the GitHub environment demo-publish, after a fixed floor of 837/1,080.
-->
