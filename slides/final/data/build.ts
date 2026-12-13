// How we built the model: the three build slides (fine-tune, distill,
// quantize). Sizes and T2-dev counts not repeated here come from data/size.ts and
// data/distillation.ts. T2-dev counts are exact strict recall on our development set
// (1,080 personal values in 100 texts, data/testset.ts), model alone.
import type { Count } from './util'

// GLiNER2-PII as published, the model we started from. 12 layers.
// Size: params.yaml:185 teacher_size_bytes 1244444426 (data/size.ts O3_TEACHER_BYTES).
// T2-dev: docs/teacher.md:241 "T2-dev (1,080) | 88.80 % (959)"; docs/teacher.md:52 "959/1,080".
// What it lacks: docs/baselines.md:126, the model card has no label for titles, ages, sex,
// gender and times.
// Character precision on T2-dev, model alone (the same value as data/distillation.ts
// PRECISION_FLOOR): docs/distillation.md:446 "Published GLiNER2-PII | 0.50 | ... |
// 959/1,080 (88.8%) | 12,064/13,072 (92.3%)".
export const PUBLISHED = {
  name: 'GLiNER2-PII',
  layers: 12,
  t2dev: { n: 959, of: 1080 } as Count,
  charPrecision: { n: 12_064, of: 13_072 } as Count,
}

// Why we fine-tuned (slide "We fine-tuned the teacher"). The published model misses values we
// must protect, and distillation needs a teacher stronger than the published model.
export const WHY_FINETUNE = {
  // Published model alone on the T1 OpenPII-1M sample: results/recall_per_type.csv:198
  // "gliner2,t1-openpii-1m,TITLE,461,67" (14.5 %) and :181 "gliner2,t1-openpii-1m,AGE,379,19"
  // (5.0 %); docs/baselines.md:69-70 rounds them to 15 % and 5 %, and :126 says why: "The model
  // card has no label for them, so the model does not look for them".
  titles: { n: 67, of: 461 } as Count,
  ages: { n: 19, of: 379 } as Count,
  sample: 'T1 OpenPII-1M',
  // T1-Swiss, all entity types, published model alone:
  // docs/baselines.md:179 "Swiss, all gold types | gliner2 | 4,393 / 5,614 | 78.25 %";
  // teacher v2: docs/teacher.md:55 "Swiss-set strict recall | 5,122/5,614".
  swissPublished: { n: 4393, of: 5614 } as Count,
  swissTeacherV2: { n: 5122, of: 5614 } as Count,
  // docs/smart-goals.md:13 "We fine-tune a teacher, distill it into a small student, quantize the
  // student": the fine-tuned teacher gives the student better training targets (its
  // per-character, per-label probabilities, mixed half and half with the gold labels,
  // docs/distillation.md "Promoted teacher targets" and "Loss").
}

// Step 1, fine-tuning the teacher.
export const TEACHER_V1 = {
  // docs/teacher.md:213: trained 2026-11-28 by cloud_training --full (a Vertex AI custom job),
  // MLflow run dae301b6953445f3b756dccfa1995ba6, 50,000 rows, 2 epochs, 12,359 updates in 2 h 39.
  // The GPU: docs/cloud-training.md:202-207, one NVIDIA T4, 165.4 min running time.
  gpu: 'T4',
  time: '2 h 39',
  rows: '50,000',
  epochs: 2,
  mlflowRun: 'dae301b6',
  // docs/teacher.md:241 "80.09 % (865)"
  t2dev: { n: 865, of: 1080 } as Count,
  // The data: docs/teacher.md:143-144 "OpenPII-1M | train | 40,000" (short sentences) and
  // "Gretel | train | 10,000" (finance documents); docs/teacher.md:253 "Our rows are sentences
  // (OpenPII-1M) and financial documents (Gretel)".
  openPii: '40,000',
  gretel: '10,000',
}

// What was wrong with v1, measured on T2-dev (docs/teacher.md "Why the teacher is below
// GLiNER2-PII on T2-dev", lines 249 to 264). The fine-tuning slide shows the plain version.
export const V1_WRONG = {
  // :251 "The teacher misses 165 entities that GLiNER2-PII finds"; :253 "74 of the 165 lost
  // entities are in the CSV files of T2" ("No tables in training").
  lost: 165,
  gained: 71, // docs/teacher.md:251, 959 - 165 + 71 = 865.
  lostInTables: 74,
  // :254 "None of the 35,424 OpenPII-1M dates of the subset has the dd.mm.yyyy form" ("No Swiss
  // dates in training"); :255 121 CH or LI IBANs in 50,000 rows ("Few Swiss IBANs").
  swissIbans: 121,
  // :264 "For teacher v1, to_example gave every training row all 35 labels of TARGETS, with an
  // empty list for each absent type. In GLiNER2 an empty list trains a negative": each row said
  // "none here" for the types its dataset never marks. v2 keeps only the row's own labels
  // (docs/teacher.md:9 "source-aware supervision").
  // :251 "the longer the training, the more the teacher forgets what GLiNER2-PII already did well".
}
export const TEACHER_V2 = {
  // docs/teacher.md:7 and models/teacher-v2/training.json:29, 50,000 rows in the subset.
  rows: 50_000,
  // docs/distillation.md:448, teacher v2 run 2 on T2-dev, model alone.
  charPrecision: { n: 12_417, of: 12_990 } as Count,
  // T1 OpenPII-1M, same sample as WHY_FINETUNE. results/recall_per_type.csv
  // lines 1811 and 1828, teacher-v2-fp32, archive 425c8d1a.
  ages: { n: 356, of: 379 } as Count,
  titles: { n: 460, of: 461 } as Count,
  // models/teacher-v2/training.json:38 "machine": "l4" (one NVIDIA L4, Vertex AI custom job)
  gpu: 'L4',
  // docs/teacher.md:7: the 50,000-row subset kept 45,000 rows and replaced 5,000 with 3,000
  // tables, 1,500 extracts and 500 short prose examples; tracked by
  // data/train/teacher-v2-aug.jsonl.dvc. docs/teacher.md:9: one epoch.
  tables: '3,000',
  extracts: '1,500',
  prose: '500',
  replaced: '5,000',
  epochs: 1,
  // docs/teacher.md:9: source-aware supervision (each row trains only the labels its source
  // annotates, :264), one epoch with linear learning-rate decay. docs/teacher.md:3 and :18: the
  // operating point is POLICY31 (31 of the 35 labels) at a cutoff of 0.40. Several changes at
  // once, so the slide claims no single cause.
  labels: 31,
  cutoff: '0.40',
  // docs/teacher.md:52 "T2-dev strict recall | 991/1,080"
  t2dev: { n: 991, of: 1080 } as Count,
  // models/teacher-v2/training.json:52 "train_seconds": 3039.146..., 50.7 minutes of training
  // for the one pass over the 50,000 rows (setup and evaluation not counted).
  minutes: '51',
}

// What the published model missed in our own texts, and what fine-tuning changed, for the
// appendix fine-tuning slide. T2-dev, model alone, exact strict recall per type, from
// results/recall_per_type.csv: line 303 "gliner2,t2-dev,AVS,84,47" and line 326
// "gliner2,t2-dev,title,43,6" (published, fp32); line 1830 "teacher-v2-fp32,t2-dev,AVS,84,84"
// and line 1853 "teacher-v2-fp32,t2-dev,title,43,22" (our teacher, fp32, archive 425c8d1a,
// the same rows as TEACHER_V2.ages and .titles). The per-type rows of each model add up to its
// T2-dev total, 959 and 991 of 1,080.
export const FINETUNE_BY_TYPE = {
  avs: { published: { n: 47, of: 84 } as Count, teacher: { n: 84, of: 84 } as Count },
  titles: { published: { n: 6, of: 43 } as Count, teacher: { n: 22, of: 43 } as Count },
}
// docs/teacher.md:195: the training worker checks the subset MD5 and logs the recipe, learning
// rates, subset hash, row count, epochs, machine and scheduling to MLflow and training.json.
// docs/architecture.md:74: MLflow tracks each run, parameters, metrics and artifacts.

// Fully hidden values in T2-dev tables, model alone. Published and first attempt:
// results/teacher-v2/diagnosis-swiss/breakdown.json:5272-5288 (csv, gold,
// published-0.50 and teacher-0.50). Revised teacher:
// results/teacher-v2/stage2-v2-run2/v2-promotion.md:67, CSV model.
export const TABLE_VALUES = { of: 216, published: 200, first: 137, revised: 189 }

// Step 2, distillation.
export const DISTILL = {
  // docs/distillation.md:9: the student keeps 6 of the teacher's 12 encoder layers.
  layers: 6,
  // docs/distillation.md:36-38: the student and its control train on the same 50,000 rows
  // (data/train/teacher-v2-aug.jsonl); the teacher's scores are cached in
  // data/train/teacher-v2-targets.sqlite, versioned with DVC (docs/cloud-training.md:271-272).
  rows: '50,000',
  // docs/distillation.md:86-87: loss = alpha x (match the teacher's character scores) +
  // (1 - alpha) x (match the gold labels). Alpha 0.7 (docs/distillation.md:370) was the
  // teacher-v1 screens. The teacher-v2 screens locked student-first-full-a5 (docs/distillation.md:391-414,
  // table "Screens using teacher v2") and the full run used alpha 0.5 (params.yaml:148).
  // docs/distillation.md:96-97: alpha 0 for the gold-only control, same start, data and steps.
  alpha: 0.5,
  // docs/distillation.md:418-428: both full runs completed on their first placement, an L4 Spot
  // worker in us-central1; 2 epochs; distilled 3,694.1 s (61.6 min), control 3,540.9 s (59.0 min).
  gpu: 'Spot L4',
  minutes: '61.6',
  controlMinutes: '59.0',
  epochs: 2,
  // docs/distillation.md:320 and 393-407. All eight screens using teacher v2 completed.
  screens: 8,
}

// The distillation recipe we used, for the theory on the distillation slide and the appendix.
// Delivered student: params.yaml:142-149 (delivery: init first, vocabulary full, alpha 0.5,
// ptq-int8, threshold 0.40), locked as student-first-full-a5 (docs/distillation.md:400).
export const DISTILL_RECIPE = {
  // docs/distillation.md:84-88, the loss:
  //   L = alpha * BCE(student character probabilities, teacher character probabilities)
  //     + (1 - alpha) * BCE(student span probabilities, gold span labels)
  // BCE, binary cross-entropy: each label is its own yes-or-no score. No temperature and no KL
  // divergence: the teacher's targets are already probabilities (docs/distillation.md:46-48).
  loss: 'BCE',
  // docs/distillation.md:46-48: a float32 probability per character and per label, the
  // maximum sigmoid score over the teacher's spans of that label covering the character
  soft: 'a probability for every character and every label',
  // docs/distillation.md:93-94: gold targets of zero or one
  gold: '0 or 1',
  // params.yaml:148 (delivery alpha 0.5); docs/distillation.md:96-98: alpha 0 for the control
  alpha: 0.5,
  controlAlpha: 0,
  // docs/distillation.md:125-126: the teacher is v2 run 2 (POLICY31 at 0.40)
  teacher: 'teacher v2',
  // docs/distillation.md:18 and 128, params.yaml:146: init "first" copies the teacher's layers
  // 0 to 5 as the student's starting weights
  init: "the teacher's layers 0 to 5",
  // docs/distillation.md:22 and 129, params.yaml:147: the full kept-token list, 82,857 of the
  // teacher's 250,112 tokens
  vocabulary: '82,857',
  vocabularyFull: '250,112',
}

// How int8 works in our files (PTQ, dynamic): src/pii_pseudonymizer/quantization.py:182-185
// (quantize_dynamic with default_dynamic_qconfig for nn.Linear and
// float_qparams_weight_only_qconfig for the word embedding), the same scheme as the QAT run
// simulated (docs/distillation.md:906-914):
//   - linear weights: signed int8, symmetric, one scale per matrix (per tensor), zero point 0.
//     PyTorch's observer, which src/pii_pseudonymizer/student_qat.py:22-28 reproduces (and
//     tests/test_student_qat.py:22-30 checks against PTQ): scale = max(max|w| / 127.5, float32
//     epsilon), integer = clamp(round(w / scale), -128, 127), weight ~ scale x integer;
//   - the inputs of those layers: unsigned int8, scaled on the fly for each input while the
//     model runs (dynamic), so no calibration set for them; the detection cutoff of each PTQ
//     export was calibrated separately on validation data (docs/distillation.md:430-436);
//   - the word table: unsigned int8 with its own scale and zero point for each row (affine, not
//     the symmetric rule above);
//   - the six feed-forward output projections keep float activations (their weights stay int8):
//     one outlier would set the scale of the whole input (docs/baselines.md:151,
//     src/pii_pseudonymizer/quantize_gliner2.py:30, docs/distillation.md:908-909);
//   - biases, norms and relative-position weights stay in floating point (docs/distillation.md:910-911).
// Illustrative weights for the appendix, with a chosen scale of 0.01.
// The web slide uses the first weight only. Its example column maximum
// follows from scale × 127.5 (scripts/onnx/quantize_student.py:85-90).
export const INT8_EXAMPLE = {
  weights: [0.823, -0.314, 0.052, -1.27],
  scale: 0.01,
}

// The feed-forward output projections that keep float inputs in the int8 files (one per
// layer of the student): docs/baselines.md:151, src/pii_pseudonymizer/quantize_gliner2.py:30,
// docs/distillation.md:908-909; the six `output.dense` projections of the browser file,
// docs/browser-detection.md, "Step 7: the variant, chosen on validation and frozen".
export const INT8_FLOAT_INPUT_LAYERS = 6

// Step 3, quantization. int8 after training (PTQ): most weights in 1 byte instead of 4, with
// the int8 CPU loader (docs/distillation.md:895-899). Sizes: data/size.ts. Counts:
// data/distillation.ts (DISTILLED.int8 954, CONTROL.int8 895, QAT_INT8 936).
// The same int8 file on different cloud CPUs: 951 to 958 (data/champion.ts CLOUD_RANGE), so the
// release gate scores the champion in the same job, on the same machine, since
// NoeBerdoz/poyamask#154 (docs/distillation.md:218-234).
