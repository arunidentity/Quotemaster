# QuoteMaster V2.0 (built on the supplied V1.1)

## Install / run (Windows)
1. Install Python 3.10+ (tick "Add to PATH"). No packages are needed for normal use; `pip install openpyxl` only if you import .xlsx files.
2. Unzip the folder. Double-click `Start QuoteMaster.cmd` (unchanged from V1.1) - the editor opens as "QuoteMaster v2.0".
3. Word is used for PDF export if installed; otherwise LibreOffice is used if present.
Command line (no GUI needed):
- `python quotemaster.py --generate job.json --out quote.docx --pdf`
- `python quotemaster.py --check job.json`   (gate report, RED/AMBER/GREEN)
- `python quotemaster.py --migrate` / `--rollback-db N` (SQLite at data\quotemaster.db)
- `python quotemaster.py --import stock FILE.csv --asof 2026-11-19` (preview); add `--commit` to write
- `python quotemaster.py --selftest`

## Backup / rollback
- The pristine V1.1 is in `legacy_v11_original\` (script + original zip). Your V1.1 jobs open unchanged; V2 migrates them on load.
- Database: `qm.db.backup()` before migrations; `--rollback-db N` runs the down-scripts. Stock imports roll back per batch. Learned rules roll back via `learning.rollback_ruleset`.
- To go back to V1.1: unzip `legacy_v11_original\QuoteMaster v1.1.zip` elsewhere.

## What changed from V1.1
- Workflow DRAFT -> REVIEW -> APPROVED -> FINAL with hash-chained audit log; any edit after approval reverts to DRAFT; customer documents are labelled DRAFT unless approved.
- Gates: unresolved critical technical deviation, unapproved substitution, below-15% margin, missing RFQ line etc. block approval; waivers need the right role plus a reason.
- Line statuses: priced, pending_price, no_quote, discontinued, declined, excluded, foc. RFQ line numbers preserved. Main and alternative offers never summed together.
- Decimal AED maths (ROUND_HALF_UP); margin = (price-cost)/price on verified landed cost only; no cost = "margin unverifiable", never back-calculated.
- SQLite store, stock import with preview/mapping, stock-first matching, quoted history kept apart from invoices, price suggestions that need approval.
- Learning loop: corrections -> quarantined rules -> regression + holdout evaluation -> approved promotion -> rollback.
- Document engine ("family_b") built from the four reference quotes; V1.1 layout still available and byte-identical.
- Footer never carries the quote number; no internal data (cost, margin, stock, history) in customer documents.

## Test evidence (this build)
60 unit/integration tests pass (`docs\TEST_RESULTS.txt`). Mutation check: 14/14 deliberate bugs caught. Acceptance tests 1-8 are in `tests\test_acceptance.py`.
Run: `python -m unittest discover -s tests -t .` (needs python-docx, lxml; LibreOffice for render tests).

## Failures and limitations (honest list)
- **GUI (editor.py) NOT TESTED**: no Tk display in the build environment. The code compiles but buttons ("Release status", "Stock and history") were never clicked.
- **Windows Word PDF export and the .cmd launcher NOT TESTED** (built on Linux; LibreOffice used for PDFs here). Fonts: Carlito substitutes Calibri in renders.
- **Visual regression is advisory**: page counts match the references (NRC 2/2, Khalifa 3/3, GMSC 2/2, Liwa 2/2) but pixel overlap is moderate (0.1-0.7). Liwa differs most because that reference is a different layout family; human review of `docs\visual_compare\` is required.
- Data sets in `data\synthetic` are SYNTHETIC; no real stock, invoice or cost data was supplied, so none exists in the DB. Approver identities are self-attested unless an approvers registry is configured.
- No LLM/online features are enabled; nothing is sent to any third party.
- Liwa fixture's "proposed equivalent" claims carry no evidence, so the gate flags them; catalogue numbers were not independently verified.
- Per your MILAB rules: the quote number is never placed in the footer; no clarifications section is generated.
