// The two build scenes (pages/05a-distill-scene.md and pages/05b-quantize-scene.md): what the
// pictures need that the other data files do not hold. Every measured number of those slides
// comes from data/distillation.ts, data/size.ts and data/build.ts, each with its source line.

// The distillation scene's example sentence: a made-up person and address, as on the recap and
// workflow slides. Nothing here is real data.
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

// The quantization scene: what one weight takes before and after int8. A 32-bit float takes
// 4 bytes and an int8 value 1 byte (that is what the names mean). "Most weights": the linear
// weights and the word embedding go to int8, while biases, norms and the relative-position
// weights stay in floating point (docs/distillation.md:890-895).
export const WEIGHT_BYTES = { fp32: 4, int8: 1 }

// Labels the pictures must show, so the drawn parts never read as measurements.
//   scores    next to the distillation bars, visible on every click (the bars are drawn by hand);
//             scoresShort is what fits today in the bars' top label without touching a bar
//   unit      the distillation counter counts training examples, not sentences: the 50,000
//             rows include tables and document extracts (docs/teacher.md:7), over two epochs
//   example   the workflow's example test text while the weaker model and our student are
//             tested: the prompt and the two predictions are made up, only the totals are logged
export const SCENE_TEXT = { scores: 'Illustrative word scores', scoresShort: 'Illustrative', unit: 'examples', example: 'Illustrative example' }
