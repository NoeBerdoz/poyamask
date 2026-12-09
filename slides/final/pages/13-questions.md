---
layout: closing
---

<script setup lang="ts">
// The five hearts, as on the goals slide (data/goals.ts)
import { GOALS } from '../data/goals'
// The web version, which the QR code opens (data/web.ts). The code itself is the static
// public/qr-poyamask.svg, written by scripts/qr.mjs for exactly SITE.url. The model files a visitor
// downloads: data/web.ts MODEL_BYTES, about 155 MB.
import { SITE, MODEL_BYTES } from '../data/web'
import { mb } from '../data/util'

const GREY = 'color-mix(in srgb, var(--ink) 30%, var(--paper))'
const hearts = GOALS.map((g) => (g.status === 'missed' ? 'var(--red)' : g.status === 'met' ? 'var(--ink)' : GREY))
</script>

<p class="eyebrow">Keeping personal data on the laptop</p>

# Thank you. Questions?

<ArrivalScene :hearts="hearts" />

<a class="try-web" :href="SITE.url" target="_blank" rel="noopener">
  <img src="/qr-poyamask.svg" :alt="`QR code that opens ${SITE.url}`" width="220" height="220" />
  <span class="try-line">Try it, with made-up data</span>
  <span class="try-url">{{ SITE.host }}</span>
  <span class="try-note">About {{ mb(MODEL_BYTES, 0) }} MB: use Wi-Fi</span>
</a>

<style>
.slidev-layout.closing {
  justify-content: flex-start;
  padding-top: 150px;
}
.slidev-layout.closing h1 {
  margin-top: 14px;
}
/* The QR card: top right, clear of the title and of the band */
.slidev-layout.closing .try-web {
  position: absolute;
  top: 100px;
  right: var(--margin);
  width: 284px;
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 16px 16px 14px;
  background: var(--card);
  border: 1px solid var(--hair);
  border-radius: 8px;
  box-shadow:
    0 1px 0 rgba(22, 22, 22, 0.04),
    0 16px 30px -22px rgba(22, 22, 22, 0.38);
  color: var(--ink);
  text-decoration: none;
}
.slidev-layout.closing .try-web img {
  display: block;
  width: 220px;
  height: 220px;
}
.slidev-layout.closing .try-line {
  margin-top: 10px;
  font-size: 20px;
  line-height: 1.25;
  white-space: nowrap;
}
.slidev-layout.closing .try-url {
  margin-top: 4px;
  font-family: var(--mono);
  font-size: 16px;
  color: var(--muted);
}
.slidev-layout.closing .try-note {
  margin-top: 4px;
  font-size: 16px;
  line-height: 1.25;
  color: var(--muted);
  white-space: nowrap;
}
</style>

<!--
Target time 0:05. [speaker] Block 4 ends here.

The herd is home. Thank you. We are happy to take your questions.

The QR code opens poyamask.web.app, the web version. The model runs in the browser. The browser replaces the values it finds and sends the resulting text. A missed value can still go through, so use made-up data. The model is about 155 MB: use Wi-Fi.
-->
