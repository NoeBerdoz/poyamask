<script setup lang="ts">
// The bridge line: on a slide's last click, one muted line at the bottom left draws the slide's
// conclusion and opens the next slide. The speaker can read it aloud and move on.
//   <Bridge :at="3" :delay="2600" text="Our teacher is great, but ..." />
// at: the click that shows it. delay: how long it waits, in ms, so the click's own beat ends
// first. Going back hides it at once; print shows it at rest (style.css, .is-print).
import { computed, unref } from 'vue'
import { useSlideContext } from '@slidev/client'

const props = withDefaults(defineProps<{ text: string; at?: number; delay?: number }>(), { at: 0, delay: 0 })
const { $clicks } = useSlideContext()
const on = computed(() => Number(unref($clicks) ?? 0) >= props.at)
</script>

<template>
  <!-- The wrapper takes the slide's rise-in; the line inside keeps its own fade. -->
  <div class="bridge-frame">
    <p class="bridge-line" :class="{ on }" :style="{ '--bridge-delay': delay + 'ms' }">{{ text }}</p>
  </div>
</template>

<style scoped>
.bridge-frame {
  position: absolute;
  inset: 0;
  pointer-events: none;
}
/* In the footer's free left side, on the line of the rail. */
.bridge-line {
  position: absolute;
  left: var(--margin);
  bottom: 21px;
  max-width: 940px;
  margin: 0;
  font-size: 22px;
  line-height: 1.3;
  color: var(--muted);
  opacity: 0;
  transform: translateY(4px);
  transition: opacity 120ms linear, transform 120ms linear;
}
.bridge-line.on {
  opacity: 1;
  transform: none;
  transition:
    opacity 700ms var(--ease) var(--bridge-delay),
    transform 900ms var(--ease-out) var(--bridge-delay);
}
@media (prefers-reduced-motion: reduce) {
  .bridge-line,
  .bridge-line.on {
    transform: none;
  }
}
</style>
