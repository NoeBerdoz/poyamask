# WiSE-FT tuning-set verification

The 30 November 2026 comparison used the frozen T2-val and public validation samples, with both weighting and strict recall as defined in the [search record](../../../docs/teacher-search.md). WiSE-FT interpolated the published GLiNER2-PII weights and teacher v1 weights. `targets` uses 35 labels. `union` uses the 54 distinct prompts in card-first order.

All 12 model-only points missed the frozen T2-val precision floor of 18,173/21,949. The highest precision was 12,415/15,158. [Development grid](wiseft_grid.json)

| Teacher weight λ | Prompts | Threshold | Weighted T2-val recall | Weighted T2-val precision | Public recall |
|---|---|---:|---:|---:|---:|
| 0.7 | targets | 0.4 | (2542/3) / 933 | (38218/3) / (48701/3) | 6546 / 6870 |
| 0.7 | targets | 0.5 | 785 / 933 | 12042 / (45664/3) | 6509 / 6870 |
| 0.7 | union | 0.4 | (2588/3) / 933 | (38842/3) / 16502 | 6532 / 6870 |
| 0.7 | union | 0.5 | (2444/3) / 933 | (36898/3) / (46418/3) | 6480 / 6870 |
| 0.8 | targets | 0.4 | (2533/3) / 933 | 12684 / (47810/3) | 6570 / 6870 |
| 0.8 | targets | 0.5 | (2404/3) / 933 | 12186 / (45535/3) | 6538 / 6870 |
| 0.8 | union | 0.4 | 868 / 933 | (38911/3) / (48706/3) | 6556 / 6870 |
| 0.8 | union | 0.5 | (2482/3) / 933 | (37298/3) / (46228/3) | 6524 / 6870 |
| 0.9 | targets | 0.4 | 843 / 933 | (37976/3) / (46855/3) | 6583 / 6870 |
| 0.9 | targets | 0.5 | (2401/3) / 933 | (36653/3) / (44905/3) | 6561 / 6870 |
| 0.9 | union | 0.4 | (2591/3) / 933 | 12865 / 15913 | 6580 / 6870 |
| 0.9 | union | 0.5 | 825 / 933 | 12415 / 15158 | 6549 / 6870 |
