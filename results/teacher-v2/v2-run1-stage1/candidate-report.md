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
| v2-aug-e1 @ 0.5 | model | 85.49% [(2393/3) / 933] | 91.38% [12011 / (39433/3)] | 87.71% [6026 / 6870] | 79.30% [(364/3) / 153] | 81.37% [83 / 102] |
| v2-aug-e1 @ 0.5 | regex+model | 88.92% [(2489/3) / 933] | 89.77% [(37588/3) / (41873/3)] | 87.77% [6030 / 6870] | 83.01% [127 / 153] | 81.37% [83 / 102] |
| v2-aug-e2 @ 0.5 | model | 88.32% [824 / 933] | 90.22% [12528 / (41656/3)] | 87.85% [6035 / 6870] | 81.48% [(374/3) / 153] | 86.27% [88 / 102] |
| v2-aug-e2 @ 0.5 | regex+model | 90.18% [(2524/3) / 933] | 89.62% [12785 / (42799/3)] | 87.89% [6038 / 6870] | 83.66% [128 / 153] | 86.27% [88 / 102] |
| v2-aug-e1 @ 0.4 | model | 88.50% [(2477/3) / 933] | 91.09% [12401 / (40844/3)] | 89.39% [6141 / 6870] | 81.48% [(374/3) / 153] | 85.29% [87 / 102] |
| v2-aug-e1 @ 0.4 | regex+model | 90.78% [847 / 933] | 89.40% [12730 / (42716/3)] | 89.43% [6144 / 6870] | 84.31% [129 / 153] | 85.29% [87 / 102] |
| v2-aug-e1 @ 0.45 | model | 86.85% [(2431/3) / 933] | 91.17% [(36562/3) / (40103/3)] | 88.75% [6097 / 6870] | 79.74% [122 / 153] | 82.35% [84 / 102] |
| v2-aug-e1 @ 0.45 | regex+model | 89.57% [(2507/3) / 933] | 89.51% [12588 / (42190/3)] | 88.79% [6100 / 6870] | 83.01% [127 / 153] | 82.35% [84 / 102] |
| v2-aug-e1 @ 0.55 | model | 83.60% [780 / 933] | 91.39% [(35332/3) / (38659/3)] | 86.91% [5971 / 6870] | 76.91% [(353/3) / 153] | 81.37% [83 / 102] |
| v2-aug-e1 @ 0.55 | regex+model | 87.57% [817 / 933] | 89.82% [12390 / 13794] | 86.97% [5975 / 6870] | 81.05% [124 / 153] | 81.37% [83 / 102] |
| v2-aug-e1 @ 0.6 | model | 81.39% [(2278/3) / 933] | 91.45% [(34580/3) / 12605] | 86.00% [5908 / 6870] | 75.60% [(347/3) / 153] | 77.45% [79 / 102] |
| v2-aug-e1 @ 0.6 | regex+model | 85.78% [(2401/3) / 933] | 89.70% [(36622/3) / (40826/3)] | 86.06% [5912 / 6870] | 79.74% [122 / 153] | 77.45% [79 / 102] |
| v2-aug-e1 @ 0.65 | model | 79.46% [(2224/3) / 933] | 91.55% [(34000/3) / (37138/3)] | 84.95% [5836 / 6870] | 74.73% [(343/3) / 153] | 76.47% [78 / 102] |
| v2-aug-e1 @ 0.65 | regex+model | 84.14% [785 / 933] | 89.81% [12061 / 13430] | 85.01% [5840 / 6870] | 79.74% [122 / 153] | 76.47% [78 / 102] |
| v2-aug-e2 @ 0.4 | model | 91.10% [850 / 933] | 90.03% [(38417/3) / (42671/3)] | 89.45% [6145 / 6870] | 84.75% [(389/3) / 153] | 90.20% [92 / 102] |
| v2-aug-e2 @ 0.4 | regex+model | 92.60% [864 / 933] | 89.41% [13014 / 14556] | 89.45% [6145 / 6870] | 86.93% [133 / 153] | 90.20% [92 / 102] |
| v2-aug-e2 @ 0.45 | model | 90.14% [841 / 933] | 90.13% [12694 / (42254/3)] | 88.69% [6093 / 6870] | 84.75% [(389/3) / 153] | 87.25% [89 / 102] |
| v2-aug-e2 @ 0.45 | regex+model | 91.75% [856 / 933] | 89.51% [12918 / (43298/3)] | 88.70% [6094 / 6870] | 86.93% [133 / 153] | 87.25% [89 / 102] |
| v2-aug-e2 @ 0.55 | model | 87.00% [(2435/3) / 933] | 90.44% [12389 / 13698] | 86.78% [5962 / 6870] | 79.74% [122 / 153] | 84.31% [86 / 102] |
| v2-aug-e2 @ 0.55 | regex+model | 88.92% [(2489/3) / 933] | 89.83% [(37961/3) / (42260/3)] | 86.83% [5965 / 6870] | 82.35% [126 / 153] | 84.31% [86 / 102] |
| v2-aug-e2 @ 0.6 | model | 86.28% [805 / 933] | 90.84% [(36881/3) / 13534] | 85.94% [5904 / 6870] | 77.12% [118 / 153] | 82.35% [84 / 102] |
| v2-aug-e2 @ 0.6 | regex+model | 88.28% [(2471/3) / 933] | 90.00% [(37709/3) / 13967] | 85.98% [5907 / 6870] | 79.74% [122 / 153] | 82.35% [84 / 102] |
| v2-aug-e2 @ 0.65 | model | 84.39% [(2362/3) / 933] | 91.21% [12119 / 13287] | 85.04% [5842 / 6870] | 73.42% [(337/3) / 153] | 80.39% [82 / 102] |
| v2-aug-e2 @ 0.65 | regex+model | 86.46% [(2420/3) / 933] | 90.35% [(37208/3) / (41183/3)] | 85.08% [5845 / 6870] | 76.25% [(350/3) / 153] | 80.39% [82 / 102] |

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
| v2-aug-e1 @ 0.5 | model | Prompt | 89.17% [(527/3) / 197] |
| v2-aug-e1 @ 0.5 | model | Email | 88.24% [(638/3) / 241] |
| v2-aug-e1 @ 0.5 | model | PDF | 83.33% [(335/3) / 134] |
| v2-aug-e1 @ 0.5 | model | DOCX | 88.05% [(280/3) / 106] |
| v2-aug-e1 @ 0.5 | model | CSV | 79.30% [(364/3) / 153] |
| v2-aug-e1 @ 0.5 | model | Plain text | 81.37% [83 / 102] |
| v2-aug-e1 @ 0.5 | model | AVS | 82.14% [46 / 56] |
| v2-aug-e1 @ 0.5 | model | IBAN | 79.17% [38 / 48] |
| v2-aug-e1 @ 0.5 | model | PHONE | 83.33% [60 / 72] |
| v2-aug-e1 @ 0.5 | regex+model | Prompt | 92.39% [182 / 197] |
| v2-aug-e1 @ 0.5 | regex+model | Email | 92.53% [223 / 241] |
| v2-aug-e1 @ 0.5 | regex+model | PDF | 87.31% [117 / 134] |
| v2-aug-e1 @ 0.5 | regex+model | DOCX | 92.14% [(293/3) / 106] |
| v2-aug-e1 @ 0.5 | regex+model | CSV | 83.01% [127 / 153] |
| v2-aug-e1 @ 0.5 | regex+model | Plain text | 81.37% [83 / 102] |
| v2-aug-e1 @ 0.5 | regex+model | AVS | 100.00% [56 / 56] |
| v2-aug-e1 @ 0.5 | regex+model | IBAN | 100.00% [48 / 48] |
| v2-aug-e1 @ 0.5 | regex+model | PHONE | 100.00% [72 / 72] |
| v2-aug-e2 @ 0.5 | model | Prompt | 87.65% [(518/3) / 197] |
| v2-aug-e2 @ 0.5 | model | Email | 92.25% [(667/3) / 241] |
| v2-aug-e2 @ 0.5 | model | PDF | 90.55% [(364/3) / 134] |
| v2-aug-e2 @ 0.5 | model | DOCX | 89.62% [95 / 106] |
| v2-aug-e2 @ 0.5 | model | CSV | 81.48% [(374/3) / 153] |
| v2-aug-e2 @ 0.5 | model | Plain text | 86.27% [88 / 102] |
| v2-aug-e2 @ 0.5 | model | AVS | 91.67% [(154/3) / 56] |
| v2-aug-e2 @ 0.5 | model | IBAN | 97.22% [(140/3) / 48] |
| v2-aug-e2 @ 0.5 | model | PHONE | 84.26% [(182/3) / 72] |
| v2-aug-e2 @ 0.5 | regex+model | Prompt | 89.85% [177 / 197] |
| v2-aug-e2 @ 0.5 | regex+model | Email | 94.19% [227 / 241] |
| v2-aug-e2 @ 0.5 | regex+model | PDF | 92.79% [(373/3) / 134] |
| v2-aug-e2 @ 0.5 | regex+model | DOCX | 91.51% [97 / 106] |
| v2-aug-e2 @ 0.5 | regex+model | CSV | 83.66% [128 / 153] |
| v2-aug-e2 @ 0.5 | regex+model | Plain text | 86.27% [88 / 102] |
| v2-aug-e2 @ 0.5 | regex+model | AVS | 100.00% [56 / 56] |
| v2-aug-e2 @ 0.5 | regex+model | IBAN | 100.00% [48 / 48] |
| v2-aug-e2 @ 0.5 | regex+model | PHONE | 100.00% [72 / 72] |
| v2-aug-e1 @ 0.4 | model | Prompt | 90.36% [178 / 197] |
| v2-aug-e1 @ 0.4 | model | Email | 92.95% [224 / 241] |
| v2-aug-e1 @ 0.4 | model | PDF | 87.56% [(352/3) / 134] |
| v2-aug-e1 @ 0.4 | model | DOCX | 89.31% [(284/3) / 106] |
| v2-aug-e1 @ 0.4 | model | CSV | 81.48% [(374/3) / 153] |
| v2-aug-e1 @ 0.4 | model | Plain text | 85.29% [87 / 102] |
| v2-aug-e1 @ 0.4 | model | AVS | 89.29% [50 / 56] |
| v2-aug-e1 @ 0.4 | model | IBAN | 92.36% [(133/3) / 48] |
| v2-aug-e1 @ 0.4 | model | PHONE | 83.80% [(181/3) / 72] |
| v2-aug-e1 @ 0.4 | regex+model | Prompt | 92.89% [183 / 197] |
| v2-aug-e1 @ 0.4 | regex+model | Email | 95.02% [229 / 241] |
| v2-aug-e1 @ 0.4 | regex+model | PDF | 90.30% [121 / 134] |
| v2-aug-e1 @ 0.4 | regex+model | DOCX | 92.45% [98 / 106] |
| v2-aug-e1 @ 0.4 | regex+model | CSV | 84.31% [129 / 153] |
| v2-aug-e1 @ 0.4 | regex+model | Plain text | 85.29% [87 / 102] |
| v2-aug-e1 @ 0.4 | regex+model | AVS | 100.00% [56 / 56] |
| v2-aug-e1 @ 0.4 | regex+model | IBAN | 100.00% [48 / 48] |
| v2-aug-e1 @ 0.4 | regex+model | PHONE | 100.00% [72 / 72] |
| v2-aug-e1 @ 0.45 | model | Prompt | 90.19% [(533/3) / 197] |
| v2-aug-e1 @ 0.45 | model | Email | 89.90% [(650/3) / 241] |
| v2-aug-e1 @ 0.45 | model | PDF | 86.32% [(347/3) / 134] |
| v2-aug-e1 @ 0.45 | model | DOCX | 88.99% [(283/3) / 106] |
| v2-aug-e1 @ 0.45 | model | CSV | 79.74% [122 / 153] |
| v2-aug-e1 @ 0.45 | model | Plain text | 82.35% [84 / 102] |
| v2-aug-e1 @ 0.45 | model | AVS | 86.31% [(145/3) / 56] |
| v2-aug-e1 @ 0.45 | model | IBAN | 87.50% [42 / 48] |
| v2-aug-e1 @ 0.45 | model | PHONE | 83.80% [(181/3) / 72] |
| v2-aug-e1 @ 0.45 | regex+model | Prompt | 92.89% [183 / 197] |
| v2-aug-e1 @ 0.45 | regex+model | Email | 92.95% [224 / 241] |
| v2-aug-e1 @ 0.45 | regex+model | PDF | 89.30% [(359/3) / 134] |
| v2-aug-e1 @ 0.45 | regex+model | DOCX | 92.45% [98 / 106] |
| v2-aug-e1 @ 0.45 | regex+model | CSV | 83.01% [127 / 153] |
| v2-aug-e1 @ 0.45 | regex+model | Plain text | 82.35% [84 / 102] |
| v2-aug-e1 @ 0.45 | regex+model | AVS | 100.00% [56 / 56] |
| v2-aug-e1 @ 0.45 | regex+model | IBAN | 100.00% [48 / 48] |
| v2-aug-e1 @ 0.45 | regex+model | PHONE | 100.00% [72 / 72] |
| v2-aug-e1 @ 0.55 | model | Prompt | 88.16% [(521/3) / 197] |
| v2-aug-e1 @ 0.55 | model | Email | 85.62% [(619/3) / 241] |
| v2-aug-e1 @ 0.55 | model | PDF | 80.85% [(325/3) / 134] |
| v2-aug-e1 @ 0.55 | model | DOCX | 85.85% [91 / 106] |
| v2-aug-e1 @ 0.55 | model | CSV | 76.91% [(353/3) / 153] |
| v2-aug-e1 @ 0.55 | model | Plain text | 81.37% [83 / 102] |
| v2-aug-e1 @ 0.55 | model | AVS | 79.76% [(134/3) / 56] |
| v2-aug-e1 @ 0.55 | model | IBAN | 71.53% [(103/3) / 48] |
| v2-aug-e1 @ 0.55 | model | PHONE | 83.33% [60 / 72] |
| v2-aug-e1 @ 0.55 | regex+model | Prompt | 91.37% [180 / 197] |
| v2-aug-e1 @ 0.55 | regex+model | Email | 90.46% [218 / 241] |
| v2-aug-e1 @ 0.55 | regex+model | PDF | 85.82% [115 / 134] |
| v2-aug-e1 @ 0.55 | regex+model | DOCX | 91.51% [97 / 106] |
| v2-aug-e1 @ 0.55 | regex+model | CSV | 81.05% [124 / 153] |
| v2-aug-e1 @ 0.55 | regex+model | Plain text | 81.37% [83 / 102] |
| v2-aug-e1 @ 0.55 | regex+model | AVS | 100.00% [56 / 56] |
| v2-aug-e1 @ 0.55 | regex+model | IBAN | 100.00% [48 / 48] |
| v2-aug-e1 @ 0.55 | regex+model | PHONE | 100.00% [72 / 72] |
| v2-aug-e1 @ 0.6 | model | Prompt | 86.97% [(514/3) / 197] |
| v2-aug-e1 @ 0.6 | model | Email | 83.40% [201 / 241] |
| v2-aug-e1 @ 0.6 | model | PDF | 80.60% [108 / 134] |
| v2-aug-e1 @ 0.6 | model | DOCX | 79.56% [(253/3) / 106] |
| v2-aug-e1 @ 0.6 | model | CSV | 75.60% [(347/3) / 153] |
| v2-aug-e1 @ 0.6 | model | Plain text | 77.45% [79 / 102] |
| v2-aug-e1 @ 0.6 | model | AVS | 76.19% [(128/3) / 56] |
| v2-aug-e1 @ 0.6 | model | IBAN | 67.36% [(97/3) / 48] |
| v2-aug-e1 @ 0.6 | model | PHONE | 83.33% [60 / 72] |
| v2-aug-e1 @ 0.6 | regex+model | Prompt | 90.36% [178 / 197] |
| v2-aug-e1 @ 0.6 | regex+model | Email | 88.80% [214 / 241] |
| v2-aug-e1 @ 0.6 | regex+model | PDF | 85.82% [115 / 134] |
| v2-aug-e1 @ 0.6 | regex+model | DOCX | 87.11% [(277/3) / 106] |
| v2-aug-e1 @ 0.6 | regex+model | CSV | 79.74% [122 / 153] |
| v2-aug-e1 @ 0.6 | regex+model | Plain text | 77.45% [79 / 102] |
| v2-aug-e1 @ 0.6 | regex+model | AVS | 100.00% [56 / 56] |
| v2-aug-e1 @ 0.6 | regex+model | IBAN | 100.00% [48 / 48] |
| v2-aug-e1 @ 0.6 | regex+model | PHONE | 100.00% [72 / 72] |
| v2-aug-e1 @ 0.65 | model | Prompt | 84.43% [(499/3) / 197] |
| v2-aug-e1 @ 0.65 | model | Email | 81.47% [(589/3) / 241] |
| v2-aug-e1 @ 0.65 | model | PDF | 78.11% [(314/3) / 134] |
| v2-aug-e1 @ 0.65 | model | DOCX | 77.04% [(245/3) / 106] |
| v2-aug-e1 @ 0.65 | model | CSV | 74.73% [(343/3) / 153] |
| v2-aug-e1 @ 0.65 | model | Plain text | 76.47% [78 / 102] |
| v2-aug-e1 @ 0.65 | model | AVS | 75.00% [42 / 56] |
| v2-aug-e1 @ 0.65 | model | IBAN | 63.89% [(92/3) / 48] |
| v2-aug-e1 @ 0.65 | model | PHONE | 82.87% [(179/3) / 72] |
| v2-aug-e1 @ 0.65 | regex+model | Prompt | 87.82% [173 / 197] |
| v2-aug-e1 @ 0.65 | regex+model | Email | 87.14% [210 / 241] |
| v2-aug-e1 @ 0.65 | regex+model | PDF | 83.58% [112 / 134] |
| v2-aug-e1 @ 0.65 | regex+model | DOCX | 84.91% [90 / 106] |
| v2-aug-e1 @ 0.65 | regex+model | CSV | 79.74% [122 / 153] |
| v2-aug-e1 @ 0.65 | regex+model | Plain text | 76.47% [78 / 102] |
| v2-aug-e1 @ 0.65 | regex+model | AVS | 100.00% [56 / 56] |
| v2-aug-e1 @ 0.65 | regex+model | IBAN | 100.00% [48 / 48] |
| v2-aug-e1 @ 0.65 | regex+model | PHONE | 100.00% [72 / 72] |
| v2-aug-e2 @ 0.4 | model | Prompt | 90.86% [179 / 197] |
| v2-aug-e2 @ 0.4 | model | Email | 94.47% [(683/3) / 241] |
| v2-aug-e2 @ 0.4 | model | PDF | 93.03% [(374/3) / 134] |
| v2-aug-e2 @ 0.4 | model | DOCX | 91.51% [97 / 106] |
| v2-aug-e2 @ 0.4 | model | CSV | 84.75% [(389/3) / 153] |
| v2-aug-e2 @ 0.4 | model | Plain text | 90.20% [92 / 102] |
| v2-aug-e2 @ 0.4 | model | AVS | 96.43% [54 / 56] |
| v2-aug-e2 @ 0.4 | model | IBAN | 98.61% [(142/3) / 48] |
| v2-aug-e2 @ 0.4 | model | PHONE | 84.26% [(182/3) / 72] |
| v2-aug-e2 @ 0.4 | regex+model | Prompt | 92.89% [183 / 197] |
| v2-aug-e2 @ 0.4 | regex+model | Email | 95.44% [230 / 241] |
| v2-aug-e2 @ 0.4 | regex+model | PDF | 94.78% [127 / 134] |
| v2-aug-e2 @ 0.4 | regex+model | DOCX | 93.40% [99 / 106] |
| v2-aug-e2 @ 0.4 | regex+model | CSV | 86.93% [133 / 153] |
| v2-aug-e2 @ 0.4 | regex+model | Plain text | 90.20% [92 / 102] |
| v2-aug-e2 @ 0.4 | regex+model | AVS | 100.00% [56 / 56] |
| v2-aug-e2 @ 0.4 | regex+model | IBAN | 100.00% [48 / 48] |
| v2-aug-e2 @ 0.4 | regex+model | PHONE | 100.00% [72 / 72] |
| v2-aug-e2 @ 0.45 | model | Prompt | 89.68% [(530/3) / 197] |
| v2-aug-e2 @ 0.45 | model | Email | 93.78% [226 / 241] |
| v2-aug-e2 @ 0.45 | model | PDF | 93.03% [(374/3) / 134] |
| v2-aug-e2 @ 0.45 | model | DOCX | 89.62% [95 / 106] |
| v2-aug-e2 @ 0.45 | model | CSV | 84.75% [(389/3) / 153] |
| v2-aug-e2 @ 0.45 | model | Plain text | 87.25% [89 / 102] |
| v2-aug-e2 @ 0.45 | model | AVS | 95.24% [(160/3) / 56] |
| v2-aug-e2 @ 0.45 | model | IBAN | 97.92% [47 / 48] |
| v2-aug-e2 @ 0.45 | model | PHONE | 84.26% [(182/3) / 72] |
| v2-aug-e2 @ 0.45 | regex+model | Prompt | 91.88% [181 / 197] |
| v2-aug-e2 @ 0.45 | regex+model | Email | 95.02% [229 / 241] |
| v2-aug-e2 @ 0.45 | regex+model | PDF | 94.78% [127 / 134] |
| v2-aug-e2 @ 0.45 | regex+model | DOCX | 91.51% [97 / 106] |
| v2-aug-e2 @ 0.45 | regex+model | CSV | 86.93% [133 / 153] |
| v2-aug-e2 @ 0.45 | regex+model | Plain text | 87.25% [89 / 102] |
| v2-aug-e2 @ 0.45 | regex+model | AVS | 100.00% [56 / 56] |
| v2-aug-e2 @ 0.45 | regex+model | IBAN | 100.00% [48 / 48] |
| v2-aug-e2 @ 0.45 | regex+model | PHONE | 100.00% [72 / 72] |
| v2-aug-e2 @ 0.55 | model | Prompt | 86.63% [(512/3) / 197] |
| v2-aug-e2 @ 0.55 | model | Email | 91.01% [(658/3) / 241] |
| v2-aug-e2 @ 0.55 | model | PDF | 88.81% [119 / 134] |
| v2-aug-e2 @ 0.55 | model | DOCX | 89.31% [(284/3) / 106] |
| v2-aug-e2 @ 0.55 | model | CSV | 79.74% [122 / 153] |
| v2-aug-e2 @ 0.55 | model | Plain text | 84.31% [86 / 102] |
| v2-aug-e2 @ 0.55 | model | AVS | 91.07% [51 / 56] |
| v2-aug-e2 @ 0.55 | model | IBAN | 97.22% [(140/3) / 48] |
| v2-aug-e2 @ 0.55 | model | PHONE | 83.80% [(181/3) / 72] |
| v2-aug-e2 @ 0.55 | regex+model | Prompt | 88.83% [175 / 197] |
| v2-aug-e2 @ 0.55 | regex+model | Email | 92.95% [224 / 241] |
| v2-aug-e2 @ 0.55 | regex+model | PDF | 91.04% [122 / 134] |
| v2-aug-e2 @ 0.55 | regex+model | DOCX | 91.19% [(290/3) / 106] |
| v2-aug-e2 @ 0.55 | regex+model | CSV | 82.35% [126 / 153] |
| v2-aug-e2 @ 0.55 | regex+model | Plain text | 84.31% [86 / 102] |
| v2-aug-e2 @ 0.55 | regex+model | AVS | 100.00% [56 / 56] |
| v2-aug-e2 @ 0.55 | regex+model | IBAN | 100.00% [48 / 48] |
| v2-aug-e2 @ 0.55 | regex+model | PHONE | 100.00% [72 / 72] |
| v2-aug-e2 @ 0.6 | model | Prompt | 86.63% [(512/3) / 197] |
| v2-aug-e2 @ 0.6 | model | Email | 90.87% [219 / 241] |
| v2-aug-e2 @ 0.6 | model | PDF | 88.56% [(356/3) / 134] |
| v2-aug-e2 @ 0.6 | model | DOCX | 89.31% [(284/3) / 106] |
| v2-aug-e2 @ 0.6 | model | CSV | 77.12% [118 / 153] |
| v2-aug-e2 @ 0.6 | model | Plain text | 82.35% [84 / 102] |
| v2-aug-e2 @ 0.6 | model | AVS | 90.48% [(152/3) / 56] |
| v2-aug-e2 @ 0.6 | model | IBAN | 96.53% [(139/3) / 48] |
| v2-aug-e2 @ 0.6 | model | PHONE | 83.80% [(181/3) / 72] |
| v2-aug-e2 @ 0.6 | regex+model | Prompt | 88.83% [175 / 197] |
| v2-aug-e2 @ 0.6 | regex+model | Email | 92.95% [224 / 241] |
| v2-aug-e2 @ 0.6 | regex+model | PDF | 91.04% [122 / 134] |
| v2-aug-e2 @ 0.6 | regex+model | DOCX | 91.19% [(290/3) / 106] |
| v2-aug-e2 @ 0.6 | regex+model | CSV | 79.74% [122 / 153] |
| v2-aug-e2 @ 0.6 | regex+model | Plain text | 82.35% [84 / 102] |
| v2-aug-e2 @ 0.6 | regex+model | AVS | 100.00% [56 / 56] |
| v2-aug-e2 @ 0.6 | regex+model | IBAN | 100.00% [48 / 48] |
| v2-aug-e2 @ 0.6 | regex+model | PHONE | 100.00% [72 / 72] |
| v2-aug-e2 @ 0.65 | model | Prompt | 85.11% [(503/3) / 197] |
| v2-aug-e2 @ 0.65 | model | Email | 89.63% [216 / 241] |
| v2-aug-e2 @ 0.65 | model | PDF | 86.07% [(346/3) / 134] |
| v2-aug-e2 @ 0.65 | model | DOCX | 88.68% [94 / 106] |
| v2-aug-e2 @ 0.65 | model | CSV | 73.42% [(337/3) / 153] |
| v2-aug-e2 @ 0.65 | model | Plain text | 80.39% [82 / 102] |
| v2-aug-e2 @ 0.65 | model | AVS | 89.88% [(151/3) / 56] |
| v2-aug-e2 @ 0.65 | model | IBAN | 96.53% [(139/3) / 48] |
| v2-aug-e2 @ 0.65 | model | PHONE | 83.33% [60 / 72] |
| v2-aug-e2 @ 0.65 | regex+model | Prompt | 87.31% [172 / 197] |
| v2-aug-e2 @ 0.65 | regex+model | Email | 91.70% [221 / 241] |
| v2-aug-e2 @ 0.65 | regex+model | PDF | 88.81% [119 / 134] |
| v2-aug-e2 @ 0.65 | regex+model | DOCX | 90.57% [96 / 106] |
| v2-aug-e2 @ 0.65 | regex+model | CSV | 76.25% [(350/3) / 153] |
| v2-aug-e2 @ 0.65 | regex+model | Plain text | 80.39% [82 / 102] |
| v2-aug-e2 @ 0.65 | regex+model | AVS | 100.00% [56 / 56] |
| v2-aug-e2 @ 0.65 | regex+model | IBAN | 100.00% [48 / 48] |
| v2-aug-e2 @ 0.65 | regex+model | PHONE | 100.00% [72 / 72] |

## Validation floors

| Model-only measure | Minimum |
| --- | --- |
| T2-val precision | 18931/21100 |
| Public recall | 10393/11450 |
| CSV recall | 30023/45900 |
| Plain-text recall | 4297/5100 |

| Point | Missed floors |
| --- | --- |
| v2-aug-e1 @ 0.5 | Public recall, Plain-text recall |
| v2-aug-e2 @ 0.5 | Public recall |
| v2-aug-e1 @ 0.4 | Public recall |
| v2-aug-e1 @ 0.45 | Public recall, Plain-text recall |
| v2-aug-e1 @ 0.55 | Public recall, Plain-text recall |
| v2-aug-e1 @ 0.6 | Public recall, Plain-text recall |
| v2-aug-e1 @ 0.65 | Public recall, Plain-text recall |
| v2-aug-e2 @ 0.4 | Public recall |
| v2-aug-e2 @ 0.45 | Public recall |
| v2-aug-e2 @ 0.55 | Public recall |
| v2-aug-e2 @ 0.6 | Public recall, Plain-text recall |
| v2-aug-e2 @ 0.65 | Public recall, Plain-text recall |

## Paired model-only changes against the matching Round 3 epoch

| Point | Reference | Weighted recall change | Weighted precision change | Public recall change | T2-val gained | T2-val lost | Public gained | Public lost |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| v2-aug-e1 @ 0.5 | v1-fixed-e1 @ 0.5 | +3.61 | -0.98 | +4.60 | 238/3 | 137/3 | 403 | 87 |
| v2-aug-e1 @ 0.4 | v1-fixed-e1 @ 0.4 | +2.68 | -0.92 | +3.65 | 161/3 | 86/3 | 341 | 90 |
| v2-aug-e1 @ 0.45 | v1-fixed-e1 @ 0.45 | +3.04 | -1.11 | +4.24 | 200/3 | 115/3 | 378 | 87 |
| v2-aug-e1 @ 0.55 | v1-fixed-e1 @ 0.55 | +3.61 | -1.17 | +4.91 | 260/3 | 53 | 424 | 87 |
| v2-aug-e1 @ 0.6 | v1-fixed-e1 @ 0.6 | +5.36 | -1.25 | +5.34 | 313/3 | 163/3 | 444 | 77 |
| v2-aug-e1 @ 0.65 | v1-fixed-e1 @ 0.65 | +7.40 | -1.14 | +5.75 | 114 | 45 | 481 | 86 |
| v2-aug-e2 @ 0.5 | v1-fixed-e2 @ 0.5 | +0.43 | -1.55 | -0.70 | 134/3 | 122/3 | 105 | 153 |
| v2-aug-e2 @ 0.4 | v1-fixed-e2 @ 0.4 | +0.14 | -0.95 | -0.31 | 92/3 | 88/3 | 82 | 103 |
| v2-aug-e2 @ 0.45 | v1-fixed-e2 @ 0.45 | +0.46 | -1.21 | -0.45 | 35 | 92/3 | 97 | 128 |
| v2-aug-e2 @ 0.55 | v1-fixed-e2 @ 0.55 | +0.61 | -1.58 | -0.99 | 149/3 | 44 | 120 | 188 |
| v2-aug-e2 @ 0.6 | v1-fixed-e2 @ 0.6 | +2.22 | -1.09 | -1.11 | 61 | 121/3 | 128 | 204 |
| v2-aug-e2 @ 0.65 | v1-fixed-e2 @ 0.65 | +2.29 | -0.86 | -1.02 | 68 | 140/3 | 144 | 214 |
