# Phase 3 - quotation output (2.5.0)

Samples (synthetic data only) are in `docs/samples_2.5.0/` (Word, PDF, page PNGs): S1 one page, S2 five pages with 18 lines, long technical text and ALT rows, S3 unreleased draft. Regenerate with `python tools/phase3_samples.py OUT_DIR`.

## Checked (automatic, `tests/test_v250_format.py`, 7 tests; run on Windows build 49356174727 with LibreOffice installed)
Dark borders, larger QUOTATION heading, navy/orange palette, no Origin column in the item table, 30-day payment default, configurable validity/delivery, VAT and totals (half-up rounding), repeated table header and continuation header/footer, ALT rows, draft labelling, long descriptions split across pages with no text lost.

## Fixed in this phase
Very long description rows were clipped in the Word render; rows are now allowed to break across pages (S2 went from 6 to 5 pages, all text present).

## Differences / open items
1. The approved `MILAB_DANAT_Premium_Quotation_Final_11pt.docx` was not available to me, so no side-by-side visual comparison against it has been done. Status: **pending - please supply the file**.
2. In a LibreOffice render of the Word file, the sign-off block of a very short (3-line) quotation can move to page 2; the app's own PDF is one page. Real Word has not been checked. Status: **open defect**.
3. Images (banner, logos, stamp) come from the approved branding assets already in the app; their appearance against the reference is part of item 1.

Status labels: format rules = implemented + automatically tested; visual match to the approved reference = not yet validated; owner acceptance = none.

## Comparison with the five owner-approved reference quotations (added 14 Dec 2026)
The five approved .docx files are real customer quotations and are **kept outside the repository** (not committed, not in CI). They were rendered locally and compared page by page with the synthetic samples.

| Area | Approved references | App output 2.5.0 | Action |
|---|---|---|---|
| Quote details box | `MIQS<no>/<yy>/AV` first line, then `Date:`, `TRN:`; no "Quotation No.:" label | `Date:` first, then `Quotation No.: MIQS<no>`, RFQ, TRN | proposed change (needs owner decision on the `/yy/AV` display suffix) |
| Heading | `QUOTATION` plain, navy | larger `QUOTATION` + orange DRAFT tag when draft | matches spec; draft tag is intended |
| Intro line | "Thank you for your enquiry. We are pleased to submit our quotation as follows." | project line + "Thank you for your enquiry. Please find below our offer." | wording to align |
| Terms table | only DELIVERY, PAYMENT, VALIDITY (+ WARRANTY when applicable) | also SUPPLIER, FREIGHT, COUNTRY OF ORIGIN when filled | rows should stay hidden unless the user fills them; confirm |
| Totals | COMMERCIAL SUMMARY on the last page with navy total row; for price-list quotes a single line "VAT of 5% WILL BE APPLICABLE TO ABOVE PRICES" | summary box with peach total row | colour of total row and VAT-line variant to align |
| Footer left text | `MILAB SCIENTIFIC / <project short name>` | uses customer/site name | use project short name field |
| Column headers | ITEM/UOM/QTY on multi-line detailed quotes, "RFQ NO." on price-list quotes | RFQ NO. | confirm which is default |
| Sign-off | Kind regards, name, GSM, MiLAB + Al Batha logos, stamp (stamp on last page) | same; stamp image supplied by branding assets | matches |

Nothing above has been changed in code yet: these are layout and wording decisions on approved documents, so I am listing them for the owner rather than silently altering the approved output.


## Changes made after the comparison (owner approved 14 Dec 2026)
All seven differences were implemented in the Word, PDF and Excel writers (`qm/docmeta.py` holds the shared rules):
1. Quote details: `MIQS<no>/<yy>/<initials>` first, then `Date:` and `TRN:`; no "Quotation No." label. `<yy>` is the quotation date's year; `<initials>` are the preparer's initials (display name, e.g. Arun Vijayan -> AV), recorded when the quotation is submitted or released. Without accounts (single-user mode) `AV` is used. The stored number, ledger and history are unchanged. Old order available as `details_order = legacy_date_first`.
2. New quotations open with "Thank you for your enquiry. We are pleased to submit our quotation as follows." Existing saved quotations keep their wording.
3. Terms table already showed Supplier / Freight / Country of origin only when filled; unchanged, so they stay hidden unless the user fills them.
4. Total row is navy with white text. Setting "Totals" to `vat_note` replaces the summary table by "VAT of 5% WILL BE APPLICABLE TO ABOVE PRICES" (Word and PDF; the Excel working copy always keeps its live summary).
5. Footer reads `MILAB SCIENTIFIC / <customer short name> <project>`; never the number.
6. First column heading is selectable: `RFQ NO.` (default) or `ITEM` (More details > "First column heading").
Tests: 8 new in `tests/test_v250_format.py`. Visual check of regenerated samples against the references: page 1 layout now matches in structure; pixel comparison in real Word is still pending.
