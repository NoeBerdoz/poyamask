<script setup lang="ts">
// The cover's paper cut: the alp at the left (the mountain, the chalet), and the herd coming
// down the slope toward the road, led by the crowned queen and the armailli. The head of the
// procession walks out of the frame at the right, toward the rest of the talk. When the talk
// opens in the main view, the herd takes one calm step forward; thumbnails, print and reduced
// motion show it at rest. Cut in the deck's ink only, so the title keeps the page's one red.
//
// The cover is lighter than the band the other slides frame: its sky is empty (no clouds, no
// birds) and the thin far horizon at the right (small firs and a small house on a line) is
// left out, so the eye goes from the title to the mountain, the herd and the frieze.
import { computed } from 'vue'
import PoyaBand from './PoyaBand.vue'
import { BAND_SCENE, WINDOWS, type Fig } from './band-data'
import { useBeats, inOutCubic, type Seg } from '../lib/beats'

// The far horizon of the cover window, in band units: everything that starts in this box goes.
const FAR = { x0: 1100, x1: 1440, y0: 215, y1: 240 }
const far = (x: number, y: number) => x >= FAR.x0 && x <= FAR.x1 && y >= FAR.y0 && y <= FAR.y1
const SKY_Y = 120 // a cut piece that starts above this line is sky: the clouds and the birds

// Drop the subpaths of a path that start on the far horizon. Every subpath of the band's
// paths is closed and starts with a relative move, so each one starts where the move from the
// previous start lands; the kept ones get an absolute move (and an explicit relative line
// after it), which keeps them in place.
function dropFar(d: string): string {
  const subs = d.split(/(?=m)/)
  let x = 0, y = 0
  const kept: string[] = []
  for (const s of subs) {
    const m = s.match(/^m\s*(-?(?:\d+\.?\d*|\.\d+))[\s,]*(-?(?:\d+\.?\d*|\.\d+))/)
    if (!m || !/z\s*$/i.test(s)) return d // not the shape this expects: leave the path whole
    x += parseFloat(m[1]); y += parseFloat(m[2])
    // after a move, bare number pairs are relative lines: after an absolute move, say so
    const rest = s.slice(m[0].length).replace(/^[\s,]*(?=[-.\d])/, 'l')
    if (!far(x, y)) kept.push(`M${+x.toFixed(2)} ${+y.toFixed(2)}` + rest)
  }
  return kept.join('')
}

function lighten(scene: string): string {
  return scene.replace(/<(path|use)\b[^>]*>/g, (el) => {
    const d = el.match(/ d="([^"]*)"/)?.[1]
    if (d) {
      const start = d.match(/^m\s*(-?[\d.]+)[\s,]*(-?[\d.]+)/)
      if (start && parseFloat(start[2]) < SKY_Y) return ''
      return el.replace(d, dropFar(d))
    }
    const t = el.match(/translate\((-?[\d.]+) (-?[\d.]+)\)/)
    return t && far(parseFloat(t[1]), parseFloat(t[2])) ? '' : el
  })
}
const COVER_SCENE = lighten(BAND_SCENE)

const HERD: [string, number][] = [
  ['dog', 506], ['goatA', 566], ['goatW', 630], ['heifer', 734], ['cowS1', 852], ['cowD4', 978],
  ['cowD3', 1104], ['manPipe', 1132], ['cowD2', 1258], ['cowQ', 1392], ['manLead', 1420],
]
const { ch } = useBeats({
  target: () => ({ step: 0 }),
  beats: {},
  entry: { from: { step: -84 }, segs: [{ k: 'step', to: 0, at: 0, dur: 1800, ease: inOutCubic }] as Seg[] },
})
const figures = computed<Fig[]>(() => HERD.map(([n, x]) => ({ n, x: x + ch.step })))
</script>

<template>
  <div class="cover-band">
    <PoyaBand :view="WINDOWS.cover" :scene="COVER_SCENE" :figures="figures" label="A paper cut of the désalpe: the herd comes down from the alp, led by the crowned queen" />
  </div>
</template>

<style scoped>
.cover-band {
  position: absolute;
  left: 0;
  bottom: 0;
  width: 1280px;
  --pa-red: var(--ink);
  --pa-crown: var(--ink);
}
</style>
