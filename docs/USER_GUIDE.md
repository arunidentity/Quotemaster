# QuoteMaster 2.1 - Operation guide
(Features are those of V2.0, validated on Linux; the Windows window itself is not yet tested - see WINDOWS_GUI_TEST_REPORT.md.)
- **Start a quote:** *Browse RFQ file* (Word, RTF, PDF with selectable text, text/CSV) or *Paste from email*; review the proposed lines; *Import reviewed lines*. RFQ line numbers are preserved.
- **Edit:** Items tab - catalogue code, description, UOM, qty, unit price, status (priced, pending price, no quote, discontinued, declined, excluded, FOC), main/alternative.
- **Stock and history:** read-only proposals from the local database (stock-first, quoted vs invoiced history kept separate). Nothing is applied automatically; prices always need your approval.
- **Review checks / Release status:** shows RED/AMBER/GREEN. RED items (e.g. unresolved critical technical deviation, margin below 15% on verified landed cost) block APPROVED/FINAL unless waived by the right role with a reason. Approver names are **self-declared** - this is not authenticated.
- **Export quotation:** always writes an editable Word file; unapproved quotes are clearly marked DRAFT. The internal validation report (cost, margin, findings) is saved privately under `reports\` in the data folder - **not** next to the customer file. Optionally also saves a PDF.
- **Import stock / sales history (command line):** `QuoteMasterCLI.exe --import stock FILE.csv --asof 2026-11-19` shows a preview; add `--commit` to write. Same for `quotes` and `invoices`. (A GUI import screen is not part of V2.1.)
- **Backup / data** button: back up now, restore, see the data folder and which PDF converter was found.
