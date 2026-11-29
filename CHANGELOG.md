# QuoteMaster changelog

## 2.3.0 (this release)
**Fixed**
- RFQ import found no lines in the owner's enquiry `1. Gilson — F171703 — 10 Nos. / 2. Thermo Scientific — 368632 — 10 Nos.` (Word and PDF). The rigid 2.2 templates were replaced by a layout-independent engine. The enquiry is now a mandatory regression in Word, PDF, Word auto-numbering, pasted text and scanned PDF, and the installed app re-checks it in its self-test.
- Windows data folder creation (`qm/paths.py`): `PureWindowsPath` has no `mkdir()`; the installed 2.2 build would have stopped at start-up without `QUOTEMASTER_HOME`. (Fixed in the 2.2.0 release build as well.)

**Added**
- `qm/rfq_extract.py` intelligent extraction:
  - Table headings recognised by synonym, and tables without headings read by column content.
  - PDF columns kept by position.
  - Numbered, bulleted and multi-line items, labelled fields, and items written as sentences.
  - Manufacturer recognition (lab brand dictionary plus manufacturers in your stock list).
  - Catalogue numbers chosen by scoring.
  - Confidence and source text per field; nothing is invented.
- `rfq_import.py` readers: Word (automatic numbering, merged cells, one-cell boxes), PDF (two text modes), Excel .xlsx, CSV/TSV/TXT, e-mail .eml (HTML tables and attachments), images and scanned PDFs (OCR).
- `qm/ocr.py`: Tesseract OCR bundled (English), used only when a document has no text layer. Every OCR line is marked for review.
- `qm/identify.py` identification against local stock, invoices and quotations:
  - Statuses: VERIFIED / PROBABLE / SUGGESTION / NOT FOUND.
  - Verified stock items are applied with the 2.2 stock logic.
  - Price suggestions use the 2.2 price-intelligence rules and are accepted only by the operator (logged in the price log and audit chain).
  - Optional "Check manufacturer website" opens the browser; nothing is copied automatically.
- Release gates: `PRODUCT_NOT_VERIFIED` and `DESCRIPTION_FROM_CODE` (AMBER) keep a human check before approval.
- New interface: sidebar navigation, dashboard (current quotation, identification results, local data, recent quotations), redesigned workspace (items table with identification and suggested price, detail tabs), new RFQ review window, light and dark mode (remembered), responsive dashboard cards.
- 96 synthetic RFQs in three corpora with field-level measurement (`tools/measure_extraction.py`; reports in the build logs).
- Windows build checks:
  - Extraction accuracy floors.
  - Frozen-app self-test of the RFQ engine and OCR.
  - Real upgrade from the published 2.2.0 installer, checking that the database and saved quotations are kept.
  - Clean install and uninstall.

**Unchanged**
- Quotation document format, calculations, database schema (v3), release gates and approval workflow from 2.2, apart from the two new AMBER checks.

**Tests**: 123 (2.2) -> 139.


**Fixed**
- Fresh RFQ now ALWAYS creates a new quotation (`qm/newjob.py`, `gui_newquote.py`). Previously importing RFQ lines replaced only the item list, so the old customer, address, quotation number, subject, supplier, freight, warranty, origin, delivery and per-item data stayed. Leak detector `newjob.find_leaks` is covered by tests on the JSON and the generated Word XML.
- Short-description UOM ("packs", "boxes") no longer wraps; simple quotations fit one page (original page counts of the reference quotes are unchanged).

**Added**
- Data Center (`gui_datacenter.py`, `qm/datacenter.py`): choose file -> source type -> worksheet (data sheet auto-picked) -> heading row (auto-detected, adjustable) -> column mapping (remembered) -> preview -> currency / as-of date -> import. 12 source profiles (inventory movement, stock list, item-wise invoices, Sales MI, customer and supplier roll-ups, pending POs, receivables, customer list, site master, quote register, supplier quotes; derived Churned/Dropped reports are refused). Total/Grand-Total rows excluded; leading zeros and hyphenated codes kept; negative and no-code stock flagged; duplicates handled by occurrence numbering; same file cannot be imported twice by accident; automatic pre-import backup; one-click rollback; rejected rows exportable.
- Spec-first stock recommender (`qm/specs.py`, `qm/recommend.py`): material, type, capacity, sterility, filter, neck/thread, glove size/powder, grade are checked BEFORE ranking. Conflicts are shown as NON-COMPLIANT ALTERNATIVES and can never be Tier 1 (an LDPE 500 mL requirement vs a PP wash bottle is covered by a test). Physical closing quantity is never presented as available-to-promise.
- Price intelligence (`qm/priceintel.py`, `qm/crosswalk.py`): invoiced, quoted, inventory last-sold, supplier and book value are separate, labelled, dated and traceable to a voucher/source. Invoice lines without a catalogue number count only after a named person approves the product link; unapproved description matches are shown as SUGGESTED. Unit mismatches are not comparable. Margin = (net price - verified landed cost) / price, else MARGIN UNVERIFIABLE; 15% floor.
- Finance intelligence (`qm/finance.py`, Finance check button): year roll-ups vs invoice lines, Sales MI vs invoices with voucher-level decomposition, inventory movement vs control stock list, pending POs (non-positive lines isolated), receivables (gross vs net, top-10 recomputed). Differences are reported, never silently resolved.
- Validated learning (`qm/learning.py`): rejected recommendations become quarantined `candidate_block` rules; they only take effect after a regression + holdout evaluation (false substitutions must not rise) and a named promotion; every promotion is a restorable ruleset version.
- App-issued quotations are archived as QUOTED history (not sales) on a released export.
- Database migration 003 (reversible), automatic pre-migration backup, FK check.
- Packaging: version 2.2.0 in spec, Inno script and workflow; GUI smoke now opens the new windows.

**Tests**: 79 (V2.1) -> 123, all passing on Linux. See `docs/TEST_RESULTS_2.2.txt`.

**Not done in this session**: the Windows installer was not built, and the GUI was not run on Windows (see `docs/RELEASE_STATUS.md`).

## 2.1.0
Installer packaging, backup/restore, release gates, audit trail (see `docs/CHANGES_FROM_V2_0.md`).
