# Windows GUI validation checklist (to be executed by a person on Windows 10/11 - NOT yet run)
Mark each line PASS/FAIL with the date and your initials.
1. Install `QuoteMaster_Setup_2.2.0_x64.exe` over an existing 2.1 install; your jobs and database are still there; app opens.
2. Click Backup / data: a backup file is listed.
3. Paste the five-item RFQ (see `docs/evidence/DEMO_fresh_five_item_quotation.pdf` for the expected result) via Paste from email; five lines found with correct quantities and units.
4. Create quotation: dialog opens, refuses an empty customer, refuses until the terms box is ticked; the new quotation shows no data from the previous one (customer, number, supplier, footer, delivery, every item field).
5. Data Center: choose each of your real Tally files (only with your own authorisation). Check: correct sheet, heading row, mapping suggestion, preview summary, control totals, rejected rows. Import one file; confirm the backup; roll the batch back; import again.
6. Stock and prices: for each line check the groups (verified / needs attention / NON-COMPLIANT), the price evidence labels, the Link invoice descriptions dialog, Apply price.
7. Finance check: figures agree with your finance team's own reports, or the differences are explained.
8. Export quotation: Word file opens, is editable, one page for 5 lines, no cost / margin / stock / other customer; Export PDF works.
9. Window sizes and scrolling at 100%, 125% and 150% display scaling; long descriptions; resize the window.
10. Uninstall keeps `%LOCALAPPDATA%\MILAB\QuoteMaster`.
