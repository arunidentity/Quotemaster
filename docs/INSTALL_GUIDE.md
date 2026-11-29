# QuoteMaster 2.1 - Installation guide (Windows 10/11 x64)
*Applies once the installer has been built (see RELEASE_STATUS.md). Steps below are the intended behaviour of `packaging/QuoteMaster.iss`; they have NOT yet been run on Windows.*

1. Double-click **QuoteMaster_Setup_2.1.0_x64.exe**. No administrator rights are needed (per-user install to `%LOCALAPPDATA%\Programs\MILAB\QuoteMaster`; the wizard lets you choose another folder).
   Windows SmartScreen may warn "unknown publisher" because the installer is not code-signed (see limitations): choose *More info > Run anyway* only for an installer you built or received from your own IT.
2. Follow the wizard. Tick **Create a desktop shortcut** if wanted. A Start Menu group "MILAB QuoteMaster" is always created.
3. Start QuoteMaster from the shortcut. Python is **not** required. No internet is required.
4. PDF output needs **Microsoft Word** or **LibreOffice** on the PC. Without either, Word (.docx) export still works and the app says PDF is unavailable. Check the status in *Backup / data*.
**Upgrade:** run a newer installer; it installs over the old version and keeps all data (a copy of the database is saved to `backups` first, and the app backs up again before any database migration).
**Uninstall:** Settings > Apps > QuoteMaster. Your data is **kept by default**; deleting it needs two explicit confirmations (silent uninstalls never delete data).
**Where data lives:** `%LOCALAPPDATA%\MILAB\QuoteMaster\` (quotemaster.db, backups\, reports\, logs\, jobs\, settings.json, policy.json).
**If installation fails:** the wizard shows the error; a log can be created with `QuoteMaster_Setup_2.1.0_x64.exe /LOG=install.log`.
