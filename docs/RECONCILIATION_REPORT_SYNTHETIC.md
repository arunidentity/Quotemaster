# QuoteMaster 2.2 reconciliation report (SYNTHETIC DATA)

Import log:
- inventory_movement: SYN_Item_Wise_Inventory_Movement.xlsx -> 18424 rows, 0 rejected, 1 Total rows excluded
- invoice_items: SYN_Item_Wise_Sales_Data.xlsx -> 25599 rows, 0 rejected, 1 Total rows excluded
- stock_summary: SYN_Stock_List_Oct2026.xlsx -> 12369 rows, 0 rejected, 1 Total rows excluded
- sales_mi: SYN_Sales_2026_YTD_MI.xlsx -> 1984 rows, 0 rejected, 1 Total rows excluded
- customer_rollup: SYN_By_Customer_Invoiced_Value_by_Year.xlsx -> 2908 rows, 0 rejected, 1 Total rows excluded
- supplier_rollup: SYN_By_Supplier_Invoiced_Value_by_Year.xlsx -> 48 rows, 0 rejected, 1 Total rows excluded
- pending_po: SYN_Pending_POs.xlsx -> 1128 rows, 0 rejected, 1 Total rows excluded
- ar_due: SYN_Due_Customer_Payment_Summary.xlsx -> 167 rows, 0 rejected, 1 Total rows excluded
- customer_list: SYN_Customer_List.xlsx -> 1426 rows, 0 rejected, 0 Total rows excluded
- site_master: SYN_Customer_Database_Site_Master.xlsx -> 1066 rows, 0 rejected, 0 Total rows excluded

# QuoteMaster 2.2 - reconciliation report (INTERNAL)

Generated 2026-11-29T14:21:27. Recomputed from imported source rows; Total/Grand-Total rows are excluded from all sums. This report states differences; it does not decide which source is finance-authoritative.

## 1. Invoice history (item-wise sales)
- 25,599 lines, 9,414 distinct vouchers; lines without UOM: 10,759; without a rate: 85
| Year | Invoice-line total (AED as filed) |
|---|---:|
| 2023 | 26,852,500.34 |
| 2024 | 32,694,413.08 |
| 2025 | 33,197,492.55 |
| 2026 | 29,277,102.80 |
| **All** | **122,021,508.77** |

## 2. Roll-ups versus invoice lines
**Customer roll-up** - Customer revenue roll-up; reconciliation and repeat-order analysis only.
| Year | Roll-up | Invoice lines | Difference |
|---|---:|---:|---:|
| 2023 | 26,852,500.34 | 26,852,500.34 | 0.00 OK |
| 2024 | 32,694,413.08 | 32,694,413.08 | 0.00 OK |
| 2025 | 33,197,492.55 | 33,197,492.55 | 0.00 OK |
| 2026 | 29,277,102.80 | 29,277,102.80 | 0.00 OK |

**Supplier roll-up** - Revenue ATTRIBUTED to suppliers/brands. It is not a purchase ledger: never use it as cost or to compute margin.
| Year | Roll-up | Invoice lines | Difference |
|---|---:|---:|---:|
| 2023 | 26,852,500.34 | 26,852,500.34 | 0.00 OK |
| 2024 | 32,694,413.08 | 32,694,413.08 | 0.00 OK |
| 2025 | 33,197,492.55 | 33,197,492.55 | 0.00 OK |
| 2026 | 29,277,102.80 | 29,277,102.80 | 0.00 OK |

## 3. Sales MI versus invoice lines (same period)
- Period 2026-01-02 to 2026-10-30; MI rows 1,984 (negative-net lines 24)
- MI net sales 22,600,820.14; recorded cost 15,048,747.79; gross profit 7,552,072.35 (33.42%)
- Invoice lines from 2026-01-01 to 2026-10-30 (whole year to the MI end date) 24,658,836.75; **difference 2,058,016.61**
- Authoritative source: UNDETERMINED - finance must confirm scope (VAT, returns, discounts, cut-off, adjustments)

| Voucher-level component | Count | Amount |
|---|---:|---:|
| Only in invoice lines | 54 | 625,157.75 |
| Only in Sales MI | 1 | 150,000.00 |
| Matched, different value (invoice - MI) | 31 | 1,582,858.86 |
| Matched, identical | 1952 | 0.00 |
| **Unexplained remainder** | | **0.00** |

## 4. Stock: inventory movement vs control snapshot
- Movement (2026-11-27): 18,424 items; book closing value 5,373,677.43; positive-qty items 12,349; negative-qty 1; positive-qty without code 1; repeated catalogue codes 1
- Control snapshot (2026-10-31): 12,369 items; value 7,230,130.59
- **Valuation difference (control - movement): 1,856,453.16** - UNRECONCILED - different granularity/date/scope. Do not merge or sum the two; finance must explain the difference.

## 5. Pending purchase orders
- Snapshot 2026-11-27: 1,128 lines; reported pending 8,952,850.38; zero-qty lines 273; negative-qty lines 1; amount carried by non-positive-qty lines 2,443,640.91 (investigate; not discarded)
- Open orders are follow-up information. They are not sales, receipts or reservations and are never subtracted from stock automatically.

## 6. Receivables snapshot
- Snapshot 2026-11-27: 167 customers; net 9,132,273.95; due 4,490,127.13; not due 4,642,146.82; due + not due = net: True; credit balances 2
- Gross positive due 4,870,872.13; top-10 due recomputed from rows: 545,586.53. The top-10 due balances can never exceed the sum of all positive due balances; a dashboard figure above that is a formula/definition error (credits only reduce the NET due).
- Point-in-time balances. Overdue days, payment default and commission eligibility cannot be derived from these rows.

