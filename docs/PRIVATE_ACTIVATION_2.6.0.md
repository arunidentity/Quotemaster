# Private data activation - QuoteMaster 2.6.0 (development build)

The installer and the public repository contain **no** MILAB customer, sales, stock or quotation data. Your data arrives as one separate
`.qmdata` package that you keep private. Activating it fills the customer dropdown and the product / quotation history on first use.

## Steps (Windows)
1. Install QuoteMaster 2.6.0 (per-user installer). Copy your `.qmdata` package anywhere on the PC (not into the install folder).
2. Start Menu -> **Activate MILAB private data** (or `QuoteMaster.exe --activate-wizard`; or Business Intelligence -> *Private data and backup* -> *ACTIVATE*).
3. If sign-in is switched on, an **Administrator** must sign in. Managers and sales staff are refused.
4. Choose the package. The **preview** shows every report, its row count and each snapshot's as-of date. Nothing has been written yet.
5. Choose the **currency** (never assumed) and check each snapshot date (a date that is not in the file name must be typed). Tick the confirmation and press **ACTIVATE**.
6. QuoteMaster takes a verified backup, prepares everything on a working copy of your database, checks it, and only then switches. The result shows how many customers are now in the Customer Master and how many possible duplicates wait in the review queue.

Command line (same rules): `QuoteMasterCLI.exe --activate-private FILE.qmdata` (preview only), then add `--currency AED --snapshot-date "FILE.xlsx=2026-10-30"` for each snapshot to confirm and run.

## What it guarantees
- **Package checked before anything is extracted**: manifest present; every member listed; SHA-256 of every file; no absolute, drive, `..`, backslash, link or encrypted members; no executables; allowed types only (checked by content, not just by name); limits of 400 MB package, 5,000 files, 150 MB per file, 1.5 GB in total and a compression-ratio cap.
- **Your live database is untouched until the working copy passes every check** (integrity, references, accounts, numbering ledger, customers and manual contacts unchanged or only blank fields filled, originals re-hashed).
- **Cancel, failure, power cut or restart**: a journal records the stage. On the next start the activation is rolled forward if the new database is whole, otherwise your database (or the pre-activation backup) is put back. A damaged file is moved aside, never deleted.
- **Repeating it does nothing**: files are recognised by SHA-256; no document rows or empty batches are added.
- **No MIQS number is issued** by an import. Imported quotations are *archived documents*, labelled as such in Saved Quotes; only "Copy for a new enquiry" creates an editable draft, and its number is issued by the ledger when you finalise.
- Accounts, roles and the numbering ledger are never reset or rewritten.
- Tally customers are added to the Customer Master; same-name records only get blanks filled; look-alikes (similar name, shared TRN) go to the review queue, never merged silently.

## Moving to another PC / restoring
Copy the whole data folder (`%LOCALAPPDATA%\MILAB\QuoteMaster`, including `history_sources`) or restore a backup into a data folder that still has `history_sources`. At the next start QuoteMaster re-links each original document by its SHA-256 and re-verifies its content; a missing or altered original is reported, never silently accepted. Or simply activate the same package on the new PC.

## Recovery
Backups are in `backups\` (`*-pre-activation.db` is taken before each activation). Business Intelligence -> *Private data and backup* -> *Restore a backup*.

## Before going live (not done by activation)
Reconcile with the central last-issued MIQS number before anyone releases a real quotation on a new PC. Stock and "pending orders" are dated snapshots of Tally data; pending orders are customer orders, not supplier purchases, and stock is never shown as live.
