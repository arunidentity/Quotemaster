# Phase 4 - data validation, regression and scale (2.5.0)

## What was done and how it is labelled
| Item | Implemented | Automatically tested | Validated on real MILAB data | Owner-accepted |
|---|---|---|---|---|
| Gilson F171703 and Thermo 368632 regression (extraction, identification, quotation line) | yes (kept) | yes - `tests/test_v23_extraction.py`, `tests/test_v240.py`, run in every Windows build | n/a (public sample lines) | no |
| Opportunity Radar never treats history, stock or pending POs as confirmed quotation input | yes (kept) | yes - `tests/test_v243_opportunities.py`: evidence kept separate; draft from an opportunity carries no price and no quantity and no MIQS number; ambiguous duplicate stock codes not recommended | not yet | no |
| 10,000-quotation library | yes (search, paging, SQL numbering fast path) | benchmark below (synthetic) | not yet on the real library | no |
| RFQ evaluation on 100+ historical RFQs | tool ready (`tools/private_eval.py`) | harness checked on a synthetic copy | **NOT DONE - needs the real RFQ files on your computer** | no |
| Customer Master / invoices / stock / supplier prices / pending POs reconciliation | existing finance modules and `tools/run_reconciliation.py` | synthetic audit figure reproduced in CI | **NOT DONE - needs private exports** | no |

Nothing in this phase proves accuracy on real RFQs. The synthetic corpora were written together with the extractor and score near 100 %; that only guards against regression.

## 10,000-quotation benchmark (synthetic, Linux container, 14 Dec 2026)
Database 45.5 MB. Medians in milliseconds, one run, so treat as indicative; Windows laptops will differ.
| Operation | median ms | worst ms |
|---|---|---|
| search by customer word | 18.4 | 21.8 |
| search, two words any order | 13.1 | 15.6 |
| search by exact catalogue number | 13.1 | 13.6 |
| search by quotation number | 12.7 | 13.9 |
| search with no match | 11.3 | 11.8 |
| filter: finished only | 19.3 | 20.9 |
| date range + text | 3.9 | 4.2 |
| open page 5 of 100 | 0.6 | 0.7 |
| count | 0.6 | 0.7 |
| open one quotation | 0.0 | 0.1 |
| next MIQS number | 6.9 | 7.1 |
| verify the whole numbering ledger | 38.9 | 39.8 |
The archive page shows 500 rows with a "Show more" button and the true match count. Re-run: `python tools/bench_library.py 10000`.

## How you complete the private part (about an hour)
Follow `docs/PRIVATE_VALIDATION_2.5.0.md`. Only the printed aggregate numbers come back to me; the tool refuses folders inside the repository, and nothing real goes to GitHub, Actions logs or build artifacts.

## Remaining limitations
- Real extraction accuracy, real reconciliation results and Radar behaviour on real history are unknown until the private runs are done.
- The benchmark library is synthetic; real quotations have longer descriptions and more attachments.
