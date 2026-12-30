# Candidate search: thresholds and results

How the search for the same product in other suppliers' lists (`src/pricor/domain/candidate_search.py`) was measured, and why its thresholds have the values they have. The search calls no model, and it only proposes: a person confirms every pair.

The real lists and the labels are not published. This page has aggregate numbers only. Measured on 2026-12-30 with `uv run python -m tools.matching evaluate`, on a desktop computer.

## Thresholds

| Constant | Value | Reason |
|---|---|---|
| `MIN_SCORE` | 0.60 | Finds as many labeled matches as any lower value, and leaves more products without a counterpart empty. It keeps a margin before 0.66, where matches start to be lost. |
| `PER_SUPPLIER` | 5 | A short list to choose from. The right product was first in 24 of 25 cases, so more candidates would add little. |
| `SIZE_CONFLICT` | 0.6 | Chosen by reasoning, **not by measurement**: 0.4, 0.6, 0.8 and 1.0 give the same results on the labels. It places another size of an article below the same size. |

The score orders the candidates. It is not a probability of being the same product.

## Labeled products

A person compared 40 stationery products from two suppliers, each with 3 options from the other supplier's list. The options came from several search methods, mixed and without scores. The person marked every option that was the same product, none, or "I do not know".

- Same product: only the units per package change, or only one of the two states the colour.
- Not the same: another weight, size, brand, model, number of pieces in a set, or two different colours.
- Unknown: one of the two does not state the brand and it could be any.

Result: 25 products with a match, 10 without one and 5 unknown, which are not counted.

| Minimum score | Right one first | Right one in the first three | Right one found | No match: empty list | A wrong one first |
|---|---|---|---|---|---|
| 0.40 to 0.65 | 24/25 | 24/25 | 25/25 | 2/10 | 9/35 |
| 0.70 | 20/25 | 20/25 | 21/25 | 4/10 | 7/35 |
| 0.75 | 17/25 | 17/25 | 18/25 | 6/10 | 5/35 |

At 0.60, 8 of the 10 products without a match still get a candidate. These are the hardest cases, because the sample was chosen among products that resemble something in the other list: another size or another brand of the same article. No minimum score separates them from the real matches, so the interface must show the differences and must not present the first candidate as the answer.

## Products of any kind

Share of products that get an empty list, for 100 products chosen at random from each list and searched in the lists of the same trade. Nobody checked whether these products have a counterpart, so the numbers show how often the search stays silent, not how often it is right.

| List | 0.50 | 0.55 | **0.60** | 0.65 | 0.70 |
|---|---|---|---|---|---|
| Stationery, DistriLap | 50% | 64% | **71%** | 79% | 87% |
| Stationery, Megamayorista | 58% | 63% | **67%** | 73% | 77% |
| Hardware, Dipel | 89% | 96% | **98%** | 98% | 98% |
| Hardware, Distribución Masiva | 88% | 92% | **94%** | 95% | 97% |
| Hardware, Electricidad Emilio | 99% | 100% | **100%** | 100% | 100% |
| Hardware, Bulonera Camba | 89% | 94% | **96%** | 97% | 98% |

The hardware suppliers rarely sell the same brands, so few candidates are expected there.

## Time

One product against the lists of other suppliers, without a cache:

| Lists | Rows | Median | Worst |
|---|---|---|---|
| 1 | 4,348 | 41 ms | 90 ms |
| 5 | 24,467 | 212 ms | 312 ms |
| 5, through the HTTP API and SQLite | 24,467 | 322 ms | 424 ms |

## Comments of a model

Issue #254 asked whether a model can point out differences in brand, model, size or pack between a product and the candidates that the search found. Measured on 2026-12-30 with `uv run python -m tools.matching comments`: GPT-6 Luna through OpenRouter, two attempts of three runs and 204 calls each, USD 0.04 in all.

The bar was set before the first call: in all three runs, flag at least 7 of the 13 wrong pairs that the rules miss, and flag by mistake at most 3 of the 29 right pairs.

- **First attempt: did not meet it.** The model wrote a sentence per candidate. Of its 20 mistakes in the first group, 16 were about a colour that only one of the two descriptions states, although the prompt said that this is not a difference.
- **Second attempt: met it.** The model copies the value that each description states, and the code drops a difference that only one of them states, or whose words are not in its description.

A pair counts as flagged when something says it is another product: for the rules, a size that only one of the two descriptions states; for the model, a difference in anything but the pack count. Each cell has the three runs.

| Pairs | | Rules | First attempt | Second attempt |
|---|---|---|---|---|
| Found by the search | Wrong, flagged | 11/24 | 21, 19, 21 | 17, 19, 18 |
| | Wrong that the rules miss, flagged | 0/13 | 12, 12, 12 | **11, 12, 11** |
| | Right, flagged by mistake | 12/29 | 7, 8, 5 | **1, 1, 1** |
| Offered to the person | Wrong, flagged | 54/75 | 66, 66, 67 | 63, 65, 63 |
| | Right, flagged by mistake | 13/30 | 4, 4, 7 | 1, 2, 3 |

- **The second attempt was designed after seeing the mistakes of the first, on the same labels.** So it was measured again on other products, see below.
- **The provider refuses some products.** The same 12 calls failed in both attempts, always for black articles ("negro" in Spanish), and none failed in the confirmation. The answer is a refusal with the finish reason `content_filter`. Other products with that word are answered. They count as pairs without comments.
- **Time:** 2.0 s median and 4.7 s at worst per product, against 0.3 s for the search.

### Confirmation with other products

20 stationery products chosen after the second attempt was designed, with every candidate that the app shows for them, labeled by the same person: 31 pairs, 9 right and 22 wrong. Three runs, 60 calls, USD 0.005. The bar was set before the calls: in all runs, flag at least half of the wrong pairs that the rules miss, and flag by mistake at most 10% of the right ones.

| | Rules | Model |
|---|---|---|
| Wrong, flagged | 13/22 | 17, 19, 19 |
| Wrong that the rules miss, flagged | 0/9 | **8, 8, 8** |
| Right, flagged by mistake | 5/9 | **1, 2, 1** |

**It met the first half of the bar and not the second.** With 9 right pairs, a single mistake is already 11%, so the sample is too small to tell 5% from 20%.

**It was shipped as an exception to that bar**, decided by the owner of the project on 2026-12-30: it finds most of the wrong pairs that nothing else points out, it is shown as a suggestion with the two values in view, and the person still decides.

Of the 4 mistakes, 2 take a short form of a brand for another brand, 1 is the same measure written in other units, and 1 compares two different counts. The search already treats the first two kinds as equal. The app applies those rules too. On the saved replies that leaves 1, 0 and 0 mistakes and loses no wrong pair in any of the measurements, but that was also decided after seeing the mistakes, so it still needs other products to be confirmed. The app also leaves out a size or a pack count that the search already points out.

## Limits

- **Small sample.** With 25 matches, one product more or less changes the result by 4 points.
- **Stationery only, and easier than a real list.** Products with a strong resemblance were preferred, so the share of products with a match says nothing about a whole list.
- **The thresholds were chosen on the same labels that measure them.** There is no separate test set.
- **The review of the labels favours the search.** Seven answers were corrected, with the approval of the person who labeled, because they contradicted the rules above. They were found by looking at the cases where the search disagreed with the label. Before the corrections, and before the usual short forms ("c/", "p/", "80h") were read as words, the right product was first in 18 of 20 cases at a minimum of 0.50.
- **Barcodes are not measured.** Only one of the lists has valid barcodes, so there are no real pairs that share one. That path is covered by tests only.
