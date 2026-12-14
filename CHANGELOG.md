# QuoteMaster changelog

## 2.6.0 - Quotation intelligence, historical memory and safe private-data activation (development build)
**Fixed**
- Private-data activation never promoted the Tally customer list into the Customer Master, so the customer dropdown stayed empty. It now does (existing `activate.customers_from_ledger`), inside a staged, verified, recoverable procedure (`qm/activation.py`).
- Repeating an activation or import wrote duplicate document rows and a duplicate-only batch every time; it is now a true no-op.
- Historical gross profit: blank, invalid (non-numeric, NaN, infinite), partial, inconsistent, bad-date, non-positive-sales and mixed-currency MI lines, and rolled-back imports, can no longer produce a margin; the reason is shown. Previously SQL `SUM` turned text into 0 and could report 0.0%.
- A restore could not take its safety copy when the live database was damaged; recovery now moves it aside.
**Added**
- Activation: validate-before-extract with size/path/type/ratio limits, preview, explicit currency and snapshot-date confirmation, administrator-only, backup first, staged copy, verification, atomic promotion, journal and start-up recovery, original-document re-linking by SHA-256 after a move or restore.
- Saved Quotes lists archived historical documents next to editable jobs ("Type" column, archive filter, read-only view, copy-for-new-enquiry) and a visible **History** shortcut.
- Workflow: real 2.5.0 baseline installer is built from `release/2.5.0-demo` and upgraded (schema 9 to 10); installed-app activation acceptance with a synthetic package; publishing is manual, approval-gated and draft-only.
- `tools/privacy_scan.py` scans the staged diff / a tree / an archive for private-data shapes.

## 2.5.0 - Phase 2: sign-in, roles and approval (development)
**Added**
- Version corrected to 2.5.0 (application, installer, CI checks). Database schema 9.
- User accounts (PBKDF2-HMAC-SHA256, per-user salt, lock-out after five wrong passwords, forced password change after reset). The first start after the upgrade creates the Administrator; every later start asks for sign-in.
- Roles: Administrator, Manager, Sales Engineer, Coordinator. A Coordinator or Sales Engineer prepares and submits; only a Manager or Administrator can release (number issue + approval). Permissions are enforced in the engine, not just the screens, and re-read from the database on every protected action.
- Manager dashboard (Approvals): waiting quotations with customer, prepared by, submitted date, value, margin and exceptions; preview; multi-select; one-operation bulk approval; return with comments; approval history; import submissions; finish pending exports.
- Bulk approval re-runs every gate per quotation: red (mandatory) findings are never approved; amber exceptions only with an explicit, logged acknowledgement; an altered quotation or one the manager submitted himself/herself is refused. A failure of one never undoes another.
- Any material edit after submission or approval withdraws it (revision raised, number kept).
- Cross-computer approval: one authority computer owns MIQS numbering; offline preparers move signed `.qmpkg` files (per-user pairing keys). Duplicate, tampered, wrong-site, disabled-sender, stale and conflicting packages are refused and logged; replaced drafts are archived.
- Append-only, hash-chained activity log (sign-ins, user changes, submissions, approvals, returns, package exchange).

## 2.5.0 - Phase 1: engineering corrections
**Fixed**
- Releasing a quotation is now one database transaction: MIQS number issue, approval, FINAL status and "export pending" commit together or not at all. A failed approval no longer leaves a FINAL row or a burned number, and the caller's quotation is restored exactly.
- MIQS issue is atomic (`BEGIN IMMEDIATE`): two windows, processes or computers on one database can no longer be given the same number; the same quotation finalised twice gets one number.
- A number can only be changed by the ledger: a different number in an edited job is refused (and logged) on save and on release; a typed-in number is refused unless the operator knowingly adopts it.
- Editing a released quotation and releasing it again archives the previous version and raises the revision even when no autosave happened in between; re-export keeps number and revision.
- Word / PDF / Excel files are written to a hidden staging folder and moved into place only when all succeed: an interrupted export never leaves a truncated file or replaces a good earlier one.
- Interrupted or failed exports are remembered (`export_state`) and finished with the same number after a restart (`finish.recover`, `finish.resume_export`).
- Tkinter "invalid command name ... _autosave_tick / _recalc_now" errors: every pending `after()` callback is cancelled when the window closes or is destroyed.

**Added**
- Migration 008: append-only, hash-chained `numbering_ledger` (issued, adopted, legacy, released, revision, reexport, export_pending/done/failed, rejected, baseline). Numbers that pre-date it are registered as `legacy` automatically. Database triggers forbid update and delete.
- Database connections wait up to 30 s for another window's write lock.

## 2.4.3 - Offline Opportunity Radar (development)
**Added**
- A local Radar view for customer reactivation, dropped customer-product history, exact-code stock selling signals and open-PO follow-up.
- Uses committed QuoteMaster imports only: invoice lines, customer master/approved aliases, dated physical stock and inventory movement, supplier quotes, manufacturer price lists and open POs.
- Keeps follow-up status, owner and notes in the local SQLite database with an event trail and audit-log entry.
- A selected customer/product signal opens a saved quotation draft with source-backed customer/product details, an empty quantity and no price or MIQS number. The operator confirms current customer/contact, unit, stock and price.
- Local filtered CSV export and pagination. No customer communication or network access is initiated.

**Controls**
- Historical invoiced value is labelled past evidence, never an opportunity forecast.
- Customer identity uses exact customer master names and approved aliases only. Product-to-stock joins require an exact catalogue number or a unique approved crosswalk. Ambiguous stock codes are omitted.
- Stock is shown as dated physical closing quantity; unknown reservations remain unknown. Open POs are follow-up records, never stock availability or sales. Price records remain source-labelled cost evidence, with undated/expired records flagged.
- Additive database migration 007 creates review and review-event tables; existing customer, quotation, stock and history records are untouched. Private source data is not added to the public repository.

**Validation**: development implementation; full test and Windows installer results are recorded in `docs/RELEASE_STATUS.md` after CI.

## 2.4.2 - Fast stock entry and private MILAB data pack

- Search stock by catalogue number or description directly from Enter RFQ; confirm quantity, unit and optional offer price in one dialog.
- The Windows installer loads a local MILAB data pack when it is beside the installer. Customers are not overwritten and older stock never displaces a newer snapshot. No customer or stock files are stored in this repository.
- Exact catalogue matches with specification conflicts are no longer applied automatically.

## 2.4.1 - Faster matching

- Product matching remembers how it has already read each stock and invoice description, instead of reading it again for every RFQ line (same results).
- "Check items again" now shows a progress window, so the app no longer looks frozen while it works.
- No database change.

## 2.4.0 - Real-data activation (Customer Master, inventory, sales history, price lists)

- **Customer Master activation** (`qm/activate.py`): the Tally customer list becomes searchable customers in one click (Data Center > Customers). Repeat imports create no duplicates and never overwrite typed values or contacts. A shared TRN, a similar name or a 2027-workbook match is **never merged automatically**: it goes to a review list (keep both / merge, the old name stays as an alias). Aliases, branch, group and website fields; prospects (2027 lead workbook) are kept apart from customers.
- **Inventory**: the movement workbook is recognised (`Item Name1`, `Cat No`, `Cat No 2`, `Closing Amt`, `Last Sold Price`); items with no quantity of any kind show "NO STOCK RECORDED"; a catalogue number typed on its own (even with spaces) or glued to a word in the description is probed exactly; an exact catalogue match always ranks first. Physical stock is never shown as available-to-promise; the valuation snapshot is never added to the movement report.
- **Sales history** window (Data Center area): search by description words, catalogue, customer (aliases included), invoice, dates, unit; last / min / max / median over comparable lines only; approve a link between invoice wording and a catalogue number.
- **Manufacturer price lists**: one reusable profile for any manufacturer (worksheet, heading row and columns chosen on screen; manufacturer, version, effective date can be typed when the sheet lacks them; discount % read safely; net price computed and flagged).
- **Commercial fields kept apart**: historical quoted, last invoiced, last selling (inventory report), inventory book value, supplier list price, discounted purchase price, verified landed cost, proposed selling; GP % only against a verified landed cost (target 15 %); warnings for stale lists, currency, pack and missing cost.
- **Data Center Overview**: counts, freshness and warnings per dataset.
- Database schema 5 (additive; migration 005 can be rolled back). Upgrade from 2.2.x / 2.3.x keeps all data (automatic backup first).

## 2.3.1 (this release): customer management and premium interface
**Added**
- **Customer Master** (`qm/customers.py`, migration `004_customers.sql`): a permanent local customer list with name (the only required field), code, address, city, emirate, country, contact number, e-mail, TRN, payment terms, notes and any number of contacts. Add, edit, search, archive and restore. Exact duplicates (same name after case / punctuation / spacing, same code or same TRN) are blocked; similar names ("... LLC" vs "...") are flagged for you to decide. Archived customers keep their history and can be restored.
- **Customer list import** from Excel or CSV with a preview (new / duplicate / possible duplicate / repeated in file / no name), optional "fill empty fields only", and an automatic database backup before anything is written. All-or-nothing: a failed import changes nothing.
- **Searchable customer dropdown** in the quotation workspace and the new-quotation dialog: alphabetical, filters as you type (partial words, any order), arrow keys / Enter / Escape / Tab, a pinned **+ Add New Customer** row, and quick-add without leaving the quotation. Selecting a customer fills the address and payment terms; everything stays editable for that quotation. A name that is not in the list can still be used for one quotation and saved with one click.
- **Attention / Concerned Person** field directly below the customer: free text (titles, spelling and capitalisation exactly as typed), suggestions only from the selected customer's own contacts, "+ Add Contact", and an offer to remember a new person for next time. A contact is never suggested for another customer, and the field is optional. The person appears after "Attn:" in the Word and PDF quotation exactly as typed.
- **Premium interface** in the brand palette (Deep Navy #0C304A, Ocean Blue #12668A, Emerald #098A76, Mint #5EE0AC, Soft White #F0F5F7), light and dark: sidebar with vector icons, application header, dashboard with live metrics, rounded cards / buttons / inputs with anti-aliased corners and subtle depth, themed dialogs for messages, errors and confirmations, progress indicator while an enquiry is read, redesigned RFQ review and new-quotation dialogs.
- **Quotation workspace** arranged as A Customer information, B Quotation information, C Product information, D Quotation actions (pinned at the bottom). The window scrolls on small screens.
- **Display scaling**: Windows DPI awareness, all sizes follow 100%-200% scaling, icons are vector and sharp at every scale, the sidebar collapses to icons (with hover names) and the action bar adapts on narrow windows.
- Command line: `--customer-add NAME [--contact NAME]`, `--customer-list`, `--customer-import FILE [--commit]`.
- Tests: 140 -> 202 (62 new: customer logic, real-window interface tests, layout at 4 resolutions x 4 scalings).
- Windows build: upgrade from the published 2.3.0 and 2.2.0 installers, automatic pre-migration backup, database schema 4, customers and contacts surviving restart, upgrade, uninstall and reinstall; test report, validation report and screenshots attached to the release.

**Changed**
- Database schema 3 -> 4 (additive: two new tables; nothing existing is touched; reversible).
- The quotation customer field is now the dropdown; the job stores `customer_id` beside the customer name (older quotations open unchanged).
- Message boxes and prompts use the themed dialogs.

**Unchanged (verified by the existing tests)**: RFQ extraction, OCR, product identification, price suggestions, confidence indicators, approval workflow, commercial calculations, the MILAB Word / PDF quotation layout, existing databases and saved quotations.

## 2.3.0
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

## 2.5.0 - Phase 3 format alignment
- Documents show `MIQS<no>/<yy>/<preparer initials>` first in the quote details box (display only; stored number unchanged).
- Navy total row; optional "VAT ... WILL BE APPLICABLE TO ABOVE PRICES" line; footer carries customer and project short names; selectable ITEM / RFQ NO. heading; new default opening sentence.
