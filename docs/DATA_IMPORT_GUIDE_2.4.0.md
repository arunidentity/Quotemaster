# Loading MILAB data into QuoteMaster 2.4.0 (all on your own PC, no commands)

Your files never leave the computer. They are **not** put in GitHub and are not part of the installer. The database lives in `%LOCALAPPDATA%\MILAB\QuoteMaster`.

## First load (once)
Open **Data Center** (sidebar). For each file: **Choose Excel / CSV file**, check the suggested "What is this file?", worksheet, heading row and columns, press **Preview (nothing is saved)**, read the numbers, choose the currency (AED) and the "as of" date for snapshots, then **Import into database**. A backup is taken before every import.

| File | What is this file? | As-of date |
|---|---|---|
| ITEM WISE SALES DATA FROM 2023 | Invoice items | - |
| Item Wise Inventory Movement | Inventory movement (worksheet `Export`) | date of the report |
| Stock List | Stock control snapshot (valuation only) | date of the report |
| Customer List Milab | Customer list (Tally address book) | date of the report |
| Pending POs | Pending purchase orders | date of the report |
| Due Customer Payment Summary | Customer payments due | date of the report |
| By Customer / By Supplier invoiced value | rollup profiles | date of the report |
| Sales 2026 YTD MI | Sales & cost analytics | - |

Then open the **Customers (Tally + prospects)** tab: **Add Tally customer list to Customer Master**, optionally **Import 2027 prospect workbook**, then work through **possible duplicates** (keep both or merge). **Overview** shows counts, freshness and warnings.

Do **not** import the Churned-customer or Dropped-item workbooks: QuoteMaster refuses them (they repeat sales already imported).

## Every month
1. Export the new Item Wise Inventory Movement. 2. Data Center: same steps, new "as of" date. Older snapshots are kept; the newest date is used for stock checks. Re-importing the same date asks you to tick "replace the earlier snapshot".

## Manufacturer price list (any manufacturer)
Data Center > choose the file > "Manufacturer price list" > pick the worksheet and the heading row > map the columns (catalogue no., description, pack, currency, list price, discount, net price, effective date; **only the catalogue number is required**) > type **Manufacturer**, **List version** and **Effective date** if the sheet has no such columns > Preview > choose the currency > Import. A new revision is simply another import; earlier versions stay. A price list is never a landed cost.

## Acceptance checklist (about 30 minutes)
1. Install over the old version; open it; existing quotations still open.
2. Data Center > Overview shows the counts you expect for each file you imported; warnings make sense.
3. New quotation: type part of a real customer name; the dropdown finds it; address fills; Attention suggests only that customer's contacts.
4. Add a contact for that customer; start another quotation for the same customer; the contact is suggested.
5. Paste an RFQ with 5 catalogue numbers you know are in stock, 1 that is not, 1 with no catalogue number: the in-stock ones show the exact catalogue match first with quantity and snapshot date; the other two are clearly flagged.
6. Sales history: search a product you know; compare last / min / max with your own records.
7. Approve one link, create a quotation line for that catalogue number: the invoice rate appears as an editable suggestion with its basis; GP says "unverifiable" (no landed cost).
8. Close and reopen QuoteMaster: customers, contacts and imports are still there.
9. Customers > review list: decide a few pairs.
