// Examples for the model chapter. The measured results live in the data files
// for training, distillation and the web release.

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

export const SCENE_TEXT = { scores: 'Illustrative word scores' }

// The first example weight and scale come from data/build.ts INT8_EXAMPLE.
// For the web export, one scale per output column, signed int8 and float compute:
// scripts/onnx/quantize_student.py:24-27, 85-90 and docs/browser-detection.md:241, 253, 279.
export const WEB_WEIGHT = { beforeBits: 32, bits: 8, min: -128, max: 127 }

// The timing column in data/latency.ts WEB_REFERENCE is the 95th percentile
// (docs/browser-detection.md:434), with the teacher and student in Chrome.
export const WEB_PERCENTILE = 95
