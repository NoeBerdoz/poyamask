<script setup lang="ts">
import { computed, useId } from 'vue'
import PaperCow from './PaperCow.vue'
import type { CowLook } from './cow-shape'

const props = defineProps<{ phase: number; student: CowLook; k: number }>()

// 48 x 40 squares. # is black, o is white, . is open air.
// The two patches, belly mark, blaze and bell all share this grid.
const rows = [
  '.......................................##.......',
  '......................................####......',
  '.....................................#####......',
  '.............................#####.########.....',
  '........####...............########o####o##.....',
  '.....##########........###o###oooo#o####oo##....',
  '....###ooo#################oo###########oo##....',
  '...##oooooooo#######ooooo####ooooooo#####oo##...',
  '..##oooooooooo#####oooooo########o##o####oo##...',
  '..##oooooooooo#####ooooo#########o##o#oo##oo##..',
  '.###ooooooooo#######ooooo########o##o#####oo##..',
  '.#.##oooooooo######ooooooo#######o##o######oo##.',
  '.#.##ooo##ooo#######oo#oo#########o##o#####oo##.',
  '.#.###oo##########################o##o######oo##',
  '###.##############################o##o######oo##',
  '###.##############################o##o##########',
  '###.###############oo#############o##...#####oo#',
  '###.##############oooooooo########o##.....#####.',
  '.#...##############oooooo#######..####......##..',
  '.....#######.....########.######.#oooo#.........',
  '.....#######...............#####.#o##o#.........',
  '.....######.................####.##oo##.........',
  '.....######.................####.#o##o#.........',
  '.....#####..................###..#oooo#.........',
  '.....#####..................###.########........',
  '.....#####..................###.................',
  '.....#####..................####................',
  '.....#####.................#####................',
  '.....##o##.................##o##................',
  '......#o##.................##o##................',
  '......#.##.................##.##................',
  '......#.##.................##.##................',
  '.....##.##.................##.##................',
  '.....##.##.................##.##................',
  '.....##.##.................##..##...............',
  '.....##..##...............##...##...............',
  '.....##..##...............##...##...............',
  '.....##..##...............##...##...............',
  '.....##..##...............##...##...............',
  '.....###.###..............###..###..............',
]

// Join consecutive pixels of one colour into a single horizontal cut.
function runs(colour: RegExp) {
  let path = ''
  rows.forEach((row, y) => {
    for (const run of row.matchAll(colour)) {
      const width = run[0].length
      path += `M${run.index} ${y}h${width}v1h-${width}Z`
    }
  })
  return path
}
const black = runs(/#+/g)
const white = runs(/o+/g)
const cell = 1.6 // Two screen pixels per square at 200 px, eight at 4x.
const left = 80 - cell * rows[0].length / 2
const top = 112 - cell * rows.length

// Fit the smooth calf to the grid first, keeping its hooves on y = 112.
// Then replace whole cells from tail to muzzle. The two clips meet on
// the same grid lines. A short repeating pattern staggers nearby rows.
const id = useId()
const fit = 0.2
const scale = computed(() => props.k * (1 - .13 * Math.min(1, props.phase / fit)))
const offset = [0, 1, 3, 2, 4, 3, 1, 2]
const edge = computed(() => {
  const progress = (props.phase - fit) / (1 - fit)
  const column = Math.floor(progress * (rows[0].length + Math.max(...offset)))
  let path = ''
  // The tip of the muzzle and the tail both reach row 18.
  for (let y = 0; y <= 18; y++) {
    const x = column - offset[y % offset.length]
    path += `H${left + cell * x}V${top + cell * (y + 1)}`
  }
  // Snap the hind legs, front legs and bell as units when the wave reaches them.
  const lower = column < 9 ? 0 : column < 32 ? 19 : column < 39 ? 32 : rows[0].length
  return path + `H${left + cell * lower}`
})
const changing = computed(() => props.phase > fit && props.phase < 1)
</script>

<template>
  <g>
    <defs v-if="changing">
      <clipPath :id="`${id}-smooth`"><path :d="`M160 0${edge}V120H160Z`" /></clipPath>
      <clipPath :id="`${id}-pixels`"><path :d="`M0 0${edge}V120H0Z`" /></clipPath>
    </defs>
    <g v-if="phase < 1" :clip-path="changing ? `url(#${id}-smooth)` : undefined">
      <PaperCow :look="student" :x="80" :y="112" :k="scale" :head="-3" />
    </g>
    <g v-if="phase > fit" :clip-path="changing ? `url(#${id}-pixels)` : undefined" shape-rendering="crispEdges">
      <g :transform="`translate(${left} ${top}) scale(${cell})`">
        <path :d="black" fill="#000" />
        <path :d="white" fill="#fff" />
      </g>
    </g>
  </g>
</template>
