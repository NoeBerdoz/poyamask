// Poyamask group report.
// Build from the repository root with:
//   typst compile --font-path report/fonts report/main.typ report/main.pdf
// The numbers come from docs/final-results.md and the files it links. The data/ files name their sources.

#import "theme/poyamask-report.typ": *

#show: report.with(
  title: [What compression costs in protection],
  subtitle: [An on-device PII pseudonymizer for cloud LLM users in Switzerland],
  kind: [Group report],
  authors: ("Noé Berdoz", "Nicolas Hertling", "Raul Santos Barreira", "Michael Strefeler"),
  affiliation: [MSE HES-SO, Lausanne],
  course: [TSM\_MachLeData, Machine Learning and Data in Operation],
  date: [December 2026],
  repository: [github.com/NoeBerdoz/poyamask],
  cover: "band",
  wide: "tables",
  short-title: [What compression costs in protection],
  abstract: [
    Prompts and documents sent to cloud large language models (LLMs) often hold personally identifiable information (PII) such as names, social security numbers and bank accounts. Masking them on the device keeps them off the cloud, but a CPU-sized detector may miss more values than a large model. We study what compression costs in personal data protection when sensitive spans are replaced locally with placeholders before a cloud LLM call and restored in the reply. Starting from GLiNER2-PII, a 1.24 GB multilingual personal data detector, we fine-tuned a teacher on multilingual and Swiss-format texts, distilled a six-layer student with a pruned vocabulary, and quantized it to 8-bit integers. The 154.2 MB student is 8.07 times smaller than the teacher and 1.71 times faster at the 95th percentile on a reference laptop CPU, passing our compression goal. On our final test set, it protected 905 of 1,121 values against 951 for the published model, and 17 of 20 prompts stayed correctly answered with placeholders, below our 90% target. To put this model to use, we built Poyamask, a local pseudonymizer pairing it with regular expressions on laptops and browsers behind a gated cloud MLOps pipeline. The system met our application safety and MLOps goals.
  ],
  keywords: ("PII", "pseudonymization", "knowledge distillation", "quantization", "MLOps"),
)

// Chart data loaded from CSV files in data/.
#let curve = csv("data/compression-curve.csv", row-type: dictionary)
#let curve-refs = csv("data/curve-references.csv", row-type: dictionary)
#let final = csv("data/t2-final-protected.csv", row-type: dictionary)
#let teacher-tables = csv("data/teacher-tables.csv", row-type: dictionary)
#let int8-policies = csv("data/int8-policies.csv", row-type: dictionary)
#let spy = csv("data/spy-recall.csv", row-type: dictionary)
#let errors-type = csv("data/final-errors-type.csv", row-type: dictionary)
#let errors-split = csv("data/final-errors-split.csv", row-type: dictionary)

#let mb(row) = float(row.size_bytes) / 1e6
#let recall(row) = 100 * float(row.protected) / float(row.entities)
#let ref-row(name) = curve-refs.find(r => r.reference == name)

= Introduction

Users who draft messages or analyze documents with cloud LLMs routinely paste personally identifiable information (PII) such as names, social security numbers and bank details into prompts, placing those values outside their control. Keeping them off the cloud means masking them on the device while leaving the prompt usable.

To do this, the method we study inspects prompts and attached files before transmission, detects personal values locally, and replaces each with a typed placeholder. For example, with a name and a Swiss AVS social security number, "Write a one-line reminder to #pii[Marie Dupont], AVS #pii[756.1234.5678.97], to sign her contract" leaves the device as "Write a one-line reminder to #chip[PERSON_1], AVS #chip[AVS_1], to sign her contract". The cloud LLM answers using placeholders, and the local client restores the real values (@fig-prompt-trip).

#figure(
  placement: none,
  align(center, image("figures/prompt-trip.svg", width: 100%)),
  caption: [Sequence diagram of one message sent to a cloud LLM with local pseudonymization.],
) <fig-prompt-trip>

#colbreak()

Because the local client maps each placeholder back to its original value, the data stay linked to a person. Under the General Data Protection Regulation (GDPR), we call this pseudonymization rather than anonymization.#footnote[Article 4(5) defines pseudonymization as processing after which personal data can no longer be attributed to a person without additional information kept separately, and Recital 26 states that such data remain personal data @gdpr. Here the mapping table is that information and never leaves the device. In Switzerland, Article 5(a) of the Federal Act on Data Protection (FADP) likewise covers any information relating to an identifiable natural person @fadp.]

Local pseudonymization creates a trade-off between model size, speed and protection. Our advanced topic, model optimization, tackles it through fine-tuning, knowledge distillation and 8-bit quantization. Our research question is: "How small and fast can a personal data detector become on a regular CPU while keeping leaks low on multilingual Swiss texts?"

To evaluate that detector end to end, we built Poyamask, a local application for laptops and browsers. We made the research question measurable by freezing five SMART goals on 16 November 2026 before training, so we could not change the targets after seeing the results:

// The five goals stay together in one column.
#block(breakable: false, above: 0.9em)[
  #set list(marker: none, indent: 0pt, body-indent: 0pt, spacing: 0.5em)
  - *SMART goal 1 (protection)* requires the student alone to retain at least 95% of the fine-tuned teacher's recall and match published GLiNER2-PII on the public benchmark and our final test set, and reach 99% pooled Swiss-identifier recall with regular expressions.
  - *SMART goal 2 (utility)* requires at least 90% paired utility on 20 frozen prompts, and character precision on our final test set at least equal to published GLiNER2-PII so a model cannot protect everything by masking everything.
  - *SMART goal 3 (compression)* requires the student to be at least 8 times smaller in exact bytes and 1.5 times faster at 95th-percentile (p95) latency on a reference laptop CPU than the 32-bit floating-point (float32) teacher.
  - *SMART goal 4 (application safety)* requires zero leaks added by the application, 100% restoration of intact placeholders, and zero requests sent on detector failure.
  - *SMART goal 5 (MLOps)* requires zero installed model versions without a passing gate record, plus an alert when masking slows down.
]

#pagebreak()
= State of the Art

Placing a pseudonymizer between a user and a cloud LLM is an active area in both research and software. Hide and Seek @has hides private entities in a prompt before transmission and uses a small local model to restore them in the reply, evaluating privacy and task accuracy on translation and classification. PrivAiTe @privaite applies the same pattern in open-source software, replacing personal data with placeholders that it restores on return and removing secrets before requests reach an LLM API.

In industry, Proton announced Lumo Code and the Lumo API @proton2026 on 10 December 2026. Its optional privacy mode replaces e-mail addresses, phone numbers, card numbers, API keys and user-chosen terms with placeholders before a request leaves the computer, restores them in the reply, and offers an optional local model to find names and places. As a company announcement, the post gives no detection method and no accuracy figures, but it shows that on-device prompt pseudonymization is a current industry use case.

Local pseudonymizers depend on personal data detectors. Microsoft Presidio @presidio combines pattern recognizers with language-specific spaCy models in a pluggable service. Two recent open-weight neural models address the task directly. OpenAI Privacy Filter @privacyfilter is a bidirectional token-classification model with 1.5 billion total parameters and 50 million active per token, using constrained Viterbi decoding for local data minimization. Published GLiNER2-PII @gliner2pii is a multilingual span-based detector built on GLiNER2 @gliner2.

None of these works measures what compressing a multilingual span detector through fine-tuning, distillation and 8-bit quantization costs in strict recall and LLM utility on Swiss multilingual prompts and office files, on a laptop CPU and in a web browser. Poyamask measures that trade-off step by step, combining Swiss regular expressions with a compressed model derived from GLiNER2-PII.

= Data and Evaluation Methodology

Public datasets do not match our target use case on their own. Scanning OpenPII-1M @openpii1m, Gretel synthetic finance documents @gretel2024 and two other public corpora found zero labelled Swiss IBANs and roughly 90% invalid check digits among OpenPII-1M's AVS-like strings, along with no text extracted from office files or bilingual user prompts. We therefore combine public data with our own Swiss benchmark (@tab-datasets), which also records each dataset's code in the repository.

#figure(
  placement: bottom,
  scope: "parent",
  table(
    columns: (1.2fr, auto, auto, auto, 1.8fr),
    align: (left, left, right, right, left),
    table.header[Report name][Code][Texts][Entities][Composition and role],
    [Our training data], [-], [50,000], [-], [OpenPII-1M and Gretel rows plus Swiss IDs and 5,000 tables, extracts and prose (teacher v2 and students)],
    [The public benchmark], [#mono("T1")], [1,000], [7,275], [OpenPII-1M validation split (seed 42, 250 per language, never trained on)],
    [Our validation set], [#mono("T2-dev")], [100], [1,080], [Half of our 200 Swiss snippets (60 planted, 40 realistic), pinned for tuning and release checks],
    [Our final test set], [#mono("T2-final")], [100], [1,121], [Held-out half (85 AVS, 74 IBAN, 107 phone), locked until the final run of 7 December 2026],
  ),
  caption: [Datasets used for training, development and final evaluation.],
) <tab-datasets>

We authored 200 synthetic snippets across French, German, Italian and English covering prompts, e-mails, CSV tables, plain text and PDF or DOCX files processed by the application's own text extractor so character offsets match runtime input. They come from 120 units, namely 80 realistic snippets hand-labelled by their authors and 40 templates of three variants each where our generator labels planted valid Swiss identifiers. To check the labels, two of us who had not written them re-read a random 20% sample (24 of the 120 units, seed 42) against our written labelling rules, passing 20 and fixing 4. Those rules list what counts as personal data and its label, including names, addresses, dates of a person, identifiers and personal attributes such as titles, ages, sex and gender.

Before running any detector, we split the 200 snippets by group with zero shared people or templates across halves, stratified by source, kind and language with seed 42. The validation SHA-256 is pinned in the repository configuration file #mono("params.yaml"), while our final test set stayed behind a holdout manifest until 7 December 2026.

In pseudonymization, we prioritize recall over precision because a missed personal value leaks to the cloud LLM, whereas masking an extra non-sensitive word only makes the prompt harder to answer. An entity counts as protected only when every non-whitespace character is covered by merged predicted spans, so a partly masked IBAN counts as a leak. Strict recall is the micro-average share of protected entities, and one minus strict recall is the leak rate. Character precision is the share of masked non-whitespace characters inside gold entities, preventing a detector from passing by masking everything. All SMART and gate verdicts compare exact integer fractions rather than rounded percentages.

For SMART goal 2 (utility), we froze 20 task prompts, 12 with attached files, and 5 out-of-scope name-linking stress prompts with deterministic answer checks. Each prompt runs three times with and without pseudonymization on local Ollama using #mono("qwen3:4b") with its recommended sampling settings @qwen3card, and counts as solved when at least two of three runs pass. For SMART goal 3 (compression), disk size sums every runtime file in exact bytes. Official latency is measured on an Intel Core i5-1130G7 reference laptop with 4 intra-op threads and batch size 1 over 30 stratified snippets from our validation set, using 5 warm-up calls and 10 timed calls per snippet for 300 calls per model.

= GLiNER2-PII

== Span-Based PII Detection

GLiNER @gliner and GLiNER2 @gliner2 jointly encode label names and input text inside a bidirectional DeBERTaV3 @debertav3 backbone. Rather than predicting token tags, the model scores each candidate text span against each label prompt through a sigmoid and masks spans above a chosen cutoff.

Published GLiNER2-PII @gliner2pii adapts this architecture to multilingual personal data detection. It contains 307 million parameters in float32, taking 1,244.4 MB on disk. Of those parameters, 192 million, or 63%, sit in the word embedding matrix of its 250,112-token multilingual vocabulary. Pruning tokens that never appear in our four target languages removes storage without changing runtime computation @abdaoui2020.

== Baselines Before Training

Before training any model, we scored existing detectors on our validation set. Regular expressions alone protected 339 of 1,080 personal values for 31.4% strict recall, because they only match e-mail addresses and structured Swiss identifiers including AVS numbers, IBANs and phone numbers. Scored alone, Presidio @presidio protected 643 values for 59.5% strict recall, but its 77.5% character precision on our validation set showed frequent false positives on ordinary words.

Published GLiNER2-PII reached 88.8% strict recall and 92.3% character precision on our validation set (@tab-registry). On the public benchmark it reached 80.6% strict recall, mostly because its model card omits labels for titles, ages, sex, gender or times. We chose it as our starting checkpoint and reference bar for SMART goal 1 (protection).

= Fine-Tuning

Pre-trained transformer encoders adapt to a new label set through gradient-based training on labelled examples at a small learning rate @devlin2019. Fine-tuning updates both GLiNER2's encoder and its span-scoring heads, with a smaller learning rate for the encoder. As teacher v1 shows below, too many epochs or treating unannotated types as negatives can make the model forget known formats.

We fine-tuned GLiNER2-PII so the teacher would cover the missing attribute types and Swiss formats before we distilled it. Teacher v1 trained for two epochs on 50,000 rows of our training data, combining 40,000 OpenPII-1M sentences with 10,000 Gretel finance documents @gretel2024. On the public benchmark, strict recall rose from 80.6% to 99.1%. On our validation set, however, recall dropped to 80.1%, which is 8.7 points below the published model.

To find out why, we compared teacher v1 against published GLiNER2-PII entity by entity. Teacher v1 lost 165 entities that the published model found and gained 71. Almost half of those losses, 74 of 165, were in CSV tables, because our first training data held no tables at all (@fig-teacher-csv). The OpenPII-1M rows also held no Swiss `dd.mm.yyyy` dates and the whole subset held only 121 Swiss IBANs. Giving every row all 35 labels also taught negative examples for types a source never annotates.

#figure(
  chart-bars(
    max: 216,
    ticks: (0, 50, 100, 150, 200),
    title: [Table entities protected on validation set, of 216],
    bars: teacher-tables.map(r => (
      label: r.label,
      value: int(r.protected),
      tone: if r.model == "teacher-v1" { "light" } else if r.model == "teacher-v2" { "muted" } else { "ink" },
    )),
    refs: ((value: 200, label: [Published, 200]),),
  ),
  caption: [Bar chart of table entities protected in the CSV files of our validation set (216 entities, models alone).],
) <fig-teacher-csv>

For teacher v2, we replaced 5,000 of the 50,000 rows with 3,000 tables, 1,500 document extracts and 500 short prose texts. We trained each row only on the labels that its source dataset annotates, ran for one epoch instead of two to reduce forgetting, and used 31 labels at a 0.40 cutoff at inference. On our validation set, teacher v2 reached 91.8% strict recall and 95.6% character precision, recovering 52 table entities (@fig-teacher-csv). On the public benchmark it kept 98.6% strict recall. Because data, supervision, epoch count and cutoff changed together, this gain comes from the combined recipe rather than one change alone.

= Distillation

== Principle

In knowledge distillation @hinton2015, a compact student learns from both a large teacher's continuous probabilities and hard ground-truth labels. The teacher's probabilities convey structural cues that binary labels omit, such as partial overlap between first names and surnames. Following DistilBERT @sanh2019, which kept half of BERT's encoder layers while retaining 97% of its accuracy and running 1.63 times faster on CPU, our student halves GLiNER2's 12-layer encoder to 6 layers while preserving the teacher's tokenizer, pruned embeddings and task heads.

During training, the student minimizes the combined binary cross-entropy (BCE) loss of @eq-distill:

$ cal(L) = alpha dot "BCE"(hat(p)_S, p_T) + (1 - alpha) dot "BCE"(hat(q)_S, y) $ <eq-distill>

Here $hat(p)_S$ and $p_T$ are the student's and teacher's probabilities for each character and label, taken as the highest span probability covering that character. The term $hat(q)_S$ is the student's probability for each candidate span, and $y in {0, 1}$ is the gold span label over the types annotated in that dataset. Our distilled student trains with $alpha = 0.5$. To measure what teacher supervision adds, we train a gold-label control student with $alpha = 0$ using the same six-layer architecture, training data and compute budget.

== Training and Choosing the Student

Pruning the vocabulary to the 82,857 tokens observed in our first training subset shrank float32 teacher v2 from 1,244.4 MB to 719.8 MB while keeping 990 of 1,080 protected values, or 91.7% strict recall, on our validation set (@fig-curve). Even quantized to 8 bits, a 12-layer pruned teacher still weighs 196.9 MB against the 155.6 MB size limit of SMART goal 3 (compression). On our reference laptop, its p95 latency is 760.51 ms against the 345.75 ms speed limit, so halving the encoder to six layers was required for both size and speed.

Using a separate tuning split held outside our validation and final test sets, we compared layer copying, two vocabulary sizes and two distillation weights, selecting the first six layers, 82,857 tokens and $alpha = 0.5$. We trained this distilled student and the gold-label control from the same copied teacher layers for two epochs on teacher v2's 50,000 rows. In float32, the distilled student reached 88.3% strict recall and 94.7% character precision on our validation set, and 98.5% strict recall on the public benchmark. The gold-label control's release-gate evaluation after 8-bit quantization appears in @sec-mlops, and both 8-bit integer (int8) students are compared on unseen texts in @sec-final-eval.

#pagebreak()
= Quantization

== From 32-Bit Floats to 8-Bit Integers

Post-training quantization (PTQ) maps 32-bit floating-point weights to 8-bit integers paired with a scale factor, cutting weight storage from 4 bytes to 1 byte per parameter @jacob2018 @nagel2021. Each weight $w$ is rounded and clipped to an integer $q$, then reconstructed as $hat(w)$ according to @eq-int8:

$ q = "clip"("round"(w / s), -128, 127), quad hat(w) = s dot q $ <eq-int8>

The symmetric scale $s$ equals the largest absolute weight in a group divided by 127.5, keeping zero exact. Our desktop PyTorch export assigns one scale per weight matrix, whereas our browser Open Neural Network Exchange (ONNX) export (@sec-app-runtimes) uses one scale per output column. Dynamic quantization also quantizes linear-layer inputs on the fly with one scale per tensor. Quantization-aware training (QAT) instead inserts simulated rounding into fine-tuning via straight-through estimators @bengio2013 so weights can adapt.

== Solving the 8-Bit Recall Drop

Before distilling, we tested dynamic 8-bit PTQ on published GLiNER2-PII to measure what 8-bit weights cost in recall. Quantizing every linear layer and the word table shrank the model from 1,244.4 MB to 337.6 MB, but recall fell sharply. On an Apple silicon laptop, strict recall on the public benchmark dropped by about 17 points, from 80.6% to 63.8%. On our reference laptop, we found an even worse drop on x86, where PyTorch's default engine fell to 0.2% strict recall on a 200-text subset of the public benchmark, and an ablation on an Intel Core i7-1355U reproduced that collapse at 0.27%.

#figure(
  placement: none,
  chart-bars(
    max: 100,
    thickness: 0.85em,
    gap: 0.6em,
    ticks: (0, 25, 50, 75, 100),
    format: v => [#v%],
    title: [Strict recall on 200-text public subset, %],
    bars: int8-policies.map(r => (
      label: r.label,
      value: float(r.recall_pct),
      display: digits(float(r.recall_pct), decimals: 2) + "%",
      tone: r.tone,
    )),
    refs: ((value: 81.91, label: [float32, 81.91%]),),
  ),
  caption: [Bar chart of strict recall for published GLiNER2-PII across quantization policies on the 200-text public subset (Intel Core i7-1355U).],
) <fig-int8-outlier>

That ablation traced the error to the encoder's 12 feed-forward output projections. In transformer encoders, a few activation channels in those projections take values far larger than the rest @bondarenko2021. Because a single outlier sets the dynamic scale for the whole input tensor, most ordinary activations fall below half a step and round to zero. On x86, PyTorch's default engine also uses a narrower integer range, which makes the step coarser and erases the remaining signal so the model detects almost no spans.

Two changes fixed this on the Intel Core i7-1355U over the same 200-text subset. Switching from the default reduced-range x86 engine to full-range int8 raised strict recall from 0.27% to 64.43%. Keeping the 12 feed-forward output projections in float activations at run time while storing their weights as int8 on disk then lifted strict recall to 80.81%, close to float32's 81.91% (@fig-int8-outlier), with p95 latency 27% below float32's. In the six-layer student, this keeps six projections in float activations.

== Quantizing the Student

Applying this mixed int8 PTQ policy to the distilled six-layer student brings disk size to 154.2 MB, 8.07 times smaller than the teacher and under the 155.6 MB limit of SMART goal 3 (compression) (@fig-curve). On our validation set it protects 954 of 1,080 entities at 88.3% strict recall, matching float32 with zero recall loss, and keeps 98.4% recall on the public benchmark (@tab-registry).

#figure(
  {
    let teacher = curve.filter(r => r.series == "teacher")
    let student = curve.filter(r => r.series == "student")
    let limit = ref-row("o3-size-limit")
    let published = ref-row("published-model-t2-dev")
    chart-xy(
      aspect: 0.56,
      x: (min: 100, max: 2000, log: true, ticks: (100, 200, 500, 1000, 2000),
          title: [Size on disk, MB (log scale)]),
      y: (min: 87, max: 93, ticks: (87, 88, 89, 90, 91, 92, 93),
          title: [Strict recall on validation set, %]),
      refs: (
        (axis: "x", value: mb(limit), side: "right",
         label: [SMART goal 3 limit \ #digits(mb(limit), decimals: 1) MB]),
        (axis: "y", value: recall(published), at: "end",
         label: [Published model, #digits(recall(published), decimals: 1)%]),
      ),
      series: (
        (points: teacher.map(r => (mb(r), recall(r))), line: true, marker: "circle",
         labels: teacher.map(r => if r.point == "teacher-v2-pruned-int8" [Pruned + int8, #digits(recall(r), decimals: 1)%] else [#r.label \ #digits(recall(r), decimals: 1)%]),
         anchors: ("below", "above", "right")),
        (points: student.map(r => (mb(r), recall(r))), marker: "diamond", tone: "red",
         labels: student.map(r => [#r.label \ #digits(recall(r), decimals: 1)%]),
         anchors: ("below-right",)),
      ),
    )
  },
  caption: [Line and scatter chart of disk size against strict recall on our validation set across compression steps (Apple silicon laptop).],
) <fig-curve>

We compared PTQ against QAT on the same distilled checkpoint. On our validation set, one epoch of QAT reached 86.7% strict recall at cutoff 0.50, protecting 936 of 1,080 entities against PTQ's 954 at cutoff 0.40, so we kept PTQ because it was simpler and more accurate. @tab-registry collects every model evaluated without regular expressions across these stages and the browser export (@sec-app-runtimes). Each row uses its model's selected cutoff from 0.40 to 0.65, scored on an x86 CPU for the first two rows and an Apple silicon laptop for the rest.

= Application and MLOps

== Python and Browser Runtimes <sec-app-runtimes>

Poyamask offers two client runtimes sharing one web interface. The laptop application runs a FastAPI and uvicorn server bound to #mono("127.0.0.1") with plain HTML, CSS and JavaScript. The browser edition at #mono("poyamask.web.app") serves that interface statically from Firebase Hosting and runs the quantized student via ONNX Runtime Web without Python. Users type prompts and attach PDF, TXT, DOCX or CSV files.

On the user's device, the local engine separates detection from replacement so models and masking policies can change independently. Detection combines two layers:

- The neural detector finds contextual values such as names, street addresses, dates and user names.
- Regular expressions match structured identifiers, namely 13-digit Swiss AVS numbers validated by their 756 prefix and EAN-13 check digit @avs, Swiss and Liechtenstein IBANs validated by their mod-97 checksum @iso13616, Swiss phone numbers and e-mail addresses.

#figure(
  placement: top,
  scope: "parent",
  table(
    columns: (1.5fr, auto, auto, auto, auto, auto),
    align: (left, right, right, right, right, center),
    table.header[Model][Size (MB)][Public recall][Val. recall][Val. prec.][Gate],
    [Published GLiNER2-PII], [1,244.4], [5,867 (80.6%)], [959 (88.8%)], [92.3%], [-],
    [Teacher v1], [1,244.4], [7,211 (99.1%)], [865 (80.1%)], [94.5%], [-],
    [Teacher v2], [1,244.4], [7,172 (98.6%)], [991 (91.8%)], [95.6%], [-],
    [Student float32], [-], [7,167 (98.5%)], [954 (88.3%)], [94.7%], [-],
    [Control PTQ int8], [154.2], [7,069 (97.2%)], [895 (82.9%)], [96.1%], verdict(false),
    [Student PTQ int8], [154.2], [7,158 (98.4%)], [954 (88.3%)], [94.7%], verdict(true),
    [Student QAT int8], [154.2], [7,108 (97.7%)], [936 (86.7%)], [95.2%], [-],
    [Student in browser (ONNX)], [154.7], [7,164 (98.5%)], [952 (88.1%)], [94.7%], verdict(true),
  ),
  caption: [Models evaluated without regex rules on the public benchmark (7,275 entities) and our validation set (1,080 entities). Gate refers to the release gate of @sec-mlops, and a dash means unmeasured or not sent.],
) <tab-registry>

The browser edition runs the same regular expressions in JavaScript. Each detected span gets a typed placeholder such as #chip[PERSON_1], and repeated values of the same type reuse it across a conversation. Detected values are also matched as whole words across later turns, line-break hyphens and Unicode differences. Annex A (@fig-app) shows the browser interface after masking and restoration.

Only pseudonymized text reaches our FastAPI backend on Google Cloud Run, which forwards requests through the OpenAI-compatible Chat Completions API. Values the detector misses still travel in that text, which SMART goals 1 and 4 measure. The deployed demo queries Gemini 3.5 Flash-Lite, falling back to Gemini 3.1 Flash-Lite when busy, while local development and the SMART goal 2 benchmark run against #mono("qwen3:4b") on Ollama. On detector failure, such as a missing model or unreadable file, nothing leaves the device and the interface informs the user. If the LLM corrupts a placeholder in its reply, for example writing `<PERSON-1>`, the application leaves it un-restored and displays a warning.

To deliver the student to the browser, we exported it to one ONNX graph. Storing weights in per-channel int8 kept the unpacked files at 154.7 MB, under the 155.6 MB limit, while expanding them to float during matrix products avoided runtime rounding differences. In Chrome, it matched native ONNX Runtime span for span on all 105 parity texts, covering 5 invented texts and our 100 validation snippets. On our validation set it protected 952 of 1,080 entities at 88.1% strict recall, only 2 fewer than PyTorch on the same laptop, and reached 98.5% recall on the public benchmark (@tab-registry). It passed the web gate (@sec-mlops) and was deployed to #mono("poyamask.web.app").

#figure(
  placement: top,
  scope: "parent",
  image("figures/mlops-pipeline.svg", width: 100%),
  caption: [Pipeline diagram of Poyamask's training, gated model release, browser execution and code delivery paths.],
) <fig-pipeline>

== MLOps Pipeline, Release Gate and Monitoring <sec-mlops>

Code and models move to production through independent pipelines (@fig-pipeline). Every pull request runs linting and unit tests in GitHub Actions. Merging a pull request into #mono("main") deploys the Cloud Run backends as staged revisions and updates Firebase Hosting while verifying that the live site keeps its approved model untouched.

Model data, test sets and archives live in Google Cloud Storage and are versioned with Data Version Control (DVC) @dvc, so Git holds only small hash pointers and stage definitions in #mono("dvc.yaml"). GPU training jobs execute on Google Cloud Agent Platform, while an MLflow server @mlflow on a Compute Engine virtual machine logs parameters, metrics and archive SHA-256 digests. @lst-delivery shows lines 142 to 150 of #mono("params.yaml"), which pin the delivered student, its unfiltered 82,857-token kept vocabulary, its 31 ordered labels and its 0.40 cutoff. Before loading, evaluation and gate commands check the export's SHA-256 digest, pinned on line 152 just below this excerpt.

#figure(
  placement: none,
  ```
  delivery:
    profile: student-distilled
    quantization: ptq-int8
    layers: 6
    init: first
    vocabulary: full
    alpha: 0.5
    prompts: POLICY31
    threshold: 0.40
  ```,
  caption: [Delivered student configuration in #mono("params.yaml") (lines 142 to 150).],
) <lst-delivery>

Both the desktop and web channels resolve their production model through an MLflow #mono("champion") alias. When an operator triggers #mono("demo-publish.yml"), GitHub Actions scores the challenger and the active champion in the same job, on the same runner, over our frozen validation set. Decisions compare exact integer fractions, and equality passes.

Both channels require recall and character precision at least equal to the champion. The desktop channel also checks fixed thresholds on teacher recall retention, Swiss identifier recall, disk size and p95 latency, while the web channel checks the size limit and exact Chrome parity on the 105 texts. On a pass, the workflow registers the exact archive and updates the #mono("champion") alias via compare-and-set without human approval. On a fail, nothing is published. The #mono("rollback.yml") workflow reverts an alias only to an earlier version whose gate record and SHA-256 match.

We tested the quantized gold-label control against both channel gates. On our validation set, the desktop control at cutoff 0.65 protected 895 of 1,080 values on a laptop, and the desktop gate refused it on our continuous integration (CI) runner with 891 against the champion's 958. At the browser's 0.40 cutoff it reached 973 of 1,080, but character precision dropped to 93.9% against the web champion's 94.7%, so the web gate refused it for over-masking. The distilled student passed both gates (@tab-registry).

The browser worker and the laptop loader verify the size and SHA-256 digest of every downloaded file before activating a new model, and the laptop application test-loads the weights first, keeping its previous version on any error. Sentry tracks #mono("pseudonymization_time"), full response time and stripped exceptions tagged by channel. Hooks strip request headers, file paths, exception messages and trace headers so no prompt or personal value reaches Sentry. An alert triggers when the p95 masking time exceeds 10 seconds over a 10-minute window, configured in lines 194 to 196 of #mono("params.yaml"). Users can also submit thumbs ratings with locally pseudonymized comments to a Cloud Storage feedback bucket.

Between 2 November and 12 December 2026, the project cost USD 42.07 on Google Cloud before education credits, with USD 36.48 spent on GPU training and USD 5.59 on MLflow, storage and hosting.

= Final Evaluation <sec-final-eval>

On 7 December 2026, we ran the final held-out evaluation alongside the latency, utility, leak and MLOps checks (@tab-goals). Nine of 12 checks passed, meeting SMART goals 3 (compression), 4 (application safety) and 5 (MLOps). The three misses were the published-model recall and precision floors and the 90% paired utility bar.

#figure(
  placement: top,
  scope: "parent",
  table(
    columns: (auto, 1.35fr, auto, auto, auto),
    align: (left, left, right, right, center),
    table.header[SMART goal][Check][Measured][Threshold][Verdict],
    [Goal 1 (protection)], [Teacher v1 retention, public benchmark], [7,158/7,211], [95/100], verdict(true),
    [Goal 1 (protection)], [Published floor, public benchmark], [7,158/7,275], [5,867/7,275], verdict(true),
    [Goal 1 (protection)], [Teacher v1 retention, final test set], [905/820], [95/100], verdict(true),
    [Goal 1 (protection)], [Published floor, final test set], [905/1,121], [951/1,121], verdict(false),
    [Goal 1 (protection)], [Swiss IDs with regex, final test set], [266/266], [99/100], verdict(true),
    [Goal 2 (utility)], [Character precision, final test set], [11,723/12,898], [12,051/13,120], verdict(false),
    [Goal 2 (utility)], [Paired utility, 20 test prompts], [17/20], [90%], verdict(false),
    [Goal 3 (compression)], [Disk size in bytes], [154,172,538], [155,555,553], verdict(true),
    [Goal 3 (compression)], [p95 latency, reference laptop], [303.84 ms], [345.75 ms], verdict(true),
    [Goal 4 (app safety)], [Leaks added by application], [0], [0], verdict(true),
    [Goal 4 (app safety)], [Intact placeholders restored], [111/111], [100%], verdict(true),
    [Goal 5 (MLOps)], [Installed versions without gate pass], [0], [0], verdict(true),
  ),
  caption: [Final verdicts against the five SMART goals frozen on 16 November 2026.],
) <tab-goals>

== Protection and Distillation on Unseen Texts

On the public benchmark, the student reached 98.4% strict recall, passing both bars. On our final test set, it reached 80.7% strict recall against 84.8% for published GLiNER2-PII (@fig-final). Even full-size teacher v2 stayed 8 values below the published model on our final test set. The compressed student finished 46 values short, at 95.2% of the published count on that set.

The frozen retention verdict compares with teacher v1 (@tab-goals). Against teacher v2, the student keeps 99.8% of protected values on the public benchmark, 96.3% on our validation set and 96.0% on our final test set, clearing the 95% bar on all three. Teacher v2's score on our final test set (84.1% strict recall) comes from a reference run on 17 December that changes no verdict. On our final test set, the distilled student protected 61 more values than the gold-label control, 80.7% against 75.3% strict recall (@fig-final), reaching 90.9% character precision at cutoff 0.40 against 91.8% for the control at 0.65.

With regex rules enabled, the student protected 926 values on our final test set (82.6% strict recall) and caught every Swiss identifier (@tab-goals), leaving 195 misses (Section 9.2). The browser ONNX export, made after the final run, has no final test score (@tab-registry).


#figure(
  placement: none,
  chart-bars(
    max: 1121,
    ticks: (0, 250, 500, 750, 1000),
    title: [Values protected, of 1,121],
    bars: final.map(r => (
      label: r.label,
      value: int(r.protected),
      tone: if r.model == "published-gliner2" { "ink" } else if r.model == "student-distilled-int8" { "red" } else if r.model == "teacher-v2" { "muted" } else { "light" },
      note: if r.model == "student-distilled-int8" { verdict(false) } else { none },
    )),
    refs: ((value: 951, label: [Goal 1 (prot.) floor, 951]),),
    thickness: 0.85em,
    gap: 0.6em,
  ),
  caption: [Bar chart of personal values protected on our final test set (1,121 entities, models alone, each at its selected cutoff).],
) <fig-final>

== Where the Student Still Leaks

On our final test set, the student misses 216 values alone and 195 with regex rules, which catch every Swiss identifier (@tab-errors). Fine-tuning cut misses on Swiss identifiers and on titles, ages and sex, but raised them on addresses, other ID numbers, dates and online values. Compression added 38 misses, mostly addresses and other ID numbers such as member, claim, patient and employee numbers, while names barely moved. These two groups explain most of that rise, but not most of the 195 values missed. Every model also misses all 9 ages, such as "78 Jahre". French is the hardest language, where the student alone misses 27% on that set against 15 to 17% in the other languages. CSV tables hold the most student misses and remain a weak point of our fine-tuning. Teacher v2's counts come from the reference run of Section 9.1.

#figure(
  placement: none,
  {
    let rows = errors-type.slice(0, -1) + errors-split
    let total = errors-type.last()
    let short = (
      names: [Names], attributes: [Titles, ages, sex], dates: [Dates], addresses: [Addresses],
      swiss: [AVS, IBAN, phone], other-ids: [Other ID numbers], online: [Online IDs, secrets],
    )
    let name(r) = if r.group in short { short.at(r.group) } else { r.label }
    let cells(r) = (name(r), digits(int(r.entities)), digits(int(r.published)), digits(int(r.teacher_v2)), digits(int(r.student)))
    // Full model names in the header: a smaller letter spacing lets them fit one line.
    show table.cell.where(y: 0): set text(tracking: 0.03em)
    table(
      columns: (1fr, auto, auto, auto, auto),
      inset: (x: 3.5pt, y: 3.1pt),
      align: (left, right, right, right, right),
      table.header[Group][Values][Published][Teacher v2][Student],
      ..rows.map(r => {
        let line = if r.group == "lang-fr" or r.group == "source-prompt" { (table.hline(stroke: 0.5pt + hair),) } else { () }
        line + cells(r).map(c => [#c])
      }).flatten(),
      table.hline(stroke: 0.5pt + hair),
      ..cells(total).map(c => strong(c)),
    )
  },
  caption: [Values missed on our final test set by each model alone, by type, language and source. Online IDs are e-mails, user names and IP addresses.],
) <tab-errors>

Beyond our Swiss texts, we also tested SPY @spy, unseen English legal and medical texts (@fig-spy). Our set-up reproduces the published F1 @gliner2pii at 0.475 against 0.471 reported. On SPY, the student keeps 94.8% of teacher v2's count and beats the control at nearly the same character precision. OpenAI Privacy Filter leads mainly because 14% of SPY values are URLs, which neither label list includes.

#figure(
  placement: none,
  {
    let shown = ("published", "teacher-v2", "student", "control", "privacy-filter")
    let rows = shown.map(s => spy.find(r => r.system == s))
    let short = (published: [GLiNER2-PII], teacher-v2: [Teacher v2], student: [Student int8], control: [Control int8], privacy-filter: [OpenAI Privacy Filter])
    let tone = (published: "ink", teacher-v2: "muted", student: "red", control: "light", privacy-filter: rgb("#c9c8c2"))
    align(left, chart-groups(
      series: rows.map(r => (label: short.at(r.system), tone: tone.at(r.system))),
      groups: (("legal", [Legal]), ("medical", [Medical]), ("both", [Both domains])).map(((k, l)) => (
        label: l,
        values: rows.map(r => float(r.at(k))),
      )),
      max: 100,
      ticks: (0, 25, 50, 75, 100),
      decimals: 0,
      height: 19mm,
      title: [Strict recall on SPY, %],
    ))
  },
  caption: [Grouped bar chart of strict recall on 1,000 legal and 1,000 medical SPY texts (13,397 values, models alone).],
) <fig-spy>


== Compression, Utility, Safety and MLOps

SMART goal 3 passed (@tab-goals), and the student sits 1.38 MB below the 155.6 MB limit. On the reference laptop, p95 latency fell from 518.62 ms for the float32 teacher to 303.84 ms, under the 345.75 ms limit. Median latency fell from 387.88 ms to 209.94 ms.

SMART goal 2 missed both checks. Running on #mono("qwen3:4b") through local Ollama, all 20 frozen prompts succeeded without pseudonymization and 17 succeeded with placeholders, giving 85% paired utility on those 20 prompts, one prompt below the 90% bar. All three misses needed a masked date, including a meeting date and a deadline that our labelling rules do not count as personal. A larger LLM, Gemma 4 26B, also missed these three, pointing to over-masking rather than to the choice of LLM. On the five out-of-scope name-linking stress prompts, all 5 passed without placeholders and 3 passed with them, failing when first and last names sat in separate table columns. On our final test set, character precision was 90.9% against 91.9% for published GLiNER2-PII (@tab-goals).

SMART goal 4 passed completely. Across four scripted requests holding 100 planted identifiers across 111 occurrences, the student with regex detected all 100 and leaked none to the backend, the LLM or Sentry. All 111 intact placeholders were restored on screen. In separate failure tests, all 9 injected placeholder corruptions were flagged to the user and 0 requests reached the backend across 6 simulated failure cases.

SMART goal 5 also passed. Zero installed model versions lacked a passing gate record, and all five demonstration scenarios succeeded, including an injected 12-second slowdown on 7 December that fired the Sentry alert at 12.2 s p95.

= Limits and Conclusion

== Limits

Four technical limits remain for future work:

- In the browser on the reference laptop, the web student passed the paired speed rule at 587.38 ms p95 against 1,535.94 ms for the float32 teacher in Chrome, a ratio of 0.38, but WebAssembly execution remains nearly twice as slow as desktop PyTorch at 303.84 ms.
- The four desktop compression-curve models were timed once each in a fixed order on the reference laptop, so run-order effects such as thermal throttling were not isolated, and the pruned float32 teacher ran slower than the unpruned teacher despite identical computation.
- Future model versions need a new held-out test set, since ours has now been used. The scripted leak test of SMART goal 4 ran on the laptop application only, not yet on the browser edition.
- Other optional out-of-distribution benchmarks such as TAB @tab, GraSCCo @grascco and BigCode PII @bigcodepii were not run, and the application protects only text extracted from files sent through its interface, leaving out scanned PDFs, images and valid placeholder swaps made by the LLM.

== Conclusion

Compressing GLiNER2-PII from 1.24 GB to 154.2 MB cut reference-laptop p95 latency from 518.62 ms to 303.84 ms and let the detector run on laptops and browsers. Compression cost 3.4 recall points on our validation and final test sets.

On our final test set, the student protected 905 of 1,121 values, or 95.2% of the published count. It beat the gold-label control by 61 values at each selected cutoff and covered all 266 Swiss identifiers with regex rules. The application added zero leaks in scripted tests, every installed model passed an automated gate, and placeholder utility stayed one prompt short of 90% on our 20 frozen prompts. Future work can speed up browser WebAssembly and raise answer utility by narrowing the date label or using placeholders that keep what a task needs from a date.

#bibliography("refs.bib")

#pagebreak()
// The lists and annexes keep the running header and page number.
#set page(columns: 1)

#{
  show outline.entry: set block(above: 5.5pt)
  heading(numbering: none)[List of Figures]
  outline(title: none, target: figure.where(kind: image))
  v(14pt)
  heading(numbering: none)[List of Tables]
  outline(title: none, target: figure.where(kind: table))
}

#pagebreak()
#include "annex-app.typ"

#pagebreak()
#heading(numbering: none)[Annex B: Team and Contributions]

The team tracked all work in one GitHub Project, organized in issues and pull requests and available at #box(link("https://github.com/users/NoeBerdoz/projects/2", mono("github.com/users/NoeBerdoz/projects/2"))). @tab-contributions summarizes each member's main areas across the project.

#counter(figure.where(kind: table)).update(0)
#figure(
  kind: table,
  supplement: [Table],
  numbering: n => "B" + str(n),
  block(
    width: 100%,
    table(
      columns: (1.1fr, 2.9fr),
      align: (left, left),
      table.header[Member][Main areas],
      [Noé Berdoz], [Validation and final test sets, teacher v2, distillation and quantization, MLOps pipeline and quality gate, browser ONNX application],
      [Michael Strefeler], [Public datasets and labelling policy, baselines, thresholds and utility prompts, distillation student, reference-laptop latency benchmarks],
      [Raul Santos Barreira], [System architecture, local application and detection engine, backend API and Cloud Run deployment, Sentry monitoring],
      [Nicolas Hertling], [Initial cloud training setup and cost estimate, Swiss training data generation, teacher v1 training, application leak captures],
    ),
  ),
  caption: [Main areas of contribution by team member across data, modelling, application and operations.],
) <tab-contributions>
