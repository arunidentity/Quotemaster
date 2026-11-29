# QuoteMaster 2.4.0 development progress (for independent review)

Branch `claude/charming-franklin-5476jv`, built from 2.3.1 (kept as fallback, release `v2.3.1-ci`). `main` untouched; PR #1 not merged. No MILAB file, customer, price or total is in this repository; tests use synthetic workbooks only (`tests/test_v24_activation.py`, `tests/test_v24_gui.py`), and a test fails if a data file (.xlsx/.db) is tracked outside the test fixtures.

| Area | Files |
|---|---|
| Schema 5 (additive, reversible) | `migrations/005_data_activation.sql` |
| Customer activation, aliases, review queue, prospects | `qm/activate.py`, `qm/customers.py` (shared TRN is a *possible* duplicate), `gui_activation.py`, `gui_customers.py` |
| Data Center profiles and fixes | `qm/datacenter.py` (inventory-movement headers, price_list profile, `defaults`, header-row merging), `qm/finance.py` |
| Stock-first | `qm/recommend.py` (exact first, no-stock-recorded), `qm/matching.py` (catalogue probes) |
| Commercial evidence | `qm/priceintel.py` (`commercial_fields`, alias-aware same-customer, price lists) |
| Sales history, status | `qm/saleshistory.py`, `gui_history.py`, `qm/datastatus.py` |

Risk areas worth a second look: duplicate rules in `activate._upsert`, the "no stock recorded" rule (only for inventory-movement snapshots), price-list discount parsing (`_pct`), the approve-link action in `gui_history.py`.
