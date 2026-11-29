# Backup and recovery
- **Automatic:** before any database migration (new version) the app copies the database to `backups\quotemaster-<time>-auto-premigrate.db`; the installer also copies it to `...-pre-upgrade.db` before overwriting program files. Only the newest 20 *automatic* backups are kept; manual, pre-restore and pre-upgrade copies are never pruned.
- **Manual:** *Backup / data > Yes*, or `QuoteMasterCLI.exe --backup`.
- **Restore:** *Backup / data > No* then choose a file, or `QuoteMasterCLI.exe --restore <file>`. The backup is integrity-checked first; the current database is saved as `...-pre-restore.db`, so a restore can itself be undone.
- **Damaged database:** startup runs an integrity check; if it fails, the file is left untouched, a warning is shown, and you restore a backup. Never delete `quotemaster.db` by hand.
- **Schema rollback:** `QuoteMasterCLI.exe --rollback-db <version>` (takes a backup first). Learned-rule rollback: `learning.rollback_ruleset`.
- **Off-machine copy:** copy the whole `%LOCALAPPDATA%\MILAB\QuoteMaster\` folder to company storage regularly; the app never uploads anything itself.
