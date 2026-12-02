# T2-dev promotion check

**NO PROMOTION**

`v1-fixed` used 31 `POLICY31` prompts with a detection threshold of 0.40. Archive SHA-256 `6a6a0a9d20570ae04520c89959c5241b157859ae7ce0235b4d08672e8db476f7`.

## Promotion gates

| Model-only gate | Measured | Minimum | Result |
| --- | --- | --- | --- |
| T2-dev strict recall | 87.22% [942 / 1080] | 90.74% [980/1080] | Fail |
| T2-dev character precision | 94.76% [11975 / 12637] | 92.29% [12064/13072] | Pass |
| T1 OpenPII-1M strict recall | 98.54% [7169 / 7275] | 95.00% [95/100] | Pass |
| Swiss-set strict recall | 91.50% [5137 / 5614] | 94.00% [94/100] | Fail |

## Published GLiNER2-PII comparison (informational)

The candidate falls short of the 42-prompt comparison.

| T2-dev model-only measure | Measured | Requirement |
| --- | --- | --- |
| Protected entities | 942 | More than 959 |
| Character precision | 94.76% [11975 / 12637] | At least 12064/13072 |

## Dataset scores

| Dataset | Mask | Strict recall | Character precision |
| --- | --- | --- | --- |
| t2-dev | model | 87.22% [942 / 1080] | 94.76% [11975 / 12637] |
| t1-openpii-1m | model | 98.54% [7169 / 7275] | 99.40% [71348 / 71779] |
| t1-swiss | model | 91.50% [5137 / 5614] | 95.84% [58562 / 61105] |
| t2-dev | regex+model | 89.54% [967 / 1080] | 94.90% [12316 / 12978] |
| t1-openpii-1m | regex+model | 98.56% [7170 / 7275] | 99.40% [71365 / 71797] |
| t1-swiss | regex+model | 92.70% [5204 / 5614] | 95.86% [59736 / 62319] |

## T2-dev scores by format

| Format | Mask | Strict recall | Character precision |
| --- | --- | --- | --- |
| Prompt | model | 92.78% [180 / 194] | 96.86% [2003 / 2068] |
| Email | model | 92.41% [219 / 237] | 90.04% [3364 / 3736] |
| PDF | model | 86.49% [192 / 222] | 96.34% [2289 / 2376] |
| DOCX | model | 93.43% [128 / 137] | 94.93% [1648 / 1736] |
| CSV | model | 73.15% [158 / 216] | 99.18% [1930 / 1946] |
| Plain text | model | 87.84% [65 / 74] | 95.61% [741 / 775] |
| Prompt | regex+model | 94.33% [183 / 194] | 96.94% [2060 / 2125] |
| Email | regex+model | 95.36% [226 / 237] | 90.34% [3480 / 3852] |
| PDF | regex+model | 90.09% [200 / 222] | 96.45% [2363 / 2450] |
| DOCX | regex+model | 97.08% [133 / 137] | 95.13% [1719 / 1807] |
| CSV | regex+model | 74.07% [160 / 216] | 99.19% [1953 / 1969] |
| Plain text | regex+model | 87.84% [65 / 74] | 95.61% [741 / 775] |

## Historical model-only reference scores

| Detector at 0.50 | T2-dev strict recall | T2-dev character precision | T1 OpenPII-1M strict recall | Swiss-set strict recall |
| --- | --- | --- | --- | --- |
| Teacher v1, 35 prompts | 865/1080 | 11304/11964 | 7211/7275 | 5403/5614 |
| Published GLiNER2-PII, 42 prompts | 959/1080 | 12064/13072 | 5867/7275 | 4393/5614 |
| Published GLiNER2-PII, 35 prompts | 980/1080 | 12293/14063 | — | — |
