<script setup lang="ts">
// The default slide. The masthead, the footer rail and the thin procession band come from
// slide-top.vue; this layout places the claim headline, the lede and the body between them.
// With band: n in the frontmatter, the body keeps clear of the band (.has-band in style.css).
import { computed, unref } from 'vue'
import { useSlideContext } from '@slidev/client'

const { $frontmatter } = useSlideContext()
const band = computed(() => {
  const fm = (unref($frontmatter) ?? {}) as Record<string, unknown>
  return fm.band !== undefined && fm.band !== false
})
</script>

<template>
  <div class="slidev-layout doc" :class="{ 'has-band': band }">
    <slot />
  </div>
</template>

<style scoped>
.doc {
  position: relative;
  height: 100%;
  background: var(--paper);
  padding: 92px var(--margin) 64px;
}
</style>
