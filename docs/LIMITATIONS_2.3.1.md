# QuoteMaster 2.3.1: known limitations and outstanding issues

**Validation scope**
- Everything was validated on GitHub-hosted Windows Server 2022 machines and on Linux with synthetic data. The owner's own acceptance test on a real PC (real screen, fonts, display scaling, real customers) is still required.
- Display scaling (125% / 150% / 200%) and screen sizes (1280x720 ... 1920x1080) were tested by simulating the scale inside the application. A real Windows monitor can differ slightly (fonts, taskbar).
- Changing the Windows display scaling or moving the window to a monitor with different scaling while QuoteMaster is open is not handled; restart the application.

**Customers**
- Duplicate detection finds exact duplicates (name, code, TRN) and "same name apart from LLC / FZE / Ltd" cases. Spelling variants such as "Univ." versus "University" or a missing word are not detected.
- The customer import recognises columns by their names (Customer, Code, City, TRN, Attention ...). There is no manual column-mapping screen; only the first Excel sheet is read.
- The customer list lives on one computer. There is no sharing between computers and no multi-user locking. Back it up with Backup and data.
- Quotations saved before 2.3.1 are not linked to a customer record: they open with the typed customer name and offer "Save to customers".
- The quotation document shows the customer name, address and "Attn: person". A contact's phone / e-mail and the customer's TRN are shown in the workspace only (the approved MILAB layout is unchanged).

**Interface**
- Rounded, anti-aliased corners are drawn by QuoteMaster on its own widgets. Windows' standard file dialogs, scroll bars and table headers keep their Windows look.
- Fonts: the interface uses Segoe UI (present on Windows). The Linux screenshots in the documentation use a substitute font, so spacing is only approximate.
- Icon-only mode (narrow windows) shows names on hover; there is no keyboard shortcut list yet.
- "Quotation preview" is the existing Review checks (internal validation) plus the exported Word document; there is no in-app page preview of the Word layout.

**Out of scope for this release (separate assignments)**: automatic MIQS numbering, quotation library and historical bulk import, universal quotation search, new AI models or paid APIs, further commercial intelligence.

**Carried over from 2.3.0**: extraction accuracy about 94% of fields on unseen layouts, OCR about 74% (every OCR line is marked for review), identification depends on your imported stock and sales data, the installer is not code-signed (Windows SmartScreen asks you to confirm).
