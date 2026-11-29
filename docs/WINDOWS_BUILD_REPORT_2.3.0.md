# QuoteMaster 2.3.0: Windows build report

**Result: SUCCESS.** GitHub Actions run [46283122387](https://github.com/arunidentity/Quotemaster/actions/runs/46283122387) (commit `ed2e56b`) ran on Windows Server 2022 with Python 3.12 x64. The pull-request run [46283129014](https://github.com/arunidentity/Quotemaster/actions/runs/46283129014) on the same commit also succeeded.

## Download

| File | Link |
|---|---|
| Installer (71.7 MB, OCR included) | https://github.com/arunidentity/Quotemaster/releases/download/v2.3.0-ci/QuoteMaster_Setup_2.3.0_x64.exe |
| Checksum file | https://github.com/arunidentity/Quotemaster/releases/download/v2.3.0-ci/SHA256SUMS.txt |
| Release page | https://github.com/arunidentity/Quotemaster/releases/tag/v2.3.0-ci |
| Previous version (recoverable baseline) | https://github.com/arunidentity/Quotemaster/releases/tag/v2.2.0-ci |

SHA-256: `1aab341a6aa9f98d99aa0db3283fc1cc06693395b4c27c4d55c9d1e79fb5f5f0`. This was verified by downloading the published file and hashing it again.

## Automated Windows validation (all on the GitHub Windows runner)

| Step | Result |
|---|---|
| Unit, integration and 2.3 tests from source | **140 run, 0 failures**, 34 skipped (private customer reference quotations are deliberately not in the public repository) |
| Mandatory regression: Gilson F171703 / Thermo Scientific 368632 (Word, PDF, Word auto-numbering, pasted text, scanned PDF) | PASS |
| Extraction accuracy: development set (61 RFQs) | 1522/1522 fields (100%), 270/270 lines |
| Extraction accuracy: held-out set (20 RFQs) | 238/238 (100%). The first run, before fixes, was 66.0% |
| Extraction accuracy: blind set (15 RFQs) | 374/376 (99.5%). The first run, before fixes, was 93.9%. Remaining: B07 model name "C-MAG HS 7" kept in the description |
| Synthetic finance reconciliation (2.2 audit total reproduced) | PASS |
| OCR component staged (Tesseract 5.5.3, English) | PASS |
| PyInstaller build | PASS |
| Frozen-app self-test | PASS: resources, database v3 and verified backup, data hub, DOCX build (total 719.25), PDF converter, **RFQ engine (Word and PDF), OCR with the bundled component** |
| Frozen-app window test | PASS: dashboard, workspace with the 2 extracted lines, review window, Data Center, new-quotation and stock windows, light/dark switch |
| Inno Setup installer | PASS |
| Clean install on a fresh profile, plus self-test of the installed copy | PASS |
| **Upgrade from the published 2.2.0 installer** | PASS: 2.2.0 installed and working → 2.3.0 installed over it → new version runs, database kept, saved quotation byte-identical |
| Uninstall | PASS: program removed, database and saved quotations kept |

### Found and fixed by the Windows builds

- **One field out of 1,522.** On the earlier 2.3 build, Windows (with a newer PDF library) scored 1521/1522. A PDF's closing sentence ("Delivery required within 2 weeks. Regards, …") was joined to the last item. This was fixed generally (closing sentences never join an item) and a regression test was added. Windows now matches Linux exactly.
- **2.2 data folder bug.** See the 2.2.0 report.

## Not covered by automated validation (your final test)

- Your own PC, screen and fonts.
- Your real RFQs, stock list and sales history.
- Microsoft Word PDF export.
- Real mouse and keyboard use of every screen.

All automated runs used synthetic data on a clean GitHub machine.

## Known limitations

See `LIMITATIONS_2.3.md`. In short:

- About 94% of fields on unseen layouts (blind first run), with a review window for every import.
- OCR is about 74% of fields and is always marked for review.
- No .msg or .xls files.
- Identification needs your imported stock list and sales history.
- The installer is unsigned (SmartScreen will ask you to confirm).

## Installation (simple)

1. Download the installer from the link above and double-click it. If Windows shows a blue box, click **More info**, then **Run anyway**.
2. Click **Next** until **Install**, then **Finish**. You don't need administrator rights or Python. Installing over 2.2 keeps all your data.
3. Open **QuoteMaster** from the Start menu. On the Dashboard, click **Try the sample enquiry** to see the Gilson/Thermo enquiry extracted automatically.
4. For a real enquiry, click **Import an RFQ file** or **Paste an e-mail enquiry**. Check the lines, then click **Create quotation from these lines**.
5. To go back to 2.2, uninstall 2.3 (your data stays) and install `QuoteMaster_Setup_2.2.0_x64.exe` from the baseline link.
