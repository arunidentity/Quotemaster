# QuoteMaster 2.2.0 — Windows build report

**Result: SUCCESS** — GitHub Actions run [46277192279](https://github.com/arunidentity/Quotemaster/actions/runs/46277192279), commit `915395f`, runner `windows-2022`, Python 3.12.10 x64.

## Download

| File | Link |
|---|---|
| Installer (14.5 MB) | https://github.com/arunidentity/Quotemaster/releases/download/v2.2.0-ci/QuoteMaster_Setup_2.2.0_x64.exe |
| Checksum file | https://github.com/arunidentity/Quotemaster/releases/download/v2.2.0-ci/SHA256SUMS.txt |
| Release page | https://github.com/arunidentity/Quotemaster/releases/tag/v2.2.0-ci |

SHA-256: `47c6eb276adac43ab93d6f86c06c955a3c5bab3778210786540e7949b986aa6d`
(verified independently by downloading the published file and re-hashing it).

## Defects found and fixed

| # | Defect | Effect | Fix |
|---|---|---|---|
| 1 | `qm/workflow.py` and `qm/__init__.py` missing from the repository (lost during browser upload) | `ModuleNotFoundError: qm.workflow`; 13 test errors; approval / DRAFT labelling / audit log unusable | Restored the owner's original files |
| 2 | `qm/paths.py`: on Windows without `QUOTEMASTER_HOME`, `data_dir()` called `mkdir()` on a `PureWindowsPath` | 7 test errors on Windows; **the installed app would have crashed at startup** on a normal PC | Convert to a concrete `Path` before creating folders |
| 3 | Compiled `__pycache__` files committed | Clutter, stale bytecode | Removed; `.gitignore` added |
| 4 | CI only built on `main` and had no download link | — | Builds on `claude/**` branches too; publishes the tested installer as a pre-release |

No other missing modules or dependencies were found (every `import` in the code base resolves).

## Automated validation on the Windows runner

| Step | Result |
|---|---|
| Unit + integration tests from source | **123 run, 0 failures, 34 skipped** |
| Reconciliation on synthetic data (audit total 122,021,508.77 reproduced) | PASS |
| PyInstaller one-folder build | PASS |
| Frozen app smoke test: resources, DB schema v3 + verified backup, data hub, DOCX build, PDF converter found | PASS |
| Frozen app GUI smoke (real window opened and closed) | PASS (`GUI_SMOKE_OK`) |
| Inno Setup compile | PASS |
| Silent clean install + smoke test of installed copy | PASS |
| Re-install over the top (upgrade path, same AppId) keeps the database | PASS |
| Silent uninstall removes the program but keeps business data | PASS |

Skipped tests: 32 need private customer reference quotations (deliberately not in this public repository); 1 needs private legacy reference files; 3 visual/PDF page-count tests could not find LibreOffice from inside the test step (some are in both counts) — PDF export itself was confirmed by the smoke test.

## Known limitations

- **Not yet tested on the owner's PC.** All checks above ran on a clean GitHub Windows Server 2022 machine.
- The installer is **not code-signed**: Windows SmartScreen will show "Windows protected your PC" — click *More info* → *Run anyway*. Signing needs a paid certificate (not enabled).
- "Upgrade" was validated by re-installing 2.2.0 over itself, not by upgrading a real 2.1 installation.
- Tests that compare against real customer quotations only run on the owner's computer, where those files live.
- PDF export needs Microsoft Word or LibreOffice on the PC; DOCX export needs neither.
- The pre-release `v2.2.0-ci` is rebuilt (new checksum) every time a build runs on a `claude/**` branch or `main`.

## Simple installation instructions

1. Click the installer link above; the file downloads.
2. Double-click `QuoteMaster_Setup_2.2.0_x64.exe`. If Windows shows a blue warning, click **More info**, then **Run anyway**.
3. Click **Next** until **Install**, then **Finish**. No administrator rights and no Python are needed.
4. Start QuoteMaster from the Start menu (**MILAB QuoteMaster → QuoteMaster**).
5. Your data is kept in `%LOCALAPPDATA%\MILAB\QuoteMaster` and survives upgrades and uninstalls.
6. To upgrade later: run the newer installer the same way. To uninstall: Start menu → **Uninstall QuoteMaster** (your data is kept).
