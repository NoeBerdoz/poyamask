---
eyebrow: Appendix for readers
source: 'Sources: our teacher report, our test results per type of value and our Google Cloud bill, December 2026.'
---

<script setup>
// Every value: data/build.ts (PUBLISHED, TEACHER_V2, FINETUNE_BY_TYPE), data/size.ts
// (O3_TEACHER_BYTES, SIZE_PATH), data/cost.ts (TEACHER_COST) and data/testset.ts (T2_DEV),
// each with its source line.
import { PUBLISHED, TEACHER_V2, FINETUNE_BY_TYPE } from '../data/build'
import { O3_TEACHER_BYTES, SIZE_PATH } from '../data/size'
import { TEACHER_COST } from '../data/cost'
import { T2_DEV } from '../data/testset'
import { pct } from '../data/util'
const MB = (bytes) => `${Math.round(bytes / 1e6).toLocaleString('en-US')} MB`
const ROWS = [
  { what: 'Personal values fully hidden', a: pct(PUBLISHED.t2dev), b: pct(TEACHER_V2.t2dev) },
  { what: 'Swiss AVS numbers (social security)', a: pct(FINETUNE_BY_TYPE.avs.published), b: pct(FINETUNE_BY_TYPE.avs.teacher) },
  { what: 'Titles, such as Dr', a: pct(FINETUNE_BY_TYPE.titles.published), b: pct(FINETUNE_BY_TYPE.titles.teacher) },
  { what: 'Precision: masked text that is personal', a: pct(PUBLISHED.charPrecision), b: pct(TEACHER_V2.charPrecision) },
  { what: 'Size, all files', a: MB(O3_TEACHER_BYTES), b: MB(SIZE_PATH[0].bytes) },
]
</script>

# *Fine-tuning*: the published model learns our kind of text

It knew names, but it missed values that are common in our texts. Fine-tuning keeps what a model knows and trains it further on our examples.

<div class="appx-step ft-step">
  <div class="appx-metrics" style="--cols: 2; --fig-w: 190px">
    <div class="head appx-kicker">Our test set, {{ T2_DEV.values.toLocaleString('en-US') }} values</div>
    <div class="head">Published model</div>
    <div class="head">Our teacher</div>
    <template v-for="r in ROWS" :key="r.what">
      <div class="what">{{ r.what }}</div>
      <div class="fig prior">{{ r.a }}</div>
      <div class="fig">{{ r.b }}</div>
    </template>
  </div>
  <div class="appx-facts">
    <div class="appx-kicker">How we trained it</div>
    <div class="appx-fact">
      <div class="v">{{ TEACHER_V2.rows.toLocaleString('en-US') }} examples</div>
      <div class="k">Sentences, finance documents, {{ TEACHER_V2.tables }} tables and {{ TEACHER_V2.extracts }} document extracts.</div>
    </div>
    <div class="appx-fact">
      <div class="v">{{ TEACHER_V2.minutes }} minutes</div>
      <div class="k">One pass, on one cloud GPU.</div>
    </div>
    <div class="appx-fact">
      <div class="v">About ${{ TEACHER_COST.approxUsd }}</div>
      <div class="k">All our teacher runs on Google Cloud.</div>
    </div>
  </div>
</div>

<style>
.slidev-layout .ft-step {
  grid-template-columns: 1fr 360px;
}
</style>

<!--
Appendix for readers, not presented. It deepens the fine-tuning slide.

If asked
- What is fine-tuning here? We start from the published weights and keep training all of them on our labelled examples. The model keeps its names and addresses, and learns labels it did not have, such as title and age. The encoder learns more slowly than the task heads.
- Why these two types? They show the gap best. The published model has no label for titles, and it found only some Swiss AVS numbers. On the public OpenPII sample it hid 15 percent of titles and 5 percent of ages. Our teacher hid 99.8 and 93.9 percent there.
- Is 51 percent of titles good? No, it is still weak. Titles are short words like Dr or Frau. The regex rules do not cover them.
- Why is the size the same? Fine-tuning changes the values of the weights, not their number. Both are 12 layers. "All files" counts weights, configuration and tokenizer. The ONNX model file alone of our teacher is 1,226 MB, the number on the quantization slide.
- Was the first try better? No. Our first teacher, trained two passes on sentences and finance documents only, hid fewer values than the published model on our test set (80.1 against 88.8 percent). The second one added tables, document extracts and short texts, trained each row only on the types its source marks, and ran one pass. Several changes at once, so we claim no single cause.
- What does 51 minutes count? The training time of the teacher we kept, one pass, from its training record. The $16 is an estimate for every teacher run on Google Cloud, from November 22 to December 2, before credits, between $11.96 and $21.53. Education credits paid it.
- Our test set: 100 texts we wrote with made-up data (prompts, e-mails, PDF, DOCX and CSV extracts), 1,080 values. We also used it during development, so its scores are a little optimistic.

Sources (internal names)
- Values fully hidden and precision on T2-dev: published 959/1,080 and 12,064/13,072, teacher v2 run 2 991/1,080 and 12,417/12,990 (docs/distillation.md:446-448, docs/teacher.md:52; data/build.ts PUBLISHED, TEACHER_V2).
- AVS and titles on T2-dev: results/recall_per_type.csv lines 303, 326, 1830 and 1853 (published 47/84 and 6/43, teacher v2 84/84 and 22/43; data/build.ts FINETUNE_BY_TYPE).
- Sizes: params.yaml:185 (published, 1,244,444,426 bytes) and docs/distillation.md:517 (teacher v2 fp32 folder, 1,244,445,146 bytes); data/size.ts.
- Training: docs/teacher.md:7-9 (50,000 rows: 45,000 kept, 3,000 tables, 1,500 extracts, 500 short prose; one epoch), models/teacher-v2/training.json:52 (3,039 s on one L4). Cost: data/cost.ts TEACHER_COST, billing export queried December 12.
- T1 titles and ages: results/recall_per_type.csv lines 181, 198, 1811 and 1828 (data/build.ts WHY_FINETUNE, TEACHER_V2). Teacher v1: docs/teacher.md:241.
-->
