## 12th Gen Intel(R) Core(TM) i7-1255U

| Model | Dataset | Strict recall | Char. precision | Size (MB) | p95 latency (ms) |
|---|---|---|---|---|---|
| teacher-v1 | t1-open-pii-500k | 95.4 % | 99.0 % | 1244.4 |  |
| teacher-v1 | t1-openpii-1m | 99.1 % | 99.6 % | 1244.4 |  |
| teacher-v1 | t1-swiss | 96.2 % | 95.3 % | 1244.4 |  |
| teacher-v1 | t2-dev | 80.1 % | 94.5 % | 1244.4 |  |
| teacher-v1-epoch-1 | t2-dev | 74.6 % | 95.5 % | 1244.4 |  |

## Apple M5 Max

| Model | Dataset | Strict recall | Char. precision | Size (MB) | p95 latency (ms) |
|---|---|---|---|---|---|
| engine-qwen3 | t1-open-pii-500k-200 | 63.5 % | 92.3 % | 2497.3 |  |
| engine-qwen3 | t1-openpii-1m-200 | 62.4 % | 87.4 % | 2497.3 | 941.15 |
| engine-qwen3 | t1-swiss-200 | 64.9 % | 84.5 % | 2497.3 |  |
| engine-qwen3-cpu | t1-openpii-1m-200 | 63.3 % | 86.6 % | 2497.3 | 6615.18 |
| gliner2 | t1-open-pii-500k | 81.8 % | 96.7 % | 1244.4 |  |
| gliner2 | t1-open-pii-500k-200 | 82.6 % | 98.1 % | 1244.4 |  |
| gliner2 | t1-openpii-1m | 80.6 % | 98.2 % | 1244.4 | 138.27 |
| gliner2 | t1-openpii-1m-200 | 81.9 % | 98.5 % | 1244.4 | 138.29 |
| gliner2 | t1-swiss | 78.3 % | 89.6 % | 1244.4 |  |
| gliner2 | t1-swiss-200 | 77.1 % | 91.7 % | 1244.4 |  |
| gliner2-int8 (17326bd4e2ff) | t1-openpii-1m | 79.7 % | 98.2 % | 337.6 |  |
| gliner2-int8 (17326bd4e2ff) | t1-openpii-1m-200 | 80.8 % | 98.8 % | 337.6 | 424.23 |
| gliner2-int8 (17326bd4e2ff) | t1-swiss | 77.0 % | 89.4 % | 337.6 |  |
| gliner2-pii-fp32 | t1-open-pii-500k | 81.8 % | 96.7 % | 1244.4 |  |
| gliner2-pii-fp32 | t1-openpii-1m | 80.6 % | 98.2 % | 1244.4 |  |
| gliner2-pii-fp32 | t2-dev | 88.8 % | 92.3 % | 1244.4 | 134.98 |
| gliner2-pii-fp32-shared-scorer | t2-dev | 88.8 % | 92.3 % | 1244.4 | 134.19 |
| gliner2-pii-pruned | t1-open-pii-500k | 81.8 % | 96.9 % | 719.8 |  |
| gliner2-pii-pruned | t1-openpii-1m | 80.6 % | 98.2 % | 719.8 |  |
| gliner2-pii-pruned | t2-dev | 88.7 % | 92.4 % | 719.8 | 126.89 |
| gliner2-pii-pruned-int8 | t1-open-pii-500k | 80.7 % | 96.8 % | 196.9 |  |
| gliner2-pii-pruned-int8 | t1-openpii-1m | 79.8 % | 98.3 % | 196.9 |  |
| gliner2-pii-pruned-int8 | t2-dev | 87.6 % | 92.6 % | 196.9 | 279.04 |
| gliner2-pii-pruned-int8-shared-scorer | t2-dev | 87.6 % | 92.6 % | 196.9 | 296.77 |
| gliner2-pii-pruned-shared-scorer | t2-dev | 88.7 % | 92.4 % | 719.8 | 135.07 |
| presidio | t1-open-pii-500k | 63.5 % | 89.0 % | 2357.4 |  |
| presidio | t1-open-pii-500k-200 | 65.9 % | 89.7 % | 2357.4 |  |
| presidio | t1-openpii-1m | 54.3 % | 85.7 % | 2357.4 |  |
| presidio | t1-openpii-1m-200 | 55.0 % | 87.0 % | 2357.4 | 9.88 |
| presidio | t1-swiss | 57.7 % | 68.1 % | 2357.4 |  |
| presidio | t1-swiss-200 | 57.1 % | 69.2 % | 2357.4 |  |
| privacy-filter | t1-open-pii-500k | 69.8 % | 96.6 % | 2826.9 |  |
| privacy-filter | t1-open-pii-500k-200 | 73.1 % | 97.1 % | 2826.9 |  |
| privacy-filter | t1-openpii-1m | 78.8 % | 97.3 % | 2826.9 |  |
| privacy-filter | t1-openpii-1m-200 | 79.4 % | 97.5 % | 2826.9 | 360.17 |
| privacy-filter | t1-swiss | 76.7 % | 91.1 % | 2826.9 |  |
| privacy-filter | t1-swiss-200 | 75.7 % | 90.6 % | 2826.9 |  |
| regex | t1-open-pii-500k | 6.3 % | 100.0 % |  |  |
| regex | t1-open-pii-500k-200 | 6.2 % | 99.8 % |  |  |
| regex | t1-openpii-1m | 8.0 % | 99.4 % |  |  |
| regex | t1-openpii-1m-200 | 7.5 % | 100.0 % |  | 0.04 |
| regex | t1-swiss | 19.7 % | 99.6 % |  |  |
| regex | t1-swiss-200 | 20.0 % | 100.0 % |  |  |
| regex+gliner2 | t1-open-pii-500k | 81.8 % | 96.7 % | 1244.4 |  |
| regex+gliner2 | t1-open-pii-500k-200 | 82.6 % | 98.1 % | 1244.4 |  |
| regex+gliner2 | t1-openpii-1m | 80.7 % | 98.2 % | 1244.4 |  |
| regex+gliner2 | t1-openpii-1m-200 | 82.0 % | 98.5 % | 1244.4 | 137.27 |
| regex+gliner2 | t1-swiss | 80.3 % | 89.9 % | 1244.4 |  |
| regex+gliner2 | t1-swiss-200 | 79.2 % | 91.9 % | 1244.4 |  |
| regex+privacy-filter | t1-open-pii-500k | 70.0 % | 96.6 % | 2826.9 |  |
| regex+privacy-filter | t1-open-pii-500k-200 | 73.3 % | 97.1 % | 2826.9 |  |
| regex+privacy-filter | t1-openpii-1m | 79.0 % | 97.3 % | 2826.9 |  |
| regex+privacy-filter | t1-openpii-1m-200 | 79.5 % | 97.5 % | 2826.9 | 355.51 |
| regex+privacy-filter | t1-swiss | 78.1 % | 91.3 % | 2826.9 |  |
| regex+privacy-filter | t1-swiss-200 | 76.7 % | 90.8 % | 2826.9 |  |
| student-distilled-pruned-int8 | t1-openpii-1m | 98.4 % | 99.3 % | 154.2 |  |
| student-distilled-pruned-int8 | t2-dev | 88.3 % | 94.7 % | 154.2 | 366.84 |
| teacher-v2-fp32 | t1-openpii-1m | 98.6 % | 99.4 % | 1244.4 |  |
| teacher-v2-fp32 | t2-dev | 91.8 % | 95.6 % | 1244.4 | 312.98 |
| teacher-v2-pruned | t1-openpii-1m | 98.5 % | 99.4 % | 719.8 |  |
| teacher-v2-pruned | t2-dev | 91.7 % | 95.6 % | 719.8 | 284.24 |
| teacher-v2-pruned-int8 | t1-openpii-1m | 98.3 % | 99.4 % | 196.9 |  |
| teacher-v2-pruned-int8 | t2-dev | 89.3 % | 96.6 % | 196.9 | 544.77 |

## Intel(R) Core(TM) i5-10300H CPU @ 2.50GHz

| Model | Dataset | Strict recall | Char. precision | Size (MB) | p95 latency (ms) |
|---|---|---|---|---|---|
| engine | t1-openpii-1m-200 | 82.0 % | 98.5 % | 1244.4 |  |

## Intel(R) Core(TM) i9-10850K CPU @ 3.60GHz

| Model | Dataset | Strict recall | Char. precision | Size (MB) | p95 latency (ms) |
|---|---|---|---|---|---|
| engine-qwen3 | t2-dev | 68.0 % | 91.5 % | 2497.3 | 1806.15 |
| gliner2 | t2-dev | 88.8 % | 92.3 % | 1244.4 | 441.78 |
| gliner2-int8 (d567a2515149) | t2-dev | 87.3 % | 93.3 % | 337.6 | 449.04 |
| presidio | t2-dev | 59.5 % | 77.5 % | 2357.4 | 25.58 |
| privacy-filter | t2-dev | 81.7 % | 93.5 % | 2826.9 | 1451.25 |
| regex | t2-dev | 31.4 % | 95.4 % |  | 0.08 |
| regex+gliner2 | t2-dev | 93.1 % | 92.7 % | 1244.4 | 450.56 |
| regex+privacy-filter | t2-dev | 83.1 % | 93.0 % | 2826.9 | 1445.29 |
