# Baselines

What off-the-shelf detectors already reach, before we train anything (issue #6). We ran four detectors through the evaluation script of [evaluation.md](evaluation.md) on samples of the two candidate T1 validation splits named in [datasets.md](datasets.md).

These are **T1 candidate numbers only**. T2-dev does not exist yet (NoeBerdoz/tsm-machledata-anonymizer#5), so the T2-dev rows, the latency, the 30-text latency sample and the one threshold that a rule still sets on T2-dev (the character precision of O2, see [smart-goals.md](smart-goals.md)) come later. Most rows come from the Apple M5 Max (ARM). The int8 section also gives results from an Intel Core i7-1355U. Each wall time applies to its own CPU. The reference laptop measurements come later.

## The detectors

- **regex** (`src/pii_anonymizer/rules.py`): our rules for Swiss identifiers, pure Python. AVS numbers (756 and 10 digits, EAN-13 check digit), CH and LI IBANs (mod-97 checksum), Swiss phone numbers (+41, 0041 or 0, then nine digits in the usual groups) and e-mail addresses. Labels `AVS`, `IBAN`, `PHONE`, `EMAIL`.
- **presidio**: Presidio's `AnalyzerEngine` 2.2.366 with the spaCy large models for English, French, German and Italian, the default recognizers and the default score threshold. The default configuration already gives the language-independent pattern recognizers (e-mail, IBAN, phone, IP, URL, date) to every language. We add the credit card recognizer to French and German, because the default lists it only for English and Italian. Presidio receives the true language of each text, which slightly favours it (see [evaluation.md](evaluation.md)).
- **gliner2**: `fastino/gliner2-privacy-filter-PII-multi` as published, on the CPU, with the 42 labels of its model card and the card's threshold of 0.5. Texts go through `extract_entities_long`, the library's way to handle long texts. Our texts are short (at most 177 words), so each text fits in one chunk. On a long Gretel document, the library gave the last word an end one character past the text. We clip such a span to the text.
- **gliner2-int8**: the same labels, threshold and span offsets, with a local [int8 checkpoint](#gliner2-int8).
- **regex+gliner2**: the two detectors together. It masks every span that either of them finds, because goal O1 measures the Swiss identifiers caught by the regex and the model together. Its size is the size of GLiNER2, since the regex has no files.
- **privacy-filter**: `openai/privacy-filter` as published, on the CPU, in its published bfloat16 weights. We run it through the token-classification pipeline of transformers 5.22.2 with `aggregation_strategy="simple"`, the documented way to get spans with character offsets. This takes the most likely tag of each token. It does not run the constrained Viterbi decoder of OpenAI's own repo, so the operating points of the model card are not used. The pipeline only knows B- and I- tags, and the model writes B-, I-, E- and S- tags, so the last token of an entity comes back as a separate span. We join spans of the same type that touch, and we strip the space that the tokens carry before a word. We checked the offsets by hand on accented and multilingual texts: they point at the right characters.
- **regex+privacy-filter**: the regex and Privacy Filter together, built like `regex+gliner2`.
- **engine**: the detector of our app, `engine.detect()`. Since issue #66 it runs the rules of `rules.py` and the GLiNER2 model of the `PII_MODEL_DIR` folder (README), merged as the app merges them. Its runtime and size are the model's.
- **engine-qwen3**: the rows of the engine before issue #66, kept under this name. It had its own regex rules (AVS, IBAN, e-mail, phone) and asked qwen3:4b, through Ollama, for names, addresses, birth dates and health data. It ran as in the app, so Ollama chose the device (the GPU on a Mac). **engine-qwen3-cpu** is the same detector on the CPU with the protocol's 4 threads, for the latency (see below).

The code of the detectors is in `src/pii_anonymizer/baselines.py`. They need the `baselines` dependency group ([development.md](development.md)).

## The samples

`uv run python -m pii_anonymizer.public_data data/test/` writes two T1 files (and the Gretel sample of [swiss-identifiers.md](swiss-identifiers.md)). Each T1 file holds 250 rows per language (FR, DE, IT, EN) of a validation split, drawn with a fixed seed (42). The labels stay as the datasets write them. The script reads a pinned commit of each dataset (`PARQUET_REVISIONS` in `public_data.py`), so it rebuilds the same files byte for byte. The downloaded models are pinned the same way (`GLINER2_REVISION` and `PRIVACY_FILTER_REVISION` in `baselines.py`). The `runtime` column of `results/results.csv` records the commit for those downloads and the engine and activation policy for the local int8 run.

| File | Source | Texts | Entities | Words per text (median, max) |
|---|---|---|---|---|
| `t1-openpii-1m.jsonl` | `ai4privacy/pii-masking-openpii-1m`, validation | 1,000 | 7,275 | 40, 177 |
| `t1-open-pii-500k.jsonl` | `ai4privacy/open-pii-masking-500k-ai4privacy`, validation | 1,000 | 2,324 | 17, 63 |

We checked every offset: for all 9,599 entities, `text[start:end]` equals the `value` of the dataset. So no entity was dropped. Neither sample has an IBAN label, and an AVS number is labelled `SOCIALNUM`.

## Results

| Detector | Sample | Strict recall | Char. precision | Size (MB) |
|---|---|---|---|---|
| regex | OpenPII-1M | 8.0 % | 99.4 % | (rules) |
| presidio | OpenPII-1M | 54.3 % | 85.7 % | 2,357 |
| gliner2 | OpenPII-1M | 80.6 % | 98.2 % | 1,244 |
| regex | 500k | 6.3 % | 99.96 % | (rules) |
| presidio | 500k | 63.5 % | 89.0 % | 2,357 |
| gliner2 | 500k | 81.8 % | 96.7 % | 1,244 |
| regex+gliner2 | OpenPII-1M | 80.7 % | 98.2 % | 1,244 |
| regex+gliner2 | 500k | 81.8 % | 96.7 % | 1,244 |
| privacy-filter | OpenPII-1M | 78.8 % | 97.3 % | 2,827 |
| privacy-filter | 500k | 69.8 % | 96.6 % | 2,827 |
| regex+privacy-filter | OpenPII-1M | 79.0 % | 97.3 % | 2,827 |
| regex+privacy-filter | 500k | 70.0 % | 96.6 % | 2,827 |

`regex+gliner2` gives almost the same numbers as GLiNER2 alone (80.7 % against 80.6 % on OpenPII-1M, the same once rounded on 500k): the samples have almost no valid Swiss values for the regex to add. It protects 5 more entities on OpenPII-1M, among them 2 `SOCIALNUM` and 2 `EMAIL`, and 1 more `TELEPHONENUM` on 500k. The regex adds a little more to Privacy Filter: 13 entities on OpenPII-1M and 5 on 500k, mostly e-mails.

The size of Presidio is the four spaCy models. The size of GLiNER2 is its weights in fp32, its configs and its tokenizer. The size of Privacy Filter is its weights in bfloat16, its config and its tokenizer. The repo also holds ONNX exports and a second copy of the weights, which we do not count because we do not use them. The full rows are in `results/results.csv` and `results/recall_per_type.csv`.

Recall per type for the main types (OpenPII-1M first, then 500k):

| Type | Gold (1M / 500k) | regex | presidio | gliner2 | privacy-filter |
|---|---|---|---|---|---|
| GIVENNAME | 858 / 771 | 0 / 0 % | 79 / 79 % | 95 / 90 % | 85 / 73 % |
| SURNAME | 764 / 307 | 0 / 0 % | 78 / 78 % | 95 / 93 % | 87 / 78 % |
| DATE | 871 / 106 | 0 / 0 % | 46 / 58 % | 86 / 92 % | 96 / 92 % |
| EMAIL | 511 / 123 | 100 / 100 % | 100 / 100 % | 99 / 100 % | 98 / 97 % |
| CITY | 506 / 158 | 0 / 0 % | 83 / 87 % | 88 / 80 % | 68 / 49 % |
| TELEPHONENUM | 376 / 147 | 13 / 14 % | 45 / 48 % | 99 / 99 % | 97 / 95 % |
| STREET | 339 / 103 | 0 / 0 % | 59 / 55 % | 96 / 93 % | 80 / 72 % |
| BUILDINGNUM | 330 / 93 | 0 / 0 % | 12 / 16 % | 94 / 89 % | 75 / 68 % |
| ZIPCODE | 294 / 43 | 0 / 0 % | 19 / 19 % | 94 / 79 % | 84 / 65 % |
| IDCARDNUM | 241 / 89 | 0 / 0 % | 29 / 36 % | 92 / 81 % | 97 / 89 % |
| CREDITCARDNUMBER | 232 / 16 | 0 / 0 % | 24 / 12 % | 90 / 94 % | 94 / 100 % |
| SOCIALNUM | 168 / 17 | 5 / 12 % | 44 / 47 % | 67 / 88 % | 96 / 76 % |
| TITLE | 461 / 85 | 0 / 0 % | 51 / 47 % | 15 / 26 % | 70 / 51 % |
| AGE | 379 / 50 | 0 / 0 % | 15 / 14 % | 5 / 14 % | 4 / 2 % |
| TIME | 0 / 98 | (none) / 0 % | (none) / 17 % | (none) / 0 % | (none) / 5 % |

Wall time for one run of 1,000 texts on this machine, loading included: regex about 1 s, Presidio 16 s (OpenPII-1M) and 12 s (500k), GLiNER2 134 s and 105 s, Privacy Filter 184 s and 92 s (`regex+privacy-filter` 182 s and 92 s).

## T2-dev

T2-dev (`data/test/t2-dev.jsonl`, 100 snippets, 1,080 entities, SHA-256 `17449f07…d02595a`) holds our own app traffic: prompts, e-mails, CSV, plain text and the text extracted from PDF and DOCX files. We ran every detector on it on 2026-11-25, before any tuning (issue #56). Nothing here reads T2-final.

| Detector | Strict recall | Protected / entities | Char. precision | Correct / masked chars | Size (MB) |
|---|---|---|---|---|---|
| regex | 31.4 % | 339 / 1,080 | 95.4 % | 6,264 / 6,569 | (rules) |
| presidio | 59.5 % | 643 / 1,080 | 77.5 % | 8,385 / 10,826 | 2,357 |
| gliner2 | 88.8 % | 959 / 1,080 | 92.3 % | 12,064 / 13,072 | 1,244 |
| gliner2-int8 | 87.3 % | 943 / 1,080 | 93.3 % | 11,866 / 12,719 | 338 |
| regex+gliner2 | 93.1 % | 1,006 / 1,080 | 92.7 % | 12,755 / 13,763 | 1,244 |
| privacy-filter | 81.7 % | 882 / 1,080 | 93.5 % | 11,665 / 12,471 | 2,827 |
| regex+privacy-filter | 83.1 % | 897 / 1,080 | 93.0 % | 11,887 / 12,775 | 2,827 |
| engine-qwen3 | 68.0 % | 734 / 1,080 | 91.5 % | 10,428 / 11,391 | 2,497 |

GLiNER2-PII's character precision, 12,064 of 13,072 (92.29 %), is the O2 floor of the development gate ([smart-goals.md](smart-goals.md#thresholds)). `engine-qwen3-cpu` is left out, as the issue asks. `gliner2-int8` is the published checkpoint at `1cb4166`, quantized with `quantize_gliner2`. The regex adds 47 entities to GLiNER2 here, against 5 on T1, because T2-dev holds Swiss identifiers. The per-type counts are in `results/recall_per_type.csv`.

The latency sample `src/pii_anonymizer/latency_ids.txt` was drawn before these runs: 30 snippets with seed 0, each source getting its share (7 prompts, 6 e-mails, 5 each of CSV, PDF and DOCX, 2 plain text), of 6 to 167 words, 57 in the median (`python -m pii_anonymizer.latency_sample`). These runs timed it on an Intel i9-10850K desktop, not the reference laptop, so the latency in `results/results.csv` compares only with rows of that CPU. The `engine-qwen3` row let Ollama 0.40.18 choose the device, and the PC has an NVIDIA GPU.

```
uv run --group baselines python -m pii_anonymizer.evaluate <detector> data/test/t2-dev.jsonl results/
```

## The main misses

### regex

The regex only looks for four Swiss types, so its low recall is expected. It finds almost every e-mail. Its precision is close to 100 %.

- **E-mail**: it missed one address out of 634, `kde montena@hotmail.com`, which has a space inside and is not a valid address. Accented letters before the @ (`noémiaeghm@protonmail.com`) are allowed.
- **AVS numbers** (`SOCIALNUM`): the samples hold 47 numbers shaped like an AVS number (756 and 10 digits), but only 4 have a correct check digit. The others, such as `756.4960.4829.25`, are random digits. Our rule checks the digit, so it skips them. Real AVS numbers always have a correct digit, so the rule is right and the data is wrong.
- **Phones**: most phone numbers in the samples are not Swiss, or use odd groups (`+49.09.019-8629`, `(623)-4953269`, `05.9780 9444`). The rule only knows Swiss groups, so it finds 13 % of them.

### presidio

Presidio reaches 54 % and 64 %. Its pattern recognizers find every e-mail. Its spaCy models find most names and cities. It misses most of the rest.

- **Numbers without context**: building numbers (`820`, `2A`), postcodes (`34520`, `6024`) and ages (`27`) are almost never found. Presidio has no recognizer for them.
- **Credit cards** (24 % and 12 %): the recognizer checks the Luhn digit, and most card numbers in the samples are random, such as `3553304180453896`.
- **Phones** (45 %): it misses the odd formats, such as `+65-30.724-4208` or `0140-32.755.0117`.
- **Identity numbers, passports, tax numbers** (29 to 54 %): only the US and Italian recognizers exist for these. Swiss `CHE-674 087 803` tax numbers and AVS numbers such as `756.8530.6229.65` are missed.
- **Dates** (46 %): written dates such as `März 6., 1997`, `20º giugno 1943` or `Mai/54` are missed, mostly in German and Italian.
- **Titles and gender**: `Professeure`, `Mademoiselle`, `Weiblich` are missed half the time or more.
- **False positives**: words tagged as organisations or places, such as `Medicaid`, `Indirizzo` or `Cognome`. This is why its precision (86 %, 89 %) is the lowest.

Presidio's recall is lower in French and German (50 % and 47 % on OpenPII-1M) than in English (64 %).

### gliner2

GLiNER2 reaches 81 % and 82 %, with a precision of 97 to 98 %. It finds almost every phone number, e-mail, name, street and number type. Its recall is about the same in the four languages (79 to 84 %).

- **Attributes that are not on its label list**: titles (15 %, `Dekan`, `Sig.ra`), ages (5 %, `64`), gender and sex (43 to 53 %, `Weiblich`, `F`) and times (0 %, `5:38 AM`). The model card has no label for them, so the model does not look for them. Without these five types, its recall is 92 % on OpenPII-1M and 90 % on 500k.
- **Dates in ISO format**: `1999-07-19T00:00:00` and some `21/08/2002` are missed.
- **AVS numbers**: some are missed (`756.8602.4112.23`), and so are French social security numbers written in groups (`1 42 10 49647 462 12`).
- **Long city names**: only part of `Linz Urfahr` or `Swansea Three Crosses` is masked, so the entity counts as a leak.
- **False positives**: few. Common nouns as last names (`women`, `famiglia`), and words such as `credit card` tagged as `payment_card`.

### gliner2-int8

The converter applies dynamic int8 quantization to the linear layers and 8-bit weight-only quantization to the input word table. The checkpoint holds the quantized weights, tokenizer and configs. It loads offline from that folder. The run below uses the published checkpoint at `1cb4166`.

```sh
uv run --group baselines python -m pii_anonymizer.quantize_gliner2 <fp32-folder> gliner2-int8
GLINER2_INT8_DIR=gliner2-int8 uv run --group baselines python -m pii_anonymizer.evaluate gliner2-int8 data/test/t1-openpii-1m.jsonl results/
```

Reuse an existing int8 folder or convert to a new path. The published fp32 folder weighed 1,244,444,426 bytes. The Mac's int8 folder weighs 337,560,744 bytes, including its tokenizer and manifest, a 72.87 % reduction. The folder for the Intel Core i7-1355U was converted on that CPU and has a different digest and 2,048 more bytes. The saved tensors match except for 230 word-embedding codes that differ by one quantization step. The manifest records the source model, artifact digest and emitted files.

At load time, the published model's 12 encoder feed-forward output projections use float activations because large outliers can erase small signals in those layers. The loader dequantizes their saved weights once. For the other linears, it chooses QNNPACK on ARM and prefers oneDNN on x86, with PyTorch's x86 or FBGEMM engine when oneDNN is unavailable. The loader alone selects and validates the engine. It checks each candidate engine before packing and caches the result of the arithmetic check, so the check runs once per process at load time. If an engine fails the check, the loader uses reduced range on that engine if supported. If QNNPACK fails, the loader switches to an available engine that supports reduced range or raises a load error. The loader restores the caller's engine when PyTorch allows it. Michael's QNNPACK workaround can be dropped.

The 12 float projections add 84,934,656 bytes of weight payload in RAM, computed from the saved tensor shapes and the extra three bytes per weight. O3 counts model files on disk.

#### Why we changed the int8 policy (2026-11-18)

Can we keep the size gain and recover the recall? **Yes. We keep int8 weights on disk and use float activations in the feed-forward output projections.**

Our first loader ran every linear in dynamic int8 with PyTorch's default engine. It lost about 17 recall points on OpenPII-1M with QNNPACK on the Mac. Michael's review on the reference laptop found 0.2 % recall on the OpenPII-1M subset with the default x86 engine and 66.1 % with QNNPACK forced. The original Mac ablation reached 80.67 % with just the word table in 8 bits, 63.07 % with just the linears in int8, and 63.84 % with both the word table and encoder linears quantized. The feed-forward output projections had the largest activation error. One outlier sets the scale for the whole input, so many ordinary values round to zero. The x86 reduced range made the loss worse. GLiNER2 first predicts how many entities a text has and skips span scoring when that count is zero. [Review on NoeBerdoz/tsm-machledata-anonymizer#82](https://github.com/NoeBerdoz/tsm-machledata-anonymizer/pull/82#issuecomment-6975713648)

These Intel Core i7-1355U runs use the same OpenPII-1M subset and latency IDs.

| Policy | Strict recall | p95 (ms) |
|---|---:|---:|
| fp32 | 81.91 % | 1,372.40 |
| Default x86 engine | 0.27 % | 1,035.88 |
| QNNPACK at conversion and load | 67.10 % | 1,906.80 |
| oneDNN, full range in every linear | 64.43 % | 883.55 |
| oneDNN, full range with float feed-forward outputs | 80.81 % | 996.72 |
| x86, float activations in every encoder linear | 81.49 % | 1,352.78 |
| oneDNN with AVX2 limit, reduced range with float feed-forward outputs | 78.55 % | 1,251.12 |

Of these options, we chose the mixed policy for recall close to fp32 at a lower p95 than fp32 or using float activations throughout the encoder. We withdrew the expectation that QAT would likely be needed. The O1 results of the int8 student that fits the O3 size limit decide whether we run QAT. [O3 rule](smart-goals.md#o3-compression)

#### T1 results

The p95 values use the fixed OpenPII-1M subset.

**Apple M5 Max, ARM.** The mixed policy uses QNNPACK. The int8 p95 is indicative only. It was measured on a different day from the fp32 value in the table, with other work running on the Mac. An fp32 rerun that evening gave 201.41 ms, compared with the earlier 138.29 ms.

| T1 sample | Detector | Protected | Strict recall | Char. precision | p95 (ms) |
|---|---|---:|---:|---:|---:|
| OpenPII-1M | `gliner2` | 5,867 / 7,275 | 80.65 % | 98.23 % | — |
| OpenPII-1M | `gliner2-int8` | 5,796 / 7,275 | 79.67 % | 98.23 % | — |
| OpenPII-1M subset | `gliner2` | 1,195 / 1,459 | 81.91 % | 98.53 % | 138.29 |
| OpenPII-1M subset | `gliner2-int8` | 1,179 / 1,459 | 80.81 % | 98.81 % | 424.23 (indicative) |
| Swiss, all gold types | `gliner2` | 4,393 / 5,614 | 78.25 % | 89.59 % | — |
| Swiss, all gold types | `gliner2-int8` | 4,323 / 5,614 | 77.00 % | 89.38 % | — |

**Intel Core i7-1355U.** The mixed policy uses full-range oneDNN.

| T1 sample | Detector | Protected | Strict recall | Char. precision | p95 (ms) |
|---|---|---:|---:|---:|---:|
| OpenPII-1M | `gliner2` | 5,867 / 7,275 | 80.65 % | 98.23 % | — |
| OpenPII-1M | `gliner2-int8` | 5,796 / 7,275 | 79.67 % | 98.35 % | — |
| OpenPII-1M subset | `gliner2` | 1,195 / 1,459 | 81.91 % | 98.53 % | 1,372.40 |
| OpenPII-1M subset | `gliner2-int8` | 1,179 / 1,459 | 80.81 % | 98.67 % | 996.72 |

Use the Intel table for the current latency comparison and the reference laptop to judge O3. The deployed int8 detector uses a non-factorized span scorer. In an earlier Mac run, using that scorer for fp32 added about 7.5 % to p95. For the O3 comparison, use `score --shared-scorer` to run all three points with the non-factorized scorer. The result rows record the scorer in `runtime`. [O3 reference laptop command](final-results.md#commands) · [NoeBerdoz/tsm-machledata-anonymizer#73](https://github.com/NoeBerdoz/tsm-machledata-anonymizer/issues/73)

### privacy-filter

OpenAI Privacy Filter is a model that OpenAI published under the Apache 2.0 license. It has 1.5 billion parameters, but it is a sparse mixture of experts: only about 50 million of them work on each token. So it is fast for its size, but it is not small on disk (2.8 GB). It knows 8 types: people, addresses, e-mails, phones, URLs, dates, account numbers and secrets. Its model card says it is primarily English.

It reaches 79 % on OpenPII-1M and 70 % on 500k, with a precision of 97 %. That is below GLiNER2 on both samples, and the gap is larger on 500k, where a third of the entities are given names. Without the five attribute types that neither model looks for (titles, ages, sex, gender, times), it reaches 88 % on OpenPII-1M and 77 % on 500k, against 92 % and 90 % for GLiNER2.

| Language | OpenPII-1M | 500k |
|---|---|---|
| FR | 82.1 % | 69.9 % |
| DE | 77.1 % | 70.5 % |
| IT | 78.9 % | 75.3 % |
| EN | 76.9 % | 64.5 % |

English is not its best language here, even though the card says it is primarily English. Without the five attribute types, English stays the lowest (85.2 % on OpenPII-1M, against 92.2 % in French, 89.4 % in Italian and 86.6 % in German). We have not found why yet.

- **Numbers and IDs**: it is better than GLiNER2 on structured values. It finds 96 % of the dates, 96 % of the `SOCIALNUM` values on OpenPII-1M (GLiNER2 67 %), and 94 to 97 % of the ID, passport, licence and card numbers. It labels almost all of them `account_number`.
- **Names and places**: it misses more names than GLiNER2 (85 % of given names against 95 %), and many cities, streets and building numbers (68 %, 80 % and 75 % on OpenPII-1M). Its card says the model keeps context that is not strongly linked to a person, which may explain part of these misses.
- **Titles**: it masks 70 % of them, against 15 % for GLiNER2, because it puts the title inside the person span (`Dr Nongluk Salihodzic`, `Mlle Marialucia Hivin Magagna`).
- **Attributes**: ages (4 %), sex (3 %), gender (11 %) and times (5 %) are almost never found. It has no type for them.
- **Spans**: the token-by-token choice sometimes cuts an entity. An e-mail can lose its `.com`, or a phone its `+41`. In one Italian text the span of `B@hotmail.com` starts one word too early and stops before `.com`. The constrained decoder of OpenAI's repo is meant to fix such boundaries, and we do not run it.

We also ran it in float32 on OpenPII-1M and on the Swiss set. The recall moved by less than 0.2 points, and the run was faster on this machine (134 s against 184 s on OpenPII-1M). We keep the published bfloat16 weights in the table.

## Which split for T1

Both splits give GLiNER2 the same recall (81 % and 82 %). Presidio does better on 500k (64 % against 54 %), because 500k is mostly short texts full of names: a third of its entities are given names. OpenPII-1M is harder and more varied. Its texts are longer, they hold three times as many entities per text, and its types are more balanced (dates, addresses, ID numbers, cards).

We also found a data problem in 500k: 6 of its 1,000 texts still contain generator placeholders, such as `CITYPlaceHolder_14` or `ORGANISATIONPLACEHOLDER_17`. We found none in OpenPII-1M.

So the numbers support the recommendation of [datasets.md](datasets.md): OpenPII-1M as the training set and its validation split as T1. It is the harder test and the cleaner data. The license and the size were the first reasons, and these runs do not contradict them.

## Swiss identifiers

These samples cannot measure the Swiss part of O1: they have no Swiss IBAN and almost no valid AVS number. So we built a Swiss test set, `t1-swiss.jsonl`, by putting valid fake AVS numbers, IBANs and phone numbers into public rows from validation and test splits. On it, the regex alone reaches 95.4 % on the three Swiss types, GLiNER2 alone 84.8 %, Privacy Filter alone 92.6 %, `regex+gliner2` 99.2 % and `regex+privacy-filter` 99.5 %. See [swiss-identifiers.md](swiss-identifiers.md).

## The app's engine, on 200 texts per set

`engine-qwen3` is the engine before issue #66, with qwen3:4b, and the text below describes it. `engine` is the engine since issue #66, with GLiNER2-PII as published. We scored it on OpenPII-1M only, on 2026-11-25 on an Intel i5-10300H (Windows), without the latency. The other rows come from an Apple M5 Max.

A 4B model is slow, so we scored the engine on 200 texts per test set, 50 per language, drawn with a fixed seed by `uv run python -m pii_anonymizer.subset` (for example `data/test/t1-openpii-1m.jsonl data/test/t1-openpii-1m-200.jsonl`). Every other detector ran on the same 200 texts, so the table compares like with like. The engine ran on this Mac's GPU, as the app runs it, and no call failed. Forced on the CPU (`engine-qwen3-cpu`, see the latency below), a few of its answers differ, and it scores 63.3 % / 86.6 % on OpenPII-1M.

Strict recall / character precision on the two T1 samples, and recall on the three Swiss types (AVS, IBAN, PHONE) of the Swiss sample. The size counts every file the detector needs to run.

| Detector | OpenPII-1M, 200 texts | open-pii-500k, 200 texts | Swiss types, 251 values | Size |
|---|---|---|---|---|
| regex | 7.5 % / 100.0 % | 6.2 % / 99.8 % | 96.8 % | rules only |
| presidio | 55.0 % / 87.0 % | 65.9 % / 89.7 % | 77.3 % | 2,357 MB |
| gliner2 | 81.9 % / 98.5 % | 82.6 % / 98.1 % | 84.1 % | 1,244 MB |
| privacy-filter | 79.4 % / 97.5 % | 73.1 % / 97.1 % | 94.4 % | 2,827 MB |
| regex+gliner2 | 82.0 % / 98.5 % | 82.6 % / 98.1 % | 99.2 % | 1,244 MB |
| regex+privacy-filter | 79.5 % / 97.5 % | 73.3 % / 97.1 % | 100.0 % | 2,827 MB |
| engine-qwen3 | 62.4 % / 87.4 % | 63.5 % / 92.3 % | 100.0 % | 2,497 MB |
| engine | 82.0 % / 98.5 % | not measured | not measured | 1,244 MB |

What the engine shows:

- It finds about 63 % of the entities, about 20 points below GLiNER2, and it masks more text that is not personal data (87.4 % character precision on OpenPII-1M against 98.5 %).
- Most of its misses are types it does not look for. On OpenPII-1M it finds 11 % of the credit card numbers, 15 to 27 % of the ID, passport, tax and driving licence numbers and 13 % of the ages, where GLiNER2 finds 85 to 96 % of the numbers. It finds 54 % of the dates, which it only asks for as birth dates, against 88 %.
- Its rules are its strength. They find all 251 Swiss values, more than our `rules.py` (96.8 %), because they already accept AVS numbers with dashes and lowercase IBANs (review of PR #19).
- Its model is already quantized to 4 bits (Q4_K_M, 4.0B parameters), and its files still weigh twice GLiNER2's.

200 texts is a small sample: one entity is 0.07 points on OpenPII-1M and 0.4 points of the Swiss column. The 1,000-text numbers above stay the reference for the other detectors.

## Latency on an Apple M5 Max

The protocol times 30 T2-dev snippets. Before T2-dev existed, `src/pii_anonymizer/latency_ids_t1.txt` held a temporary sample of 30 texts of `t1-openpii-1m-200.jsonl` (seed 0, written by the `subset` command of the time; the file was removed in #56 and stays in the git history). They have 12 to 177 words, 34 in the median. Each detector made 5 warm-up calls and then 10 runs per text, so 300 timed calls, on 4 CPU threads.

We measured on 2026-11-10 on an Apple M5 Max, a high-end laptop. A browser stayed open, and the load average stayed between 2 and 5, the run's own 4 threads included. GLiNER2, run twice, gave a p95 of 137.5 ms and then 138.3 ms. These numbers compare only with rows from the same machine. The official numbers for O3 will come from the reference laptop.

| Detector | p50 | p95 | p95 per 100 words |
|---|---|---|---|
| regex | 0.01 ms | 0.04 ms | 0.04 ms |
| presidio | 3 ms | 10 ms | 13 ms |
| gliner2 | 77 ms | 138 ms | 426 ms |
| privacy-filter | 137 ms | 360 ms | 512 ms |
| regex+gliner2 | 76 ms | 137 ms | 425 ms |
| regex+privacy-filter | 131 ms | 356 ms | 502 ms |
| engine-qwen3-cpu | 2,962 ms | 6,615 ms | 15,359 ms |
| engine-qwen3, on the GPU as the app ran it | 621 ms | 941 ms | 2,740 ms |

`engine-qwen3-cpu` passed `num_gpu` 0 and `num_thread` 4 to Ollama, which the app left empty, so its latency compares with the other CPU rows. On the CPU, the engine takes 6.6 s at p95, 48 times GLiNER2's 138 ms. On the GPU, as the app runs it, it takes 0.94 s, still about 7 times GLiNER2 on the CPU. The regex adds nothing measurable to GLiNER2. The `engine-qwen3-cpu` run, with its 200 texts scored, took 36 minutes on this Mac.

The per-100-words values are higher than the per-call ones because most texts are shorter than 100 words.

```
git show 53a2831^:src/pii_anonymizer/latency_ids_t1.txt > /tmp/latency_ids_t1.txt
uv run --group baselines python -m pii_anonymizer.evaluate <detector> data/test/t1-openpii-1m-200.jsonl results/ --latency-ids /tmp/latency_ids_t1.txt
```

## The vocabulary of our four languages

The frozen vocabulary keeps **82,857 of 250,112 tokens** (33.1 %). It uses the 50,000 rows of `data/train/teacher-v1.jsonl`, including the subwords GLiNER2 gets after splitting and lowercasing those texts. It also keeps the special tokens and the schema and label prompts. DVC tracks the list at `data/train/teacher-v1-kept-tokens.json.dvc`. The header records the training subset's SHA-256, the tokenizer revision and the source tokenizer's fingerprint. Checkpoints with that tokenizer can reuse the list across different weights and encoder depths.

The published GLiNER2-PII checkpoint is **1,244,444,426 bytes**. The pruned checkpoint is **719,812,707 bytes**, including all five files. It uses the original embedding precision and reloads as a local GLiNER2 checkpoint. The converter supports Unigram, WordLevel and WordPiece tokenizers. It rejects BPE and verifies that the saved tokenizer reloads with exactly the frozen tokens.

With the published snapshot in `$MODEL_DIR`, write the pruned checkpoint to a new folder.

```sh
HF_HUB_OFFLINE=1 uv run --group gliner2-tests python -m pii_anonymizer.prune_gliner2 prune \
  "$MODEL_DIR" data/train/teacher-v1-kept-tokens.json .pipeline/gliner2-pruned
```

`uv run --group baselines python -m pii_anonymizer.vocab` provides the earlier estimate from the 103,718 French, German, Italian and English texts of the OpenPII-1M validation split. They use 77,347 of its 250,112 tokens (30.9 %, special tokens included), or 59.4M embedding parameters.

Many of these tokens are rare. Keeping only the tokens seen at least 10 times leaves 42,073 tokens (32.3M parameters), which still cover 98.8 % of the text. A word that loses its token would be cut into smaller tokens that remain, so recall must be measured after any pruning.

The size projections keep the GLiNER2 heads and count the tokenizer toward O3. The frozen list adds 5,510 rows to the earlier estimate, or **4,231,680 bytes** of int8 word weights at 768 bytes per row, before changes to the tokenizer and quantization metadata. The int4 projection halves the word-weight bytes. The rare-token rows still use the earlier estimate based on 42,073 tokens from validation.

| Model | Parameters | Size | Smaller than 1,244 MB |
|---|---|---|---|
| Teacher, 12 layers, 82,857 tokens, int8 | 178M | about 196 MB | 6.3 times |
| Student, 6 layers, 82,857 tokens, int8 | 136M | about 154 MB | 8.1 times |
| Same student, embeddings in int4 | 136M | about 122 MB | 10.2 times |
| Same student, tokens seen fewer than 10 times dropped | 105M | about 120 MB | 10.37 times |
| Same student, both | 105M | about 104 MB | 11.98 times |
| O3 target | | about 155.6 MB (1,244,444,426 bytes / 8) | 8 times |
| Stretch goal | | about 104 MB | 12 times |

At about 154 MB, the six-layer int8 student has roughly 1–2 MB of estimated margin under O3's 155.6 MB limit. The margin depends on the actual checkpoint, including its tokenizer and quantization metadata. Combining int4 embeddings with dropping rare tokens gets close to the stretch goal. We need to measure size and recall on the actual student.

## Next steps

- The reference laptop timed the four delivered O3 points, model alone, on the 30 texts of `latency_ids.txt` on 7 December 2026 ([final-results.md](final-results.md#delivered-curve)). The `engine` path is not timed on that laptop.
