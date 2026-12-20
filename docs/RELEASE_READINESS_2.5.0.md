# QuoteMaster 2.5.0 - release-readiness assessment (final consolidated run)

**Run:** https://github.com/arunidentity/Quotemaster/actions/runs/50632393988 (windows-2022, manual dispatch) - **success**
**Commit:** `e52529d8c77535497f864d2c431589261f011101` on `release/2.5.0-demo` (not merged to main; main untouched)
**Date:** 20 Dec 2026 (demonstration 2 Jan 2027)

## Deliverables of this run (artifact `QuoteMaster-2.5.0-windows-x64`, portable folder in `QuoteMaster-2.5.0-portable-onedir`)
| File | SHA-256 |
|---|---|
| QuoteMaster_Setup_2.5.0_x64.exe | `caa9e27dc584c4a6f1c689e9f03d906c3a5d701ccc84b935c1a6349924621976` |
| QuoteMaster_Portable_2.5.0_x64.zip | `62b11525c1b8bf83905e9be4d686c6944a95c9b681f2f01d8a22de023eba895d` |
| QuoteMaster_Source_2.5.0.zip | `26f4c977e76996ec814395411d15363d1616c31656a26d445e62b22f91195ac7` |
Binaries differ build to build (not reproducible); always use the hash from the run you install. Installer is **unsigned** (SmartScreen warning).

## Results (Windows runner, synthetic data)
* Tests: 319 run, 286 passed, 33 skipped, 0 failed. Skips: 32 need private reference data (deliberately outside the repo), 1 needs legacy v1.1 files. No "invalid command name" Tk errors in the log.
* Frozen-app self-test (RFQ engine, OCR, documents) and real-window GUI smoke: passed.
* Clean install, same-version reinstall, uninstall (program removed; database and quotations kept), uninstall + reinstall (customers survive): passed.
* Upgrade from **2.2.0, 2.3.0, 2.3.1, 2.4.0, 2.4.1, 2.4.3**: each baseline installed and worked, upgraded to 2.5.0, kept database and saved quotations, migrated to schema v9, new ledger/users tables and append-only triggers present, automatic pre-migration backup taken.
* Word/PDF/Excel generation, LibreOffice page-count and pagination tests, approvals, permissions and audit chains: covered by the 286 passing tests.

## Status by area (implemented / automatically tested / manually validated / owner-accepted)
| Area | Impl. | Auto-tested | Manual on owner PC | Owner-accepted |
|---|---|---|---|---|
| Phase 1 numbering, transactions, recovery | yes | yes (+10k-row checks) | no | no |
| Login, 4 roles, user admin | yes | yes | no | no |
| Manager dashboard, bulk approve, return, audit | yes | yes | no | no |
| Offline cross-computer exchange (.qmpkg) | yes | yes | no | no |
| Quotation format (5 approved references compared) | yes | yes | no (pixel check in Word pending) | no |
| 10,000-quotation archive | yes | benchmark, synthetic | no | no |
| Real RFQ accuracy, finance reconciliation | tooling only | harness only | **not done** | no |
| Installer, upgrades, backup, uninstall | yes | yes (CI) | no | no |
Backup/restore: automatic pre-migration backup verified in CI; manual Settings > Backup > Restore on a real database not yet exercised by me.
Display scaling: automated screenshots at 125 % only.

## Assessment
**Technically ready for a supervised demonstration; not yet ready to replace the working installation.** Reasons it is not a production go-live: no run on the owner's PC, no real-data accuracy figures, unsigned installer, open items in `DEFECT_REGISTER_2.5.0.md` (items 1-5, 10, 14).
Recommended before 2 Jan: (1) install on the demo PC and rehearse `DEMO_CHECKLIST_2.5.0.md`; (2) run the private RFQ/finance validation; (3) supply the DANAT 11pt reference and check one short quotation in real Word; (4) keep the current working installation and a database backup untouched as the fallback.
Rollback points: branches `checkpoint/2.4.3-baseline`, `2.5.0-phase1`, `-phase2`, `-phase3`, `-phase3b`, `-phase5a`; releases v2.4.x-ci remain published.

## Other development noticed
The remote also has `jarvis/2.6.0-activation-rfq-rc1/rc2` and `checkpoint/2.6.0-*` branches. I did not touch or merge them and have not verified compatibility with 2.5.0 (schema v9, accounts, numbering ledger).
