# Why the v1-fixed screen fails the Swiss gate

**Prompt suppression explains the Swiss gate failure at the locked operating point.** The same weights pass Swiss with all 35 prompts at either cutoff. At 0.40, restoring the four prompts adds **212 net** Swiss protections. It also fails both T2-dev gates. With the 31-prompt policy fixed, the planned forms directly overlap only **77** retained-label Swiss misses, against **141** needed. The broader data changes below target the remaining gap.

## Reference and gate results

The screen reproduces **942/1,080** on T2-dev and **5,137/5,614** on Swiss. It needs 38 and 141 net gains, respectively. Its T2-dev precision is **11,975/12,637**, above the **12,064/13,072** floor. The precision margin is 338 additional false-positive characters at the existing correct-character count. Its T1 recall is **7,169/7,275**, 257 above the integer floor of 6,912.

The requested 266-entity Swiss gap is to **teacher v1**. The published model scores **4,393/5,614**. The locked screen leads it by **744 net**, protecting 871 Swiss entities that the published model misses and missing 127 that it protects. Of those 127 losses, 10 are IBANs and 117 have Other labels. The largest counts are company (41), street address (21), lowercase date (20) and GIVENNAME (15). On T2-dev the published model leads by 17 net, with 87 comparator-only and 70 screen-only protections.

Teacher v1 protects 303 exact Swiss entities the screen misses. The screen protects 37 that v1 misses. The net 266 divides into **275 more Other entities and 9 fewer IBANs** for v1. AVS and phone are identical span by span. On the four omitted gold labels, v1 gains 180 exact spans and loses one, for **+179 net**. Company contributes +135 and time +39. Across retained labels it gains 123 and loses 36, for **+87 net**. The largest retained net gains are date (+43), street address (+35) and given names (+13 across the source labels). The Gretel financial rows contain 393/477 screen misses and account for 245 of the 266 net protections recovered by teacher v1.

## Same weights, 35 prompts

- **At 0.40**, Swiss reaches **5,349/5,614**, 71 above the floor. The gain is 238 recovered and 26 lost. Suppressed gold labels account for **+178 net** and retained gold labels for **+34 net**. The screen goes from 0 to 133/146 company spans and from 2 to 42/43 time spans. It also gains 42 dates and loses seven IBANs. On T2-dev it falls to **941/1,080** and **11,943/13,536** (88.23%). There are 931 more false-positive characters than at 31 prompts. The 35-prompt predictions attribute 602 false-positive characters to company and 134 to time. Those per-prompt counts can overlap.
- **At 0.50**, Swiss reaches **5,289/5,614**, 11 above the floor. At the exact same 35 prompts and 0.50, teacher v1 still has **114 more** protections. It protects 145 exact misses of the screen and gives up 31. The checkpoints’ packaged files match byte for byte apart from the weights. The residual includes 109 net on retained gold labels. The 35-prompt screen at 0.50 falls to **907/1,080** and **11,631/13,059** on T2-dev.
- **On T1**, both restored-prompt settings still pass the recall gate. The 0.40 run has **7,154/7,275**, down 15, and **71,205/73,026** character precision. The 0.50 run has **7,095/7,275**, down 74, and **70,613/72,192** character precision.
- As a span-level probe, keep the locked predictions and add only detections under the four restored prompts from the 35-prompt output at 0.40. This recovers **185** Swiss spans, bringing recall to **5,322/5,614**. Company spans alone recover 135, including 133 company entities. Time alone recovers 45, including 40 time entities. The gains can overlap. The same all-four span addition on T2-dev yields **949/1,080** and **12,027/13,322**. This probe reuses predictions to isolate mask effects. It is distinct from inference with fewer prompts.

## Method and reproduction

The three development files were available under `data/test/`. The scorer checked their SHA-256 hashes against the promotion report. Inference used the repository’s model loaders, native long-text detection and threshold replay. It ran offline on CPU using torch 2.15.0 and GLiNER2 2.1.0. Direct 0.50 inference matched the threshold replay on the shortest, median-length and longest row of each set. The published revision was `1cb4166094dc58fa8d836429f060d6c95f62b495`. The frozen promotion record and its marker were left untouched. The analysis only opened the three allowlisted development datasets. All development results are diagnostic.

Run from the repository root. The model arguments pick the prompt inventory, cutoff and checkpoint. The epoch loop uses 31 prompts at 0.40 for comparison with the locked screen.

```sh
HF_HUB_OFFLINE=1 .venv/bin/python results/teacher-v2/diagnosis-swiss/score_models.py --model screen --datasets t2-dev t1-swiss t1-openpii-1m
for model in teacher published v1-fixed-e1 v1-fixed-e2 lora-e1 lora-e2 low-lr-e1 low-lr-e2; do
  HF_HUB_OFFLINE=1 .venv/bin/python results/teacher-v2/diagnosis-swiss/score_models.py --model "$model" --datasets t2-dev t1-swiss || break
done
.venv/bin/python results/teacher-v2/diagnosis-swiss/analyze.py
.venv/bin/python results/teacher-v2/diagnosis-swiss/render_tables.py
```

Strict recall requires masking every non-whitespace character in a gold entity. Any predicted label can protect it. Precision counts the intersection of masked and gold non-whitespace characters over all masked non-whitespace characters. Counts are unweighted. In the paired comparisons, gain is comparator-only protection and loss is screen-only protection. The Swiss kind columns use the original uppercase gold labels. The two lowercase foreign `iban` gold spans on the Swiss set are in Other.

## What the planned forms cover

| Primary observed form | T2-dev misses / gold | Swiss-set misses / gold |
| --- | ---: | ---: |
| Table cell | 65/232 | 20/60 |
| Swiss date | 5/39 | 2/148 |
| IBAN variant | 9/60 | 33/214 |
| ID shape | 13/122 | 20/817 |
| Address layout | 7/147 | 34/724 |
| Key-value field | 12/100 | 62/605 |
| Other | 27/380 | 306/3,046 |
| Total | **138/1,080** | **477/5,614** |

These are heuristic form classifications. They describe the input around each miss. The primary form follows table → date → IBAN → ID → address → key-value → other. The analysis keeps overlapping tags as well. Table rows come from the CSV format or repeated explicit pipe, tab or semicolon delimiters. Swiss dates include dotted day-month-year and full written dates. Address layout uses an internal line break, a composite postal address or nearby address components. A key-value field begins after a short line-initial label with a colon or equals sign in multiline text. The artifacts contain offsets and aggregate classes.

- **T2-dev** has **92/138** misses (66.7%) in the union of tables, dotted or full written dates, CH/LI IBANs and key-value fields. One or both references protect 74 of those exact 92 spans. The screen needs 38 net recoveries, or 38/92 from that pool with no regression. The confirmed CSV slice contributes 58 misses. Repeated tab or pipe fields supply 7 more. Across all table cells, 19 dates, 14 employee IDs and 10 account IDs account for 43/65 misses. The published model protects 59/65 of the exact missed cells.
- **Swiss set** has **137/477** misses (28.7%) in the same union. That includes 60 misses with a suppressed gold label. The planned forms overlap **77/280** misses (27.5%) with retained labels, of which at least one reference protects 42. At fixed policy, even recovering all 77 directly targeted retained misses would leave 64 more to recover. Adding the broad address-layout tag grows the union to 154 misses, including 94 retained misses. The exact tag for a line break *inside* an address finds two gold spans, both already protected. The useful address target is complete boundary coverage in composite and split fields.
- **Dates** need different mixes on the two sets. The screen misses 18/64 dotted dates in T2-dev and 1/18 on Swiss. Full written dates add 0/3 and 1/135 misses, respectively. On Swiss, the 69 date misses include 14 ISO dates and 53 partial or other date shapes. Teacher v1 protects 45 of those 69 exact missed dates. More dotted dates alone address only one Swiss-set miss directly.
- **IBANs** need compact detection and full-span grouped output. T2-dev misses 5/17 compact, 4/31 grouped uppercase and 0/24 grouped lowercase. Three of the four missed grouped spans expose a suffix. The Swiss set misses 9/59 compact, 17/134 grouped uppercase and 7/21 grouped lowercase. The screen protects more Swiss IBANs overall than either reference. The case and spacing mix still matters.
- **Phones** have a shared, narrow failure. All three models miss all 10/10 T2-dev and 35/35 Swiss instances of the international trunk-marker form. The repository’s regex covers every one of those misses. As a diagnostic, adding its spans to the locked mask recovers 25 T2-dev and 67 Swiss entities in total. The Swiss recovery comprises 35 phones and 32 IBANs. Swiss AVS is already 168/168 in the locked run. T2-dev misses four AVS spans, all compact or space-separated.
- **Street address boundaries** are a larger Swiss issue than formatted dates. The Swiss miss pool contains 49 lowercase `street_address` spans, 46 of them partially masked. Teacher v1 protects 39 of those 49 exact misses. Swiss also has 36 missed `name` spans and 20 missed `GIVENNAME` spans. T2-dev has 23 title misses and 36 misses across account IDs, employee IDs and usernames. Labels and their intersections with forms are in [breakdown.json](breakdown.json).

## Exact score tables

| Set | Configuration | Strict recall | Character precision | Gain / loss vs screen |
| --- | --- | --- | --- | --- |
| t2-dev | Screen 31 / 0.40 | 942/1,080 | 11,975/12,637 | — |
| t2-dev | Screen 35 / 0.40 | 941/1,080 | 11,943/13,536 | +17 / −18 |
| t2-dev | Screen 35 / 0.50 | 907/1,080 | 11,631/13,059 | +3 / −38 |
| t2-dev | Teacher v1 35 / 0.50 | 865/1,080 | 11,304/11,964 | +28 / −105 |
| t2-dev | Published 42 / 0.50 | 959/1,080 | 12,064/13,072 | +87 / −70 |
| t1-swiss | Screen 31 / 0.40 | 5,137/5,614 | 58,562/61,105 | — |
| t1-swiss | Screen 35 / 0.40 | 5,349/5,614 | 61,593/66,339 | +238 / −26 |
| t1-swiss | Screen 35 / 0.50 | 5,289/5,614 | 60,809/64,967 | +214 / −62 |
| t1-swiss | Teacher v1 35 / 0.50 | 5,403/5,614 | 61,822/64,889 | +303 / −37 |
| t1-swiss | Published 42 / 0.50 | 4,393/5,614 | 54,118/60,405 | +127 / −871 |
| t1-openpii-1m | Screen 31 / 0.40 | 7,169/7,275 | 71,348/71,779 | — |
| t1-openpii-1m | Screen 35 / 0.40 | 7,154/7,275 | 71,205/73,026 | +13 / −28 |
| t1-openpii-1m | Screen 35 / 0.50 | 7,095/7,275 | 70,613/72,192 | +3 / −77 |

### t2-dev by kind

| Kind | Screen 31 / 0.40 | Teacher v1 35 / 0.50 | Published 42 / 0.50 | Screen misses | Teacher gain / loss | Published gain / loss |
| --- | --- | --- | --- | --- | --- | --- |
| AVS | 80/84 | 83/84 | 47/84 | 4 | +3 / −0 | +0 / −33 |
| IBAN | 63/72 | 53/72 | 72/72 | 9 | +4 / −14 | +9 / −0 |
| PHONE | 92/104 | 93/104 | 94/104 | 12 | +2 / −1 | +2 / −0 |
| other | 707/820 | 636/820 | 746/820 | 113 | +19 / −90 | +76 / −37 |

### t2-dev by label

| Label | Screen 31 / 0.40 | Teacher v1 35 / 0.50 | Published 42 / 0.50 | Screen misses | Teacher gain / loss | Published gain / loss |
| --- | --- | --- | --- | --- | --- | --- |
| AVS | 80/84 | 83/84 | 47/84 | 4 | +3 / −0 | +0 / −33 |
| IBAN | 63/72 | 53/72 | 72/72 | 9 | +4 / −14 | +9 / −0 |
| PHONE | 92/104 | 93/104 | 94/104 | 12 | +2 / −1 | +2 / −0 |
| account_id | 14/28 | 13/28 | 23/28 | 14 | +0 / −1 | +10 / −1 |
| age | 1/3 | 1/3 | 0/3 | 2 | +0 / −0 | +0 / −1 |
| api_key | 1/2 | 1/2 | 2/2 | 1 | +0 / −0 | +1 / −0 |
| city | 74/76 | 57/76 | 73/76 | 2 | +1 / −18 | +2 / −3 |
| date | 61/86 | 62/86 | 76/86 | 25 | +1 / −0 | +22 / −7 |
| email | 79/79 | 78/79 | 79/79 | 0 | +0 / −1 | +0 / −0 |
| employee_id | 23/39 | 20/39 | 34/39 | 16 | +1 / −4 | +11 / −0 |
| first_name | 38/44 | 25/44 | 44/44 | 6 | +1 / −14 | +6 / −0 |
| full_name | 209/210 | 197/210 | 210/210 | 1 | +0 / −12 | +1 / −0 |
| gender | 3/3 | 3/3 | 1/3 | 0 | +0 / −0 | +0 / −2 |
| government_id | 0/1 | 0/1 | 1/1 | 1 | +0 / −0 | +1 / −0 |
| ip_address | 10/10 | 8/10 | 10/10 | 0 | +0 / −2 | +0 / −0 |
| last_name | 37/45 | 26/45 | 42/45 | 8 | +4 / −15 | +7 / −2 |
| passport_number | 1/1 | 1/1 | 1/1 | 0 | +0 / −0 | +0 / −0 |
| password | 5/6 | 6/6 | 6/6 | 1 | +1 / −0 | +1 / −0 |
| pin | 2/2 | 2/2 | 2/2 | 0 | +0 / −0 | +0 / −0 |
| postal_code | 54/58 | 51/58 | 58/58 | 4 | +4 / −7 | +4 / −0 |
| sex | 5/5 | 5/5 | 0/5 | 0 | +0 / −0 | +0 / −5 |
| street_address | 54/57 | 54/57 | 57/57 | 3 | +3 / −3 | +3 / −0 |
| tax_number | 1/1 | 1/1 | 1/1 | 0 | +0 / −0 | +0 / −0 |
| title | 20/43 | 17/43 | 6/43 | 23 | +2 / −5 | +2 / −16 |
| username | 15/21 | 8/21 | 20/21 | 6 | +1 / −8 | +5 / −0 |

### t1-swiss by kind

| Kind | Screen 31 / 0.40 | Teacher v1 35 / 0.50 | Published 42 / 0.50 | Screen misses | Teacher gain / loss | Published gain / loss |
| --- | --- | --- | --- | --- | --- | --- |
| AVS | 168/168 | 168/168 | 127/168 | 0 | +0 / −0 | +0 / −41 |
| IBAN | 181/214 | 172/214 | 171/214 | 33 | +4 / −13 | +10 / −20 |
| PHONE | 364/399 | 364/399 | 364/399 | 35 | +0 / −0 | +0 / −0 |
| other | 4,424/4,833 | 4,699/4,833 | 3,731/4,833 | 409 | +299 / −24 | +117 / −810 |

### t1-swiss by label

| Label | Screen 31 / 0.40 | Teacher v1 35 / 0.50 | Published 42 / 0.50 | Screen misses | Teacher gain / loss | Published gain / loss |
| --- | --- | --- | --- | --- | --- | --- |
| AGE | 188/196 | 192/196 | 6/196 | 8 | +4 / −0 | +0 / −182 |
| AVS | 168/168 | 168/168 | 127/168 | 0 | +0 / −0 | +0 / −41 |
| BUILDINGNUM | 186/188 | 187/188 | 176/188 | 2 | +1 / −0 | +1 / −11 |
| CITY | 266/268 | 266/268 | 238/268 | 2 | +2 / −2 | +1 / −29 |
| CREDITCARDNUMBER | 116/116 | 116/116 | 106/116 | 0 | +0 / −0 | +0 / −10 |
| DATE | 490/490 | 490/490 | 418/490 | 0 | +0 / −0 | +0 / −72 |
| DRIVERLICENSENUM | 133/138 | 134/138 | 126/138 | 5 | +1 / −0 | +0 / −7 |
| EMAIL | 324/324 | 324/324 | 324/324 | 0 | +0 / −0 | +0 / −0 |
| GENDER | 123/123 | 123/123 | 70/123 | 0 | +0 / −0 | +0 / −53 |
| GIVENNAME | 432/452 | 445/452 | 424/452 | 20 | +16 / −3 | +15 / −23 |
| IBAN | 181/214 | 172/214 | 171/214 | 33 | +4 / −13 | +10 / −20 |
| IDCARDNUM | 138/139 | 137/139 | 131/139 | 1 | +0 / −1 | +1 / −8 |
| PASSPORTNUM | 81/81 | 80/81 | 79/81 | 0 | +0 / −1 | +0 / −2 |
| PHONE | 364/399 | 364/399 | 364/399 | 35 | +0 / −0 | +0 / −0 |
| SEX | 110/111 | 111/111 | 48/111 | 1 | +1 / −0 | +0 / −62 |
| STREET | 192/192 | 191/192 | 186/192 | 0 | +0 / −1 | +0 / −6 |
| SURNAME | 410/415 | 414/415 | 394/415 | 5 | +5 / −1 | +5 / −21 |
| TAXNUM | 127/130 | 127/130 | 121/130 | 3 | +0 / −0 | +0 / −6 |
| TITLE | 240/241 | 240/241 | 34/241 | 1 | +0 / −0 | +0 / −206 |
| ZIPCODE | 174/175 | 174/175 | 171/175 | 1 | +0 / −0 | +0 / −3 |
| account_pin | 3/3 | 3/3 | 2/3 | 0 | +0 / −0 | +0 / −1 |
| bank_routing_number | 6/7 | 6/7 | 7/7 | 1 | +0 / −0 | +1 / −0 |
| company | 0/146 | 135/146 | 41/146 | 146 | +135 / −0 | +41 / −0 |
| credit_card_security_code | 2/2 | 2/2 | 2/2 | 0 | +0 / −0 | +0 / −0 |
| customer_id | 5/5 | 5/5 | 5/5 | 0 | +0 / −0 | +0 / −0 |
| date | 166/233 | 208/233 | 137/233 | 67 | +44 / −2 | +20 / −49 |
| date_of_birth | 5/6 | 5/6 | 5/6 | 1 | +0 / −0 | +0 / −0 |
| date_time | 0/1 | 1/1 | 1/1 | 1 | +1 / −0 | +1 / −0 |
| driver_license_number | 5/5 | 5/5 | 5/5 | 0 | +0 / −0 | +0 / −0 |
| email | 33/34 | 33/34 | 32/34 | 1 | +0 / −0 | +0 / −1 |
| employee_id | 4/4 | 4/4 | 4/4 | 0 | +0 / −0 | +0 / −0 |
| first_name | 4/4 | 4/4 | 4/4 | 0 | +0 / −0 | +0 / −0 |
| iban | 2/2 | 2/2 | 2/2 | 0 | +0 / −0 | +0 / −0 |
| ipv4 | 4/4 | 4/4 | 4/4 | 0 | +0 / −0 | +0 / −0 |
| ipv6 | 0/4 | 0/4 | 0/4 | 4 | +0 / −0 | +0 / −0 |
| last_name | 4/4 | 4/4 | 4/4 | 0 | +0 / −0 | +0 / −0 |
| local_latlng | 0/2 | 0/2 | 0/2 | 2 | +0 / −0 | +0 / −0 |
| name | 310/346 | 306/346 | 283/346 | 36 | +5 / −9 | +0 / −27 |
| passport_number | 1/2 | 1/2 | 1/2 | 1 | +0 / −0 | +1 / −1 |
| password | 2/3 | 2/3 | 2/3 | 1 | +0 / −0 | +0 / −0 |
| ssn | 2/2 | 2/2 | 2/2 | 0 | +0 / −0 | +0 / −0 |
| street_address | 128/177 | 164/177 | 124/177 | 49 | +39 / −3 | +21 / −25 |
| swift_bic_code | 4/12 | 9/12 | 3/12 | 8 | +6 / −1 | +2 / −3 |
| time | 2/43 | 41/43 | 6/43 | 41 | +39 / −0 | +6 / −2 |
| user_name | 2/3 | 2/3 | 3/3 | 1 | +0 / −0 | +1 / −0 |

## Round 3 at 31 prompts and 0.40

Both low-learning-rate epochs pass the T2-dev recall and precision gates in this retrospective run. Epoch 2 reaches 990/1,080 and 12,412/13,263. Its CSV score is 188/216, up 30 from the screen’s 158/216. Its Swiss score is 5,136/5,614, one behind the screen. The best Swiss epoch is LoRA epoch 2 at 5,146/5,614, still 132 below the gate. The two low-learning-rate epochs also missed the original T2-val precision and public-val recall floors at this cutoff. The new epoch checks cover T2-dev and Swiss. Per-label and per-form epoch counts are in the analysis artifact. [Original Round 3 selection](../round3/round3-report.json) · [Breakdown](breakdown.json)

| Epoch | T2-dev recall | T2-dev precision | Swiss-set recall | Swiss-set precision | AVS | Phone | IBAN | Other |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| v1-fixed-e1 | 879/1,080 | 11,101/11,528 | 4,870/5,614 | 55,971/57,802 | 167/168 | 364/399 | 174/214 | 4,165/4,833 |
| v1-fixed-e2 | 935/1,080 | 11,965/12,502 | 5,094/5,614 | 58,394/60,509 | 167/168 | 364/399 | 195/214 | 4,368/4,833 |
| lora-e1 | 837/1,080 | 10,747/11,297 | 4,932/5,614 | 55,198/56,654 | 166/168 | 364/399 | 151/214 | 4,251/4,833 |
| lora-e2 | 931/1,080 | 11,772/12,482 | 5,146/5,614 | 58,580/61,334 | 168/168 | 364/399 | 177/214 | 4,437/4,833 |
| low-lr-e1 | 986/1,080 | 12,342/13,285 | 5,124/5,614 | 58,564/62,120 | 168/168 | 364/399 | 168/214 | 4,424/4,833 |
| low-lr-e2 | 990/1,080 | 12,412/13,263 | 5,136/5,614 | 58,586/62,050 | 168/168 | 364/399 | 169/214 | 4,435/4,833 |

| Epoch | T2-dev AVS | Phone | IBAN | Other | CSV |
| --- | --- | --- | --- | --- | --- |
| v1-fixed-e1 | 74/84 | 86/104 | 53/72 | 666/820 | 137/216 |
| v1-fixed-e2 | 80/84 | 93/104 | 69/72 | 693/820 | 154/216 |
| lora-e1 | 63/84 | 85/104 | 50/72 | 639/820 | 106/216 |
| lora-e2 | 78/84 | 94/104 | 56/72 | 703/820 | 152/216 |
| low-lr-e1 | 77/84 | 91/104 | 67/72 | 751/820 | 179/216 |
| low-lr-e2 | 80/84 | 92/104 | 66/72 | 752/820 | 188/216 |

## Ranked training-data changes

The gain budgets below assume half of each listed missed-span cohort is recovered, round down per cohort, and assume existing protections survive. They are planning targets for a 31-prompt run. Gains are listed in T2-dev / Swiss / T1 entity order. T2-dev precision stays a character gate. The estimates sum to **+66 / +139 / +52**, so even this broad recovery scenario leaves Swiss two short. Validation must measure actual gains, losses and precision.

The strongest Swiss lever is a policy choice. If a wider prompt policy is admissible, prioritize contextual negatives for company and time alongside source-aware positives. The 35-prompt run already gives +212 Swiss and −1 T2-dev at 0.40. It still needs +39 T2-dev entities and 596 fewer false-positive characters at its measured correct-character count. Swiss labels such as company and time have gold spans that T2-dev’s annotation policy can leave public. Keep positive and negative examples explicit about context.

1. **Add short tables with complete cells and contextual ID negatives.** Target 65 T2-dev misses and 4 retained Swiss misses. The references already cover 60 and 1 of those exact spans, respectively. Weight the tables toward dates, employee and account IDs, and names. Use fresh schema and values. **Budget +32 / +2 / +0.**
2. **Broaden retained date and address supervision in financial documents.** Include ISO dates, partial calendar forms, and full address boundaries. Teach when a date or address is public. The disjoint cohorts have 8 T2-dev and 120 Swiss misses. A reference protects 88 of those Swiss spans. **Budget +3 / +60 / +5.**
3. **Add CH/LI IBAN and Swiss phone forms with character-complete annotation.** Prioritize compact and lower-case IBANs, the final grouped character, and the international trunk marker. Include compact or space-separated AVS for T2-dev. These cohorts contain 23 T2-dev and 68 Swiss misses. The regex result shows that the phone form is recoverable with explicit structure. **Budget +11 / +33 / +5.**
4. **Add non-table names and titles in prose and file extracts.** Use short titles, surname boundaries and name variants across the four languages. These cohorts contain 20 T2-dev and 58 Swiss misses after accounting for the earlier changes. **Budget +10 / +29 / +22.**
5. **Keep dotted dates and add the remaining labeled fields in extracts.** Mix positive fields with dates, references and other fields that can legitimately stay visible. These two disjoint residual cohorts contain 12 T2-dev and 6 Swiss misses. The table estimate already includes the dotted dates found in table cells. **Budget +5 / +3 / +0.**
6. **Extend identifier coverage in the remaining prose and files.** Target account, user and employee codes in context, plus other missed identifiers. This residual group contains 10 T2-dev, 24 Swiss and 40 T1 misses. **Budget +5 / +12 / +20.**
