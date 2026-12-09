<script setup lang="ts">
// A browser window, drawn crisp in the deck's type: a toolbar with the window dots, back,
// forward and reload, and the address field with a lock and the site's host. The page sits in
// the viewport below, laid out at its own size (w x h, in slide pixels) and scaled into it, so
// the app inside keeps its layout and its clicks; only its size on the slide changes.
// Extra items at the right end of the toolbar go in <template #bar>.
// Use: <AppBrowser host="poyamask.web.app" :w="1134" :h="452"> ...the page... </AppBrowser>
// Palette: paper, ink and greys only (slides/seminar/THEME.md). No filters, so the PDF export
// stays crisp.
import { computed } from 'vue'

const props = withDefaults(defineProps<{ host: string; w: number; h: number; scale?: number }>(), { scale: 1 })

const vw = computed(() => Math.round(props.w * props.scale))
const vh = computed(() => Math.round(props.h * props.scale))
</script>

<template>
  <div class="br" :style="{ width: `${vw + 2}px` }">
    <div class="br-bar">
      <span class="br-dots" aria-hidden="true"><i /><i /><i /></span>
      <span class="br-nav" aria-hidden="true">
        <svg viewBox="0 0 16 16"><path d="M10 3.5 5.5 8l4.5 4.5" /></svg>
        <svg class="br-off" viewBox="0 0 16 16"><path d="M6 3.5 10.5 8 6 12.5" /></svg>
        <svg viewBox="0 0 16 16"><path d="M12.6 8.6a4.7 4.7 0 1 1-1.4-3.9" /><path d="M11.6 2.4v2.6H9" /></svg>
      </span>
      <div class="br-address" role="img" :aria-label="`Address bar: ${host}`">
        <svg class="br-lock" viewBox="0 0 16 16" aria-hidden="true">
          <rect x="3.5" y="7" width="9" height="6.5" rx="1.4" />
          <path d="M5.6 7V5.2a2.4 2.4 0 0 1 4.8 0V7" />
        </svg>
        <span class="br-host">{{ host }}</span>
      </div>
      <span class="br-grow" />
      <slot name="bar" />
    </div>
    <div class="br-view" :style="{ width: `${vw}px`, height: `${vh}px` }">
      <div class="br-page" :style="{ width: `${w}px`, height: `${h}px`, transform: scale === 1 ? 'none' : `scale(${scale})` }">
        <slot />
      </div>
    </div>
  </div>
</template>

<style scoped>
.br {
  position: relative;
  margin: 0 auto;
  border: 1px solid var(--hair);
  border-radius: 12px;
  overflow: hidden;
  background: var(--card);
  box-shadow:
    0 1px 0 rgba(22, 22, 22, 0.04),
    0 22px 44px -26px rgba(22, 22, 22, 0.4);
}
/* the toolbar: dots, the arrows, the address field and the extra items */
.br-bar {
  display: flex;
  align-items: center;
  gap: 16px;
  height: 48px;
  padding: 0 16px;
  background: #faf9f6;
  border-bottom: 1px solid var(--hair);
}
.br-dots {
  flex: none;
  display: flex;
  gap: 7px;
}
.br-dots i {
  width: 11px;
  height: 11px;
  border-radius: 50%;
  background: rgba(22, 22, 22, 0.14);
}
.br-nav {
  flex: none;
  display: flex;
  align-items: center;
  gap: 12px;
}
.br-nav svg {
  width: 18px;
  height: 18px;
  fill: none;
  stroke: var(--muted);
  stroke-width: 1.7;
  stroke-linecap: round;
  stroke-linejoin: round;
}
/* forward is greyed out, as in a browser with no page ahead */
.br-nav svg.br-off {
  stroke: rgba(22, 22, 22, 0.28);
}
/* the address field: a quiet fill, a lock and the host, read from the back of the room */
.br-address {
  flex: 0 1 440px;
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 9px;
  height: 32px;
  padding: 0 16px 0 13px;
  border-radius: 16px;
  background: var(--ui);
}
.br-lock {
  flex: none;
  width: 15px;
  height: 15px;
  fill: none;
  stroke: var(--muted);
  stroke-width: 1.5;
  stroke-linejoin: round;
}
.br-host {
  font-family: var(--sans);
  font-size: 18px;
  font-weight: 500;
  line-height: 1;
  color: var(--ink);
  white-space: nowrap;
}
.br-grow {
  flex: 1;
}
.br-view {
  position: relative;
  overflow: hidden;
  background: var(--card);
}
.br-page {
  position: relative;
  transform-origin: 0 0;
}
</style>
