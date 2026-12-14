# QuoteMaster 2.6.0 - Quotation Intelligence and Historical Memory

Development branch `claude/v2.6.0-intelligence`. 2.5.0 is preserved at `checkpoint/2.5.0-phase1..3` and `release/2.5.0-demo`. Not merged to `main`.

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
253 tests pass, 82 skipped (the Tk GUI tests, because the sandbox has no Tk). New: 25 tests in `tests/test_v260_history.py`.

## NOT verified - known limitations
- The Tk screens in `gui_intel.py` compile and import under a mocked Tk only. They have not been run, clicked or screenshotted. Windows CI must build the installer and a person must try the screens.
- No Windows installer or portable build has been produced here.
- PDF extraction is heuristic; lines whose quantity x price does not equal the amount are held out of price history (`trusted=0`) until an operator corrects them.
- True drag-and-drop is not implemented (needs `tkinterdnd2`); use file chooser or the inbox folder.
- Currency for business imports is passed as AED by the caller and must be confirmed by the operator.
- Invoice lines carry descriptions, not catalogue codes. Matching to catalogue numbers uses quotation history only.
- No supplier purchase orders, incoming stock, landed costs or reserved/available stock exist in the supplied files. "Pending POs" in the files are pending customer orders. Stock is always shown as a dated snapshot, never as live.
- Customer candidates from quotations are proposals; activation into the Customer Master is not yet a GUI action.
- xlsb price lists are catalogued but not parsed.
- Performance: 10,000 synthetic quotations / 80,000 lines load in ~1 s and every history search returns in under 100 ms (synthetic data, performance evidence only).

## Backup and recovery
Every activation, update and inbox import takes a database backup first (`maintenance.backup_now`). Restore from the Private data tab, or copy a backup `.db` over the live database with the app closed. Import batches can be rolled back individually.
