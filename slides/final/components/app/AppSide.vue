<script setup lang="ts">
// The left column of the simulated web app, drawn as an illustration of the real one
// (web/index.html, the sidebar and #modelCard, as the browser version shows them): the brand,
// the list of conversations as abstract lines, and the model card at the bottom. The talk opens
// on this slide, so the model is already in the browser: the card says so in the web app's own
// words ("stored in this browser", web/live/browser-api.js). The rest of its text is drawn as
// lines. Static: the card does not change during the replay.
import cow from './brand-cow.svg?raw'
</script>

<template>
  <aside class="ad-side">
    <div class="ad-brand" aria-label="Poyamask, PII pseudonymizer">
      <span class="ad-name">Poyamask<span class="ad-cow" aria-hidden="true" v-html="cow" /></span>
      <span class="ad-sub">PII pseudonymizer</span>
    </div>

    <ul class="ad-nav" aria-hidden="true">
      <li class="ad-cur"><span class="ad-line ad-dark" style="width: 70%" /></li>
      <li><span class="ad-line" style="width: 84%" /></li>
      <li><span class="ad-line" style="width: 58%" /></li>
    </ul>

    <section class="ad-card" aria-label="Detection model">
      <div class="ad-st">
        <span class="ad-dot" />
        <span>Model ready</span>
      </div>
      <p class="ad-cap">Stored in this browser</p>
      <div class="ad-lines" aria-hidden="true">
        <span class="ad-line" style="width: 92%" />
        <span class="ad-line" style="width: 64%" />
      </div>
    </section>
  </aside>
</template>

<style scoped>
.ad-side {
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding: 16px 12px 12px;
  min-height: 0;
  background: var(--paper);
  border-right: 1px solid var(--hair);
}
/* an abstract line of interface text */
.ad-line {
  display: block;
  height: 6px;
  border-radius: 3px;
  background: rgba(22, 22, 22, 0.1);
}
.ad-line.ad-dark {
  background: rgba(22, 22, 22, 0.32);
}
.ad-brand {
  display: grid;
  gap: 2px;
  padding: 0 4px;
}
.ad-name {
  display: flex;
  align-items: center;
  gap: 7px;
  font-size: 19px;
  font-weight: 600;
  line-height: 1.1;
  letter-spacing: -0.01em;
  color: var(--ink);
}
.ad-sub {
  font-size: 13px;
  line-height: 1.3;
  color: var(--muted);
}
.ad-cow {
  flex: none;
  display: inline-block;
  width: 28px;
  --pa-ink: var(--ink);
  --pa-hole: var(--paper);
  --pa-red: var(--ink);
  --pa-brass: var(--ink);
}
.ad-cow :deep(svg) {
  display: block;
  width: 100%;
  height: auto;
  overflow: visible;
}
.ad-nav {
  display: grid;
  gap: 4px;
  list-style: none;
  margin: 0;
  padding: 0;
}
.ad-nav li {
  margin: 0;
  padding: 9px 8px;
  border-radius: 6px;
}
.ad-nav li.ad-cur {
  background: var(--ui);
}

.ad-card {
  margin-top: auto;
  display: grid;
  gap: 8px;
  padding: 11px 11px 12px;
  border: 1px solid var(--hair);
  border-radius: 10px;
  background: var(--card);
}
.ad-st {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 16px;
  line-height: 1.25;
  font-weight: 500;
  color: var(--ink);
  white-space: nowrap;
}
.ad-dot {
  flex: none;
  width: 8px;
  height: 8px;
  margin: 0 2px;
  border-radius: 50%;
  background: var(--ink);
  box-shadow: 0 0 0 3px rgba(22, 22, 22, 0.08);
}
.ad-cap {
  margin: 0;
  font-size: 15px;
  line-height: 1.3;
  color: var(--ink);
}
.ad-lines {
  display: grid;
  gap: 6px;
  margin-top: 2px;
}
</style>
