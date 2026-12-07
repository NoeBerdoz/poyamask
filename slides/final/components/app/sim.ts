// The script of the simulated app on the live demo slide (pages/02-demo.md, <AppDemo />).
//
// What the user types and what the cloud model answers are made up, with the person and the AVS
// number used on the workflow slide. The app is drawn as an illustration of the real one
// (src/pii_pseudonymizer/web/): the prompt, the answer, the values and their placeholders are what
// the real app shows for this prompt; most other interface text is drawn as lines.
//
// One clock drives the run: app time in seconds, tweened by the clicks. The install steps, the
// download figures and the CPU and memory curves are read from it. The real numbers (archive
// size, masking time, memory at rest) come from data/app.ts. The CPU curve and the memory curve
// between its measured points are an illustration, not a measurement: the notes say so.
import { ARCHIVE_BYTES, RSS_AFTER_PROMPT_BYTES, RSS_EMPTY_BYTES, RSS_LOADED_BYTES } from '../../data/app'

// ---------- the prompt and the answer ----------

export type Val = { text: string; ph: string; type: string; by: 'model' | 'rule' }
export type Part = { t?: string; v?: Val }

// The name is found by our student; the AVS number by a rule with its checksum
// (src/pii_pseudonymizer/rules.py), so the masking panel marks it "rule", as the real app does.
export const PERSON: Val = { text: 'Marie Dupont', ph: '<PERSON_1>', type: 'PERSON', by: 'model' }
export const AVS: Val = { text: '756.1234.5678.97', ph: '<AVS_1>', type: 'AVS', by: 'rule' }
export const VALUES = [PERSON, AVS]

export const PROMPT: Part[] = [{ t: 'Write a contract reminder to ' }, { v: PERSON }, { t: ', AVS ' }, { v: AVS }, { t: '.' }]
export const ANSWER: Part[] = [{ t: 'Dear ' }, { v: PERSON }, { t: ', please sign and return your contract (AVS ' }, { v: AVS }, { t: ').' }]

export const PROMPT_TEXT = PROMPT.map((p) => p.t ?? p.v!.text).join('')

// ---------- the model ----------

export const ARCHIVE_MB = ARCHIVE_BYTES / 1e6

// ---------- the clock (app seconds) ----------

// The download runs in real time (AppDemo.vue tweens these 1.5 app seconds over 1.5 s); the
// other steps are shortened.
export const T = {
  dlEnd: 1.5, // download done
  verifyEnd: 2.3, // archive checked against the approved SHA-256
  extractEnd: 3.0,
  ready: 5.2, // model loaded and installed
  installed: 6.1, // end of click 1
  typed: 12.0, // end of typing, Send
  checked: 12.65, // the model has read the text (the CPU is busy from Send to here)
  detected: 12.5, // end of click 2, while the CPU is still busy
  waiting: 14.5, // end of click 3
  done: 17.5, // end of click 4
}

// The install step the app is on: 0 offer, 1 download, 2 verify, 3 extract, 4 load, 5 installed
export function stepAt(t: number, started: boolean) {
  if (!started) return 0
  if (t < T.dlEnd) return 1
  if (t < T.verifyEnd) return 2
  if (t < T.extractEnd) return 3
  if (t < T.ready) return 4
  return 5
}

// ---------- illustration: CPU and memory ----------

// The app polls every 500 ms, so its figures change in steps of half a second.
const POLL = 0.5
const noise = (k: number) => {
  const s = Math.sin(k * 12.9898 + 78.233) * 43758.5453
  return s - Math.floor(s) - 0.5
}

export function receivedAt(t: number) {
  return Math.min(ARCHIVE_MB, Math.max(0, (t / T.dlEnd) * ARCHIVE_MB))
}

type Key = [number, number]
// CPU of the app's process, in % of the whole CPU (the app divides by the number of cores).
// Plausible shapes for a laptop with 8 threads: quiet, a little while it downloads, one core
// while it checks and unpacks the file, more while it loads the model, about half while the
// model reads the text (4 threads), quiet again while it waits for the cloud.
const CPU: Key[] = [
  [-60, 1], [0, 1], [0.1, 4], [1.5, 5], [1.6, 12], [2.95, 12], [3.1, 14], [3.4, 31], [5.0, 36], [5.3, 4],
  [6.1, 1], [12.0, 1], [12.05, 44], [12.65, 49], [12.8, 3], [13.3, 1], [15.7, 1], [15.8, 6], [16.2, 1], [40, 1],
]
// Memory of the app's process, in GB as the app writes it (bytes / 1024 ** 3). The three levels
// are measured (data/app.ts): no model, the student loaded, after one prompt. Each click ends on
// one of them, so the figure at rest is always a measured one; only the ramps between them are
// drawn. The model loads from T.extractEnd to T.ready; the prompt is read from T.typed.
const GIB = 1024 ** 3
const RAM: Key[] = [
  [-60, RSS_EMPTY_BYTES / GIB], [T.extractEnd, RSS_EMPTY_BYTES / GIB], [4.4, (0.85 * RSS_LOADED_BYTES) / GIB],
  [T.ready, RSS_LOADED_BYTES / GIB], [12.05, RSS_LOADED_BYTES / GIB], [12.4, RSS_AFTER_PROMPT_BYTES / GIB],
  [40, RSS_AFTER_PROMPT_BYTES / GIB],
]

function interp(keys: Key[], t: number) {
  if (t <= keys[0][0]) return keys[0][1]
  for (let i = 1; i < keys.length; i++) {
    const [t1, v1] = keys[i]
    if (t <= t1) {
      const [t0, v0] = keys[i - 1]
      return v0 + ((v1 - v0) * (t - t0)) / (t1 - t0)
    }
  }
  return keys[keys.length - 1][1]
}

// One poll of each figure. CPU wobbles a little with its level; memory keeps its measured level.
export function cpuSample(k: number) {
  const v = interp(CPU, k * POLL)
  return Math.max(0, Math.min(100, v + noise(k) * (0.8 + v * 0.08)))
}
export function ramSample(k: number) {
  return interp(RAM, k * POLL)
}

// The sparkline of the last 30 s at time t, in the app's own drawing (web/app.js, spark): a
// 100 x 30 box, the value scaled to the box's max. The last point is the poll in progress, so
// the line scrolls smoothly as the clock runs.
const WINDOW = 30
export function spark(sample: (k: number) => number, t: number, max: number) {
  const k1 = Math.floor(t / POLL)
  const k0 = Math.floor((t - WINDOW) / POLL)
  const pts: [number, number][] = []
  for (let k = k0; k <= k1; k++) pts.push([k * POLL, sample(k)])
  const frac = t / POLL - k1
  pts.push([t, sample(k1) + (sample(k1 + 1) - sample(k1)) * frac])
  const xy = pts.map(([pt, v]) => {
    const x = ((pt - (t - WINDOW)) / WINDOW) * 100
    const y = 30 - (Math.min(max, v) / max) * 28 - 1
    return `${Math.max(0, x).toFixed(2)} ${y.toFixed(2)}`
  })
  const line = 'M' + xy.join('L')
  return { line, area: line + 'L100 30L0 30Z' }
}
export const ramNow = (t: number) => ramSample(Math.floor(t / POLL))

// ---------- motion helpers ----------

export const clamp01 = (x: number) => Math.max(0, Math.min(1, x))

/** Item i of n runs its own 0 to 1 inside a channel's 0 to 1, each a little after the last. */
export function stagger(p: number, i: number, n: number, spread = 0.45) {
  const lag = n > 1 ? spread / (n - 1) : 0
  const len = 1 - lag * (n - 1)
  return clamp01((p - i * lag) / len)
}

/** A station-board flip from one face to the other: the first face folds away, the second unfolds. */
export function flip(p: number) {
  const outEnd = 0.42
  const inStart = 0.36
  const a = clamp01(p / outEnd)
  const b = clamp01((p - inStart) / (1 - inStart))
  const easeOut = 1 - Math.pow(1 - b, 3)
  // at rest a face has no transform at all, so its text stays crisp on screen and in the PDF
  return {
    from: { transform: p <= 0 ? 'none' : `rotateX(${(a * a * 90).toFixed(1)}deg)`, opacity: p >= outEnd ? 0 : 1 },
    to: { transform: p >= 1 ? 'none' : `rotateX(${(-90 + easeOut * 90).toFixed(1)}deg)`, opacity: p > inStart ? 1 : 0 },
  }
}

/** ink to red, for a value the model has just found */
export function inkToRed(f: number) {
  const mix = (a: number, b: number) => Math.round(a + (b - a) * f)
  return `rgb(${mix(22, 218)}, ${mix(22, 41)}, ${mix(22, 28)})`
}
