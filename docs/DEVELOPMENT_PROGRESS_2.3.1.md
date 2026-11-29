# QuoteMaster 2.3.1: development progress and review package

For independent review (JARVIS / Codex). Branch `claude/charming-franklin-5476jv`, built from the validated 2.3.0 line. `main` is untouched; no merge has been made. All data used in tests and screenshots is **synthetic**; no real MILAB customer, contact, quotation or price is in the repository.

## 1. Features implemented

| Area | What was built | Main files |
|---|---|---|
| Customer Master | Permanent local customers: name (only required field), code, address, city, emirate, country, contact number, e-mail, TRN, payment terms, notes, many contacts. Add / edit / search / archive / restore | `migrations/004_customers.sql`, `qm/customers.py` |
| Duplicate handling | Exact duplicates blocked (same name after case / punctuation / spacing, same code, same TRN); similar names ("... LLC" vs "...") warned | `qm/customers.py` (`find_duplicates`) |
| Bulk import | Excel / CSV, column recognition by name, preview (new / duplicate / possible / repeated in file / no name), fill-empty-fields option, automatic backup, all-or-nothing transaction, 4,000 rows in 0.2 s | `qm/customers.py` (`preview`, `commit`), `gui_customers.py` (`ImportCustomersDialog`) |
| Searchable customer dropdown | Alphabetical, filters while typing (partial words, any order), keyboard (Up / Down / Enter / Esc / Tab), pinned **+ Add New Customer** row, quick add without leaving the quotation, fills address and payment terms, everything editable per quotation, one-off names allowed | `gui_widgets.py` (`SearchCombo`), `gui_customers.py` (`CustomerPicker`) |
| Attention / Concerned Person | Directly below the customer; free text kept exactly (titles, spelling, capitalisation); suggestions only from the selected customer's own contacts; "+ Add Contact"; offer to remember a new person; optional; cleared when another customer is chosen; appears as "Attn: ..." in Word / PDF | `gui_customers.py`, `qm/docengine.py` (unchanged) |
| Customers page | Search, table, details, add / edit / archive / restore, import | `gui_customers.py` (`CustomersPage`, `CustomerDialog`, `ContactDialog`) |
| Premium interface | Brand palette (Deep Navy #0C304A, Ocean Blue #12668A, Emerald #098A76, Mint #5EE0AC, Soft White #F0F5F7), light and dark, vector icons, anti-aliased rounded cards / buttons / inputs, subtle depth, themed dialogs, progress indicator, sidebar, header, dashboard | `gui_theme.py`, `gui_widgets.py`, `gui_icons.py`, `gui_dialogs.py`, `gui_dashboard.py`, `editor.py` |
| Workspace | A Customer information, B Quotation information, C Product information, D Quotation actions (pinned), scrolls on small screens | `editor.py` |
| Display scaling | Windows DPI awareness, all sizes follow 100 % - 200 %, sidebar collapses to icons with hover names, action bar and product header adapt, items table hides low-priority columns instead of clipping | `editor.py`, `gui_theme.py` |
| Safe migration | Schema 3 -> 4 is additive and reversible; automatic pre-migration backup on first start | `qm/maintenance.py` (existing), migration 004 |

Unchanged by design: RFQ extraction, OCR, identification, price suggestions, confidence indicators, approval workflow, commercial calculations, the MILAB Word layout (`qm/docengine.py`, `qm/calc.py`, `qm/gates.py`, `qm/workflow.py` have no 2.3.1 logic changes).

## 2. Features tested, and how

| Requirement | Test |
|---|---|
| Search, select existing customers | `tests/test_v231_customers.py` (Records), `tests/test_v231_gui.py` (SearchComboTests, PickerTests) |
| Add new customers; only the name required | Records, CustomerDialogTests, quick-add test |
| Edit customer information | CustomerDialogTests (all fields), CustomersPageTests |
| Import customer lists; duplicate detection; preview writes nothing | BulkImport (5 tests), ImportDialogTests |
| Several contacts per customer; customer-specific suggestions; never across customers | Records, PickerTests (`attention_suggests_only_this_customers_contacts`, `switching_customer_clears_the_attention`) |
| Quotation with customer and concerned person (Word and PDF); without a person | `Documents` (Word, titles / spelling kept, no "Attn" line, PDF via LibreOffice), `EditorIntegrationTests`, packaged self-test `customers` |
| Persistence after restart | `Persistence`, `test_data_survives_closing_and_reopening_the_application` (real windows, closed and reopened) |
| Existing databases preserved on upgrade, automatic backup | `Persistence.test_survive_restart_backup_and_upgrade_from_2_3_0`; **Windows installer acceptance: real upgrade from the published 2.3.0 and 2.2.0 installers** |
| Survives uninstall + reinstall | Windows installer acceptance |
| Light / dark themes | `ThemeTests` (repaint, remembered, brand palette, contrast >= 7:1 text, >= 4.5:1 secondary) |
| Common laptop resolutions and display scalings | `LayoutTests.test_layout_matrix`: 1280x720, 1366x768, 1536x864, 1920x1080 at 100 / 125 / 150 / 200 %: action bar inside the window, table columns not clipped, hints wrapped, Customers toolbar inside the window |
| Previous RFQ regressions | Unchanged 2.3.0 suites (`test_v23_extraction.py`: owner Gilson / Thermo enquiry in Word, PDF, scanned PDF; 96 synthetic RFQs) |
| Screenshots | `docs/screenshots/` (Linux render) and Windows captures from the build (in the release zip) |

## 3. Test results (real executions)

| Where | Result |
|---|---|
| Windows Server 2022, GitHub Actions, commit `44965b0` (run 46298997395) | **202 tests, 0 failures, 34 skipped** (private reference files); real Tk windows. Packaged self-test OK (database schema v4, RFQ engine, OCR, customers); real-window test OK; installer clean install / upgrade from 2.3.0 / upgrade from 2.2.0 / uninstall / reinstall all PASS (see `INSTALL_AND_UPGRADE_VALIDATION_2.3.1.md` in the release) |
| Linux, Python 3.12 with Tk on virtual displays of 1024x768 and 1920x1200 | all 38 interface tests pass on both |
| Extraction accuracy | development 1522 / 1522, held-out 238 / 238, blind 374 / 376 (99.5 %), unchanged from 2.3.0 |

Real-window findings that were fixed during this cycle (each now has a test):
1. Theme switch crashed on the dashboard (non-widget registered for repaint). Found by the first GUI test run.
2. Sidebar kept its light colour after switching to dark.
3. Action bar overflowed at 1280x720 / 150 %; labels now collapse to icons with hover names.
4. On the real Windows screenshots: items table clipped its last column, the Customers toolbar clipped "Edit", a hint text was not wrapped. All three fixed and covered by the layout matrix.
5. The Windows build machine has a 1024x768 screen, so the layout test judges the window size actually obtained; strict layout rules apply from 800 logical pixels of width.
6. A layout feedback loop in the customer picker on narrow windows (zero-weight grid column inside a uniform group) made the interface tests hang on a 1024x768 display; fixed and covered by the same tests.

## 4. Outstanding defects

None known at the time of writing. Items that are limitations rather than defects are in `LIMITATIONS_2.3.1.md`.

## 5. Known limitations

See `docs/LIMITATIONS_2.3.1.md` (also attached to the release). Most relevant: validation was on GitHub-hosted Windows and Linux with synthetic data and simulated display scaling; final acceptance on the owner's PC is still required; duplicate detection does not catch spelling variants; the quotation document shows name, address and "Attn:" only (layout unchanged); the installer is not code-signed.

## 6. Latest successful build

Release `v2.3.1-ci` (pre-release) on `arunidentity/Quotemaster`, built by the workflow `QuoteMaster Windows build and test`. The 2.3.0 (`v2.3.0-ci`) and 2.2.0 (`v2.2.0-ci`) installers stay published as fallbacks. The exact commit, run link and SHA-256 (`2fb83967c7153a17a60c4c114272884121f93e39b622817ae6aa395592216b0e`) are in `WINDOWS_BUILD_REPORT_2.3.1.md`. Commit `44965b0` is the build; later commits on the branch only add documents.

## 7. Installation instructions

1. Download `QuoteMaster_Setup_2.3.1_x64.exe` from the release and double-click it. If Windows shows a blue box, click **More info**, then **Run anyway** (the installer is not code-signed).
2. Click **Next** until **Install**, then **Finish**. No administrator rights and no Python are needed.
3. Installing over 2.2.x or 2.3.0 keeps all data. On first start QuoteMaster takes an automatic backup, then adds the customer tables.
4. Open **QuoteMaster** from the Start menu. Add customers on the **Customers** page (or import an Excel / CSV list) or directly from the quotation: click the customer box, then **+ Add New Customer**.
5. To go back to 2.3.0: uninstall 2.3.1 (data is kept) and install `QuoteMaster_Setup_2.3.0_x64.exe` from release `v2.3.0-ci`. Customer tables are ignored by 2.3.0.

## 8. Notes for the independent reviewer

- Start reading at `qm/customers.py` (pure logic, no Tk), then `gui_widgets.py` (`SearchCombo`), `gui_customers.py` (`CustomerPicker`), `editor.py` (workspace and responsive rules).
- Risk areas worth a second look: duplicate-detection rules (`name_key`, `loose_key`), contact isolation per customer, the all-or-nothing import, popup focus handling in `SearchCombo` on Windows, the DPI call in `editor._dpi_aware()`.
- Run the suite: `python -m unittest discover -s tests -t .` (interface tests need Tk and a display; they skip otherwise and run in the Windows workflow).
- Scope control: no MIQS numbering, quotation library, universal search, new AI or paid services were added.
