# Validating QuoteMaster against real MILAB data (private, on your own computer)

Real company information never goes into the public repository, public Actions logs or public build artifacts. Everything below runs on the MILAB computer and prints **aggregate numbers only**.

## 1. RFQ extraction on 100+ historical RFQs
1. Make a folder **outside** the repository, for example `D:\MILAB-private\rfq-eval`.
2. Put the RFQ files in it (Word, PDF, Excel, text, e-mail).
3. For each file `X`, add `X.truth.json` with the lines a person verified: `{"items":[{"line":"1","make":"","catalog":"","description":"","qty":"","unit":""}]}` and an `INDEX.json` `[{"id":"X","file":"X.pdf","kind":"pdf"}]` (same layout as `tests/rfq_corpus`).
4. Run `python tools/private_eval.py D:\MILAB-private\rfq-eval` (optionally `--local-detail D:\MILAB-private\failures.json` to keep every failure for your own review).
5. Send back only the printed JSON: documents correct, line recall, missed and spurious lines, and accuracy per field (catalogue number, quantity, unit, make, description). It lists how many documents need a human check. The tool refuses folders inside the repository.

## 2. Customer Master, invoices, stock, supplier prices, pending POs
Use Settings > Data (Data Center) to import the private exports, then `python tools/run_reconciliation.py` for the reconciliation report (kept locally). Check: invoice totals by year, stock vs movement, supplier price coverage, open POs. Do not paste the report into a public place.

## 3. Opportunity Radar
Historical prices, stock and pending quantities are evidence, never confirmed quotation inputs. Automated tests (`tests/test_v243_opportunities.py`) assert that an opportunity-to-draft quotation has no price, no MIQS number and an empty quantity. Spot-check ten recommendations against the records you know.

## 4. What the synthetic results do and do not show
The repository's synthetic corpora (61 + holdout + blind) score 98-100 % because they were written together with the extractor. They prove the harness and guard against regression; they say nothing about accuracy on real RFQs. **Real accuracy is unknown until step 1 is run.**
