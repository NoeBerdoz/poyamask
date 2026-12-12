import { DISTILL_RECIPE } from './build'

// Examples for the model chapter. The measured results live in the data files
// for training, distillation and the web release.

// Illustrative row. The age is the example in docs/baselines.md:126.
// The labels follow src/pii_pseudonymizer/teacher_labels.py:13-17.
export const EXAMPLE_ROW = [
  { text: 'Dr', label: 'Title', added: true },
  { text: 'Marie', label: 'First name', added: false },
  { text: 'Dupont', label: 'Last name', added: false },
  { text: '64', label: 'Age', added: true },
]

// GLiNER2 2.1.0, gliner2/models/span/model.py:677-715. Only a matching
// span and type gets a positive target. See also docs/distillation.md:93-94.
export const SPAN_TARGET = { match: 1, other: 0 }

// A first-name exercise using the four fixture probabilities in
// tests/test_teacher_targets.py:43-48, rearranged for this drawing.
// Three separate one-word candidates, so each span supplies the score
// for all its letters. These are not predictions from a run.
const candidates = [
  { teacher: 0.2, initial: 0.6 },
  { teacher: 0.7, initial: 0.2 },
  { teacher: 0.3, initial: 0.7 },
].map((pair, i) => ({
  ...pair,
  word: EXAMPLE_ROW[i].text,
  gold: EXAMPLE_ROW[i].label === 'First name' ? SPAN_TARGET.match : SPAN_TARGET.other,
}))

// docs/distillation.md:84-96 and src/pii_pseudonymizer/student_loss.py:76-88.
// One logit per candidate. Each letter counts once in the soft loss
// and each span once in the label loss. The real model shares weights
// across spans and uses the full text.
const { alpha } = DISTILL_RECIPE
const letters = candidates.reduce((sum, item) => sum + item.word.length, 0)
const sigmoid = (w: number) => 1 / (1 + Math.exp(-w))
const bce = (p: number, y: number) => -y * Math.log(p) - (1 - y) * Math.log1p(-p)
export const DISTILL_EXAMPLE = candidates.map(({ word, teacher, initial, gold }) => {
  const soft = alpha * word.length / letters
  const hard = (1 - alpha) / candidates.length
  const weights = [Math.log(initial / (1 - initial))]
  // Two groups of three updates. The derivative of BCE with respect to
  // the logit is p - target. Scale the step by the number of candidates.
  for (let i = 0; i < 6; i++) {
    const p = sigmoid(weights[i])
    const gradient = soft * (p - teacher) + hard * (p - gold)
    weights.push(weights[i] - candidates.length * gradient)
  }
  return { word, teacher, gold, weights, soft, hard }
})

export function distillFrame(step: number) {
  const scores = DISTILL_EXAMPLE.map(({ teacher, gold, weights, soft, hard }) => {
    const i = Math.min(Math.floor(step), weights.length - 2)
    const weight = weights[i] + (step - i) * (weights[i + 1] - weights[i])
    const student = sigmoid(weight)
    return { student, loss: soft * bce(student, teacher) + hard * bce(student, gold) }
  })
  const loss = scores.reduce((sum, s) => sum + s.loss, 0)
  return { scores, loss: loss.toFixed(2) }
}

// The first example weight and scale come from data/build.ts INT8_EXAMPLE.
// For the web export, one scale per output column, signed int8 and float compute:
// scripts/onnx/quantize_student.py:24-27, 85-90, 109-114 and docs/browser-detection.md:241, 253, 279.
// The scale uses the column's largest absolute weight (floored at 1e-12).
export const WEB_WEIGHT = { beforeBits: 32, bits: 8, min: -128, max: 127, divisor: 127.5, zero: 0 }

// The timing column in data/latency.ts WEB_REFERENCE is the 95th percentile
// (docs/browser-detection.md:434), with the teacher and student in Chrome.
export const WEB_PERCENTILE = 95
