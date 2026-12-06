<script setup lang="ts">
// The cover: a plain paper page. The title block and the procession band are written in
// pages/01-cover.md, so the art lives with the art and this layout only frames it. A
// .cover-body block sets the title block at the top left, as on the seminar cover.
</script>

<template>
  <div class="slidev-layout cover">
    <slot />
  </div>
</template>

<style>
.slidev-layout.cover {
  position: relative;
  height: 100%;
  background: var(--paper);
  padding: 0 var(--margin);
  overflow: hidden;
}
.slidev-layout.cover .cover-body {
  position: absolute;
  left: var(--margin);
  right: var(--margin);
  top: 104px;
  z-index: 1;
}
.slidev-layout.cover .cover-body h1 {
  margin-top: 14px;
}
.slidev-layout.cover .cover-body h1 + p {
  margin-top: 18px;
  font-size: 26px;
  /* Slidev's default theme sets the cover's subtitle at half opacity; the deck wants it in full */
  opacity: 1;
}
.slidev-layout.cover .cover-team {
  margin-top: 30px;
}
.slidev-layout.cover h1 {
  font-size: var(--fs-cover);
  line-height: 1.02;
  letter-spacing: -0.02em;
}
.slidev-layout.cover .cover-team {
  color: var(--ink);
}
</style>
