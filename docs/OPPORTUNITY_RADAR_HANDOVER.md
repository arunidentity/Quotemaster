# QuoteMaster Opportunity Radar handover

Updated: 9 December 2026  
Development branch: `jarvis/opportunity-radar-v1`  
Base: `jarvis/v2.4.2-fast-quotes` at `612c95f81b0d1b5ca0cdf2b51ef00cf03f87c593`  
Release line: 2.4.3 development; the working 2.4.2 line and `main` are unchanged.

## Recovered Dot work

The latest recovered Dot deliverable is `QuoteMaster_Opportunity_Radar_V2.html` with separate `QuoteMaster_Opportunity_Radar_Integration_Notes.txt`. The HTML is an offline snapshot with real MILAB commercial rows embedded. It added customer and product recovery lists, pending-PO follow-up, search/categories, follow-up states and notes, filtered CSV export, pagination and browser-local review storage. The attached integration note says the snapshot is not live Tally data and must not be committed to the public GitHub repository. No newer committed QuoteMaster code than the 2.4.2 branch was present in GitHub when this branch was started.

## Implemented in 2.4.3 branch

- Adds `qm/opportunities.py` and `gui_opportunities.py` as a separate, offline module. Existing quote calculation, template and export code are unchanged.
- Reads committed invoice-item, stock, supplier-quote, manufacturer-price-list and pending-PO imports from the user's local QuoteMaster SQLite database.
- Produces four views: inactive customer recovery (180-day default), inactive customer-product recovery, exact-code customer history matched to positive physical stock, and open-PO follow-up.
- Customer matching uses exact master names or approved aliases. Historical product-to-stock matches require a source catalogue number or a unique approved identity crosswalk. Duplicate stock codes are treated as ambiguous and withheld.
- Records an operator's review status, owner and note in migration 007 tables, with a separate event record and `audit_log` entry. `approved_to_contact` only records the user's decision; the app does not send a message.
- The quote-draft handoff uses the historical customer and product text/code only. Quantity, price and MIQS number stay blank. Customer master details may prefill when the historical account resolves exactly; the operator confirms everything before release.
- Local CSV export, search and 100-row pagination are in the Radar screen.

## Data and evidence rules

- Historical AED invoiced value is shown as past invoicing; it is not a forecast or opportunity value. Non-AED amounts are not combined into AED ranking totals.
- A stock figure is the physical closing quantity from its dated import. It is not available-to-promise. Reservation and ATP fields remain unknown if the import did not supply them. A snapshot older than 90 days is flagged.
- Inventory movement, opening, inbound and outbound amounts stay labelled separately. Pending PO rows are open-order follow-up only; neither inbound nor pending quantities are stock or sales.
- Invoice prices, inventory last-sale rates, supplier quotes and manufacturer list prices remain separate evidence. Dates, currency, pack/UOM and source are shown when supplied. Undated/expired supplier prices require verification and no price is automatically copied to a draft.
- Every decision is local and offline. No raw customer, supplier or price data is included in code, fixtures, logs or tests.

## Validation and build record

The local source regression suite passes: **240 tests run, 75 skipped, 0 failures**. The skipped cases are inherited tests requiring Windows GUI display or private reference files. New synthetic regression tests cover inactivity, credit notes, exact stock joins, ambiguous code suppression, supplier price evidence, PO follow-up, review persistence/audit and quote draft defaults. `git diff --check` also passes.

The 2.4.2 base Windows Actions run succeeded on 4 December 2026 and produced installer artifacts; that run does not validate this feature. The 2.4.3 Windows workflow has not run yet. Add its run result, installer artifact link, SHA-256 and Windows acceptance results here once available.

## Remaining work

1. Run this branch's Windows workflow and verify the installer, schema-7 upgrade, backup and preserved customer/quotation records.
3. Confirm Data Center source profiles with representative MILAB exports on Arun's PC, especially owner and party meaning in pending-PO data, exact catalogue mappings, UOM/pack differences and price-list effective dates.
4. Visually validate the new window at the normal Windows display scaling and check the load time against the real invoice volume.
5. Keep this branch and the resulting pull request separate. Merge or replace an installed release only after Arun's acceptance.
