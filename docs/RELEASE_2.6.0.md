# QuoteMaster 2.6.0 - Quotation Intelligence and Historical Memory

Development branch `claude/qm-2.6.0-dev` (rebuilt on `release/2.5.0-demo`, the newest 2.5.0 line, so the phase-3b quotation-format work is kept). 2.5.0 is preserved at `checkpoint/2.5.0-phase1..3` and `release/2.5.0-demo`. Not merged to `main`.

## What is new (all covered by tests unless stated)
- Schema v10 (additive only, `migrations/010_history.sql`; up/down tested, 9 -> 10 upgrade tested).
- `hist_extract` / `hist_import`: read-only extraction of past quotations (Word exact, PDF heuristic with arithmetic check), SHA-256 dedupe, draft/final/revised detection, canonical-version selection, conflict log, rollback by batch. Originals are never modified; copies are kept under `history_sources`.
- MIQS numbers found in old documents are only *audited*; nothing is written to the numbering ledger unless the operator runs the explicit "adopt" action.
- `bizload`: recognises Tally report types and loads them through the existing Data Center profiles (preview, backup, commit, rollback). Derived reports (dropped items, churned customers) are refused to prevent double counting. Snapshot as-of dates come from the file name (basis shown).
- `intel`: Product Intelligence, Customer 360, history search, compare, quote-from-history (no number issued; prices flagged for operator confirmation), RFQ matching (never auto-applies), internal price calculator.
- `amend`: plain-English amendments with preview, confirmation for material changes, undo/redo, approval invalidation, FINAL-quote guard.
- `inbox`: Knowledge Inbox scan (dry run), import with backup, review queue, logged corrections.
- `privpack`: `.qmdata` private data package (SHA-256 manifest, tamper detection, idempotent activation). Never committed (`.gitignore`), never in CI.
- `gui_intel.py`: Business Intelligence page (7 tabs) and standalone activation wizard (`QuoteMaster.exe --activate-wizard`, Start Menu entry).

## Verified in the Linux development sandbox
See the delivery report for the exact pass / fail / skip counts of the last full run.

## NOT verified - known limitations
- The Tk screens now run under real Tk with a virtual display on Linux (activation dialog, Saved Quotes, History shortcut). They have NOT been seen or clicked on Windows, and no screenshots were taken; Windows CI and a person must do that.
- No Windows installer or portable build has been produced here.
- PDF extraction is heuristic; lines whose quantity x price does not equal the amount are held out of price history (`trusted=0`) until an operator corrects them.
- True drag-and-drop is not implemented (needs `tkinterdnd2`); use file chooser or the inbox folder.
- Currency for business imports is passed as AED by the caller and must be confirmed by the operator.
- Invoice lines carry descriptions, not catalogue codes. Matching to catalogue numbers uses quotation history only.
- No supplier purchase orders, incoming stock, landed costs or reserved/available stock exist in the supplied files. "Pending POs" in the files are pending customer orders. Stock is always shown as a dated snapshot, never as live.
- Customer candidates found only in quotations (not in the Tally list) remain proposals; only the Tally customer list is promoted automatically.
- xlsb price lists are catalogued but not parsed.
- Performance: 10,000 synthetic quotations / 80,000 lines load in ~1 s and every history search returns in under 100 ms (synthetic data, performance evidence only).

## Backup and recovery
Every activation, update and inbox import takes a database backup first (`maintenance.backup_now`). Restore from the Private data tab, or copy a backup `.db` over the live database with the app closed. Import batches can be rolled back individually.
