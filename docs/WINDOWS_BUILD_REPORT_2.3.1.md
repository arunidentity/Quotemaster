# QuoteMaster 2.3.1: Windows build report

**Result: SUCCESS.** GitHub Actions run [46298997395](https://github.com/arunidentity/Quotemaster/actions/runs/46298997395) (commit `44965b0`), runner windows-2022, Python 3.12 x64. The pull-request run 46299006197 on the same commit also succeeded.

## Download

| File | Link |
|---|---|
| Installer (71.8 MB) | https://github.com/arunidentity/Quotemaster/releases/download/v2.3.1-ci/QuoteMaster_Setup_2.3.1_x64.exe |
| SHA-256 file | https://github.com/arunidentity/Quotemaster/releases/download/v2.3.1-ci/SHA256SUMS.txt |
| Release page (all reports) | https://github.com/arunidentity/Quotemaster/releases/tag/v2.3.1-ci |
| Fallback: 2.3.0 (validated) | https://github.com/arunidentity/Quotemaster/releases/tag/v2.3.0-ci |
| Fallback: 2.2.0 | https://github.com/arunidentity/Quotemaster/releases/tag/v2.2.0-ci |

SHA-256: `2fb83967c7153a17a60c4c114272884121f93e39b622817ae6aa395592216b0e` (verified by downloading the published file and hashing it again).

## Automated validation on the Windows runner

| Step | Result |
|---|---|
| Unit, integration and interface tests (real Tk windows) | **202 run, 0 failures**, 34 skipped (private customer reference files, deliberately not in the repository) |
| Customer tests (logic, import, persistence, documents) | 25 + interface tests for dropdown, Attention field, dialogs, import, themes, layout matrix: all pass |
| RFQ extraction accuracy (unchanged from 2.3.0) | development 1522 / 1522, held-out 238 / 238, blind 374 / 376 |
| Packaged application self-test | OK: database schema v4, RFQ engine, OCR, document build, **customers (add, duplicate check, search, 2 contacts, Attn line in the quotation)** |
| Real window test of the packaged app | OK: dashboard, workspace, customer picker, customer and import dialogs, Customers page, theme switch |
| Installer: clean install + self-test of the installed copy | PASS |
| Upgrade from the published **2.3.0** installer | PASS: new version runs, automatic pre-migration backup taken, database migrated to v4, existing records preserved, saved quotation unchanged |
| Upgrade from the published **2.2.0** installer | PASS: same checks |
| Customers and contacts: restart (new program start), reinstall over the same version | PASS |
| Uninstall keeps the database (customers included) and saved quotations; reinstall still lists the customers and contacts | PASS |
| Interface screenshots taken on the Windows runner | produced (1024x768 screen; light, dark and 125 % scaling) |

28 acceptance lines, none failed (`INSTALL_AND_UPGRADE_VALIDATION_2.3.1.md` in the release).

## Defects found by these builds and fixed in this cycle

1. Theme switch crashed on the dashboard (first real-window run).
2. Sidebar kept its light colour after switching to dark.
3. Action bar overflowed on very small windows; it now collapses to icons with hover names.
4. From the Windows screenshots: the items table clipped its last column, the Customers toolbar clipped "Edit", a hint text was not wrapped. The toolbar now wraps to two rows on narrow pages and the table hides low-priority columns instead of clipping.
5. A layout feedback loop in the customer picker (a zero-weight grid column inside a uniform group) could make the window grow without end on narrow windows; found as a hang of the interface tests on a 1024x768 display, fixed.

## Not covered by automated validation (the owner's final test)

- The owner's own PC: screen, fonts, display scaling (the Windows runner screen is 1024x768; larger sizes and scalings were exercised on a Linux display and by simulated scaling).
- Real customers, real RFQs, real stock list and sales history, Microsoft Word PDF export.
- Real mouse and keyboard use of every screen, including the open dropdown (the CI machine's window is not the foreground window, so its screenshots show the dropdown closed; the dropdown is covered by the passing real-window tests).

## Known limitations

See `docs/LIMITATIONS_2.3.1.md` (attached to the release).

## Installation

See section 7 of `docs/DEVELOPMENT_PROGRESS_2.3.1.md`: download, double-click, **More info** then **Run anyway** if Windows asks (not code-signed), Next until Install; installing over 2.2.x or 2.3.0 keeps all data and takes an automatic backup first.
