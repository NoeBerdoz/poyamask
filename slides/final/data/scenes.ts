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

// Illustrative pair from tests/test_teacher_targets.py:43-48, 76.
// Use "Dr Marie" and "Marie" for the two nested spans in the test.
// These are fixture probabilities, independent of the word illustration below.
export const OVERLAP = { longer: 0.6, shorter: 0.7 }

// The distillation scene's example sentence: a made-up person and address, as on the demo
// slide. Nothing here is real data.
// The bar heights (0 to 1, how sure a model is that a word is personal) are an ILLUSTRATION,
// drawn by hand to show the idea: they are not scores from our models, and the slide prints no
// number for them. Two things are true of the real runs and the drawing keeps them:
//   - the teacher's scores are soft (between 0 and 1), the right answers are 0 or 1
//     (docs/distillation.md:80-94, the loss: teacher character probabilities and gold span
//     labels of zero or one);
//   - the student ends close to the teacher, not equal to it.
// right: the label of the value the word belongs to in the right answers (gold spans), or none.
export type SceneWord = { w: string; right?: string; teacher: number; first: number; learned: number }
export const DISTILL_EXAMPLE: SceneWord[] = [
  { w: 'Write', teacher: 0.05, first: 0.42, learned: 0.08 },
  { w: 'to', teacher: 0.03, first: 0.26, learned: 0.05 },
  { w: 'Marie', right: 'PERSON', teacher: 0.97, first: 0.58, learned: 0.93 },
  { w: 'Dupont,', right: 'PERSON', teacher: 0.94, first: 0.3, learned: 0.9 },
  { w: 'Rue', right: 'ADDRESS', teacher: 0.74, first: 0.16, learned: 0.69 },
  { w: 'Centrale', right: 'ADDRESS', teacher: 0.88, first: 0.44, learned: 0.83 },
  { w: '4', right: 'ADDRESS', teacher: 0.62, first: 0.1, learned: 0.57 },
]

// The first example weight and scale come from data/build.ts INT8_EXAMPLE.
// For the web export, one scale per output column, signed int8 and float compute:
// scripts/onnx/quantize_student.py:24-27, 85-90, 109-114 and docs/browser-detection.md:241, 253, 279.
// The scale uses the column's largest absolute weight (floored at 1e-12).
export const WEB_WEIGHT = { beforeBits: 32, bits: 8, min: -128, max: 127, divisor: 127.5, zero: 0 }

// The timing column in data/latency.ts WEB_REFERENCE is the 95th percentile
// (docs/browser-detection.md:434), with the teacher and student in Chrome.
export const WEB_PERCENTILE = 95
