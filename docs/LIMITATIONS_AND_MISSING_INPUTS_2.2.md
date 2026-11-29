# Remaining limitations and inputs QuoteMaster still needs (2.2.0)

## What was and was not proven
- **Proven (Linux, synthetic data):** the logic and the figures. 123 tests. The reconciliation reproduces the audit's totals exactly on synthetic workbooks that were *calibrated to those totals* - this proves the arithmetic and the rules, **not** that your real workbooks will reconcile.
- **Not proven:** Windows installation, any real screen rendering, Word (as opposed to LibreOffice) page fit, behaviour with your real files.

## Real-data unknowns (the 14 real workbooks were not supplied; real data was never touched)
1. Header names of the non-invoice workbooks are synonym guesses (`docs/DATA_DICTIONARY_2.2.md`). The Data Center mapping step corrects and remembers them, but first imports may need your column choices.
2. Real sheet names, heading rows, date formats and number formats (Dr/Cr, parentheses) are handled generically; unusual layouts may be rejected row-by-row (listed, exportable) rather than guessed.
3. Real product naming: the spec parser knows common laboratory consumable attributes (material, type, capacity, sterility, filter, neck/thread, glove size/powder, grade, brands). Products outside these families (instruments, chemicals by grade/CAS, glass with special tolerances) are matched by description overlap and every unrecognised attribute is shown as "not verifiable", never as compliant.

## Business inputs that no file can supply yet
| Missing input | Effect now |
|---|---|
| Quotation register export (past quotes with number, customer, lines, prices) | "No quote history" is shown. App-issued quotes are archived from now on. |
| Validated current landed cost per product (AED, with date) | Margin always reads MARGIN UNVERIFIABLE; floor price not computed. Inventory book value is shown only as information. |
| Reserved stock / available-to-promise | Quantities are physical closing quantities with an explicit "reservations unknown" caveat. |
| Purchase receipts / allocations | Pending POs are follow-up information only; never added to stock. |
| Catalogue code on invoice lines or a product master mapping | Invoice prices count only after you approve each product link (Stock and prices -> Link invoice descriptions). |
| Unit/pack conversions (e.g. packs of 96 vs pieces) | Different units are not compared; they are shown with a unit warning. Silent conversion is never done. |
| Finance ruling on Sales MI vs invoice lines, inventory movement vs control stock, and the receivable dashboard formula | Reported as differences; no source is declared authoritative. |
| Authentication / roles | Approvals are typed names in the audit trail. They are self-declared, not authenticated. |

## Known product limits
- The customer Word file prints "To be confirmed" in the Delivery cell when delivery is blank (V2.1 layout behaviour). Give a delivery term before issuing.
- Quotes stay marked DRAFT until the V2.1 release gates (technical/commercial approvals, equivalence evidence, etc.) are satisfied; demo output is DRAFT for that reason.
- Learning covers "not suitable for this requirement" blocks and approved product links. Wider learning (ranking weights, price rules) is deliberately not automated.
- The recommender uses only the most recent committed stock snapshot; rolling back that batch removes the stock-first view until another snapshot is imported.
- Price proposals use the most recent *comparable* invoiced rate (same unit, AED, within the policy age, approved identity). Bulk/special-deal flagging beyond showing quantity and customer is not automated.
