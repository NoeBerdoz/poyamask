---
layout: closing
---

<script setup lang="ts">
// The five hearts, as on the goals slide (data/goals.ts)
import { GOALS } from '../data/goals'
// The web version, which the QR code opens (data/web.ts). The code itself is the static
// public/qr-poyamask.svg, written by scripts/qr.mjs for exactly SITE.url. The size of the model
// files a visitor downloads (data/web.ts MODEL_BYTES, about 155 MB) is said in the notes only.
import { SITE } from '../data/web'

const GREY = 'color-mix(in srgb, var(--ink) 30%, var(--paper))'
const hearts = GOALS.map((g) => (g.status === 'missed' ? 'var(--red)' : g.status === 'met' ? 'var(--ink)' : GREY))
</script>

<p class="eyebrow">Keeping personal data on your device</p>

# Thank you. Questions?

<p class="try-line">Try it, with made-up data</p>

<ArrivalScene :hearts="hearts" />

<div class="try-web">
  <a :href="SITE.url" target="_blank" rel="noopener">
    <img src="/qr-poyamask.svg" :alt="`QR code that opens ${SITE.url}`" width="220" height="220" />
    <span class="try-url">{{ SITE.host }}</span>
  </a>
</div>

<style>
/* The title, smaller than on the cover, at the top left; the QR code and the address in the
   middle of the slide, above the village scene, which is drawn smaller (ArrivalScene.vue) */
.slidev-layout.closing {
  justify-content: flex-start;
  padding-top: 104px;
}
/* the title on two lines, "Thank you." over "Questions?", so it stays well clear of the QR code */
.slidev-layout.closing h1 {
  margin-top: 10px;
  max-width: 300px;
  font-size: var(--fs-head);
  line-height: 1.1;
}
.slidev-layout.closing .try-line {
  margin-top: 10px;
  font-size: var(--fs-lede);
  line-height: 1.3;
  color: var(--muted);
}
/* a full-width row, so the group stays centred while the layout's rise animation moves it */
.slidev-layout.closing .try-web {
  position: absolute;
  top: 96px;
  left: 0;
  right: 0;
  display: flex;
  justify-content: center;
}
.slidev-layout.closing .try-web a {
  display: flex;
  flex-direction: column;
  align-items: center;
  color: var(--ink);
  text-decoration: none;
  border: none;
}
.slidev-layout.closing .try-web img {
  display: block;
  width: 220px;
  height: 220px;
}
/* the address, large and bold, to be read from the back of the room */
.slidev-layout.closing .try-url {
  margin-top: 8px;
  font-family: var(--sans);
  font-size: 58px;
  font-weight: 700;
  line-height: 1;
  letter-spacing: -0.01em;
  white-space: nowrap;
}
</style>

<!--
Target time 0:05. [speaker] Block 4 ends here.

The herd is home. Thank you. We are happy to take your questions.

The QR code opens poyamask.web.app, the app of the demo. The model runs in the browser. The browser replaces the values it finds and sends the resulting text. A missed value can still go through, so use made-up data. The model is about 155 MB: use Wi-Fi.

Before the talk, not said: the morning of the talk, on the room's Wi-Fi, open https://poyamask.web.app once in a private window and press Install. The nearby CDN server then holds the 150 MB model, so people who scan the QR code get it at once (a cold server waits about 17 s before the first byte).
-->
