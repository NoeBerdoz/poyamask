---
eyebrow: Appendix for readers
source: 'docs/browser-detection.md (The web delivery, The live demonstration), docs/architecture.md (Monitoring), champion.py (WEB_RULE), web/firebase.json, web/live/timings.js, web/deploy-hosting.mjs, runs 48298624542 and 48651436770.'
---

# The web version, in words

<script setup>
import { SITE, ENGINE, LLM } from '../data/web'
import { CHAMPION_RUN, WEB_DUEL, WEB_RELEASE } from '../data/gate'
import { T2_DEV } from '../data/testset'
import { fmtCount } from '../data/util'
</script>

<div class="appx cols">
<div>

### What runs where
- In the browser, {{ ENGINE.web }} runs our student, exported to ONNX. It finds and replaces the personal values on the device.
- The page checks the SHA-256, the fingerprint, of each model file before it loads it, cache included. One byte off: refused.
- Firebase Hosting serves the files at {{ SITE.host }}. It forwards the answer and timing requests to Cloud Run.
- The browser sends the text with the values it found replaced. A missed value can still go through: use made-up data. The backend asks {{ LLM.first }} (3.1 as a fallback), and the page puts the values back.

### What this app keeps
- Our backend logs no prompt or answer, no feedback is saved, and a conversation lives in the tab's memory only.
- The browser reports the masking time and, after an answer, the total time, with a short model ID and no message text.

</div>
<div>

### The gate for the ONNX file
- It has its own channel, `pii-student-web`, and is never compared with the PyTorch champion.
- In one run, the ONNX file exported in CI and the web champion are scored on the same {{ T2_DEV.values.toLocaleString('de-CH') }} test values with {{ ENGINE.native }}. Recall and character precision must each be at least the champion's, and the size at most 1/8 of the teacher's.
- Browser parity: in headless Chrome, {{ ENGINE.web }} must find the same values as the native model on all {{ ENGINE.parityTexts }} texts ({{ ENGINE.invented }} made up, {{ ENGINE.t2dev }} of T2-dev). Values both miss still agree.
- Run {{ CHAMPION_RUN }}, December 9th: {{ fmtCount(WEB_DUEL.challenger) }} against {{ fmtCount(WEB_DUEL.champion) }}, parity {{ fmtCount(WEB_DUEL.parity) }}. PASS, version {{ WEB_DUEL.to }}. Since December 10th: version {{ WEB_RELEASE.version }} (run {{ WEB_RELEASE.run }}), same model file and results.
- After the deploy, a script checks the served page and selected files: the page, the approved-model file, the model files and the PDF worker.

</div>
</div>

<!--
Appendix for readers, not presented. Numbers from data/web.ts and data/gate.ts. The timing reports reach Sentry, tagged channel=web, when the backend's SENTRY_DSN is set; a visitor can drop or invent them. The live check covers index.html, src/approved.js, the three registered model files, the pinned tokenizer_config.json and the pinned pdf.js worker, not every staged file.
-->
