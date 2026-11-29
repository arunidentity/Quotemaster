# QuoteMaster 2.3: intelligent RFQ engine (design and measured evaluation)

## The 2.2 defect

In the owner's acceptance test, both the Word and the PDF version of this enquiry were read but no lines were found:

```
1. Gilson — F171703 — 10 Nos.
2. Thermo Scientific — 368632 — 10 Nos.
```

**Root cause.** The 2.2 importer accepted only two layouts:

- a table with the exact column headings No / Description / Unit / Qty;
- a numbered line ending in a quantity followed by one unit from a short fixed list (ea, pcs, pack, ...).

This enquiry fails both: it has no table, no description, and its unit "Nos." was not on the list. 2.3 replaces those templates with a layout-independent engine. The enquiry is now a mandatory regression test in Word (`R001`), PDF (`R002`), Word automatic numbering (`R003`), pasted e-mail (`R004`) and scanned PDF (the OCR sample). The frozen Windows app re-runs these on every build.

## Approaches evaluated

| Approach | Used? | Measured / reasoning |
|---|---|---|
| Conventional document parsing (python-docx-like XML reading, pypdf text + layout modes, openpyxl, e-mail parser) | **Yes**: every reader | Word tables, merged cells, automatic list numbering, one-cell "boxes"; PDF plain and fixed-layout text; Excel sheets; .eml HTML tables and attachments |
| Rigid templates (2.2) | Replaced | 0/2 lines on the owner enquiry |
| Rule-based extraction with scoring | **Yes**: core | Header synonyms (≈150), header-less column inference by content, catalogue-number scoring (labels, own segment, adjacent to a manufacturer, digit count, range/size penalties), labelled fields, sentence items. Development corpus 100%, held-out 66.0% → 100% after fixes, **blind 93.9% first run** |
| Manufacturer dictionary (≈150 lab brands + names from your stock list) | **Yes** | Manufacturer field: 100% development, 96.7% blind first run |
| Semantic matching | **Yes**, for identification only | The 2.2 spec-first recommender and description matching propose stock candidates. They are always labelled SUGGESTION and never applied automatically |
| OCR (Tesseract 5, open source, bundled) | **Yes**, only for scanned PDFs and images | All 24 test PDFs read as images: **74.1% of fields, 95% of lines found** (text layouts 77.6%, tables 68.9%). Owner enquiry: 10/10 fields. Every OCR line is marked for review |
| AI / LLM extraction | **Not used** | Needs a paid API (not approved) or a multi-GB local model; on these corpora rules already reach 99.5–100% with exact, explainable results and no invented values. The extractor interface would allow an optional model later, after approval |
| Online manufacturer lookup | **User-initiated only** | "Check manufacturer website" opens the manufacturer's site search in the browser. QuoteMaster never downloads or copies web content, so nothing unverified enters a quotation |

## How a document becomes quotation lines

1. **Reader → blocks.** Text lines, real tables, and fixed-layout text (column positions kept).
2. **Strategies.** Each strategy proposes a full set of lines; the best-scoring set wins.
   - Table: headings or content-inferred columns, continuation rows merged.
   - Numbered/bulleted blocks, including multi-line items and labelled fields.
   - Un-numbered lines carrying a code or manufacturer plus a quantity.
   - Sentences, e.g. "3 units of …, Cat. No. …, and 2 boxes of …".
3. **Fields.** Each line gets: line number, manufacturer, catalogue number, description, quantity, unit and specification. Every field carries a confidence score and the exact source text.
4. **Missing information.** A field the RFQ does not state stays blank and is listed as "not stated". Nothing is invented.
5. **Review window.** Amber marks low-confidence lines or missing data. Every field can be edited.
6. **Identification** against local data:
   - **VERIFIED**: exact catalogue number in the latest stock list with a consistent manufacturer, or on an invoiced sale.
   - **PROBABLE**: the number matches but the manufacturer differs, the punctuation differs, or the item was only quoted before.
   - **SUGGESTION**: description match only.
   - **NOT FOUND**.
7. **Workspace population.**
   - Verified stock matches fill code, make, stock reference and cost, using the 2.2 "Use this stock item" logic.
   - Prices are stored as suggestions: invoiced history first, with the 15% gross-profit floor applied on verified landed cost.
   - **Accept suggested prices** is an explicit, logged operator action.
8. **Release gates.**
   - Unverified products: `PRODUCT_NOT_VERIFIED` (AMBER).
   - Lines whose title comes only from the code: `DESCRIPTION_FROM_CODE` (AMBER).
   - These, plus all 2.2 gates, still require a named approver before the quotation leaves DRAFT.

## Validation corpora (all synthetic: invented customers, codes and texts, no prices)

| Set | RFQs | Purpose | Result |
|---|---|---|---|
| Development `tests/rfq_corpus` | 61 | Word tables (6 heading sets × 4 column orders, continuation rows, no headings), Word text (numbered, multi-line, labelled, catalogue-only), PDF tables and text, Excel (title rows, no headings), CSV/TSV, pasted e-mails, .eml with Word attachment | 1522/1522 fields (100%) |
| Held-out `tests/rfq_holdout` | 20 | Hand-written different styles | **First run 66.0%**, after general fixes 100% (no longer unseen) |
| Blind `tests/rfq_blind` | 15 | Written after tuning | **First run 93.9%** (353/376), after fixes 99.5%. Remaining failure: model names with spaces (B07) |

**The best estimate for new, unseen layouts is the blind first-run figure: about 94% of fields, 97% of lines found.** Text that is clear and consistent extracts near 100%. Every line also passes through the review window. Details and every failure: `EXTRACTION_ACCURACY_2.3.md`.
