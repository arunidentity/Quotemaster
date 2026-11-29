# Stage A - Source-based dependency map (V2.0 -> V2.1)
Derived by reading the code (grep of imports, file writes and path constants), not from documentation.

**Entry points:** `quotemaster.py` (CLI + launcher; no args -> `editor.launch()`); `editor.py` (Tkinter window); `rfq_import.py` / `rfq_review.py` (RFQ import dialogs); `Start QuoteMaster.cmd` (V1.1/V2.0 dev launcher - replaced by the installed EXE).

**Python:** standard library only for the core: json, decimal, sqlite3, zipfile, xml.dom.minidom, xml.etree, csv, argparse, tkinter (+ttk, filedialog, messagebox, simpledialog, scrolledtext), subprocess, tempfile, hashlib.
**Third-party, bundled in the EXE:** `openpyxl` (.xlsx import, lazy import), `pypdf` (PDF RFQ import, lazy import in a try-block).
**Test/QA-only (NOT shipped):** python-docx, lxml, Pillow, numpy. (`lxml` was removed from the product in V2.0; docengine uses minidom.)

**External programs (optional, detected at run time):** Microsoft Word via `powershell.exe` + `Export PDF.ps1` (PDF) and `Read RFQ in Word.ps1` (.doc/.rtf import); LibreOffice `soffice` (PDF fallback; now also found in Program Files). Neither is bundled; DOCX export needs neither.

**Read-only resources (app_root):** `MILAB Layout.docx` (V1.1 layout + logos), `assets/milab_family_b_base.docx` (Family B template with logos/stamp), `migrations/*.sql`, `Export PDF.ps1`, `Read RFQ in Word.ps1`, `Technosys test.json`, `fixtures/` (smoke test + samples), `VERSION`.
**V2.0 path hazards found:** `HERE = Path(__file__).parent.parent` (legacy_v11), `Path(__file__)...` in docengine and db -> in a frozen app these resolve under `_internal`; fixed by `qm/paths.app_root()` (PyInstaller `sys._MEIPASS`).
**V2.0 write operations found:** (1) job JSON saved by user choice; (2) exported DOCX/PDF at user-chosen path; (3) `<docx>.validation.txt` written BESIDE the customer DOCX (contains cost/margin findings - risk of being emailed with the quote); (4) `data/quotemaster.db` under the program folder (would be read-only/lost on update when installed); (5) `policy` was never persisted (load_policy() ignored any file); (6) DB backups only via CLI `.bak` beside the DB; (7) temporary Tcl copy and RFQ-import temp dirs in the system temp folder.
**Dynamic imports / packaging risks:** function-level imports of `editor`, `qm.*`, `openpyxl`, `pypdf` (hidden-imports listed explicitly in the spec); Tcl/Tk data must be collected by PyInstaller; PowerShell scripts must be real files on disk (they are `datas`, not inside the PYZ); `--selftest` discovers `tests/` which is not shipped -> frozen `--selftest` now runs the smoke test.
**Known V2.0 test status:** 60 pass on Linux; GUI/Windows untested (unchanged by this audit: still untested on Windows).
**Minimum changes made:** see CHANGES_FROM_V2_0.md.
