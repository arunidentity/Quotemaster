# Windows GUI / installer test report - **NOT EXECUTED**
No Windows machine or runner was available. Nothing below has been run; the column "Result" must be filled in by a person (or by the CI for the rows marked CI).
Tester: ____  Date: ____  Windows version: ____  Word/LibreOffice present: ____  Python installed? (must be NO): ____

| # | Test | CI? | Result |
|---|---|---|---|
| 1 | Clean install on a PC without Python, no internet | CI partly (silent install) | NOT RUN |
| 2 | Start Menu entry opens the app; no console window | manual | NOT RUN |
| 3 | Optional desktop shortcut | manual | NOT RUN |
| 4 | Main window opens (`--gui-smoke`) | CI | NOT RUN |
| 5 | Browse an RFQ .docx; paste from email; lines editable | manual | NOT RUN |
| 6 | Open `Technosys test.json` (V1.1 job) and a V2 job | manual | NOT RUN |
| 7 | Edit lines, save job, reopen | manual | NOT RUN |
| 8 | Import synthetic stock via CLI, then Stock and history shows proposals | manual | NOT RUN |
| 9 | Release status: Technosys RED, cannot be approved without role waiver | manual | NOT RUN |
| 10 | Export DOCX; opens in Word with logos/footers; DRAFT label when unapproved | manual | NOT RUN |
| 11 | PDF with Word installed; PDF with LibreOffice only; friendly message with neither | manual | NOT RUN |
| 12 | Close and relaunch: data persists | manual | NOT RUN |
| 13 | Upgrade over an older install: DB kept, pre-upgrade copy in backups | CI | NOT RUN |
| 14 | Backup now, restore (safety copy made) | manual | NOT RUN |
| 15 | Silent uninstall keeps data (CI); interactive uninstall defaults to Keep | CI + manual | NOT RUN |
| 16 | NRC / Khalifa / GMSC / Liwa fixtures export and totals match | CI (smoke covers Khalifa) | NOT RUN |
