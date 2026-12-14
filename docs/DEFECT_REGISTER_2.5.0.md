# Known limitations and defect register - 2.5.0 (14 Dec 2026)
| # | Item | Severity | Status |
|---|---|---|---|
| 1 | Approved reference `MILAB_DANAT_Premium_Quotation_Final_11pt.docx` not provided; no side-by-side with it. Five other approved quotations were compared and the differences fixed | medium | open - send file |
| 2 | Short (3-line) quotation: sign-off block may move to page 2 in a LibreOffice render of the Word file; app PDF is one page; real Word unchecked | medium | open - needs Word check |
| 3 | Real RFQ extraction accuracy (100+ RFQs) not measured | high for confidence | open - owner runs `tools/private_eval.py` |
| 4 | Finance reconciliation on real exports not run | high for confidence | open - owner |
| 5 | No manual validation on the owner's PC; nothing owner-accepted | high | open |
| 6 | Pairing keys are symmetric; no automatic rotation or revocation list | low | accepted design limit |
| 7 | Single authority computer; conflicting edits are refused, not merged | low | accepted design limit |
| 8 | "Totals = vat_note" and "First column heading" are plain text boxes, not drop-downs; Excel copy always keeps its summary | low | open |
| 9 | Adopting a number from an offline computer shows a plain message, not a guided dialog | low | open |
| 10 | Installer is unsigned: Windows SmartScreen will warn | medium for demo | open - needs code-signing certificate |
| 11 | Session proxy blocks Git tags; rollback points are `checkpoint/*` branches | info | worked around |
| 12 | Tesseract test fails on Linux CI container only; Windows bundles it | info | environmental |
| 13 | CI does not yet publish a source ZIP or a portable ZIP release asset (portable folder is an artifact) | low | open |
| 14 | Windows high-DPI and 4K layout checked only by automated screenshots | medium | open - visual check |
Skipped tests on Windows (33, run 49364405715): 32 need private reference data that is deliberately not in the repository, 1 needs legacy v1.1 files. The 4 LibreOffice-dependent tests that were skipped earlier now run and pass. None hides a failure.
