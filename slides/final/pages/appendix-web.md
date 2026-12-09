---
eyebrow: Appendix for readers
source: 'docs/browser-detection.md (The web delivery, The live demonstration), docs/architecture.md (Monitoring), champion.py (WEB_RULE), web/firebase.json, run 48298624542.'
---

# The web version, in words

<script setup>
import { SITE, ENGINE, LLM } from '../data/web'
import { CHAMPION_RUN, WEB_DUEL } from '../data/gate'
import { T2_DEV } from '../data/testset'
import { fmtCount } from '../data/util'
</script>

<div class="appx cols">
<div>

### What runs where
- In the browser, {{ ENGINE.web }} runs our student, exported to ONNX. The personal values are found on the device.
- The page checks the SHA-256, the fingerprint, of each model file before it loads it, cache included. One byte off: refused.
- Firebase Hosting serves the files at {{ SITE.host }}. Its `/api/` calls go to a Cloud Run backend.
- That backend gets only the text with placeholders. It asks {{ LLM.first }}, and the page puts the values back.

### What is kept
- No prompt and no file: the backend logs no prompt or answer, no feedback is saved, and a conversation lives in the tab only.
- Sentry gets two timings per message, tagged `channel=web`, and the model's short ID. No text.

</div>
<div>

### The gate for the ONNX file
- It has its own channel, `pii-student-web`, and is never compared with the PyTorch champion.
- In one run, the ONNX file exported in CI and the web champion are scored on the same {{ T2_DEV.values.toLocaleString('de-CH') }} test values with {{ ENGINE.native }}. Recall and character precision must each be at least the champion's, and the size at most 1/8 of the teacher's.
- Browser parity: in headless Chrome, {{ ENGINE.web }} must find the same values as the gate on all {{ ENGINE.parityTexts }} texts ({{ ENGINE.invented }} made up, {{ ENGINE.t2dev }} of T2-dev).
- Run {{ CHAMPION_RUN }}, December 9th: {{ fmtCount(WEB_DUEL.challenger) }} against {{ fmtCount(WEB_DUEL.champion) }}, parity {{ fmtCount(WEB_DUEL.parity) }}. PASS, published as version {{ WEB_DUEL.to }}.
- After the deploy, a script checks the live site file by file against the recorded SHA-256.

</div>
</div>

<!--
Appendix for readers, not presented. Numbers from data/web.ts and data/gate.ts.
-->
