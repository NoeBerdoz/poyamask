// A single playhead keeps the animal, its caption and the example in step.
// At rest beat = the click number. During a click it travels to the next integer.
import { computed } from 'vue'
import { linear, useBeats, type Seg } from '../lib/beats'

export function useJourney(durations: number[]) {
  const beats: Record<number, Seg[]> = {}
  durations.forEach((dur, i) => {
    beats[i + 1] = [{ k: 'beat', to: i + 1, at: 0, dur, ease: linear }]
  })
  const { ch, fade } = useBeats({ target: beat => ({ beat }), beats })
  return { beat: computed(() => ch.beat), fade }
}

export const part = (t: number, start: number, end: number) =>
  Math.max(0, Math.min(1, (t - start) / (end - start)))

export const show = (opacity: number) => ({
  opacity,
  visibility: opacity > 0 ? 'visible' as const : 'hidden' as const,
})

export const rise = (v: number) => ({ ...show(v), transform: `translateY(${12 * (1 - v)}px)` })

// Match the four walking stances in cow-shape, with a small lift between footfalls.
export function walk(distance: number, atRest: boolean) {
  if (atRest) return { stance: 4, lift: 0 }
  const stride = Math.abs(distance) / 42
  return { stance: Math.floor(stride) % 4, lift: 1.3 * Math.abs(Math.sin(Math.PI * stride)) }
}
