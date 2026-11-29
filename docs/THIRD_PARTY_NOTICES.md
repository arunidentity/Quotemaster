# Third-party components in the QuoteMaster 2.3 installer

| Component | Use | Licence |
|---|---|---|
| Python 3.12 runtime (PyInstaller) | application runtime | PSF License |
| Tcl/Tk | windows | Tcl/Tk License (BSD-style) |
| openpyxl | Excel reading | MIT |
| pypdf | PDF text | BSD-3-Clause |
| pypdfium2 / PDFium | rendering scanned PDF pages for OCR | Apache-2.0 / BSD-3-Clause |
| Tesseract OCR 5 + English language data | OCR of scanned documents | Apache-2.0 |
| Leptonica and other libraries shipped with Tesseract for Windows | image handling for OCR | BSD-2-Clause and others, see the licence files in `_internal\tesseract` |

All components are free. No paid or cloud service is used.
