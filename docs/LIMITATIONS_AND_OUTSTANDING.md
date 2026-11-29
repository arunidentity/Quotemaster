# Remaining limitations and outstanding tests
1. **Installer EXE not built; Windows testing not done** (RELEASE_STATUS.md). Highest-risk unknowns: PyInstaller collecting Tcl/Tk and hidden imports (spec lists them; CI frozen smoke will reveal gaps), Inno `x64compatible` needs Inno 6.3+, Word automation script behaviour.
2. No code signing -> SmartScreen warning. No auto-update (upgrade = run new installer).
3. Application icon is a generic navy/orange "QM" tile I generated - no square MILAB logo asset was supplied. Documents keep the real logos from the templates.
4. Stock / sales import is command-line (`QuoteMasterCLI.exe --import ...`); there is no GUI import screen (the brief's "import stock" in the GUI is therefore only partly met).
5. Approver identity is self-attested; database is unencrypted.
6. Word-dependent features (.doc/.rtf RFQ import, Word PDF) rely on Microsoft Word being installed; LibreOffice is only a PDF fallback.
7. V2.0 limitations carry over: synthetic data only, Liwa visual layout differs from its Family-A reference, catalogue numbers/equivalence never verified by the software.
8. Per-user install location is writable by the user; an admin-wide install is possible via the wizard's privilege dialog but untested.
## Hostile self-audit (static, this session) - found and fixed
- Data would have been written under the install folder -> moved to `%LOCALAPPDATA%`.
- Internal cost/margin report was written beside the customer DOCX -> private folder.
- Policy changes never persisted -> now loaded from the data folder.
- `--selftest` would crash when frozen (tests not bundled) -> runs smoke test.
- Windowed exe has no stdout -> `print` would crash -> guarded.
- Integrity check URI broke on paths with spaces/#/% (user names like "Arun Vijayan") -> proper escaped URI + test.
- Windows consoles (cp1252) could crash on non-ASCII output -> errors="replace".
- Installer could silently destroy data on uninstall -> data folder marked uninsneveruninstall; deletion only after two explicit confirmations.
