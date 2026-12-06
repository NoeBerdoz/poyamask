<script setup lang="ts">
// The cover: a plain paper page. The title block and the procession band are written in
// pages/01-cover.md, so the art lives with the art and this layout only frames it.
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
.slidev-layout.cover h1 {
  font-size: var(--fs-cover);
  line-height: 1.02;
  letter-spacing: -0.02em;
}
.slidev-layout.cover .cover-team {
  color: var(--ink);
}
</style>
