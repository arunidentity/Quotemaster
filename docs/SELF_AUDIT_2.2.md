# Independent self-audit of QuoteMaster 2.2.0 against the brief

| Requirement | Status | Evidence / residual risk |
|---|---|---|
| Fresh RFQ must not retain old customer, number, terms, item data | Met in code | `tests/test_v22_core.py::FreshJob`, `tests/test_v22_acceptance.py` (JSON + Word XML scan with Technosys as the previous job). Risk: other places that build jobs (Open job, Load sample) are intentionally unchanged. |
| GUI import: sheet selection, heading row, mapping, preview, duplicates, rollback | Met in code, GUI unseen | Importer tests (header row 4, Total row, leading zeros, snapshots, supersede, rollback, same-file block, rejects). Risk: Tk layout never rendered. |
| Stock-first, spec-first recommendations; unapproved substitutions flagged | Met | LDPE vs PP BWP0500P: never Tier 1, material conflict shown (`Recommend.test_ldpe_requirement_never_tier1_with_pp_bottle`); exact code cannot override a spec conflict. Risk: parser coverage (see limitations). |
| Invoiced and quoted prices separate, dated, sourced, unit-aware | Met | `Prices` tests; unit mismatch -> not comparable; unapproved links -> SUGGESTED only. Risk: first-time approval workload per product. |
| No invented codes, prices, costs, stock | Met | No default prices; margin unverifiable without verified AED landed cost; book value labelled information only; ATP stays NULL. |
| Finance checks, conflicts not silently resolved | Met on synthetic | `FinanceAudit` (all 19 audit figures; zero unexplained voucher remainder). Risk: real data may expose other differences. |
| Validated learning, reversible | Met | `Learning` tests: regression detected, promote only after PASS, rollback restores, hard conflict beats alias. |
| Customer file never exposes cost/margin/other customers/internal notes | Met (scan) | `test_customer_copy_has_no_internal_data` over the Word XML. Risk: keyword scan, not a legal review. |
| Safe upgrade, existing DB preserved | Met | `test_v22_upgrade.py`, `docs/UPGRADE_DEMO_2.1_to_2.2.txt`. |
| Windows installer built and tested | **NOT MET** | Not buildable here. CI workflow prepared. |

## Defects found and fixed during this audit
Migration down/up re-run; page count regression from a global column change; spec-parser edge cases (accessory words, word order, loose glove size); stock-summary repeated names; synthetic-generator failures at full scale; the Sales-MI comparison window (now whole year to the MI end date, matching the audit's 24,658,836.75); a not-in-stock code was described as "acceptable" (message corrected); a stale recommender cache key (now includes batch content signature); invoice-sheet auto-pick in the Data Center.

## Residual risks, in order
1. Tk screens and installer unverified on Windows. 2. Real-file header names unverified. 3. Spec parser coverage. 4. Self-declared approvals. 5. Synthetic prices are unrealistic (calibration artefact), so price-proposal behaviour is verified structurally, not commercially.

## Next priorities
Run CI and the Windows checklist; import one real file at a time with authorisation and fix mappings; supply the quotation register and a validated landed-cost list; agree with finance which report is authoritative for each discrepancy; add authentication if audit weight is needed.
