<script setup lang="ts">
// The release rule, set at the head of the procession. The queen, crowned with a small fir
// and paper roses, leads on the road: she is the champion, the model the app installs today.
// The next model has not been measured yet, so it walks on the path above as a pattern drawn
// on the paper and not yet cut: a pale cow with no number, only the bar it must reach.
//   0  the queen leads the procession; her row says what she scored
//   1  the next model walks up on the path above and comes level with her; its row says
//      the count it needs
//   2  the rule: a pale copy of the crown lifts off the queen and settles on the next model,
//      the crown it takes if it is at least as good. The queen keeps her real crown.
// The scene's one red is the queen's crown. The numbers come in as props from the page.
import { computed } from 'vue'
import PoyaBand from './PoyaBand.vue'
import { BAND, WID, WINDOWS, type Fig } from './band-data'
import { useBeats, inOutCubic, outCubic, type Channels, type Seg } from '../lib/beats'

const props = defineProps<{
  // such as Champion / Our int8 student / scored in each run / same job, same machine
  champion: { label: string; name: string; value: string; extra?: string }
  // such as Next model / not trained yet / at least the champion / recall and precision
  next: { label: string; name: string; need: string; extra?: string }
}>()

const WIN = WINDOWS.champion
const QX = 3840 // the queen's front
const TY = BAND.TRACK_Y
const K = BAND.K
const GHOST = 'color-mix(in srgb, var(--ink) 24%, var(--paper))'

function target(n: number): Channels {
  const c: Channels = { pan: 0, c: QX, co: 1, tags: 1, crown: 0 }
  if (n <= 0) return { ...c, c: QX - 250, co: 0, tags: 0 }
  if (n >= 2) c.crown = 1
  return c
}
const beats: Record<number, Seg[]> = {
  1: [
    { k: 'co', to: 1, at: 0, dur: 320, ease: outCubic },
    { k: 'c', to: QX, at: 0, dur: 1150, ease: inOutCubic },
    { k: 'tags', to: 1, at: 780, dur: 420, ease: outCubic },
  ],
  2: [{ k: 'crown', to: 1, at: 0, dur: 1000, ease: inOutCubic }],
  // the page may add beats of its own after the scene's two: the scene then stays still
  3: [],
  4: [],
}
const entry = { from: { pan: -150 }, segs: [{ k: 'pan', to: 0, at: 0, dur: 1200, ease: outCubic }] as Seg[] }
const { ch, fade } = useBeats({ target, beats, entry })

const view = computed(() => ({ x: WIN.x + ch.pan * 0.6, w: WIN.w }))
const walk = (x: number) => x + ch.pan
const ghostStyle = { '--pa-ink': GHOST, '--pa-red': GHOST, '--pa-crown': GHOST }
const figures = computed<Fig[]>(() => [
  { n: 'cowS3', x: walk(3132) },
  { n: 'cowD4', x: walk(3266) },
  { n: 'cowS1', x: walk(3400) },
  { n: 'cowD3', x: walk(3536) },
  { n: 'manPipe', x: walk(3560) },
  { n: 'cowD2', x: walk(3688) },
  { n: 'cowC', x: walk(ch.c), y: TY, o: ch.co, style: ghostStyle },
  { n: 'cowQ0', x: walk(QX) },
  { n: 'manLead', x: walk(4150) },
])
// The crown is drawn in a cow's head frame: set on the queen's head (her head is turned by
// -5 degrees) or on the next model's (2 degrees). The pale copy travels on a short arc.
const W = (WID.cowQ0 ?? 104) * K
const lerp = (a: number, b: number, t: number) => a + (b - a) * t
const crownAt = (t: number) => {
  const x = lerp(walk(QX), walk(ch.c), t) - W
  const y = lerp(BAND.GY, TY, t) - Math.sin(Math.PI * t) * 30
  const a = lerp(-5, 2, t)
  return `translate(${x.toFixed(1)} ${y.toFixed(1)}) scale(${K}) rotate(${a.toFixed(2)} 82 -52)`
}
const realCrown = computed(() => crownAt(0))
const paleCrown = computed(() => crownAt(ch.crown))
</script>

<template>
  <div class="champion-scene" :style="{ opacity: fade }">
    <PoyaBand :view="view" :top="120" :figures="figures" label="The crowned queen leads the procession; the next model, not yet measured, walks level with her on the path above">
      <use v-if="ch.crown > 0" href="#pb-crQ" :transform="paleCrown" :style="ghostStyle" stroke="var(--pa-hole)" stroke-width="2" stroke-linejoin="round" />
      <use v-if="ch.crown > 0" href="#pb-crQ" :transform="paleCrown" :style="ghostStyle" />
      <use href="#pb-crQ" :transform="realCrown" />
      <template #labels="{ px, py }">
        <div class="row" :style="{ left: px(walk(QX) + 26) + 'px', top: py(TY - 94) + 'px', opacity: ch.tags }">
          <div class="eyebrow">{{ next.label }}</div>
          <div class="val"><span class="need">{{ next.need }}</span></div>
          <div v-if="next.extra" class="extra">{{ next.extra }}</div>
          <div class="name">{{ next.name }}</div>
        </div>
        <div class="row" :style="{ left: px(walk(QX) + 26) + 'px', top: py(BAND.GY - 94) + 'px' }">
          <div class="eyebrow champ">{{ champion.label }}</div>
          <div class="val">{{ champion.value }}</div>
          <div v-if="champion.extra" class="extra">{{ champion.extra }}</div>
          <div class="name">{{ champion.name }}</div>
        </div>
      </template>
    </PoyaBand>
  </div>
</template>

<style scoped>
.champion-scene {
  position: absolute;
  left: 0;
  bottom: 40px;
  width: 1280px;
  --pa-red: var(--ink);
  --pa-crown: var(--red);
}
.row {
  position: absolute;
  white-space: nowrap;
}
.row .eyebrow {
  color: var(--muted-2);
}
.row .eyebrow.champ {
  color: var(--ink);
}
.val {
  margin-top: 6px;
  font-family: var(--mono);
  font-size: 20px;
  line-height: 1.2;
  color: var(--ink);
  font-variant-numeric: tabular-nums;
}
/* the count the next model needs: a placeholder chip, ink with light mono text */
.need {
  display: inline-block;
  padding: 1px 8px 2px;
  border-radius: 3px;
  background: var(--ink);
  color: var(--paper);
}
.extra {
  margin-top: 4px;
  font-size: 18px;
  line-height: 1.3;
  color: var(--ink);
}
.name {
  margin-top: 2px;
  font-size: 18px;
  line-height: 1.3;
  color: var(--muted);
}
</style>
