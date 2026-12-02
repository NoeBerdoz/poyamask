# Augmented Teacher v3 validation

**STOP BEFORE DEVELOPMENT SCORING**

T2-val and public validation are tuning sets. T2-dev, T1 and the Swiss set are development sets and their results are optimistic. Only T2-final is unbiased.

No point met all four validation floors.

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
| v3-aug-e1 @ 0.5 | model | 89.60% [836 / 933] | 91.34% [(37906/3) / (41498/3)] | 89.16% [6125 / 6870] | 84.97% [130 / 153] | 85.29% [87 / 102] |
| v3-aug-e1 @ 0.5 | regex+model | 91.21% [851 / 933] | 90.27% [12858 / (42733/3)] | 89.16% [6125 / 6870] | 86.93% [133 / 153] | 85.29% [87 / 102] |
| v3-aug-e1 @ 0.4 | model | 91.89% [(2572/3) / 933] | 90.77% [(38530/3) / 14150] | 90.44% [6213 / 6870] | 86.93% [133 / 153] | 89.22% [91 / 102] |
| v3-aug-e1 @ 0.4 | regex+model | 93.35% [871 / 933] | 89.71% [13044 / (43619/3)] | 90.44% [6213 / 6870] | 88.89% [136 / 153] | 89.22% [91 / 102] |
| v3-aug-e1 @ 0.45 | model | 91.07% [(2549/3) / 933] | 91.14% [(38291/3) / 14004] | 89.80% [6169 / 6870] | 86.27% [132 / 153] | 87.25% [89 / 102] |
| v3-aug-e1 @ 0.45 | regex+model | 92.60% [864 / 933] | 90.08% [12974 / (43210/3)] | 89.80% [6169 / 6870] | 88.24% [135 / 153] | 87.25% [89 / 102] |
| v3-aug-e1 @ 0.55 | model | 87.96% [(2462/3) / 933] | 91.65% [(37364/3) / 13589] | 88.14% [6055 / 6870] | 84.75% [(389/3) / 153] | 81.37% [83 / 102] |
| v3-aug-e1 @ 0.55 | regex+model | 89.96% [(2518/3) / 933] | 90.58% [(38182/3) / (42152/3)] | 88.15% [6056 / 6870] | 86.93% [133 / 153] | 81.37% [83 / 102] |
| v3-aug-e1 @ 0.6 | model | 86.85% [(2431/3) / 933] | 91.81% [(37055/3) / 13454] | 86.93% [5972 / 6870] | 84.10% [(386/3) / 153] | 80.39% [82 / 102] |
| v3-aug-e1 @ 0.6 | regex+model | 89.14% [(2495/3) / 933] | 90.75% [(37996/3) / (41870/3)] | 86.96% [5974 / 6870] | 86.27% [132 / 153] | 80.39% [82 / 102] |
| v3-aug-e1 @ 0.65 | model | 84.42% [(2363/3) / 933] | 91.95% [(36236/3) / 13136] | 85.71% [5888 / 6870] | 82.14% [(377/3) / 153] | 73.53% [75 / 102] |
| v3-aug-e1 @ 0.65 | regex+model | 86.96% [(2434/3) / 933] | 90.88% [(37274/3) / 13671] | 85.74% [5890 / 6870] | 84.31% [129 / 153] | 73.53% [75 / 102] |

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
| v3-aug-e1 @ 0.5 | model | Prompt | 90.69% [(536/3) / 197] |
| v3-aug-e1 @ 0.5 | model | Email | 91.70% [221 / 241] |
| v3-aug-e1 @ 0.5 | model | PDF | 93.03% [(374/3) / 134] |
| v3-aug-e1 @ 0.5 | model | DOCX | 89.31% [(284/3) / 106] |
| v3-aug-e1 @ 0.5 | model | CSV | 84.97% [130 / 153] |
| v3-aug-e1 @ 0.5 | model | Plain text | 85.29% [87 / 102] |
| v3-aug-e1 @ 0.5 | model | AVS | 93.45% [(157/3) / 56] |
| v3-aug-e1 @ 0.5 | model | IBAN | 99.31% [(143/3) / 48] |
| v3-aug-e1 @ 0.5 | model | PHONE | 84.72% [61 / 72] |
| v3-aug-e1 @ 0.5 | regex+model | Prompt | 92.39% [182 / 197] |
| v3-aug-e1 @ 0.5 | regex+model | Email | 92.53% [223 / 241] |
| v3-aug-e1 @ 0.5 | regex+model | PDF | 94.78% [127 / 134] |
| v3-aug-e1 @ 0.5 | regex+model | DOCX | 93.40% [99 / 106] |
| v3-aug-e1 @ 0.5 | regex+model | CSV | 86.93% [133 / 153] |
| v3-aug-e1 @ 0.5 | regex+model | Plain text | 85.29% [87 / 102] |
| v3-aug-e1 @ 0.5 | regex+model | AVS | 100.00% [56 / 56] |
| v3-aug-e1 @ 0.5 | regex+model | IBAN | 100.00% [48 / 48] |
| v3-aug-e1 @ 0.5 | regex+model | PHONE | 100.00% [72 / 72] |
| v3-aug-e1 @ 0.4 | model | Prompt | 92.39% [182 / 197] |
| v3-aug-e1 @ 0.4 | model | Email | 93.50% [(676/3) / 241] |
| v3-aug-e1 @ 0.4 | model | PDF | 94.78% [127 / 134] |
| v3-aug-e1 @ 0.4 | model | DOCX | 93.40% [99 / 106] |
| v3-aug-e1 @ 0.4 | model | CSV | 86.93% [133 / 153] |
| v3-aug-e1 @ 0.4 | model | Plain text | 89.22% [91 / 102] |
| v3-aug-e1 @ 0.4 | model | AVS | 95.24% [(160/3) / 56] |
| v3-aug-e1 @ 0.4 | model | IBAN | 100.00% [48 / 48] |
| v3-aug-e1 @ 0.4 | model | PHONE | 84.72% [61 / 72] |
| v3-aug-e1 @ 0.4 | regex+model | Prompt | 93.91% [185 / 197] |
| v3-aug-e1 @ 0.4 | regex+model | Email | 94.19% [227 / 241] |
| v3-aug-e1 @ 0.4 | regex+model | PDF | 96.27% [129 / 134] |
| v3-aug-e1 @ 0.4 | regex+model | DOCX | 97.17% [103 / 106] |
| v3-aug-e1 @ 0.4 | regex+model | CSV | 88.89% [136 / 153] |
| v3-aug-e1 @ 0.4 | regex+model | Plain text | 89.22% [91 / 102] |
| v3-aug-e1 @ 0.4 | regex+model | AVS | 100.00% [56 / 56] |
| v3-aug-e1 @ 0.4 | regex+model | IBAN | 100.00% [48 / 48] |
| v3-aug-e1 @ 0.4 | regex+model | PHONE | 100.00% [72 / 72] |
| v3-aug-e1 @ 0.45 | model | Prompt | 91.88% [181 / 197] |
| v3-aug-e1 @ 0.45 | model | Email | 93.08% [(673/3) / 241] |
| v3-aug-e1 @ 0.45 | model | PDF | 93.78% [(377/3) / 134] |
| v3-aug-e1 @ 0.45 | model | DOCX | 92.14% [(293/3) / 106] |
| v3-aug-e1 @ 0.45 | model | CSV | 86.27% [132 / 153] |
| v3-aug-e1 @ 0.45 | model | Plain text | 87.25% [89 / 102] |
| v3-aug-e1 @ 0.45 | model | AVS | 94.05% [(158/3) / 56] |
| v3-aug-e1 @ 0.45 | model | IBAN | 100.00% [48 / 48] |
| v3-aug-e1 @ 0.45 | model | PHONE | 84.72% [61 / 72] |
| v3-aug-e1 @ 0.45 | regex+model | Prompt | 93.40% [184 / 197] |
| v3-aug-e1 @ 0.45 | regex+model | Email | 93.78% [226 / 241] |
| v3-aug-e1 @ 0.45 | regex+model | PDF | 95.52% [128 / 134] |
| v3-aug-e1 @ 0.45 | regex+model | DOCX | 96.23% [102 / 106] |
| v3-aug-e1 @ 0.45 | regex+model | CSV | 88.24% [135 / 153] |
| v3-aug-e1 @ 0.45 | regex+model | Plain text | 87.25% [89 / 102] |
| v3-aug-e1 @ 0.45 | regex+model | AVS | 100.00% [56 / 56] |
| v3-aug-e1 @ 0.45 | regex+model | IBAN | 100.00% [48 / 48] |
| v3-aug-e1 @ 0.45 | regex+model | PHONE | 100.00% [72 / 72] |
| v3-aug-e1 @ 0.55 | model | Prompt | 89.68% [(530/3) / 197] |
| v3-aug-e1 @ 0.55 | model | Email | 90.32% [(653/3) / 241] |
| v3-aug-e1 @ 0.55 | model | PDF | 91.29% [(367/3) / 134] |
| v3-aug-e1 @ 0.55 | model | DOCX | 86.16% [(274/3) / 106] |
| v3-aug-e1 @ 0.55 | model | CSV | 84.75% [(389/3) / 153] |
| v3-aug-e1 @ 0.55 | model | Plain text | 81.37% [83 / 102] |
| v3-aug-e1 @ 0.55 | model | AVS | 87.50% [49 / 56] |
| v3-aug-e1 @ 0.55 | model | IBAN | 99.31% [(143/3) / 48] |
| v3-aug-e1 @ 0.55 | model | PHONE | 84.26% [(182/3) / 72] |
| v3-aug-e1 @ 0.55 | regex+model | Prompt | 91.88% [181 / 197] |
| v3-aug-e1 @ 0.55 | regex+model | Email | 91.29% [220 / 241] |
| v3-aug-e1 @ 0.55 | regex+model | PDF | 93.28% [125 / 134] |
| v3-aug-e1 @ 0.55 | regex+model | DOCX | 91.82% [(292/3) / 106] |
| v3-aug-e1 @ 0.55 | regex+model | CSV | 86.93% [133 / 153] |
| v3-aug-e1 @ 0.55 | regex+model | Plain text | 81.37% [83 / 102] |
| v3-aug-e1 @ 0.55 | regex+model | AVS | 100.00% [56 / 56] |
| v3-aug-e1 @ 0.55 | regex+model | IBAN | 100.00% [48 / 48] |
| v3-aug-e1 @ 0.55 | regex+model | PHONE | 100.00% [72 / 72] |
| v3-aug-e1 @ 0.6 | model | Prompt | 88.16% [(521/3) / 197] |
| v3-aug-e1 @ 0.6 | model | Email | 89.21% [215 / 241] |
| v3-aug-e1 @ 0.6 | model | PDF | 90.05% [(362/3) / 134] |
| v3-aug-e1 @ 0.6 | model | DOCX | 85.22% [(271/3) / 106] |
| v3-aug-e1 @ 0.6 | model | CSV | 84.10% [(386/3) / 153] |
| v3-aug-e1 @ 0.6 | model | Plain text | 80.39% [82 / 102] |
| v3-aug-e1 @ 0.6 | model | AVS | 83.93% [47 / 56] |
| v3-aug-e1 @ 0.6 | model | IBAN | 97.92% [47 / 48] |
| v3-aug-e1 @ 0.6 | model | PHONE | 84.26% [(182/3) / 72] |
| v3-aug-e1 @ 0.6 | regex+model | Prompt | 90.69% [(536/3) / 197] |
| v3-aug-e1 @ 0.6 | regex+model | Email | 90.46% [218 / 241] |
| v3-aug-e1 @ 0.6 | regex+model | PDF | 92.54% [124 / 134] |
| v3-aug-e1 @ 0.6 | regex+model | DOCX | 91.51% [97 / 106] |
| v3-aug-e1 @ 0.6 | regex+model | CSV | 86.27% [132 / 153] |
| v3-aug-e1 @ 0.6 | regex+model | Plain text | 80.39% [82 / 102] |
| v3-aug-e1 @ 0.6 | regex+model | AVS | 100.00% [56 / 56] |
| v3-aug-e1 @ 0.6 | regex+model | IBAN | 100.00% [48 / 48] |
| v3-aug-e1 @ 0.6 | regex+model | PHONE | 100.00% [72 / 72] |
| v3-aug-e1 @ 0.65 | model | Prompt | 86.46% [(511/3) / 197] |
| v3-aug-e1 @ 0.65 | model | Email | 87.69% [(634/3) / 241] |
| v3-aug-e1 @ 0.65 | model | PDF | 86.07% [(346/3) / 134] |
| v3-aug-e1 @ 0.65 | model | DOCX | 84.91% [90 / 106] |
| v3-aug-e1 @ 0.65 | model | CSV | 82.14% [(377/3) / 153] |
| v3-aug-e1 @ 0.65 | model | Plain text | 73.53% [75 / 102] |
| v3-aug-e1 @ 0.65 | model | AVS | 79.76% [(134/3) / 56] |
| v3-aug-e1 @ 0.65 | model | IBAN | 97.92% [47 / 48] |
| v3-aug-e1 @ 0.65 | model | PHONE | 84.26% [(182/3) / 72] |
| v3-aug-e1 @ 0.65 | regex+model | Prompt | 89.00% [(526/3) / 197] |
| v3-aug-e1 @ 0.65 | regex+model | Email | 89.21% [215 / 241] |
| v3-aug-e1 @ 0.65 | regex+model | PDF | 89.55% [120 / 134] |
| v3-aug-e1 @ 0.65 | regex+model | DOCX | 91.51% [97 / 106] |
| v3-aug-e1 @ 0.65 | regex+model | CSV | 84.31% [129 / 153] |
| v3-aug-e1 @ 0.65 | regex+model | Plain text | 73.53% [75 / 102] |
| v3-aug-e1 @ 0.65 | regex+model | AVS | 100.00% [56 / 56] |
| v3-aug-e1 @ 0.65 | regex+model | IBAN | 100.00% [48 / 48] |
| v3-aug-e1 @ 0.65 | regex+model | PHONE | 100.00% [72 / 72] |

## Validation floors

| Model-only measure | Minimum |
| --- | --- |
| T2-val precision | 18931/21100 |
| Public recall | 10393/11450 |
| CSV recall | 30023/45900 |
| Plain-text recall | 4297/5100 |

| Point | Missed floors |
| --- | --- |
| v3-aug-e1 @ 0.5 | Public recall |
| v3-aug-e1 @ 0.4 | Public recall |
| v3-aug-e1 @ 0.45 | Public recall |
| v3-aug-e1 @ 0.55 | Public recall, Plain-text recall |
| v3-aug-e1 @ 0.6 | Public recall, Plain-text recall |
| v3-aug-e1 @ 0.65 | Public recall, Plain-text recall |

## Paired model-only changes against v2 run 2 at 0.40

| Point | Reference | Weighted recall change | Weighted precision change | Public recall change | T2-val gained | T2-val lost | Public gained | Public lost |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| v3-aug-e1 @ 0.5 | v2-aug-run2-e1 @ 0.4 | -2.07 | +0.62 | -1.30 | 71/3 | 43 | 64 | 153 |
| v3-aug-e1 @ 0.4 | v2-aug-run2-e1 @ 0.4 | +0.21 | +0.04 | -0.01 | 95/3 | 89/3 | 78 | 79 |
| v3-aug-e1 @ 0.45 | v2-aug-run2-e1 @ 0.4 | -0.61 | +0.42 | -0.66 | 88/3 | 35 | 67 | 112 |
| v3-aug-e1 @ 0.55 | v2-aug-run2-e1 @ 0.4 | -3.72 | +0.93 | -2.31 | 65/3 | 169/3 | 54 | 213 |
| v3-aug-e1 @ 0.6 | v2-aug-run2-e1 @ 0.4 | -4.82 | +1.08 | -3.52 | 61/3 | 196/3 | 47 | 289 |
| v3-aug-e1 @ 0.65 | v2-aug-run2-e1 @ 0.4 | -7.25 | +1.22 | -4.75 | 49/3 | 84 | 41 | 367 |
