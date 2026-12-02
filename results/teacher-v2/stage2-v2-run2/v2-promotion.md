# Augmented Teacher v2 promotion

T2-val and public validation are tuning sets. T2-dev, T1 and the Swiss set are development sets and their results are optimistic. Only T2-final is unbiased.

`v2-aug-run2-e1` at 0.40 with ordered `POLICY31`. Archive SHA-256 `425c8d1aee865a906ff309ea766fa7ce51443ce4bd8d0e2a193694f40476b712`.

Stage 1 stopped. Amendment 8 authorizes this exception at 0.40.

| Stage 1 point | Missed floor | Measured | Minimum |
| --- | --- | --- | --- |
| v2 run 2 | Public recall | 6214/6870 | 6236/6870 |
| Union M at 0.50 | T2-val precision | 40285/49274 | 18173/21949 |

Published-42 T2-val precision was 18931/21100. Of the 656 public misses, 266 were on the four labels omitted from POLICY31. All 6,870 gold spans were counted.

| Amendment 6 verdict | Old-bar verdict |
| --- | --- |
| PROMOTE | NO PROMOTION |

| Model-only gate | Measured | Amendment 6 | Old bar |
| --- | --- | --- | --- |
| T2-dev strict recall | 91.76% [991 / 1080] | 959/1080 (pass) | 980/1080 (pass) |
| T2-dev character precision | 95.59% [12417 / 12990] | 12064/13072 (pass) | 12064/13072 (pass) |
| T1 OpenPII-1M strict recall | 98.58% [7172 / 7275] | 6851/7275 (pass) | 95/100 (pass) |
| Swiss-set strict recall | 91.24% [5122 / 5614] | 4625/5614 (pass) | 94/100 (fail) |
| Swiss AVS/IBAN/PHONE strict recall | 91.55% [715 / 781] | 697/781 (pass) | — |

## Predeclared promotion justifications

| Measure | Measured | Reference | Change | Protected entity gain |
| --- | --- | --- | --- | --- |
| t1-openpii-1m recall vs published-42 | 98.58% [7172 / 7275] | 5867/7275 | +17.94 | 1305 |
| t1-swiss recall vs published-42 | 91.24% [5122 / 5614] | 4393/5614 | +12.99 | 729 |
| t1-swiss-avs-iban-phone recall vs published-42 | 91.55% [715 / 781] | 662/781 | +6.79 | 53 |
| T2-val precision vs union M | 90.73% [(38527/3) / 14155] | 40285/49274 | +8.97 | — |
| T2-dev precision vs union M | 95.59% [12417 / 12990] | 12775/14128 | +5.17 | — |

## Historical model-only baselines at 0.50

| Detector at 0.50 | T2-dev strict recall | T2-dev character precision | T1 OpenPII-1M strict recall | Swiss-set strict recall |
| --- | --- | --- | --- | --- |
| Teacher v1, 35 prompts | 865/1080 | 11304/11964 | 7211/7275 | 5403/5614 |
| Published GLiNER2-PII, 42 prompts | 959/1080 | 12064/13072 | 5867/7275 | 4393/5614 |
| Published GLiNER2-PII, 35 prompts | 980/1080 | 12293/14063 | — | — |

## Development scores

| Dataset | Mask | Strict recall | Character precision |
| --- | --- | --- | --- |
| t2-dev | model | 91.76% [991 / 1080] | 95.59% [12417 / 12990] |
| t1-openpii-1m | model | 98.58% [7172 / 7275] | 99.43% [71393 / 71801] |
| t1-swiss | model | 91.24% [5122 / 5614] | 96.05% [58358 / 60756] |
| t1-open-pii-500k | model | 94.32% [2192 / 2324] | 98.56% [21205 / 21514] |
| t2-dev | regex+model | 92.87% [1003 / 1080] | 94.97% [12569 / 13235] |
| t1-openpii-1m | regex+model | 98.60% [7173 / 7275] | 99.40% [71410 / 71838] |
| t1-swiss | regex+model | 92.39% [5187 / 5614] | 96.06% [59471 / 61909] |
| t1-open-pii-500k | regex+model | 94.32% [2192 / 2324] | 98.56% [21205 / 21515] |

## T2-dev by format

| Format | Mask | Strict recall | Character precision |
| --- | --- | --- | --- |
| Prompt | model | 93.81% [182 / 194] | 98.08% [2041 / 2081] |
| Email | model | 93.25% [221 / 237] | 92.20% [3415 / 3704] |
| PDF | model | 91.44% [203 / 222] | 95.93% [2383 / 2484] |
| DOCX | model | 95.62% [131 / 137] | 93.93% [1687 / 1796] |
| CSV | model | 87.50% [189 / 216] | 100.00% [2144 / 2144] |
| Plain text | model | 87.84% [65 / 74] | 95.65% [747 / 781] |
| Prompt | regex+model | 94.33% [183 / 194] | 98.09% [2056 / 2096] |
| Email | regex+model | 94.51% [224 / 237] | 90.06% [3460 / 3842] |
| PDF | regex+model | 93.69% [208 / 222] | 96.01% [2430 / 2531] |
| DOCX | regex+model | 97.81% [134 / 137] | 94.08% [1732 / 1841] |
| CSV | regex+model | 87.50% [189 / 216] | 100.00% [2144 / 2144] |
| Plain text | regex+model | 87.84% [65 / 74] | 95.65% [747 / 781] |

## Swiss identifier recall

| Dataset | Type | Mask | Strict recall |
| --- | --- | --- | --- |
| t2-dev | AVS | model | 100.00% [84 / 84] |
| t2-dev | IBAN | model | 97.22% [70 / 72] |
| t2-dev | PHONE | model | 90.38% [94 / 104] |
| t1-swiss | AVS | model | 100.00% [168 / 168] |
| t1-swiss | IBAN | model | 85.51% [183 / 214] |
| t1-swiss | PHONE | model | 91.23% [364 / 399] |
| t2-dev | AVS | regex+model | 100.00% [84 / 84] |
| t2-dev | IBAN | regex+model | 100.00% [72 / 72] |
| t2-dev | PHONE | regex+model | 100.00% [104 / 104] |
| t1-swiss | AVS | regex+model | 100.00% [168 / 168] |
| t1-swiss | IBAN | regex+model | 99.53% [213 / 214] |
| t1-swiss | PHONE | regex+model | 100.00% [399 / 399] |

Use this checkpoint as the distillation teacher and the 7 December demo teacher.
