<script setup lang="ts">
// The goals slide (pages/11-goals.md): the désalpe ends in the village under the Alps, and
// each of the five SMART goals is one cow of the herd. As in a real désalpe, a cow comes down
// crowned only after a good summer: each part of a goal that passed puts a flower on her
// crown, a goal met brings the feast, a goal missed brings the storm, a goal still pending
// waits with empty places on her crown. goals-plan.ts tells the whole beat.
//
//   on entry  the five cows walk into the village (1.5 s), each goal's name in grey under her
//   click n   goal n is read: its parts, then its verdict (GoalCow.vue draws it)
//
// Two layers move: the SVG of each cow (only the goal being read changes on a click), and one
// canvas for the particles (goals-fx.ts), which runs only while effects fly. Print,
// thumbnails, a jump or going back show the end state of the click, without particles.
//
// <GoalsFeast :goals="goals" /> with goals = [{ id, name, status, lines: [{ text, kind }] }],
// status 'met' | 'missed' | 'pending', kind 'pass' | 'miss' | 'todo'. preview prints a chip
// that says the statuses are a preview, for a design review of every state.
import { computed, onBeforeUnmount, onMounted, ref, unref, watch } from 'vue'
import { onSlideEnter, onSlideLeave, useIsSlideActive } from '@slidev/client'
import GoalCow from './GoalCow.vue'
import { BAND_SYMBOLS } from './band-data'
import { ALPS, ALPS_FAR, ALPS_RIDGES, ALPS_SNOW, COLS, GOALS_SYMBOLS, GROUND } from './goals-art'
import { GoalsFx, PALETTE } from './goals-fx'
import { fxPlan, slotsOf, timeline, type Kind, type Status } from './goals-plan'
import { useBeats, linear, type Channels, type Seg } from '../lib/beats'

type Line = { text: string; kind: Kind }
const props = defineProps<{ goals: { id: string; name: string; status: Status; lines: Line[] }[]; preview?: boolean }>()

// The band's cow parts this scene uses, taken from its symbols so a change of the drawing
// reaches this slide too; then this slide's own pieces, the ground clip and the storm's shade.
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
  '<clipPath id="pg-ground" clipPathUnits="userSpaceOnUse"><rect x="-60" y="-260" width="260" height="260.6"/></clipPath>' +
  // the storm's shade: dark under the cloud, gone at every edge of its box (focus high, circle inside the box)
  '<radialGradient id="pg-dim" cx="0.5" cy="0.5" r="0.5" fx="0.5" fy="0.3"><stop offset="0" stop-color="#77766f" stop-opacity="0.5"/><stop offset="0.55" stop-color="#77766f" stop-opacity="0.26"/><stop offset="1" stop-color="#77766f" stop-opacity="0"/></radialGradient>' +
  // the lightning's flash: paper light, strongest round the bolt, gone at the edges
  '<radialGradient id="pg-flash" cx="0.5" cy="0.5" r="0.5" fx="0.42" fy="0.42"><stop offset="0" stop-color="#ffffff" stop-opacity="1"/><stop offset="0.6" stop-color="#ffffff" stop-opacity="0.6"/><stop offset="1" stop-color="#ffffff" stop-opacity="0"/></radialGradient>'

const slots = props.goals.map((g) => slotsOf(g.status, g.lines.map((l) => l.kind)))
const durs = props.goals.map((g, i) => timeline(g.status, slots[i]).dur)

const WALK_MS = 1500
function target(n: number): Channels {
  const c: Channels = { walk: 1 }
  props.goals.forEach((_, i) => (c['v' + i] = i < n ? 1 : 0))
  return c
}
const beats: Record<number, Seg[]> = {}
props.goals.forEach((_, i) => (beats[i + 1] = [{ k: 'v' + i, to: 1, at: 0, dur: durs[i], ease: linear }]))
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
  if (live.value && unref(active) && !reduced && n === o + 1 && i >= 0 && i < props.goals.length) fx.play(fxPlan(COLS[i], i, props.goals[i].status, slots[i]))
  else fx.clear()
})

const colours = {
  '--pg-gold': PALETTE.gold,
  '--pg-gold-2': PALETTE.gold2,
  '--pg-choc': PALETTE.choc,
  '--pg-leaf': PALETTE.leaf,
  '--pg-red': 'var(--red)',
  '--pg-rain': PALETTE.rain,
  '--pg-storm': '#2b2b2a',
  '--pg-grey': '#a3a29c',
  '--pg-mtn': '#dcdad3',
  '--pg-mtn-2': '#e9e8e2',
  '--pa-ink': 'var(--ink)',
  '--pa-hole': 'var(--paper)',
}
</script>

<template>
  <div class="goals-feast" :style="{ ...colours, opacity: shown }" role="img" aria-label="Five cows of the désalpe in a village under the Alps, one per goal. A part that passed puts a flower on a cow's crown; a goal met brings a feast, a goal missed a storm; a goal still pending waits with empty places on the crown.">
    <svg class="defs" width="0" height="0" aria-hidden="true"><defs v-html="DEFS" /></svg>
    <svg class="backdrop" viewBox="0 0 1280 720" width="1280" height="720" :style="{ transform: `translateX(${drift.toFixed(1)}px)` }" aria-hidden="true">
      <path :d="ALPS_FAR" fill="var(--pg-mtn-2)" />
      <path :d="ALPS" fill="var(--pg-mtn)" />
      <path :d="ALPS_SNOW" fill="var(--paper)" />
      <path :d="ALPS_RIDGES" fill="var(--paper)" />
    </svg>
    <svg class="ground" viewBox="0 0 1280 720" width="1280" height="720" aria-hidden="true"><path :d="GROUND" fill="var(--ink)" /></svg>
    <GoalCow v-for="(g, i) in goals" :key="g.id" :i="i" :cx="COLS[i]" :goal="g" :slots="slots[i]" :v="ch['v' + i] ?? 0" :walk="ch.walk" />
    <canvas ref="canvas" class="fx" width="1280" height="720" aria-hidden="true" />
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
.preview {
  position: absolute;
  right: 72px;
  top: 104px;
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
