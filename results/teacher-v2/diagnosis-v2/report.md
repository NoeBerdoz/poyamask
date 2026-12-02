# Teacher v2 run 2 diagnosis

## Scorer reproduction

| Model-only operating point | T2-val CSV, weighted thirds | Public validation |
| --- | ---: | ---: |
| Teacher v2 run 2, POLICY31 at 0.40 | **404/459 (88.02%)** | **6,214/6,870 (90.45%)** |
| Published GLiNER2, card prompts at 0.50 | **421/459 (91.72%)** | **5,221/6,870 (76.00%)** |
| Round 2 unaugmented v1-fixed, POLICY31 at 0.40 | 344/459 (74.95%) | 6,246/6,870 (90.92%) |

Both Stage 1 checks match exactly. The Round 2 comparison also reproduces its 72 screen-only and 40 v2-only public protections. The public floor requires **6,236** protections, so v2 needs **22 net**. At this point v2 has **90.73%** weighted T2-val character precision against an **89.72%** floor, and **92/102** plain-text protections versus **94/102** for the screen and an **84.25%** floor. [Stage 1 candidate report](../v2-run2-stage1/candidate-report.md)

The replay used the scorer’s CPU loaders, ordered POLICY31 for the two checkpoints, and the 42 model-card prompts for the published reference. The scorer credits a gold span when the predicted mask covers every non-whitespace character, irrespective of predicted label. CSV realistic spans weigh 1 and planted spans weigh 1/3. All breakdowns below use raw counts unless marked as weighted. [Replay script](reproduce.py) · [Analysis script](analyze.py)

## CSV

The two models protect **206** of the same raw spans. The card protects **19** that v2 misses, v2 protects **12** that the card misses, and both miss **10**. That is **43 vs 26** exclusive weighted thirds. Realistic rows account for **15 of the 17** net thirds (12 card-only vs 7 v2-only). Planted rows account for the other 2 (7 vs 5). V2 still gains **60 weighted thirds** over the Round 2 screen.

| Gold label | Raw gold | Card only | V2 only | Neither |
| --- | ---: | ---: | ---: | ---: |
| account_id | 10 | 4 | 0 | 0 |
| PHONE | 48 | 4 | 0 | 9 |
| street_address | 9 | 3 | 0 | 0 |
| employee_id | 4 | 2 | 0 | 0 |
| government_id | 3 | 2 | 0 | 0 |
| postal_code | 9 | 2 | 0 | 0 |
| city | 9 | 1 | 0 | 0 |
| last_name | 25 | 1 | 0 | 0 |
| first_name | 25 | 0 | 5 | 0 |
| title | 6 | 0 | 5 | 1 |
| full_name | 25 | 0 | 2 | 0 |
| AVS, IBAN, date, email | 74 | 0 | 0 | 0 |

| Position or length | Raw gold | Card only | V2 only | Neither |
| --- | ---: | ---: | ---: | ---: |
| Header row | 0 | 0 | 0 | 0 |
| First column | 40 | 6 | 5 | 1 |
| Other columns | 207 | 13 | 7 | 9 |
| Other column in a row of ≥30 word tokens | 123 | 4 | 5 | 9 |
| Last two data rows in a five-line file | 39 | 3 | 1 | 1 |
| Span of 1 / 2 / 3 / 4 / ≥5 word tokens | 120 / 34 / 4 / 26 / 63 | 12 / 0 / 0 / 7 / 0 | 10 / 2 / 0 / 0 / 0 | 0 / 1 / 0 / 0 / 9 |
| Span of 1–5 / 6–12 / ≥13 characters | 23 / 86 / 138 | 2 / 10 / 7 | 5 / 5 / 2 | 1 / 0 / 9 |
| Document of 60–74 / 75–89 / 90–107 word tokens | 116 / 91 / 40 | 7 / 8 / 4 | 5 / 3 / 4 | 6 / 3 / 1 |

The 32 CSV records have 3 or 5 lines and **60–107** document word tokens. GLiNER2 2.1.0 used identical single-chunk offsets for all three models with the 384-word cap and 64-word overlap settings. Actual encoder inputs, including the prompts, were **235–339** tokens for both checkpoints and **293–397** for the card, below the encoder’s **512** positions. **Zero** gold spans fell outside the retained text. The largest length band was tied at four exclusive protections each. [Token probe](probe_csv.py)

Of the 19 card-only protections, **16** have zero v2 mask on the gold characters. The other **3** are street addresses where v2 clips coverage to the house number under `building_number`. All 10 shared misses also have zero v2 mask. V2 has **34** fully covered CSV gold spans with an exact-boundary prediction under a different canonical label and none under the exact canonical label. Those count as hits. The card’s `sensitive_account_id` mask covers seven of the eight v2 ID misses without an exact same-label prediction, illustrating the effect of its broader prompt inventory. [CSV counts and redacted span records](csv-stats.json)

## Public validation

Each language cell gives **screen only / v2 only**. Gold labels are mapped through the teacher label table.

| Gold label | Gold | All v2 misses | EN | FR | DE | IT | Total pair |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| company † | 208 | 206 | 0/0 | 0/1 | 0/0 | 0/0 | 0/1 |
| date | 985 | 102 | 0/3 | 5/1 | 1/9 | 0/3 | 6/16 |
| full_name | 357 | 97 | 0/0 | 2/1 | 5/0 | 0/1 | 7/2 |
| street_address | 405 | 90 | 3/1 | 3/0 | 9/1 | 5/0 | 20/2 |
| time † | 57 | 54 | 0/0 | 0/0 | 0/1 | 0/0 | 0/1 |
| first_name | 666 | 28 | 8/4 | 3/1 | 8/1 | 5/4 | 24/10 |
| age | 289 | 16 | 0/0 | 0/0 | 0/1 | 2/0 | 2/1 |
| national_id_number | 125 | 13 | 1/0 | 0/0 | 0/0 | 0/0 | 1/0 |
| last_name | 589 | 8 | 1/1 | 1/0 | 1/0 | 3/0 | 6/1 |
| city | 419 | 6 | 1/0 | 0/0 | 0/0 | 0/0 | 1/0 |
| swift_bic_code † | 9 | 4 | 0/0 | 0/0 | 0/1 | 0/0 | 0/1 |
| account_id | 5 | 3 | 0/0 | 0/0 | 0/0 | 1/0 | 1/0 |
| coordinates † | 4 | 2 | 0/0 | 0/0 | 0/0 | 0/0 | 0/0 |
| drivers_license_number | 173 | 2 | 0/0 | 0/1 | 0/0 | 0/0 | 0/1 |
| government_id | 179 | 2 | 0/1 | 0/1 | 1/0 | 0/0 | 1/2 |
| postal_code | 254 | 2 | 0/0 | 0/0 | 0/1 | 0/0 | 0/1 |
| routing_number | 3 | 2 | 0/0 | 0/0 | 1/0 | 0/0 | 1/0 |
| title | 380 | 2 | 0/0 | 0/0 | 0/0 | 1/0 | 1/0 |
| employee_id | 3 | 1 | 0/0 | 0/0 | 1/0 | 0/0 | 1/0 |
| username | 1 | 0 | 0/0 | 0/1 | 0/0 | 0/0 | 0/1 |
| Other labels | 1,759 | 16 | 0/0 | 0/0 | 0/0 | 0/0 | 0/0 |
| **Total** | **6,870** | **656** | **14/10** | **14/7** | **27/15** | **17/8** | **72/40** |

† POLICY31 omits these four prompts. They account for **266 of 656** misses (40.5%) across **278** gold spans. The masks incidentally protect 12 of these spans. All 72 screen-only protections have retained gold labels. Three of the 40 v2-only protections have omitted labels.

First, last and full names plus street addresses explain **57/72 losses versus 15/40 gains**, a net loss of **42**. All but one of the 20 lost street addresses are Gretel `street_address` spans, and 13/20 have incomplete v2 masks. **23/24** lost first names are OpenPII `GIVENNAME`, and 19/24 have zero v2 mask. German has the largest net loss (**12**), including nine street addresses and five full names lost. The largest retained miss bucket is dates, but v2 gains **10 net** on dates. **101/102** missed dates have Gretel’s raw `date` label, and all six screen-only date values contain letters. [Public label, source and language counts](public-stats.json)

## Training data

Both corpora contain **50,000** rows. The replacement IDs join to **5,000** originals (4,000 OpenPII, 1,000 Gretel), and the other **45,000** rows are identical as parsed JSON records. V2 adds 3,000 tables, 1,500 extracts and 500 short prose examples. A conservative rectangular-table heuristic (at least two rows and three columns) finds **231** v1 rows, including **32** among the replaced originals.

| Canonical label | V1 spans | V2 spans | V1 spans in replaced rows | Replacement spans, table / extract / prose |
| --- | ---: | ---: | ---: | ---: |
| date | 48,575 | 44,365 | 5,572 | 901 / 347 / 114 |
| full_name | 17,397 | 16,781 | 2,083 | 1,015 / 365 / 87 |
| street_address | 21,170 | 20,514 | 2,543 | 994 / 728 / 165 |
| first_name | 34,013 | 35,130 | 3,549 | 3,362 / 997 / 307 |
| last_name | 29,645 | 30,787 | 3,156 | 3,108 / 915 / 275 |
| title | 18,402 | 18,412 | 1,852 | 1,166 / 523 / 173 |
| account_id | 330 | 322 | 126 | 77 / 29 / 12 |
| employee_id | 348 | 348 | 22 | 19 / 3 / 0 |
| government_id | 9,141 | 8,694 | 1,024 | 260 / 265 / 52 |
| postal_code | 12,734 | 11,839 | 1,457 | 132 / 382 / 48 |
| city | 20,361 | 19,284 | 2,125 | 378 / 573 / 97 |
| phone_number | 17,009 | 16,205 | 1,882 | 370 / 639 / 69 |
| company † | 10,266 | 9,867 | 941 | 339 / 159 / 44 |
| time † | 2,875 | 2,737 | 250 | 59 / 47 / 6 |

Most changes are dropped fields or changed context. The renderer retains a donor field’s label, truncates the fields or values it renders, and selects dates for birth contexts. The Swiss substitutions use aliases that map back to the same canonical phone or national ID type, and the payout field adds IBAN examples. Joining unique, trimmed, identical values within each donor/replacement pair found one `date_of_birth` → `date` match (same canonical label) and one building-number/age numeric collision. The generator provides no rule for mapping building numbers to ages. The first- and last-name span totals grow, but the numbers of rows with those labels are almost identical (first name **27,695 → 27,692**, last name **25,461 → 25,461**). Date spans containing letters fall **24,391 → 21,767** and ISO timestamps **5,876 → 5,182**. The generated forms contain zero dates of either shape. [Training counts](training-stats.json) · [Forms generator](../../../src/pii_anonymizer/augment_forms.py)

| CSV property | T2-val, 32 records | Generated tables, 2,928 parseable of 3,000 |
| --- | --- | --- |
| Comma / semicolon / pipe / tab | 15 / 13 / 4 / 0 | 688 / 764 / 757 / 719 |
| Quoting none / selective / all nonempty cells | 21 / 11 / 0 | 2,175 / 69 / 684 |
| Columns and data rows | 6–10 columns, 2 or 4 data rows | 2–7 columns, two data rows in every parsed record |
| Headers | 32/32. Only 3/265 cells match the localized generator vocabulary verbatim. 79/265 contain underscores or hyphens. | 2,314/2,928. 188/8,165 header cells contain underscores or hyphens. |
| Cell content | 201/634 nonempty cells without gold, such as organization, status and notes | 1,200/20,788 nonempty cells without gold. The generator mostly fills cells with a donor span or leaves them empty, and adds at most one contextual negative field. |

The generator uses short localized headers and single values per field. Its few ID columns include **19 employee IDs and 77 account IDs** against thousands of name spans. T2-val uses alternate field names, multiple related columns such as primary and backup phones, and wider rows with more non-PII content. Both corpora have international trunk-marker phones (**381 → 594** training spans, 72 in generated tables). All nine shared CSV phone misses exhibit that shape, so adding more copies of the same pattern has weak evidence.

## Masked examples

Letters and digits are replaced by structural placeholders. CSV row numbers count data rows after the header.

| Tuning set and structure | What happened |
| --- | --- |
| CSV DE, first column under a record-reference header, `AA-AAA-####A` | Card masks the full account ID as `sensitive_account_id`. V2 emits no overlap. |
| CSV IT, row 1, address cell `AAA AAAAA AAAAAA ##` | Card masks the full address. V2 masks only the final house number. |
| CSV EN, row 1, adjacent daytime and backup phone cells `### ### ## ##,+## (#)## ### ## ##` | The card masks the daytime phone and v2 misses it. Both models miss the backup phone. |
| CSV FR, first column, salutation `AAA` | V2 masks the title and the card emits no overlap. |
| Public DE, full-name span `AAAAAAA-AAAAA` | The screen protects it. V2 emits no overlap. |
| Public EN, street-address span `#### AAAAAAA AAAAAA, #####, AAAAAAAAAAAAA` | The screen protects the whole span. V2 leaves part exposed. |
| Public FR, date fragment `AAAAAAAA ####` | The screen protects the whole span. V2 emits no overlap. |

## Ranked changes for one v3 run

1. **Restore original name and address contexts first.** Keep the 50,000-row, one-epoch L4 recipe. Within the replacement budget, retain original OpenPII rows with given names and original Gretel rows with full names and compound addresses. Draw replacement donors from other rows within the same language and source. Carry complete address spans through any re-rendering and keep the screen’s source-aware supervision. The screen demonstrates **57** recoverable name/address misses, including **13** clipped addresses, against **22** net recoveries needed. Gains can come with losses in v2-specific cases. Precision risk is overmasking nearby business names or address prose. Plain-text risk is losing some short-form name coverage if too many extracts are displaced.
2. **Preserve written and partial dates during donor selection.** Reserve originals with Gretel month or year fragments and dates in prose while retaining the existing targeted birth-date forms. V2 already adds **10 net** date protections, yet misses **101** Gretel `date` spans, including six alphabetic cases the screen protects. Keep hard negatives for revision dates and other public dates in generated forms. The main precision and plain-text risk is masking ordinary calendar references. Restrict edits to a small share of the same row budget.
3. **Use the remaining table slots for realistic ID and address rows.** Start with the **eight card-only ID spans** and **six card-only address components** as format targets. Generate new 6–10-column schemas with varied structured headers, selective quoting, contextual hard negatives and related columns. Keep full addresses, postal codes and cities as separate correctly labeled cells when the schema calls for it. Include ordinary and trunk-marker phones together in a small share of tables to vary the context of the shared phone miss. The precision risk is classifying stock IDs as personal IDs, and the plain-text risk is learning to rely on header cues. Keep paired prose originals and distinct non-PII cells in the mix.

The two recorded 50,000-row runs trained on L4 in about **51 and 54 minutes**. These are data changes within that recipe and row budget. Measure the resulting checkpoint with the existing model-only floors and threshold grid. The paired masks show opportunities on tuning data and the training audit shows exposure changes. They do not establish the size of a v3 gain.
