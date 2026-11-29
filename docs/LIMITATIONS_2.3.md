# QuoteMaster 2.3: known limitations

**Validation scope**
- All validation ran on GitHub-hosted Windows Server 2022 machines and on Linux, with synthetic data. Final acceptance on your own PC, with your real RFQs, stock list and sales history, is still needed.

**Extraction**
- On unseen layouts, expect about 94% of fields and 97% of lines to be found (blind first run). Every line passes through the review window, and amber lines need a look.
- Model names written with spaces (e.g. "IKA C-MAG HS 7") are kept in the description, not in the catalogue field (blind test B07).
- Quantities written as words ("ten") are not recognised.
- Not supported directly: Outlook .msg files (save as text or paste the e-mail), old .xls workbooks (save as .xlsx), and password-protected PDFs.
- Old .doc/.rtf files need Microsoft Word or LibreOffice on the PC.

**OCR (scanned PDFs and images)**
- English only.
- About 74% of fields on scanned test documents (tables about 69%).
- OCR lines are always marked for review.
- Handwriting is not supported.

**Identification**
- Identification is only as good as your imported data. Without a stock list or sales history, every line is "NO LOCAL DATA". Import them in Data Center.
- No online catalogue is queried automatically. "Check manufacturer website" opens your browser, and you decide what to copy.
- Descriptions are never invented. A line with only a catalogue number keeps "Manufacturer + catalogue number" as its title until a verified description is found or you type one. The AMBER check `DESCRIPTION_FROM_CODE` reminds you.

**Prices**
- Prices are never set automatically. Suggestions follow the 2.2 rules (latest comparable invoiced price, raised to the 15% gross-profit floor on verified landed cost). Accepting them is your logged action.

**AI and paid services**
- No AI or paid service is used. Rule-based extraction was chosen on measured results; an optional AI extractor would need your approval for a paid API or a large local model.

**Installer and interface**
- The installer is not code-signed, so Windows SmartScreen asks you to confirm ("More info", "Run anyway").
- The interface uses the Windows font Segoe UI. It was checked in screenshots under Linux with a substitute font, and on Windows by an automated window test. Its look on your own screen is part of your final check.
