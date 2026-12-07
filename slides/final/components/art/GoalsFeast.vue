<script setup lang="ts">
// The goals slide (pages/11-goals.md): the désalpe ends in the village under the Alps, and
// each of the five SMART goals is one cow of the herd. As in a real désalpe, a cow is crowned
// only after a good summer: the five cows walk in plain, and each one receives on her click
// what her goal's result earns. A goal met brings the feast (crown, gold bell, rockets), a
// goal missed the storm (rain, a yellow bolt under the cloud, she hangs her head), a goal pending a
// thought bubble with three dots: she waits. goals-plan.ts tells the whole beat.
//
//   on entry  the five plain cows walk into the village (1.5 s), each goal's name in grey
//   click n   goal n is read: its verdict on the cow, then its lines (GoalCow.vue draws it);
//             after the last one, the count of the verdicts appears at the end of the title
//             line, as the title's answer
//
// Two layers move: the SVG of each cow (only the goal being read changes on a click), and one
// canvas for the particles (goals-fx.ts), which runs only while effects fly. Print,
// thumbnails, a jump or going back show the end state of the click, without particles.
//
// <GoalsFeast :goals="goals" /> with goals = [{ id, name, status, lines: [{ text, kind }] }],
// status 'met' | 'missed' | 'pending', kind 'pass' | 'miss' | 'todo' (a tick, a red cross or
// an empty box in the label). preview prints a chip that says the statuses are a preview, for
// a design review of every state.
import { computed, onBeforeUnmount, onMounted, ref, unref, watch } from 'vue'
import { onSlideEnter, onSlideLeave, useIsSlideActive } from '@slidev/client'
import GoalCow from './GoalCow.vue'
import { BAND_SYMBOLS } from './band-data'
import { ALPS, ALPS_FAR, ALPS_RIDGES, ALPS_SNOW, COLS, GOALS_SYMBOLS, GROUND } from './goals-art'
import { GoalsFx, PALETTE } from './goals-fx'
import { DUR, fxPlan, type Kind, type Status } from './goals-plan'
import { useBeats, linear, type Channels, type Seg } from '../lib/beats'

type Line = { text: string; kind: Kind }
const props = defineProps<{ goals: { id: string; name: string; status: Status; lines: Line[] }[]; preview?: boolean }>()

// The band's cow parts this scene uses, taken from its symbols so a change of the drawing
// reaches this slide too; then this slide's own pieces and the ground clip.
const PARTS = new Set(['cL0', 'cL1', 'cL2', 'cL3', 'cL4', 'cB', 'cBt', 'cP0', 'cP1', 'cP2', 'cHcw', 'cHck', 'cHcb', 'cKq', 'bB'])
// (split by hand: UnoCSS reads a regex like p, b, dash, bracket as a utility class and breaks)
const cowParts = BAND_SYMBOLS.split('</symbol>')
  .filter((s) => {
    const at = s.indexOf('<symbol id="')
    const id = at < 0 ? '' : s.slice(at + 12, s.indexOf('"', at + 12))
    return id.startsWith('pb') && PARTS.has(id.slice(3))
  })
  .map((s) => s.slice(s.indexOf('<symbol id="')) + '</symbol>')
  .join('')
const DEFS =
  cowParts +
  GOALS_SYMBOLS +
  '<clipPath id="pg-ground" clipPathUnits="userSpaceOnUse"><rect x="-60" y="-260" width="260" height="260.6"/></clipPath>'

const durs = props.goals.map((g) => DUR[g.status])

const WALK_MS = 1500
const last = props.goals.length
function target(n: number): Channels {
  const c: Channels = { walk: 1, tally: n >= last ? 1 : 0 }
  props.goals.forEach((_, i) => (c['v' + i] = i < n ? 1 : 0))
  return c
}
const beats: Record<number, Seg[]> = {}
props.goals.forEach((_, i) => (beats[i + 1] = [{ k: 'v' + i, to: 1, at: 0, dur: durs[i], ease: linear }]))
// the count of the verdicts comes as the last goal settles
beats[last].push({ k: 'tally', to: 1, at: Math.max(0, durs[last - 1] - 150), dur: 420 })
const counts = computed(() => (['met', 'missed', 'pending'] as Status[]).map((s) => ({ s, n: props.goals.filter((g) => g.status === s).length })).filter((c) => c.n > 0))
const tally = computed(() => ch.tally ?? 0)
const entry = { from: { walk: 0 }, segs: [{ k: 'walk', to: 1, at: 0, dur: WALK_MS, ease: linear }] as Seg[] }
const { ch, fade, clicks, live, reduced } = useBeats({ target, beats, entry })
const active = useIsSlideActive()

// the Alps drift a little slower than the walking herd, for depth
const drift = computed(() => -26 * (1 - Math.min(1, ch.walk)) ** 3)
const shown = computed(() => fade.value * Math.min(1, ch.walk * 4))

// the particles: played on a click forward in the live view, cleared on anything else
const canvas = ref<HTMLCanvasElement | null>(null)
let fx: GoalsFx | null = null
const refit = () => fx?.refit()
onMounted(() => {
  if (canvas.value) fx = new GoalsFx(canvas.value)
  window.addEventListener('resize', refit)
})
onBeforeUnmount(() => {
  window.removeEventListener('resize', refit)
  fx?.destroy()
})
// size the canvas as the slide opens (it is measured on screen), so a click never pays for it
onSlideEnter(() => requestAnimationFrame(() => fx?.fit()))
onSlideLeave(() => fx?.clear())
watch(clicks, (n, o) => {
  if (!fx) return
  const i = n - 1
  if (live.value && unref(active) && !reduced && n === o + 1 && i >= 0 && i < props.goals.length) fx.play(fxPlan(COLS[i], i, props.goals[i].status))
  else fx.clear()
})

const colours = {
  '--pg-gold': PALETTE.gold,
  '--pg-gold-2': PALETTE.gold2,
  '--pg-choc': PALETTE.choc,
  '--pg-leaf': PALETTE.leaf,
  '--pg-red': 'var(--red)',
  '--pg-rain': PALETTE.rain,
  '--pg-bolt': PALETTE.bolt,
  '--pg-storm': '#2b2b2a',
  '--pg-cloud': '#ffffff',
  '--pg-mtn': '#dcdad3',
  '--pg-mtn-2': '#e9e8e2',
  '--pa-ink': 'var(--ink)',
  '--pa-hole': 'var(--paper)',
}
</script>

<template>
  <div class="goals-feast" :style="{ ...colours, opacity: shown }" role="img" aria-label="Five cows of the désalpe in a village under the Alps, one per goal. A goal met brings a feast: a crown, a gold bell and fireworks. A goal missed brings a storm: rain and lightning, and the cow hangs her head. For a goal pending, the cow waits with a thought bubble of three dots.">
    <svg class="defs" width="0" height="0" aria-hidden="true"><defs v-html="DEFS" /></svg>
    <svg class="backdrop" viewBox="0 0 1280 720" width="1280" height="720" :style="{ transform: `translateX(${drift.toFixed(1)}px)` }" aria-hidden="true">
      <path :d="ALPS_FAR" fill="var(--pg-mtn-2)" />
      <path :d="ALPS" fill="var(--pg-mtn)" />
      <path :d="ALPS_SNOW" fill="var(--paper)" />
      <path :d="ALPS_RIDGES" fill="var(--paper)" />
    </svg>
    <svg class="ground" viewBox="0 0 1280 720" width="1280" height="720" aria-hidden="true"><path :d="GROUND" fill="var(--ink)" /></svg>
    <GoalCow v-for="(g, i) in goals" :key="g.id" :i="i" :cx="COLS[i]" :goal="g" :v="ch['v' + i] ?? 0" :walk="ch.walk" :idle="live" />
    <canvas ref="canvas" class="fx" width="1280" height="720" aria-hidden="true" />
    <div class="tally" :style="{ opacity: tally, transform: `translateY(${((1 - tally) * 6).toFixed(1)}px)` }" :aria-hidden="tally < 1">
      <span v-for="c in counts" :key="c.s" class="t" :class="c.s">
        <svg v-if="c.s === 'pending'" class="ico" viewBox="0 0 20 20" aria-hidden="true">
          <circle v-for="k in 3" :key="k" :cx="4 + (k - 1) * 6" cy="10.5" r="2.1" class="dot" />
        </svg>
        <svg v-else class="ico" viewBox="0 0 16 16" aria-hidden="true">
          <path v-if="c.s === 'met'" d="M3.4 8.4 6.6 11.4 12.8 4.6" class="mark" />
          <path v-else d="M4 4 12 12M12 4 4 12" class="mark" />
        </svg>
        <b>{{ c.n }}</b> {{ c.s }}
      </span>
    </div>
    <div v-if="preview" class="preview">Preview of every state, not our results</div>
  </div>
</template>

<style scoped>
.goals-feast {
  position: absolute;
  inset: 0;
  width: 1280px;
  height: 720px;
  pointer-events: none;
  /* the slide's own entry: the herd walks in, the scene does not rise with the text */
  animation: none !important;
}
.defs {
  position: absolute;
  width: 0;
  height: 0;
  overflow: hidden;
}
.backdrop,
.ground,
.fx {
  position: absolute;
  left: 0;
  top: 0;
  width: 1280px;
  height: 720px;
}
.backdrop {
  overflow: visible;
  will-change: transform;
}
/* the count of the verdicts, at the end of the title line, once every goal is read */
.tally {
  position: absolute;
  right: 72px;
  top: 104px;
  display: flex;
  gap: 32px;
  font-size: 24px;
  line-height: 1.2;
  color: var(--ink);
}
.tally b {
  font-weight: 500;
  font-variant-numeric: tabular-nums;
}
.tally .missed {
  color: var(--red);
}
.tally .pending {
  color: var(--muted);
}
.tally .ico {
  display: inline-block;
  width: 20px;
  height: 20px;
  margin-right: 6px;
  vertical-align: -3px;
  overflow: visible;
}
.tally .mark {
  fill: none;
  stroke: currentColor;
  stroke-width: 2.4;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.tally .dot {
  fill: currentColor;
}
.preview {
  position: absolute;
  left: 72px;
  bottom: 26px;
  padding: 6px 12px;
  border-radius: 4px;
  background: var(--ink);
  color: var(--paper);
  font-family: var(--mono);
  font-size: 13px;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}
</style>
