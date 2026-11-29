# Security review (V2.1) - static review + Linux tests; Windows behaviour not tested
**Verified by code/tests:** no network code in the product (stdlib + local files; grep for socket/urllib/requests/http finds none in app code); no embedded credentials; customer DOCX contains no internal cost/margin/stock/history (test_docs Hygiene) and docProps are rewritten; internal validation report now stored in the private data folder (test_v21); crash log holds a traceback only (no job content); audit chain tamper detection unchanged (T1); FINAL blocked while RED findings are unresolved (T1); restore/backup never delete without a safety copy (tests); uninstall script never deletes data silently (code review of `.iss`, not executed).
**Honest limits:**
- Approvals are **self-attested** (typed names). There is no login or authentication; do not describe them as authenticated.
- The database and backups are **not encrypted**. Protect with Windows account permissions / BitLocker. `%LOCALAPPDATA%` is per-user, which limits access to that Windows account (and administrators).
- The installer and EXE are **not code-signed** -> SmartScreen warnings; unsigned binaries can't prove origin. Sign with a company certificate before wider distribution.
- PDF export through Word runs `powershell.exe -ExecutionPolicy Bypass -File <bundled script>`; the scripts are fixed files in the install folder (per-user install folder is writable by the same user - a limitation of per-user installs).
- Temporary files: RFQ import uses a temp folder deleted after import; the validation/PDF files you export stay where you saved them.
- Dependencies (openpyxl, pypdf) are parsers of user-supplied files; keep them updated via rebuilds. Files downloaded from email are untrusted input.
- Customer names in history are masked by default in proposals; the database itself contains them in clear text.
