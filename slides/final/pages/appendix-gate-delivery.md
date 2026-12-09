---
eyebrow: Appendix for readers
source: 'docs/test-set-decision.md (T2-dev), docs/demonstration.md (9 December 2026), docs/model-registry.md (The champion alias, Delivery), demo-publish.yml, rollback.yml.'
---

# The gate and delivery, in words

<script setup>
import { T2_DEV } from '../data/testset'
import { CHAMPION_RUN, DESKTOP_DUEL, WEB_DUEL } from '../data/gate'
import { fmtCount } from '../data/util'
</script>

<div class="appx cols">
<div>

### What the gate counts
- The gate counts the {{ T2_DEV.values.toLocaleString('de-CH') }} values of T2-dev, {{ T2_DEV.texts }} texts ({{ T2_DEV.realistic }} realistic, {{ T2_DEV.planted }} with planted Swiss values), frozen {{ T2_DEV.frozen }}. Its SHA-256 is in `params.yaml`.
- A test value is one labelled value in a test text, for example a name or an account number. It counts as hidden when every character except whitespace is covered: one exposed digit is enough to fail.
- Why our own texts: public data looks different from what users send and has almost no Swiss numbers, so we wrote T2 ourselves.

</div>
<div>

### From a PASS to the users
- Since December 9th, no person approves a model. A person starts the run. In one job, the gate scores the new model and the champion, the model in use: recall and character precision must each be at least the champion's, and the other checks must pass. A tie passes.
- On a PASS, the publish job sets MLflow's alias `champion` on the new version. Each channel has its own champion: `pii-student-web` for the web app, `pii-student-demo` for the laptop app. First run: {{ CHAMPION_RUN }}, a tie on each channel (web {{ fmtCount(WEB_DUEL.challenger) }}, laptop {{ fmtCount(DESKTOP_DUEL.challenger) }}).
- Every code change goes through a pull request that a person merges. If Sentry shows a problem, a person rolls one channel back to an earlier version.
- For the laptop app, the backend offers the version the alias names, or its last confirmed offer for up to 24 hours when MLflow does not answer. Its download link is signed and valid 15 minutes. The app checks size and SHA-256 and that the model loads, and keeps the last good version.

</div>
</div>

<!--
Appendix for readers, not presented. Numbers from data/testset.ts and data/gate.ts. The facts of the former gate-rules and registry slides. How the web app gets its model files is on the page "The web version, in words". Until December 9th a person approved each publication in the GitHub environment demo-publish, after a fixed floor of 837/1,080.
-->
