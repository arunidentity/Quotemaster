# QuoteMaster 2.4.3 - start here

The 2.4.3 development branch adds the offline Opportunity Radar to the 2.4.2 Windows release. See [`docs/OPPORTUNITY_RADAR_HANDOVER.md`](docs/OPPORTUNITY_RADAR_HANDOVER.md) for the feature, privacy boundary, build status and next work. Do not merge this development branch into the working release until it has been accepted.

Install with `QuoteMaster_Setup_2.3.0_x64.exe` (download link in `docs/WINDOWS_BUILD_REPORT_2.3.0.md`). Then:

1. Open QuoteMaster from the Start menu. The Dashboard opens.
2. Click **Import an RFQ file** (Word, PDF, Excel, e-mail, CSV, text, or a scan/photo) or **Paste an e-mail enquiry**.
3. Check the extracted lines (amber = please look) and click **Create quotation from these lines**.
4. Enter the customer and confirm the terms. Every line is checked against your stock and sales history automatically.
5. In the workspace, review the identification (green / amber / red), click **Accept suggested prices** or type prices, then **Release and approval** and **Export quotation**.

Try it first with **Try the sample enquiry** (Gilson F171703 and Thermo Scientific 368632).
More: `docs/RFQ_ENGINE_2.3.md` (how it works), `docs/EXTRACTION_ACCURACY_2.3.md` (measured accuracy), `docs/LIMITATIONS_2.3.md`, `CHANGELOG.md`.
Previous release: 2.2.0 stays downloadable as release `v2.2.0-ci` (see `docs/WINDOWS_BUILD_REPORT_2.2.0.md`).

---
(The text below is the older V1.1 note, kept for reference.)

# QuoteMaster v1.1 for MILAB

Extract the entire ZIP into a new folder and double-click **Start QuoteMaster.cmd**. The launcher uses the Codex Python runtime when available, or installed Python 3.10 or later for Windows with Tcl/Tk. The editor and importer run locally.

## Start a quote from an email

1. Copy the item table or relevant RFQ text in your email.
2. In QuoteMaster, select **New**, then **Paste from email**. Press **Ctrl+V** and click **Find RFQ lines**.
3. Compare the proposed lines with the pasted text. Select a line to correct its item number, description, unit, quantity or source notes. For free-form email text, use **Add line** to enter any items the app cannot identify.
4. Click **Import reviewed lines**. The editor opens the item schedule for you to enter MILAB’s product details, catalogue codes and confirmed unit prices.

The app recognizes labelled tables and numbered lists such as “1. 500 mL bottle — 20 pcs”. Some email clients remove table columns when copying. Check the source preview and complete any missing fields.

## Start a quote from a file

Choose **Browse RFQ file** and select a Word (.docx, .doc or .docm), RTF, PDF, or text (.txt, .csv or .tsv) file. Review the extracted text and proposed lines in the same way. The file stays on your computer.

PDFs need selectable text. Run OCR first for scanned PDFs, or enter the items manually. Legacy .doc and RTF imports use desktop Word. PDF import uses the bundled PDF reader if available and can use Word otherwise.

## Check and export

1. Enter customer and quotation details, commercial terms and the VAT rate on **Quotation details**. Enter only confirmed information.
2. Select **Review checks** for quantity, unit and material comparisons. Use **Internal technical review** to record part-number substitutions, dimensions and other findings.
3. Select **Save job** to keep an editable input file. Select **Export quotation** for an editable Word quotation and a separate internal validation text file. Accept the PDF prompt to export through desktop Microsoft Word.

Blank unit prices stay blank and keep totals pending. Enter 0 for a confirmed zero price. QuoteMaster rounds each quantity × unit price to two decimals, sums the extensions and applies the entered VAT rate to the subtotal.

Keep **MILAB Layout.docx** beside the generator. It contains the approved Technosys letterhead, styles, logos, schedule, commercial tables and page numbering. Select **Load Technosys test** to reproduce MIQS62754/26/AV. For a new quote, select **New**. The sample contains historical customer and commercial data.


## Start a quote from MILAB stock

For the preloaded Windows setup, keep the private **MILAB-QuoteMaster-Data.zip** beside the installer without extracting it. Run the installer normally. Existing customer edits and newer stock snapshots are kept. The pack is not part of the public installer.

1. Select **New Quote**, then **Search MILAB stock**. Type a catalogue number or words from the description, then press Enter to use the selected row.
2. Confirm the quantity, unit and optionally enter your selling price. The stock quantity on the search screen is from the date shown, not a delivery promise.
3. Select the customer, check the attention name and terms, then review and save the PDF or Word quote. Only a valid final quote receives a new MIQS number. Use the last real MIQS number when initialising a new production installation; do not use demonstration numbers in live work.
