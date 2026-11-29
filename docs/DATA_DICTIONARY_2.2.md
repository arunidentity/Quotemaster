# QuoteMaster 2.2 - Data dictionary (import profiles)

Generated from the code (`qm/datacenter.py`). Header names are SYNONYM GUESSES until checked against the real workbooks; the Data Center mapping step lets you correct any of them once and remembers it.


## Inventory movement (Tally item-wise stock)  (`inventory_movement`)
Per-product opening, inward, outward, closing quantity and value, last sale.

- Stored in table `stock_items`; type: point-in-time SNAPSHOT (needs as-of date); duplicate policy: drop; INTERNAL (never in customer documents)
- Note: Closing quantity is PHYSICAL book stock. Reserved/committed quantity is unknown, so available-to-promise is never derived.

| Field | Type | Required | Control total | Header synonyms recognised |
|---|---|---|---|---|
| Product ID | code |  |  | product id, item id, id, sl no, s no, sno |
| Catalogue no. (Cat No 2) | code |  |  | cat no 2, cat no, catalogue no, catalog no, catalogue number, part no |
| Alternate code | code |  |  | cat no 1, alias, alternate code, alt code, alias code, part no 2 |
| Description | text | yes |  | description, item description, name of item, item name, particulars, item |
| Unit | text |  |  | uom, unit, units |
| Opening qty | dec |  |  | opening quantity, opening qty, opening stock, opening |
| Inward qty | dec |  |  | inward quantity, inwards quantity, inwards qty, inward qty, inwards, inward |
| Outward qty | dec |  |  | outward quantity, outwards quantity, outwards qty, outward qty, outwards, outward |
| Closing qty (physical) | dec |  |  | closing quantity, closing qty, closing stock, closing balance quantity, closing, qty on hand |
| Closing value (book) | dec |  | yes | closing value, closing balance value, stock value, value |
| Last purchase date | date |  |  | last purchase date, last purchased on, last purchase |
| Last sale date | date |  |  | last sale date, last sold date, last sold on, last sale |
| Last sold rate | dec |  |  | last sale rate, last sold rate, last sale price, last selling rate |
| Last sold customer | text |  |  | last sale customer, last sold customer, last sold to, last customer |

## Stock control snapshot (Tally Stock Group Summary)  (`stock_summary`)
Dated item valuation control list. Kept apart from inventory movement; never summed with it.

- Stored in table `stock_control_items`; type: point-in-time SNAPSHOT (needs as-of date); duplicate policy: occurrence; INTERNAL (never in customer documents)
- Note: Item names rarely carry catalogue codes: matching against this list is advisory only.

| Field | Type | Required | Control total | Header synonyms recognised |
|---|---|---|---|---|
| Item name | text | yes |  | particulars, item name, name of item, description, item, stock item |
| Code (if any) | code |  |  | cat no, catalogue no, item code, part no, code |
| Unit | text |  |  | uom, unit |
| Quantity | dec |  |  | closing quantity, quantity, qty, closing qty |
| Rate | dec |  |  | rate, closing rate, avg rate, average rate |
| Value | dec |  | yes | closing value, value, amount |

## Invoice items (Tally item-wise sales)  (`invoice_items`)
Actual invoiced lines: date, customer, voucher, item description, quantity, unit, rate.

- Stored in table `invoice_history`; type: transactions; duplicate policy: occurrence; may support customer-facing selection
- Note: No catalogue number is supplied. Product identity comes only from the approved crosswalk. Invoiced rate is not a quoted price.

| Field | Type | Required | Control total | Header synonyms recognised |
|---|---|---|---|---|
| Date | date | yes |  | date, voucher date, invoice date |
| Customer | text |  |  | customer, party name, particulars, party, ledger |
| LPO no. | text |  |  | lpo no, lpo, po no, order no, customer po |
| Voucher type | text |  |  | voucher type, vch type |
| Voucher no. | text | yes |  | voucher no, voucher number, invoice no, invoice number, vch no, vch no. |
| Item description | text | yes |  | item, item name, stock item, description, item description, name of item |
| Quantity | dec |  |  | quantity, qty, billed quantity |
| Unit | text |  |  | uom, unit, units |
| Rate | dec |  |  | rate, unit rate, unit price, price |
| Sales value | dec |  | yes | sales value, amount, value, net sales, taxable value |
| Level 1 | text |  |  | level 1, level1, category, stock group |
| Sales name | text |  |  | sales name, salesman, sales person, salesperson |
| Division | text |  |  | division, dept, department |

## Sales & cost analytics (Sales YTD MI)  (`sales_mi`)
Management sales / recorded cost / profit lines. Not an invoice history (no quantity, no code).

- Stored in table `sales_mi_lines`; type: transactions; duplicate policy: occurrence; INTERNAL (never in customer documents)
- Note: Recorded cost on a line is NOT a verified current landed unit cost of any stock item.

| Field | Type | Required | Control total | Header synonyms recognised |
|---|---|---|---|---|
| Date | date |  |  | date, voucher date |
| Voucher no. | text |  |  | voucher no, voucher number, invoice no, vch no |
| Customer | text | yes |  | customer, party name, particulars, party |
| Item | text |  |  | item, item name, description, stock item |
| Net sales | dec | yes | yes | net sales, sales, net amount, net, sales value, amount |
| Recorded cost | dec |  | yes | cost, recorded cost, cost of sales, total cost, cogs |
| Gross profit | dec |  | yes | gross profit, profit, gp, gross margin |
| Sales name | text |  |  | sales name, salesman, sales person, salesperson |
| Division | text |  |  | division, dept |

## Customer invoiced value by year  (`customer_rollup`)
Customer revenue per year (one column per year).

- Stored in table `year_rollups`; type: point-in-time SNAPSHOT (needs as-of date); duplicate policy: drop; INTERNAL (never in customer documents)
- Note: Roll-up for reconciliation and repeat-order analysis. Not invoice lines.

| Field | Type | Required | Control total | Header synonyms recognised |
|---|---|---|---|---|
| Customer | text | yes |  | customer, customer name, particulars, party, party name, ledger |

## Supplier / brand invoiced value by year  (`supplier_rollup`)
Sales revenue ATTRIBUTED to a supplier/brand. NOT a purchase or cost ledger.

- Stored in table `year_rollups`; type: point-in-time SNAPSHOT (needs as-of date); duplicate policy: drop; INTERNAL (never in customer documents)
- Note: Revenue by supplier. Never subtract from sales to get margin; never use as landed cost.

| Field | Type | Required | Control total | Header synonyms recognised |
|---|---|---|---|---|
| Supplier / brand | text | yes |  | supplier, supplier name, manufacturer, brand, particulars, principal |

## Pending purchase orders  (`pending_po`)
Open order obligations (follow-up only; not reservations, not sales).

- Stored in table `pending_po_lines`; type: point-in-time SNAPSHOT (needs as-of date); duplicate policy: occurrence; INTERNAL (never in customer documents)
- Note: Lines with zero/negative pending quantity are flagged, never dropped.

| Field | Type | Required | Control total | Header synonyms recognised |
|---|---|---|---|---|
| Order date | date |  |  | date, order date, po date |
| Order no. | text |  |  | order no, po no, order number, ref no, voucher no, po number |
| Party | text |  |  | party name, party, supplier, customer, particulars |
| Item | text | yes |  | item, item name, name of item, description, stock item |
| Code (if any) | code |  |  | cat no, catalogue no, item code, part no, code |
| Unit | text |  |  | uom, unit |
| Ordered qty | dec |  |  | ordered qty, ordered, order qty, quantity, qty |
| Pending qty | dec |  |  | pending qty, pending quantity, balance qty, balance, pending, balance quantity |
| Rate | dec |  |  | rate, unit rate, price |
| Pending amount | dec |  | yes | pending amount, balance amount, amount, value, pending value |
| Due date | date |  |  | due on, due date, delivery date, expected date |

## Customer payments due (receivables snapshot)  (`ar_due`)
Point-in-time due / not-due balance by customer. Internal advisory only.

- Stored in table `ar_balances`; type: point-in-time SNAPSHOT (needs as-of date); duplicate policy: drop; INTERNAL (never in customer documents)
- Note: Never used to assert overdue days, default, or commission eligibility.

| Field | Type | Required | Control total | Header synonyms recognised |
|---|---|---|---|---|
| Customer | text | yes |  | customer, party name, particulars, party, ledger |
| Net balance | dec |  | yes | net balance, closing balance, balance, total, outstanding |
| Due | dec |  | yes | due, net due, overdue, due amount, total due |
| Not due | dec |  | yes | not due, net not due, not yet due, not due amount |

## Customer list (Tally address book)  (`customer_list`)
Ledger customers: name, address, phone, e-mail, TRN. Identifiers kept as text.

- Stored in table `ledger_customers`; type: point-in-time SNAPSHOT (needs as-of date); duplicate policy: drop; INTERNAL (never in customer documents)
- Note: Contains personal data: local use only; never used for outreach without authorisation.

| Field | Type | Required | Control total | Header synonyms recognised |
|---|---|---|---|---|
| Name | text | yes |  | name, ledger name, party name, customer, customer name, particulars |
| Address | text |  |  | address, mailing address, address 1 |
| Phone | text |  |  | phone, telephone, mobile, contact no, phone no, tel |
| E-mail | text |  |  | email, e mail, email id, mail |
| TRN | text |  |  | trn, tax registration number, vat no, gstin, tax no |

## Laboratory site master (lead database)  (`site_master`)
Laboratory sites / opportunities. A lead is NOT a customer until linked and approved.

- Stored in table `lab_sites`; type: point-in-time SNAPSHOT (needs as-of date); duplicate policy: drop; INTERNAL (never in customer documents)

| Field | Type | Required | Control total | Header synonyms recognised |
|---|---|---|---|---|
| Site name | text | yes |  | site name, site, laboratory, lab name, facility, name |
| Group | text |  |  | group, group name, parent, organisation, organization |
| Emirate | text |  |  | emirate, state, region |
| City | text |  |  | city, location, area |
| Technology | text |  |  | technology, lab technology, lab type, type |
| Tally ledger link | text |  |  | tally ledger name, ledger name, tally name, ledger |

## Quotation register (past quotes)  (`quote_register`)
Historic MILAB quotation lines. Quoted prices are shown separately from invoiced prices.

- Stored in table `quote_history`; type: transactions; duplicate policy: occurrence; INTERNAL (never in customer documents)
- Note: A real quotation register was not supplied with the 2.2 data room. Quotes created in QuoteMaster are archived separately.

| Field | Type | Required | Control total | Header synonyms recognised |
|---|---|---|---|---|
| Quotation no. | text | yes |  | quote no, quotation no, quote number, quotation number, quote, ref no |
| Quote date | date |  |  | quote date, quotation date, date |
| Customer | text |  |  | customer, client, company |
| Line | text |  |  | line, line no, item no, rfq no, sl no |
| Requested code | code |  |  | requested code, rfq code |
| Offered code | code | yes |  | offered code, catalogue, cat no, catalogue no, code, catalogue reference |
| Brand | text |  |  | brand, make, manufacturer |
| Quantity | dec |  |  | qty, quantity |
| Unit | text |  |  | uom, unit |
| Unit price | dec |  |  | unit price, price, selling price, rate |
| Currency | text |  |  | currency, ccy |
| Discount | dec |  |  | discount |
| Delivery | text |  |  | delivery, lead time |
| Status | text |  |  | status |
| Approval | text |  |  | approval, approved by |
| Revision | text |  |  | revision, rev |

## Supplier price list / quote  (`supplier_quote`)
Current supplier prices. Becomes verified landed cost ONLY if a landed-cost column is mapped.

- Stored in table `supplier_prices`; type: transactions; duplicate policy: occurrence; INTERNAL (never in customer documents)

| Field | Type | Required | Control total | Header synonyms recognised |
|---|---|---|---|---|
| Supplier | text |  |  | supplier, vendor, manufacturer |
| Quote ref | text |  |  | quote ref, quote no, quotation no, reference |
| Quote date | date |  |  | quote date, date, price date |
| Valid until | date |  |  | valid until, validity, valid till, expiry |
| Catalogue no. | code | yes |  | cat no, catalogue no, catalogue number, part no, item code, sku |
| Description | text |  |  | description, item description, product |
| Unit | text |  |  | uom, unit |
| Pack size | text |  |  | pack size, pack, pack qty |
| Unit price | dec |  |  | unit price, price, list price, net price |
| Currency | text |  |  | currency, ccy |
| Price basis | text |  |  | price basis, incoterm, basis |
| Landed unit cost (AED) | dec |  |  | landed cost, landed, landed unit cost |

## Churned / Dropped-item reports (derived views)  (`derived_report`)
Derived subsets of invoice history.

**Not importable** - derived report. These Churned-customer and Dropped-item reports are DERIVED from the invoice history. Importing them would count the same sales twice. Import the primary 'Invoice items' file instead; QuoteMaster computes dormant-customer and dropped-item views from it (Data Center > Analytics).

