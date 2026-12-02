# Augmented Teacher v2 validation

**STOP BEFORE DEVELOPMENT SCORING**

T2-val and public validation are tuning sets. T2-dev, T1 and the Swiss set are development sets and their results are optimistic. Only T2-final is unbiased.

## Operating points

| Point | Mask | T2-val recall | T2-val precision | Public recall | CSV recall | Plain-text recall |
| --- | --- | --- | --- | --- | --- | --- |
| gliner2-card @ 0.5 | model | 87.21% [(2441/3) / 933] | 89.72% [(37862/3) / (42200/3)] | 76.00% [5221 / 6870] | 91.72% [(421/3) / 153] | 86.27% [88 / 102] |
| gliner2-card @ 0.5 | regex+model | 91.60% [(2564/3) / 933] | 90.14% [(39638/3) / (43976/3)] | 76.04% [5224 / 6870] | 93.68% [(430/3) / 153] | 86.27% [88 / 102] |
| teacher-v1-reference @ 0.5 | model | 84.89% [792 / 933] | 82.80% [(36346/3) / (43898/3)] | 95.55% [6564 / 6870] | 71.02% [(326/3) / 153] | 83.33% [85 / 102] |
| teacher-v1-reference @ 0.5 | regex+model | 87.57% [817 / 933] | 82.38% [(37582/3) / (45620/3)] | 95.55% [6564 / 6870] | 75.16% [115 / 153] | 83.33% [85 / 102] |
| teacher-v1-policy31 @ 0.5 | model | 83.67% [(2342/3) / 933] | 89.40% [(35918/3) / (40175/3)] | 92.17% [6332 / 6870] | 71.02% [(326/3) / 153] | 83.33% [85 / 102] |
| teacher-v1-policy31 @ 0.5 | regex+model | 86.71% [809 / 933] | 88.73% [12452 / 14033] | 92.17% [6332 / 6870] | 75.82% [116 / 153] | 83.33% [85 / 102] |
| Union M @ 0.5 | model | 96.93% [(2713/3) / 933] | 81.76% [(40285/3) / (49274/3)] | 96.08% [6601 / 6870] | 95.64% [(439/3) / 153] | 98.04% [100 / 102] |
| Union M @ 0.5 | regex+model | 98.32% [(2752/3) / 933] | 81.96% [(40846/3) / (49835/3)] | 96.08% [6601 / 6870] | 97.60% [(448/3) / 153] | 98.04% [100 / 102] |
| v2-aug-run2-e1 @ 0.5 | model | 90.46% [844 / 933] | 91.65% [(38159/3) / 13879] | 89.39% [6141 / 6870] | 85.84% [(394/3) / 153] | 88.24% [90 / 102] |
| v2-aug-run2-e1 @ 0.5 | regex+model | 92.18% [860 / 933] | 90.67% [12943 / (42824/3)] | 89.39% [6141 / 6870] | 88.89% [136 / 153] | 88.24% [90 / 102] |
| v2-aug-run2-e1 @ 0.4 | model | 91.68% [(2566/3) / 933] | 90.73% [(38527/3) / 14155] | 90.45% [6214 / 6870] | 88.02% [(404/3) / 153] | 90.20% [92 / 102] |
| v2-aug-run2-e1 @ 0.4 | regex+model | 93.14% [869 / 933] | 90.01% [13038 / (43457/3)] | 90.45% [6214 / 6870] | 90.85% [139 / 153] | 90.20% [92 / 102] |
| v2-aug-run2-e1 @ 0.45 | model | 91.00% [849 / 933] | 91.05% [12778 / (42101/3)] | 89.94% [6179 / 6870] | 87.15% [(400/3) / 153] | 88.24% [90 / 102] |
| v2-aug-run2-e1 @ 0.45 | regex+model | 92.60% [864 / 933] | 90.33% [12989 / (43139/3)] | 89.94% [6179 / 6870] | 90.20% [138 / 153] | 88.24% [90 / 102] |
| v2-aug-run2-e1 @ 0.55 | model | 89.35% [(2501/3) / 933] | 92.04% [12598 / 13687] | 88.60% [6087 / 6870] | 84.53% [(388/3) / 153] | 86.27% [88 / 102] |
| v2-aug-run2-e1 @ 0.55 | regex+model | 91.43% [853 / 933] | 90.73% [12865 / 14180] | 88.63% [6089 / 6870] | 87.58% [134 / 153] | 86.27% [88 / 102] |
| v2-aug-run2-e1 @ 0.6 | model | 88.25% [(2470/3) / 933] | 92.33% [12512 / 13552] | 87.60% [6018 / 6870] | 83.44% [(383/3) / 153] | 85.29% [87 / 102] |
| v2-aug-run2-e1 @ 0.6 | regex+model | 90.46% [844 / 933] | 90.82% [12795 / 14088] | 87.64% [6021 / 6870] | 86.93% [133 / 153] | 85.29% [87 / 102] |
| v2-aug-run2-e1 @ 0.65 | model | 86.75% [(2428/3) / 933] | 92.51% [12357 / 13358] | 86.51% [5943 / 6870] | 81.48% [(374/3) / 153] | 82.35% [84 / 102] |
| v2-aug-run2-e1 @ 0.65 | regex+model | 89.17% [832 / 933] | 90.99% [12666 / 13920] | 86.55% [5946 / 6870] | 84.97% [130 / 153] | 82.35% [84 / 102] |

## T2-val format and Swiss-type recall

| Point | Mask | Slice | Recall |
| --- | --- | --- | --- |
| gliner2-card @ 0.5 | model | Prompt | 90.19% [(533/3) / 197] |
| gliner2-card @ 0.5 | model | Email | 89.07% [(644/3) / 241] |
| gliner2-card @ 0.5 | model | PDF | 79.35% [(319/3) / 134] |
| gliner2-card @ 0.5 | model | DOCX | 81.76% [(260/3) / 106] |
| gliner2-card @ 0.5 | model | CSV | 91.72% [(421/3) / 153] |
| gliner2-card @ 0.5 | model | Plain text | 86.27% [88 / 102] |
| gliner2-card @ 0.5 | model | AVS | 47.02% [(79/3) / 56] |
| gliner2-card @ 0.5 | model | IBAN | 99.31% [(143/3) / 48] |
| gliner2-card @ 0.5 | model | PHONE | 84.72% [61 / 72] |
| gliner2-card @ 0.5 | regex+model | Prompt | 92.89% [183 / 197] |
| gliner2-card @ 0.5 | regex+model | Email | 91.70% [221 / 241] |
| gliner2-card @ 0.5 | regex+model | PDF | 89.05% [(358/3) / 134] |
| gliner2-card @ 0.5 | regex+model | DOCX | 94.34% [100 / 106] |
| gliner2-card @ 0.5 | regex+model | CSV | 93.68% [(430/3) / 153] |
| gliner2-card @ 0.5 | regex+model | Plain text | 86.27% [88 / 102] |
| gliner2-card @ 0.5 | regex+model | AVS | 100.00% [56 / 56] |
| gliner2-card @ 0.5 | regex+model | IBAN | 100.00% [48 / 48] |
| gliner2-card @ 0.5 | regex+model | PHONE | 100.00% [72 / 72] |
| teacher-v1-reference @ 0.5 | model | Prompt | 87.14% [(515/3) / 197] |
| teacher-v1-reference @ 0.5 | model | Email | 89.90% [(650/3) / 241] |
| teacher-v1-reference @ 0.5 | model | PDF | 87.81% [(353/3) / 134] |
| teacher-v1-reference @ 0.5 | model | DOCX | 87.11% [(277/3) / 106] |
| teacher-v1-reference @ 0.5 | model | CSV | 71.02% [(326/3) / 153] |
| teacher-v1-reference @ 0.5 | model | Plain text | 83.33% [85 / 102] |
| teacher-v1-reference @ 0.5 | model | AVS | 95.24% [(160/3) / 56] |
| teacher-v1-reference @ 0.5 | model | IBAN | 81.25% [39 / 48] |
| teacher-v1-reference @ 0.5 | model | PHONE | 81.48% [(176/3) / 72] |
| teacher-v1-reference @ 0.5 | regex+model | Prompt | 89.85% [177 / 197] |
| teacher-v1-reference @ 0.5 | regex+model | Email | 91.70% [221 / 241] |
| teacher-v1-reference @ 0.5 | regex+model | PDF | 90.30% [121 / 134] |
| teacher-v1-reference @ 0.5 | regex+model | DOCX | 92.45% [98 / 106] |
| teacher-v1-reference @ 0.5 | regex+model | CSV | 75.16% [115 / 153] |
| teacher-v1-reference @ 0.5 | regex+model | Plain text | 83.33% [85 / 102] |
| teacher-v1-reference @ 0.5 | regex+model | AVS | 100.00% [56 / 56] |
| teacher-v1-reference @ 0.5 | regex+model | IBAN | 100.00% [48 / 48] |
| teacher-v1-reference @ 0.5 | regex+model | PHONE | 100.00% [72 / 72] |
| teacher-v1-policy31 @ 0.5 | model | Prompt | 87.14% [(515/3) / 197] |
| teacher-v1-policy31 @ 0.5 | model | Email | 85.89% [207 / 241] |
| teacher-v1-policy31 @ 0.5 | model | PDF | 87.31% [117 / 134] |
| teacher-v1-policy31 @ 0.5 | model | DOCX | 86.16% [(274/3) / 106] |
| teacher-v1-policy31 @ 0.5 | model | CSV | 71.02% [(326/3) / 153] |
| teacher-v1-policy31 @ 0.5 | model | Plain text | 83.33% [85 / 102] |
| teacher-v1-policy31 @ 0.5 | model | AVS | 94.64% [53 / 56] |
| teacher-v1-policy31 @ 0.5 | model | IBAN | 75.00% [36 / 48] |
| teacher-v1-policy31 @ 0.5 | model | PHONE | 81.48% [(176/3) / 72] |
| teacher-v1-policy31 @ 0.5 | regex+model | Prompt | 89.85% [177 / 197] |
| teacher-v1-policy31 @ 0.5 | regex+model | Email | 88.52% [(640/3) / 241] |
| teacher-v1-policy31 @ 0.5 | regex+model | PDF | 90.05% [(362/3) / 134] |
| teacher-v1-policy31 @ 0.5 | regex+model | DOCX | 91.51% [97 / 106] |
| teacher-v1-policy31 @ 0.5 | regex+model | CSV | 75.82% [116 / 153] |
| teacher-v1-policy31 @ 0.5 | regex+model | Plain text | 83.33% [85 / 102] |
| teacher-v1-policy31 @ 0.5 | regex+model | AVS | 100.00% [56 / 56] |
| teacher-v1-policy31 @ 0.5 | regex+model | IBAN | 100.00% [48 / 48] |
| teacher-v1-policy31 @ 0.5 | regex+model | PHONE | 100.00% [72 / 72] |
| Union M @ 0.5 | model | Prompt | 96.95% [191 / 197] |
| Union M @ 0.5 | model | Email | 98.34% [237 / 241] |
| Union M @ 0.5 | model | PDF | 95.27% [(383/3) / 134] |
| Union M @ 0.5 | model | DOCX | 96.54% [(307/3) / 106] |
| Union M @ 0.5 | model | CSV | 95.64% [(439/3) / 153] |
| Union M @ 0.5 | model | Plain text | 98.04% [100 / 102] |
| Union M @ 0.5 | model | AVS | 97.02% [(163/3) / 56] |
| Union M @ 0.5 | model | IBAN | 99.31% [(143/3) / 48] |
| Union M @ 0.5 | model | PHONE | 84.72% [61 / 72] |
| Union M @ 0.5 | regex+model | Prompt | 98.48% [194 / 197] |
| Union M @ 0.5 | regex+model | Email | 98.76% [238 / 241] |
| Union M @ 0.5 | regex+model | PDF | 97.01% [130 / 134] |
| Union M @ 0.5 | regex+model | DOCX | 100.00% [106 / 106] |
| Union M @ 0.5 | regex+model | CSV | 97.60% [(448/3) / 153] |
| Union M @ 0.5 | regex+model | Plain text | 98.04% [100 / 102] |
| Union M @ 0.5 | regex+model | AVS | 100.00% [56 / 56] |
| Union M @ 0.5 | regex+model | IBAN | 100.00% [48 / 48] |
| Union M @ 0.5 | regex+model | PHONE | 100.00% [72 / 72] |
| v2-aug-run2-e1 @ 0.5 | model | Prompt | 90.69% [(536/3) / 197] |
| v2-aug-run2-e1 @ 0.5 | model | Email | 93.22% [(674/3) / 241] |
| v2-aug-run2-e1 @ 0.5 | model | PDF | 90.80% [(365/3) / 134] |
| v2-aug-run2-e1 @ 0.5 | model | DOCX | 92.14% [(293/3) / 106] |
| v2-aug-run2-e1 @ 0.5 | model | CSV | 85.84% [(394/3) / 153] |
| v2-aug-run2-e1 @ 0.5 | model | Plain text | 88.24% [90 / 102] |
| v2-aug-run2-e1 @ 0.5 | model | AVS | 95.24% [(160/3) / 56] |
| v2-aug-run2-e1 @ 0.5 | model | IBAN | 100.00% [48 / 48] |
| v2-aug-run2-e1 @ 0.5 | model | PHONE | 81.48% [(176/3) / 72] |
| v2-aug-run2-e1 @ 0.5 | regex+model | Prompt | 92.89% [183 / 197] |
| v2-aug-run2-e1 @ 0.5 | regex+model | Email | 93.78% [226 / 241] |
| v2-aug-run2-e1 @ 0.5 | regex+model | PDF | 93.28% [125 / 134] |
| v2-aug-run2-e1 @ 0.5 | regex+model | DOCX | 94.34% [100 / 106] |
| v2-aug-run2-e1 @ 0.5 | regex+model | CSV | 88.89% [136 / 153] |
| v2-aug-run2-e1 @ 0.5 | regex+model | Plain text | 88.24% [90 / 102] |
| v2-aug-run2-e1 @ 0.5 | regex+model | AVS | 100.00% [56 / 56] |
| v2-aug-run2-e1 @ 0.5 | regex+model | IBAN | 100.00% [48 / 48] |
| v2-aug-run2-e1 @ 0.5 | regex+model | PHONE | 100.00% [72 / 72] |
| v2-aug-run2-e1 @ 0.4 | model | Prompt | 91.88% [181 / 197] |
| v2-aug-run2-e1 @ 0.4 | model | Email | 94.19% [227 / 241] |
| v2-aug-run2-e1 @ 0.4 | model | PDF | 91.54% [(368/3) / 134] |
| v2-aug-run2-e1 @ 0.4 | model | DOCX | 92.45% [98 / 106] |
| v2-aug-run2-e1 @ 0.4 | model | CSV | 88.02% [(404/3) / 153] |
| v2-aug-run2-e1 @ 0.4 | model | Plain text | 90.20% [92 / 102] |
| v2-aug-run2-e1 @ 0.4 | model | AVS | 97.62% [(164/3) / 56] |
| v2-aug-run2-e1 @ 0.4 | model | IBAN | 100.00% [48 / 48] |
| v2-aug-run2-e1 @ 0.4 | model | PHONE | 82.87% [(179/3) / 72] |
| v2-aug-run2-e1 @ 0.4 | regex+model | Prompt | 93.91% [185 / 197] |
| v2-aug-run2-e1 @ 0.4 | regex+model | Email | 94.61% [228 / 241] |
| v2-aug-run2-e1 @ 0.4 | regex+model | PDF | 93.28% [125 / 134] |
| v2-aug-run2-e1 @ 0.4 | regex+model | DOCX | 94.34% [100 / 106] |
| v2-aug-run2-e1 @ 0.4 | regex+model | CSV | 90.85% [139 / 153] |
| v2-aug-run2-e1 @ 0.4 | regex+model | Plain text | 90.20% [92 / 102] |
| v2-aug-run2-e1 @ 0.4 | regex+model | AVS | 100.00% [56 / 56] |
| v2-aug-run2-e1 @ 0.4 | regex+model | IBAN | 100.00% [48 / 48] |
| v2-aug-run2-e1 @ 0.4 | regex+model | PHONE | 100.00% [72 / 72] |
| v2-aug-run2-e1 @ 0.45 | model | Prompt | 91.20% [(539/3) / 197] |
| v2-aug-run2-e1 @ 0.45 | model | Email | 93.78% [226 / 241] |
| v2-aug-run2-e1 @ 0.45 | model | PDF | 91.29% [(367/3) / 134] |
| v2-aug-run2-e1 @ 0.45 | model | DOCX | 92.14% [(293/3) / 106] |
| v2-aug-run2-e1 @ 0.45 | model | CSV | 87.15% [(400/3) / 153] |
| v2-aug-run2-e1 @ 0.45 | model | Plain text | 88.24% [90 / 102] |
| v2-aug-run2-e1 @ 0.45 | model | AVS | 96.43% [54 / 56] |
| v2-aug-run2-e1 @ 0.45 | model | IBAN | 100.00% [48 / 48] |
| v2-aug-run2-e1 @ 0.45 | model | PHONE | 81.94% [59 / 72] |
| v2-aug-run2-e1 @ 0.45 | regex+model | Prompt | 93.40% [184 / 197] |
| v2-aug-run2-e1 @ 0.45 | regex+model | Email | 94.19% [227 / 241] |
| v2-aug-run2-e1 @ 0.45 | regex+model | PDF | 93.28% [125 / 134] |
| v2-aug-run2-e1 @ 0.45 | regex+model | DOCX | 94.34% [100 / 106] |
| v2-aug-run2-e1 @ 0.45 | regex+model | CSV | 90.20% [138 / 153] |
| v2-aug-run2-e1 @ 0.45 | regex+model | Plain text | 88.24% [90 / 102] |
| v2-aug-run2-e1 @ 0.45 | regex+model | AVS | 100.00% [56 / 56] |
| v2-aug-run2-e1 @ 0.45 | regex+model | IBAN | 100.00% [48 / 48] |
| v2-aug-run2-e1 @ 0.45 | regex+model | PHONE | 100.00% [72 / 72] |
| v2-aug-run2-e1 @ 0.55 | model | Prompt | 89.17% [(527/3) / 197] |
| v2-aug-run2-e1 @ 0.55 | model | Email | 92.95% [224 / 241] |
| v2-aug-run2-e1 @ 0.55 | model | PDF | 90.05% [(362/3) / 134] |
| v2-aug-run2-e1 @ 0.55 | model | DOCX | 90.57% [96 / 106] |
| v2-aug-run2-e1 @ 0.55 | model | CSV | 84.53% [(388/3) / 153] |
| v2-aug-run2-e1 @ 0.55 | model | Plain text | 86.27% [88 / 102] |
| v2-aug-run2-e1 @ 0.55 | model | AVS | 90.48% [(152/3) / 56] |
| v2-aug-run2-e1 @ 0.55 | model | IBAN | 100.00% [48 / 48] |
| v2-aug-run2-e1 @ 0.55 | model | PHONE | 80.56% [58 / 72] |
| v2-aug-run2-e1 @ 0.55 | regex+model | Prompt | 91.88% [181 / 197] |
| v2-aug-run2-e1 @ 0.55 | regex+model | Email | 93.78% [226 / 241] |
| v2-aug-run2-e1 @ 0.55 | regex+model | PDF | 93.28% [125 / 134] |
| v2-aug-run2-e1 @ 0.55 | regex+model | DOCX | 93.40% [99 / 106] |
| v2-aug-run2-e1 @ 0.55 | regex+model | CSV | 87.58% [134 / 153] |
| v2-aug-run2-e1 @ 0.55 | regex+model | Plain text | 86.27% [88 / 102] |
| v2-aug-run2-e1 @ 0.55 | regex+model | AVS | 100.00% [56 / 56] |
| v2-aug-run2-e1 @ 0.55 | regex+model | IBAN | 100.00% [48 / 48] |
| v2-aug-run2-e1 @ 0.55 | regex+model | PHONE | 100.00% [72 / 72] |
| v2-aug-run2-e1 @ 0.6 | model | Prompt | 89.17% [(527/3) / 197] |
| v2-aug-run2-e1 @ 0.6 | model | Email | 91.29% [220 / 241] |
| v2-aug-run2-e1 @ 0.6 | model | PDF | 87.56% [(352/3) / 134] |
| v2-aug-run2-e1 @ 0.6 | model | DOCX | 90.25% [(287/3) / 106] |
| v2-aug-run2-e1 @ 0.6 | model | CSV | 83.44% [(383/3) / 153] |
| v2-aug-run2-e1 @ 0.6 | model | Plain text | 85.29% [87 / 102] |
| v2-aug-run2-e1 @ 0.6 | model | AVS | 89.29% [50 / 56] |
| v2-aug-run2-e1 @ 0.6 | model | IBAN | 100.00% [48 / 48] |
| v2-aug-run2-e1 @ 0.6 | model | PHONE | 79.63% [(172/3) / 72] |
| v2-aug-run2-e1 @ 0.6 | regex+model | Prompt | 91.88% [181 / 197] |
| v2-aug-run2-e1 @ 0.6 | regex+model | Email | 92.12% [222 / 241] |
| v2-aug-run2-e1 @ 0.6 | regex+model | PDF | 91.04% [122 / 134] |
| v2-aug-run2-e1 @ 0.6 | regex+model | DOCX | 93.40% [99 / 106] |
| v2-aug-run2-e1 @ 0.6 | regex+model | CSV | 86.93% [133 / 153] |
| v2-aug-run2-e1 @ 0.6 | regex+model | Plain text | 85.29% [87 / 102] |
| v2-aug-run2-e1 @ 0.6 | regex+model | AVS | 100.00% [56 / 56] |
| v2-aug-run2-e1 @ 0.6 | regex+model | IBAN | 100.00% [48 / 48] |
| v2-aug-run2-e1 @ 0.6 | regex+model | PHONE | 100.00% [72 / 72] |
| v2-aug-run2-e1 @ 0.65 | model | Prompt | 87.48% [(517/3) / 197] |
| v2-aug-run2-e1 @ 0.65 | model | Email | 90.32% [(653/3) / 241] |
| v2-aug-run2-e1 @ 0.65 | model | PDF | 86.57% [116 / 134] |
| v2-aug-run2-e1 @ 0.65 | model | DOCX | 89.31% [(284/3) / 106] |
| v2-aug-run2-e1 @ 0.65 | model | CSV | 81.48% [(374/3) / 153] |
| v2-aug-run2-e1 @ 0.65 | model | Plain text | 82.35% [84 / 102] |
| v2-aug-run2-e1 @ 0.65 | model | AVS | 85.71% [48 / 56] |
| v2-aug-run2-e1 @ 0.65 | model | IBAN | 100.00% [48 / 48] |
| v2-aug-run2-e1 @ 0.65 | model | PHONE | 79.63% [(172/3) / 72] |
| v2-aug-run2-e1 @ 0.65 | regex+model | Prompt | 90.36% [178 / 197] |
| v2-aug-run2-e1 @ 0.65 | regex+model | Email | 91.29% [220 / 241] |
| v2-aug-run2-e1 @ 0.65 | regex+model | PDF | 90.30% [121 / 134] |
| v2-aug-run2-e1 @ 0.65 | regex+model | DOCX | 93.40% [99 / 106] |
| v2-aug-run2-e1 @ 0.65 | regex+model | CSV | 84.97% [130 / 153] |
| v2-aug-run2-e1 @ 0.65 | regex+model | Plain text | 82.35% [84 / 102] |
| v2-aug-run2-e1 @ 0.65 | regex+model | AVS | 100.00% [56 / 56] |
| v2-aug-run2-e1 @ 0.65 | regex+model | IBAN | 100.00% [48 / 48] |
| v2-aug-run2-e1 @ 0.65 | regex+model | PHONE | 100.00% [72 / 72] |

## Validation floors

| Model-only measure | Minimum |
| --- | --- |
| T2-val precision | 18931/21100 |
| Public recall | 10393/11450 |
| CSV recall | 30023/45900 |
| Plain-text recall | 4297/5100 |

| Point | Missed floors |
| --- | --- |
| v2-aug-run2-e1 @ 0.5 | Public recall |
| v2-aug-run2-e1 @ 0.4 | Public recall |
| v2-aug-run2-e1 @ 0.45 | Public recall |
| v2-aug-run2-e1 @ 0.55 | Public recall |
| v2-aug-run2-e1 @ 0.6 | Public recall |
| v2-aug-run2-e1 @ 0.65 | Public recall, Plain-text recall |

## Paired model-only changes against the Round 2 v1-fixed screen

| Point | Reference | Weighted recall change | Weighted precision change | Public recall change | T2-val gained | T2-val lost | Public gained | Public lost |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| v2-aug-run2-e1 @ 0.5 | v1-fixed @ 0.5 | +2.39 | +0.91 | -0.99 | 145/3 | 26 | 45 | 113 |
| v2-aug-run2-e1 @ 0.4 | v1-fixed @ 0.4 | +0.68 | +0.99 | -0.47 | 104/3 | 85/3 | 40 | 72 |
| v2-aug-run2-e1 @ 0.45 | v1-fixed @ 0.45 | +1.04 | +0.63 | -0.70 | 115/3 | 86/3 | 43 | 91 |
| v2-aug-run2-e1 @ 0.55 | v1-fixed @ 0.55 | +2.14 | +1.17 | -1.16 | 149/3 | 89/3 | 62 | 142 |
| v2-aug-run2-e1 @ 0.6 | v1-fixed @ 0.6 | +3.00 | +1.41 | -1.44 | 170/3 | 86/3 | 61 | 160 |
| v2-aug-run2-e1 @ 0.65 | v1-fixed @ 0.65 | +3.25 | +1.70 | -1.86 | 182/3 | 91/3 | 62 | 190 |

## Run 1 aggregate model-only scores for comparison

| Checkpoint | Threshold | T2-val recall | T2-val precision | Public recall | CSV recall | Plain-text recall |
| --- | --- | --- | --- | --- | --- | --- |
| v2-aug-e1 | 0.50 | 2393/2799 | 36033/39433 | 3013/3435 | 364/459 | 83/102 |
| v2-aug-e2 | 0.50 | 824/933 | 4698/5207 | 1207/1374 | 22/27 | 44/51 |
| v2-aug-e1 | 0.40 | 2477/2799 | 37203/40844 | 2047/2290 | 22/27 | 29/34 |
| v2-aug-e1 | 0.45 | 2431/2799 | 36562/40103 | 6097/6870 | 122/153 | 14/17 |
| v2-aug-e1 | 0.55 | 260/311 | 35332/38659 | 5971/6870 | 353/459 | 83/102 |
| v2-aug-e1 | 0.60 | 2278/2799 | 6916/7563 | 2954/3435 | 347/459 | 79/102 |
| v2-aug-e1 | 0.65 | 2224/2799 | 17000/18569 | 2918/3435 | 343/459 | 13/17 |
| v2-aug-e2 | 0.40 | 850/933 | 38417/42671 | 1229/1374 | 389/459 | 46/51 |
| v2-aug-e2 | 0.45 | 841/933 | 19041/21127 | 2031/2290 | 389/459 | 89/102 |
| v2-aug-e2 | 0.55 | 2435/2799 | 12389/13698 | 2981/3435 | 122/153 | 43/51 |
| v2-aug-e2 | 0.60 | 805/933 | 36881/40602 | 984/1145 | 118/153 | 14/17 |
| v2-aug-e2 | 0.65 | 2362/2799 | 12119/13287 | 2921/3435 | 337/459 | 41/51 |
