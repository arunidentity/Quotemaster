# QuoteMaster 2.4.3 - RELEASE STATUS (development branch)

This page replaces the historical 2.2.0 status below. Development is on `jarvis/opportunity-radar-v1`, based on the separately tested `jarvis/v2.4.2-fast-quotes` branch. Nothing has been merged into `main`.

| Item | State |
|---|---|
| Opportunity Radar logic, UI, additive migration and blank-priced quote-draft handoff | Implemented; local regression suite passes |
| Windows build, installer, migration/upgrade acceptance | Passed in run [48376696220](https://github.com/arunidentity/Quotemaster/actions/runs/48376696220); 240 tests (35 skipped), installer built, real-window smoke and v7 upgrade/record preservation passed |
| Private MILAB commercial source data | Stays in local QuoteMaster imports; no raw customer or price data committed |
| Working 2.4.2 line | Preserved as the base; do not merge until owner acceptance |

Installer: `QuoteMaster_Setup_2.4.3_x64.exe`; SHA-256: `e688df42d3261c1a5b33f8e74948ba403e678d1a18589fdd7d9a42cd01cd3c71`. Download the Windows artifact from the Actions run above. This is a draft feature branch build; the installer has not been validated on Arun's PC and no GitHub release was published.

## Historical 2.2.0 status

## EXE NOT BUILT OR WINDOWS-TESTED
`QuoteMaster_Setup_2.2.0_x64.exe` was **not built**. The build environment (Linux) has no Windows, Wine, PyInstaller, Inno Setup or Tkinter, and no network. No Windows test of any kind was run. The Tk screens (Data Center, New quotation, Stock and prices) were exercised only through a mock-tkinter harness that checks their logic and wiring, not how they look or behave on screen.

| Item | State |
|---|---|
| Logic: fresh job, importer, finance, recommender, price evidence, crosswalk, learning, DB migration/upgrade, Word export | DONE - 123 automated tests pass on Linux (`docs/TEST_RESULTS_2.2.txt`) |
| Word quotation (editable) rendered through LibreOffice | DONE - 1 page, checked visually (`docs/evidence/`) |
| Tk screens | WRITTEN; compiled; logic exercised with a mock Tk; **never shown on a real screen** |
| PyInstaller spec, Inno Setup script, Windows CI workflow (updated to 2.2.0) | WRITTEN; **never executed** |
| Installer EXE, install / upgrade / uninstall, Start Menu shortcut, Word-to-PDF on Windows | **NOT BUILT / NOT TESTED** |

## How to get the installer without using Python, PowerShell or a command line
1. Put this folder in a **private** GitHub repository (the folder contains no real company data; `data/` holds synthetic files only) and open Actions -> "QuoteMaster Windows build and test" -> Run workflow. The workflow runs the tests, builds the app, runs the smoke tests (which now open the new windows), builds the installer, performs a silent install/upgrade/uninstall check and uploads `QuoteMaster_Setup_2.2.0_x64.exe` with SHA-256 and logs.
2. Run the installer (per-user, no administrator rights). Your existing database in `%LOCALAPPDATA%\MILAB\QuoteMaster` is upgraded automatically on first start after a backup (demonstrated in `docs/UPGRADE_DEMO_2.1_to_2.2.txt`).
3. Work through `docs/WINDOWS_GUI_VALIDATION.md` on the real PC and record the result. Only a green CI run AND a passed checklist make this release complete.
