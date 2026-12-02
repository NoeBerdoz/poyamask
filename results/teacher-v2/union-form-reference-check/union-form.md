# Union target-form validation

Reference verification complete.

Both reference rows reproduce the exact Round 2 counts.

## Model-only floors

- T2-val weighted strict recall > 2441/2799
- T2-val weighted character precision >= 18173/21949
- Public strict recall >= 10393/11450
- T2-val CSV strict recall >= 40723/45900
- T2-val plain-text strict recall >= 4247/5100
- Published-42 weighted character precision reference 18931/21100

Realistic rows have weight 1, planted rows 1/3, and public rows 1. Counts are pooled before division. Gains and losses use the published-42 model-only mask as the reference in both columns.

The verdict selects the distillation target for NoeBerdoz/tsm-machledata-anonymizer#68. The student's own measurements determine O1–O3, with union recall retention reported alongside.

## gliner2-card at 0.50

| Slice | Model recall | Model precision | Regex + model recall | Regex + model precision |
| --- | --- | --- | --- | --- |
| T2-val pooled | 87.21% [(2441/3) / 933] | 89.72% [(37862/3) / (42200/3)] | 91.60% [(2564/3) / 933] | 90.14% [(39638/3) / (43976/3)] |
| realistic | 90.04% [615 / 683] | 90.65% [9402 / 10372] | 90.04% [615 / 683] | 90.65% [9402 / 10372] |
| planted | 79.47% [(596/3) / 250] | 87.12% [(9656/3) / (11084/3)] | 95.87% [(719/3) / 250] | 88.90% [(11432/3) / (12860/3)] |
| Prompt | 90.19% [(533/3) / 197] | 93.39% [(8132/3) / (8708/3)] | 92.89% [183 / 197] | 93.56% [2790 / 2982] |
| Email | 89.07% [(644/3) / 241] | 88.41% [(11834/3) / (13385/3)] | 91.70% [221 / 241] | 88.65% [4037 / 4554] |
| PDF | 79.35% [(319/3) / 134] | 88.45% [(4711/3) / (5326/3)] | 89.05% [(358/3) / 134] | 89.56% [(5278/3) / (5893/3)] |
| DOCX | 81.76% [(260/3) / 106] | 89.18% [(4007/3) / (4493/3)] | 94.34% [100 / 106] | 90.38% [1522 / 1684] |
| CSV | 91.72% [(421/3) / 153] | 85.82% [(5227/3) / (6091/3)] | 93.68% [(430/3) / 153] | 86.12% [(5362/3) / (6226/3)] |
| Plain text | 86.27% [88 / 102] | 94.14% [1317 / 1399] | 86.27% [88 / 102] | 94.14% [1317 / 1399] |
| Swiss | 76.70% [135 / 176] | — | 100.00% [176 / 176] | — |
| Other | 89.65% [(2036/3) / 757] | — | 89.65% [(2036/3) / 757] | — |
| Public | 76.00% [5221 / 6870] | 87.62% [61123 / 69763] | 76.04% [5224 / 6870] | 87.61% [61165 / 69815] |
| Weighted entities gained vs published-42 | 0 | — | 41 | — |
| Weighted entities lost vs published-42 | 0 | — | 0 | — |

## teacher-v1-reference at 0.50

| Slice | Model recall | Model precision | Regex + model recall | Regex + model precision |
| --- | --- | --- | --- | --- |
| T2-val pooled | 84.89% [792 / 933] | 82.80% [(36346/3) / (43898/3)] | 87.57% [817 / 933] | 82.38% [(37582/3) / (45620/3)] |
| realistic | 85.36% [583 / 683] | 82.07% [8795 / 10717] | 85.36% [583 / 683] | 81.58% [8795 / 10781] |
| planted | 83.60% [209 / 250] | 84.80% [(9961/3) / (11747/3)] | 93.60% [234 / 250] | 84.33% [(11197/3) / (13277/3)] |
| Prompt | 87.14% [(515/3) / 197] | 91.19% [(7643/3) / (8381/3)] | 89.85% [177 / 197] | 91.47% [2639 / 2885] |
| Email | 89.90% [(650/3) / 241] | 83.69% [(11803/3) / (14104/3)] | 91.70% [221 / 241] | 81.23% [(12058/3) / (14845/3)] |
| PDF | 87.81% [(353/3) / 134] | 82.22% [(5056/3) / (6149/3)] | 90.30% [121 / 134] | 82.66% [1737 / (6304/3)] |
| DOCX | 87.11% [(277/3) / 106] | 84.51% [(4156/3) / (4918/3)] | 92.45% [98 / 106] | 85.34% [1479 / 1733] |
| CSV | 71.02% [(326/3) / 153] | 67.68% [(4184/3) / (6182/3)] | 75.16% [115 / 153] | 69.04% [1485 / 2151] |
| Plain text | 83.33% [85 / 102] | 84.15% [1168 / 1388] | 83.33% [85 / 102] | 84.15% [1168 / 1388] |
| Swiss | 85.80% [151 / 176] | — | 100.00% [176 / 176] | — |
| Other | 84.68% [641 / 757] | — | 84.68% [641 / 757] | — |
| Public | 95.55% [6564 / 6870] | 95.33% [70208 / 73651] | 95.55% [6564 / 6870] | 95.26% [70208 / 73705] |
| Weighted entities gained vs published-42 | 272/3 | — | 311/3 | — |
| Weighted entities lost vs published-42 | 337/3 | — | 301/3 | — |
