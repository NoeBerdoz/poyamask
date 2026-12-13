<script setup lang="ts">
// A 160 x 120 cut, centred on x = 80, with the cows' hooves on y = 112.
// <PoyaIcon kind="gate" :width="200" :phase="ch.open" />
// The int8 calf also takes shrink (0 to 1): smaller in whole pixels per square, to 40 %.
// The browser takes empty: its little alp waits without the calf.
// The scene supplies phase (0 to 1). No clock here, so a still needs no setup.
import { computed, useId } from 'vue'
import ChibiCalf from './Int8Calf.vue'
import PaperCow from './PaperCow.vue'
import PixelCalf from './PixelCalf.vue'
import { BAND } from './band-data'
import { heart, PATCHES, type CowLook } from './cow-shape'
import { meadow, pickSymbols } from './scene-bits'

// Keep CalfScene's two animals, including the starting pose for quantization.
const student: CowLook = { kind: 'calf', stance: 5, patches: PATCHES[1] }
const herd = {
  teacher: { k: 1.4, look: { patches: PATCHES[0], bell: 1.8 } },
  calf: { k: 1.4 * 2.4 / 3.1, look: student },
}

type Kind = keyof typeof herd | 'int8' | 'data' | 'gpu' | 'training' | 'book' | 'gate' | 'ci' | 'release' | 'host' | 'browser' | 'alert'
const props = withDefaults(defineProps<{ kind: Kind; variant?: 'chibi'; width?: number; phase?: number; shrink?: number; empty?: boolean }>(), { width: 160, empty: false })
// Without a phase, show the finished int8 calf. An explicit zero matches the student.
const v = computed(() => Math.max(0, Math.min(1, props.phase ?? (props.kind === 'int8' ? 1 : 0))))

// A slide and its preview can both have a gate or a browser.
const id = useId()
const gate = computed(() => pickSymbols(['gate', 'gateLeaf'], id))
const firs = computed(() => pickSymbols(['firB', 'firE'], id))
const hinge = BAND.GATE_HINGE
</script>

<template>
  <svg class="poya-icon" :width="width" :height="width * 0.75" viewBox="0 0 160 120" aria-hidden="true">
    <PaperCow v-if="kind === 'teacher' || kind === 'calf'"
      :look="herd[kind].look" :k="herd[kind].k" :x="80" :y="112" :head="-3 + 12 * v" :ring="v" />
    <ChibiCalf v-else-if="kind === 'int8' && variant === 'chibi'" :phase="v" :student="student" :k="herd.calf.k" />
    <PixelCalf v-else-if="kind === 'int8'" :phase="v" :student="student" :k="herd.calf.k" :shrink="shrink" :unit="width / 160" />

    <!-- The hayloft holds a stack of data. The two braced doors slide apart. -->
    <g v-else-if="kind === 'data'">
      <path d="M8 62L32 25L80 7L128 25L152 62L143 63L123 32L80 16L37 32L17 63Z" />
      <path d="M23 61L39 34L80 19L121 34L137 61V110H23Z" />
      <path class="paper" :d="heart(80, 36, 9)" />
      <path class="paper" d="M40 38L64 30L62 34L41 41ZM120 38L96 30L98 34L119 41ZM28 58H132V61H28Z" />
      <path v-for="i in 13" :key="i" class="paper" :d="`M${31 + 7 * i} 49h4l-2 6Z`" />
      <path class="paper" d="M48 64H112V110H48Z" />
      <ellipse cx="80" cy="71" rx="20" ry="5.5" />
      <path v-for="y in [75, 86, 97]" :key="y" :transform="`translate(80 ${y})`" d="M-20 0C-14 6 14 6 20 0V7C17 14 -17 14 -20 7Z" />
      <g v-for="side in [-1, 1]" :key="side" :transform="`translate(${80 + side * v * 13} 0) scale(${side} 1)`">
        <path d="M23 62H57V110H23Z" />
        <path class="paper" d="M27 65H53V107H27Z" />
        <path d="M29 67H49L29 98ZM51 74V105H31Z" />
      </g>
      <path d="M17 109H143V113H17Z" />
    </g>

    <!-- Fan blades curl like petals around each hub. -->
    <g v-else-if="kind === 'gpu'">
      <!-- Bracket, shroud and the split row of contacts along the bottom edge. -->
      <path d="M5 21H20V36H24V29H139L152 42V88L145 95H121V101H115V95H102V104H59V95H55V104H37V95H24V88H20V108H14V27H5Z" />
      <path class="paper" d="M19 42H25V51H19ZM19 57H25V66H19ZM19 72H25V81H19ZM31 33H69L34 35L28 41ZM108 91L142 89L149 82L144 92Z" />
      <path v-for="x in [40, 44, 48, 52, 62, 66, 70, 74, 78, 82, 86, 90, 94, 98]" :key="x" class="paper" :d="`M${x} 96h1.5v8H${x}Z`" />
      <g v-for="x in [57, 119]" :key="x" :transform="`translate(${x} 62) rotate(${v * 360})`">
        <circle class="paper" r="27" />
        <circle r="25" />
        <path v-for="i in 9" :key="i" class="paper" :transform="`rotate(${40 * i})`" d="M-2 -7Q-12 -15 -5 -22Q0 -24 5 -22Q-2 -18 1 -8Z" />
        <circle class="paper" r="5.4" />
        <circle r="2.6" />
      </g>
      <path class="paper" d="M88 35L91 41L88 49L85 41ZM88 75L91 83L88 89L85 83Z" />
      <circle class="paper" cx="30" cy="90" r="1.6" />
    </g>

    <!-- The teacher in the cloud, cut in reverse. -->
    <g v-else-if="kind === 'training'">
      <path d="M31 104C15 104 5 94 5 79Q4 60 23 53Q20 30 45 30C56 1 99 2 110 28Q135 25 139 55C163 63 160 103 134 104Z" />
      <g class="reverse">
        <PaperCow :look="herd.teacher.look" :x="78" :y="93" :k=".75" :cut="0" :head="-4 + v * 12" />
        <path d="M30 92H130L115 94H45Z" fill="var(--pa-ink)" />
      </g>
    </g>

    <!-- The book opens at a run's results. The quill pivots about its nib. -->
    <g v-else-if="kind === 'book'">
      <path d="M10 36Q45 25 78 40Q106 26 146 36L151 103Q115 94 84 109Q78 114 72 109Q44 95 5 103Z" />
      <path class="paper" d="M14 30Q46 21 78 36Q109 21 142 30L145 97Q108 89 78 104Q47 89 11 97Z" />
      <path d="M17 23Q50 19 78 33Q106 19 139 23L142 94Q111 87 78 102Q45 87 14 94Z" />
      <path class="paper" d="M21 27Q48 24 76 37V96Q47 84 19 89ZM81 37Q106 24 135 27L137 89Q108 84 81 96Z" />
      <path d="M32 87H46V112L39 105L32 111ZM27 36Q48 35 67 43V47Q47 39 27 40Z" />
      <g v-for="i in 3" :key="i" :transform="`translate(0 ${i * 12})`">
        <circle cx="30" cy="38" r="2.6" />
        <path d="M37 37Q55 38 67 43V46Q53 41 37 40Z" />
      </g>
      <path d="M90 80L91 61L97 60V79ZM101 78V54L108 52V77ZM112 77V66L119 65V76ZM123 76V48L130 46V76Z" />
      <g :transform="`translate(91 60) rotate(${-8 * v}) scale(.86) translate(-91 -60)`" stroke="var(--pa-hole)" stroke-width="4" paint-order="stroke">
        <path d="M91 60L103 39Q102 28 110 19L111 28L115 15Q125 6 151 4L144 17L131 21L141 21L132 30L121 31L127 34Q119 41 106 42L93 61Z" />
        <path class="paper" stroke="none" d="M105 40Q119 21 140 11Q120 25 105 40Z" />
      </g>
    </g>

    <g v-else-if="kind === 'gate'" transform="translate(80 112) scale(.58)">
      <defs v-html="gate" />
      <use :href="`#${id}-gate`" />
      <use :href="`#${id}-gateLeaf`" :transform="`translate(${hinge} 0) scale(${1 - 0.86 * v} 1) translate(${-hinge} 0)`" />
    </g>

    <!-- The wheel turns under the check. -->
    <g v-else-if="kind === 'ci'" transform="translate(80 60)">
      <circle r="44" />
      <g v-for="i in 12" :key="i" :transform="`rotate(${i * 30 + v * 45})`">
        <path d="M-10 -41L-7 -53H7L10 -41Z" />
        <path class="paper" d="M0 -46L2.3 -41L0 -36L-2.3 -41Z" />
      </g>
      <circle class="paper" r="33" />
      <path d="M-24 0L-17 -7L-6 4L17 -19L24 -12L-6 19Z" />
    </g>

    <!-- The release is a parcel with a swinging tag. -->
    <g v-else-if="kind === 'release'">
      <path d="M22 31L80 9L138 31L80 54ZM22 35L78 58V114L22 90ZM82 58L138 35V90L82 114Z" />
      <path class="paper" d="M40 24L53 19L112 42L112 64L106 62L100 69V47ZM31 61L49 51L67 76L54 71V91L43 86V66Z" />
      <path class="paper" d="M27 77L37 81V85L27 81ZM27 84L37 88V90L27 86Z" />
      <g :transform="`rotate(${24 * v} 115 46)`">
        <path d="M106 44Q119 38 123 58" stroke="var(--pa-hole)" stroke-width="2.5" fill="none" />
        <path d="M113 67L120 52L135 57L149 85L127 98Z" stroke="var(--pa-hole)" stroke-width="3" />
        <circle class="paper" cx="124" cy="60" r="2.7" />
        <path class="paper" :d="heart(131, 77, 7)" transform="rotate(-30 131 77)" />
      </g>
    </g>

    <!-- A pair of servers under the chalet roof. -->
    <g v-else-if="kind === 'host'">
      <path d="M16 64L80 31L144 64L138 70L80 42L22 70ZM30 69L80 45L130 69V112H30Z" />
      <path class="paper" :d="heart(80, 58, 6)" />
      <g v-for="y in [70, 90]" :key="y" :transform="`translate(37 ${y})`">
        <path class="paper" d="M0 0H86V16H0Z" />
        <circle cx="9" cy="8" r="4" />
        <circle cx="21" cy="8" :r="2 + 2 * v" />
        <path v-for="i in 7" :key="i" :d="`M${38 + i * 5} 4h3v8h-3Z`" />
      </g>
      <g :transform="`translate(80 26) scale(${.84 + v * .08})`">
        <circle r="3.4" />
        <path d="M-13 -10Q0 -21 13 -10L10 -6Q0 -14 -10 -6ZM-21 -18Q0 -35 21 -18L18 -14Q0 -28 -18 -14Z" />
      </g>
    </g>

    <g v-else-if="kind === 'browser'">
      <defs v-html="firs" />
      <path d="M14 14H146Q152 14 152 20V103Q152 109 146 109H14Q8 109 8 103V20Q8 14 14 14Z" />
      <g class="paper">
        <circle v-for="x in [19, 28, 37]" :key="x" :cx="x" cy="24" r="2.6" />
        <path d="M48 21H144V27H48ZM13 34H147V100H13Z" />
      </g>
      <use :href="`#${id}-firB`" transform="translate(27 100) scale(.88)" />
      <use :href="`#${id}-firE`" transform="translate(43 100) scale(.82)" />
      <use :href="`#${id}-firE`" transform="translate(137 100) scale(.89)" />
      <path v-once :d="meadow(26, 294, 200)" transform="scale(.5)" />
      <PaperCow v-if="!empty" :look="student" :x="85 + v * 8" :y="100" :k=".82" :cut="1.6" />
    </g>

    <!-- The one red signal. The clapper swings back against the bell. -->
    <g v-else-if="kind === 'alert'">
      <path :transform="`rotate(${-v * 4} 80 24)`" d="M76 82H84V99A8 8 0 1 1 76 99Z" />
      <g :transform="`rotate(${v * 8} 80 17)`">
        <path d="M69 26V18C69 3 91 3 91 18V26H85V18C85 11 75 11 75 18V26Z" />
        <path d="M34 99V93Q48 84 51 52C53 32 62 22 74 22H86C98 22 107 32 109 52Q112 84 126 93V99Z" />
        <path class="paper" d="M54 42Q80 34 106 42L105 39Q80 31 55 39ZM41 89Q80 82 119 89L117 86Q80 79 43 86ZM74 47Q80 45 86 47L83 67H77Z" />
        <circle class="paper" cx="80" cy="75" r="4.5" />
      </g>
      <path v-for="side in [-1, 1]" :key="side" fill="var(--red, #da291c)"
        :transform="`translate(${80 + side * v * 5} 0) scale(${side} 1)`"
        d="M39 31Q53 45 48 64L42 62Q46 47 35 36ZM51 22Q70 40 63 68L57 66Q63 42 47 27Z" />
    </g>
  </svg>
</template>

<style scoped>
.poya-icon {
  --pa-ink: var(--ink, #161616);
  --pa-hole: var(--paper, #f6f5f1);
  fill: var(--pa-ink);
}
.paper {
  fill: var(--pa-hole);
}
.reverse {
  --pa-ink: var(--paper, #f6f5f1);
  --pa-hole: var(--ink, #161616);
}
</style>
