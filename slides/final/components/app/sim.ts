// The script of the simulated web app on the demo slide (pages/02-demo.md, <AppDemo />).
//
// What the user types and what the cloud model answers are made up, with the person and the AVS
// number used on the workflow slide. The app is drawn as an illustration of the real one, the
// page that https://poyamask.web.app serves (src/pii_pseudonymizer/web/, with
// web/live/browser-api.js): the prompt, the answer, the values and their placeholders are what
// the real app shows for this prompt; most other interface text is drawn as lines.
//
// The replay shows no masking time, CPU or memory figure: we have no browser measurement of the
// model file the site serves (results/browser/browser-latency.json timed an earlier prototype
// file, student-int8.onnx, cf2c7bcb..., not the weight-only file of web/browser/src/approved.js).

// ---------- the prompt and the answer ----------

export type Val = { text: string; ph: string; type: string; by: 'model' | 'rule' }
export type Part = { t?: string; v?: Val }

// The name is found by our student; the AVS number by a rule with its checksum
// (src/pii_pseudonymizer/rules.py, ported to web/browser/src/rules.js), so the masking panel
// marks it "rule", as the real app does. On 9 December 2026 the real web app found both values,
// the name by the model and the number by a rule (the backup still, public/web-restored.png).
export const PERSON: Val = { text: 'Marie Dupont', ph: '<PERSON_1>', type: 'PERSON', by: 'model' }
export const AVS: Val = { text: '756.1234.5678.97', ph: '<AVS_1>', type: 'AVS', by: 'rule' }
export const VALUES = [PERSON, AVS]

export const PROMPT: Part[] = [{ t: 'Write a contract reminder to ' }, { v: PERSON }, { t: ', AVS ' }, { v: AVS }, { t: '.' }]
export const ANSWER: Part[] = [{ t: 'Dear ' }, { v: PERSON }, { t: ', please sign and return your contract (AVS ' }, { v: AVS }, { t: ').' }]

export const PROMPT_TEXT = PROMPT.map((p) => p.t ?? p.v!.text).join('')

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
