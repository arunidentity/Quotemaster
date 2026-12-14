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
