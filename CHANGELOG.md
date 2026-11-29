# QuoteMaster changelog

## 2.2.0 (this release)
**Fixed**
- Fresh RFQ now ALWAYS creates a new quotation (`qm/newjob.py`, `gui_newquote.py`). Previously importing RFQ lines replaced only the item list, so the old customer, address, quotation number, subject, supplier, freight, warranty, origin, delivery and per-item data stayed. Leak detector `newjob.find_leaks` is covered by tests on the JSON and the generated Word XML.
- Short-description UOM ("packs", "boxes") no longer wraps; simple quotations fit one page (original page counts of the reference quotes are unchanged).

**Added**
- Data Center (`gui_datacenter.py`, `qm/datacenter.py`): choose file -> source type -> worksheet (data sheet auto-picked) -> heading row (auto-detected, adjustable) -> column mapping (remembered) -> preview -> currency / as-of date -> import. 12 source profiles (inventory movement, stock list, item-wise invoices, Sales MI, customer and supplier roll-ups, pending POs, receivables, customer list, site master, quote register, supplier quotes; derived Churned/Dropped reports are refused). Total/Grand-Total rows excluded; leading zeros and hyphenated codes kept; negative and no-code stock flagged; duplicates handled by occurrence numbering; same file cannot be imported twice by accident; automatic pre-import backup; one-click rollback; rejected rows exportable.
- Spec-first stock recommender (`qm/specs.py`, `qm/recommend.py`): material, type, capacity, sterility, filter, neck/thread, glove size/powder, grade are checked BEFORE ranking. Conflicts are shown as NON-COMPLIANT ALTERNATIVES and can never be Tier 1 (an LDPE 500 mL requirement vs a PP wash bottle is covered by a test). Physical closing quantity is never presented as available-to-promise.
- Price intelligence (`qm/priceintel.py`, `qm/crosswalk.py`): invoiced, quoted, inventory last-sold, supplier and book value are separate, labelled, dated and traceable to a voucher/source. Invoice lines without a catalogue number count only after a named person approves the product link; unapproved description matches are shown as SUGGESTED. Unit mismatches are not comparable. Margin = (net price - verified landed cost) / price, else MARGIN UNVERIFIABLE; 15% floor.
- Finance intelligence (`qm/finance.py`, Finance check button): year roll-ups vs invoice lines, Sales MI vs invoices with voucher-level decomposition, inventory movement vs control stock list, pending POs (non-positive lines isolated), receivables (gross vs net, top-10 recomputed). Differences are reported, never silently resolved.
- Validated learning (`qm/learning.py`): rejected recommendations become quarantined `candidate_block` rules; they only take effect after a regression + holdout evaluation (false substitutions must not rise) and a named promotion; every promotion is a restorable ruleset version.
- App-issued quotations are archived as QUOTED history (not sales) on a released export.
- Database migration 003 (reversible), automatic pre-migration backup, FK check.
- Packaging: version 2.2.0 in spec, Inno script and workflow; GUI smoke now opens the new windows.

**Tests**: 79 (V2.1) -> 123, all passing on Linux. See `docs/TEST_RESULTS_2.2.txt`.

**Not done in this session**: the Windows installer was not built, and the GUI was not run on Windows (see `docs/RELEASE_STATUS.md`).

## 2.1.0
Installer packaging, backup/restore, release gates, audit trail (see `docs/CHANGES_FROM_V2_0.md`).
