---
layout: closing
---

<script setup lang="ts">
// The five hearts, as on the goals slide (data/goals.ts)
import { GOALS } from '../data/goals'
// The web version, which the QR code opens (data/web.ts). The code itself is the static
// public/qr-poyamask.svg, written by scripts/qr.mjs for exactly SITE.url.
import { SITE } from '../data/web'

const GREY = 'color-mix(in srgb, var(--ink) 30%, var(--paper))'
const hearts = GOALS.map((g) => (g.status === 'missed' ? 'var(--red)' : g.status === 'met' ? 'var(--ink)' : GREY))
</script>

<p class="eyebrow">Keeping personal data on the laptop</p>

# Thank you. Questions?

<ArrivalScene :hearts="hearts" />

<a class="try-web" :href="SITE.url" target="_blank" rel="noopener">
  <img src="/qr-poyamask.svg" :alt="`QR code that opens ${SITE.url}`" width="200" height="200" />
  <span class="try-line">Try it, with made-up data</span>
  <span class="try-url">{{ SITE.host }}</span>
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
  width: 272px;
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
  width: 200px;
  height: 200px;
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
</style>

<!--
Target time 0:05. [speaker] Block 4 ends here.

The herd is home. Thank you. We are happy to take your questions.

The QR code opens poyamask.web.app, the web version. The model runs in the browser, and personal values leave the device only as placeholders. Try it with made-up data, never with real personal data: the detector can miss a value.
-->
