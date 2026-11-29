"""HELD-OUT synthetic RFQs (V2.3): hand-written in styles NOT produced by make_rfq_corpus.py, used to estimate accuracy on
unseen documents. All content is invented. Output: tests/rfq_holdout/<id>.<ext> + <id>.truth.json + INDEX.json"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_rfq_corpus as mk  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "tests" / "rfq_holdout"


def T(line, make, catalog, description, qty, unit):
    return {"line": line, "make": make, "catalog": catalog, "description": description, "qty": qty, "unit": unit}


CASES = [
    ("H01", "txt", "terse WhatsApp-style list", """need price pls
gilson F123602 x 2
eppendorf 0030 121.023 - 5 packs
corning 431720 qty 10
""", [T("1", "Gilson", "F123602", "", "2", ""), T("2", "Eppendorf", "0030 121.023", "", "5", "Pack"), T("3", "Corning", "431720", "", "10", "")]),
    ("H02", "txt", "sentence-style request", """Dear MILAB team,

We would like to request a quotation for 3 units of Sartorius analytical balance, Cat. No. BCE224I-1S, and 2 boxes of
nitrile gloves size M.

Best regards,
Lab Supervisor
""", [T("1", "Sartorius", "BCE224I-1S", "analytical balance", "3", "Unit"), T("2", "", "", "nitrile gloves size M", "2", "Box")]),
    ("H03", "txt", "numbered with item code first and brackets", """RFQ# SYN-77
1) [S1120-3810] Starlab TipOne tips 1000ul graduated -- 20 pkts
2) [4651] Thermo Scientific Finnpipette F3 single channel -- 4 nos
3) [EW-04661-10] Cole-Parmer stir bar assortment -- 1 set
""", [T("1", "Starlab", "S1120-3810", "TipOne tips 1000ul graduated", "20", "Pack"), T("2", "Thermo Scientific", "4651", "Finnpipette F3 single channel", "4", "Nos"),
      T("3", "Cole-Parmer", "EW-04661-10", "stir bar assortment", "1", "Set")]),
    ("H04", "txt", "tab separated paste from Excel with quantity before description", "Qty\tUnit\tDescription\tBrand\tCat#\n12\tea\tVolumetric flask 250 ml class A\tDuran\t24 678 44 54\n6\tea\tMeasuring cylinder 100 ml\tBrand\t32 715\n",
     [T("1", "Duran", "24 678 44 54", "Volumetric flask 250 ml class A", "12", "EA"), T("2", "Brand", "32 715", "Measuring cylinder 100 ml", "6", "EA")]),
    ("H05", "txt", "labelled blocks without numbering", """Item: Centrifuge tubes 15 ml, conical, sterile
Brand: Greiner Bio-One
Code: 188271
Quantity: 500 pcs

Item: Cryovials 2 ml external thread
Brand: Corning
Code: 430659
Quantity: 200 pcs
""", [T("1", "Greiner Bio-One", "188271", "Centrifuge tubes 15 ml, conical, sterile", "500", "Pcs"), T("2", "Corning", "430659", "Cryovials 2 ml external thread", "200", "Pcs")]),
    ("H06", "txt", "description only, quantities at end", """Kindly quote:
1. Glass beaker 250ml - 24 nos
2. Conical flask 500ml - 12 nos
3. Test tube rack, 40 holes, PP - 6 nos
4. Wash bottle 500ml - 10 nos
""", [T("1", "", "", "Glass beaker 250ml", "24", "Nos"), T("2", "", "", "Conical flask 500ml", "12", "Nos"), T("3", "", "", "Test tube rack, 40 holes, PP", "6", "Nos"),
      T("4", "", "", "Wash bottle 500ml", "10", "Nos")]),
    ("H07", "txt", "pipe table pasted from a portal", """| Line | Part No | Manufacturer | Description | Qty | UOM |
|---|---|---|---|---|---|
| 10 | 5067-4626 | Agilent | High Sensitivity DNA kit | 1 | KIT |
| 20 | 186003034 | Waters | ACQUITY UPLC BEH C18 column | 2 | EA |
""", [T("10", "Agilent", "5067-4626", "High Sensitivity DNA kit", "1", "Kit"), T("20", "Waters", "186003034", "ACQUITY UPLC BEH C18 column", "2", "EA")]),
    ("H08", "txt", "catalogue numbers only, no manufacturer", """Please quote the following catalogue numbers:
1. 3123000063 - 2 Nos
2. 0030120086 - 10 packs
3. 022331201 - 1 No
""", [T("1", "", "3123000063", "", "2", "Nos"), T("2", "", "0030120086", "", "10", "Pack"), T("3", "", "022331201", "", "1", "Nos")]),
    ("H09", "txt", "quantity written first per line", """Requirement for microbiology lab:
- 10 x Petri dishes 90mm sterile (pack of 500)
- 5 x Inoculation loops 10ul (Sarstedt 86.1562.010)
- 2 x Bunsen burner, natural gas
""", [T("1", "", "", "Petri dishes 90mm sterile (pack of 500)", "10", ""), T("2", "Sarstedt", "86.1562.010", "Inoculation loops 10ul", "5", ""),
      T("3", "", "", "Bunsen burner, natural gas", "2", "")]),
]


def write_docx_cases():
    import docx
    out = []
    # H10: Word table with merged description cell spanning two rows and a remarks column
    d = docx.Document()
    d.add_paragraph("PURCHASE REQUISITION / RFQ")
    t = d.add_table(rows=1, cols=6)
    for c, h in zip(t.rows[0].cells, ["Sr", "Item Description", "Specification", "Make", "Qty", "Remarks"]):
        c.text = h
    for row in [["1", "Hot plate magnetic stirrer", "up to 340 °C, 15 L", "IKA", "2 Nos", "urgent"],
                ["2", "Digital pH meter", "with ATC probe", "Hanna Instruments", "1 Set", ""],
                ["3", "Micropipette tips 200ul yellow", "bulk 1000/pk", "", "30 Pack", ""]]:
        for c, v in zip(t.add_row().cells, row):
            c.text = v
    d.save(OUT / "H10.docx")
    out.append(("H10", "docx", "Word table, qty+unit in one cell, specification column",
                [T("1", "IKA", "", "Hot plate magnetic stirrer", "2", "Nos"), T("2", "Hanna Instruments", "", "Digital pH meter", "1", "Set"),
                 T("3", "", "", "Micropipette tips 200ul yellow", "30", "Pack")]))
    # H11: Word paragraphs, brand in bold heading style lines, qty in next line
    d = docx.Document()
    d.add_paragraph("Enquiry for consumables")
    for p in ["Item 1: Whatman filter paper Grade 42, 110 mm, Cat No 1442-110", "Required: 10 packs",
              "Item 2: Millipore syringe filter 0.45 µm PVDF, Cat No SLHV033RS", "Required: 4 boxes"]:
        d.add_paragraph(p)
    d.save(OUT / "H11.docx")
    out.append(("H11", "docx", "Word 'Item n:' lines with quantity on the following 'Required:' line",
                [T("1", "Whatman", "1442-110", "filter paper Grade 42, 110 mm", "10", "Pack"), T("2", "Millipore", "SLHV033RS", "syringe filter 0.45 µm PVDF", "4", "Box")]))
    # H12: Word table without headings, qty column contains 'Nos' text
    d = docx.Document()
    d.add_paragraph("Please quote:")
    t = d.add_table(rows=0, cols=4)
    for row in [["1", "Mettler Toledo", "30019029 - Seven2Go pH meter S2", "2 Nos"], ["2", "Ohaus", "30430044 - Scout portable balance", "3 Nos"]]:
        for c, v in zip(t.add_row().cells, row):
            c.text = v
    d.save(OUT / "H12.docx")
    out.append(("H12", "docx", "Word table without headings, code inside the description cell",
                [T("1", "Mettler Toledo", "30019029", "Seven2Go pH meter S2", "2", "Nos"), T("2", "Ohaus", "30430044", "Scout portable balance", "3", "Nos")]))
    return out


def write_pdf_cases():
    out = []
    mk.pdf_text(OUT / "H13.pdf", ["Item  Qty  Description", "A  4  Eppendorf Centrifuge 5425, Cat. 5405000013",
                                  "B  1  Eppendorf ThermoMixer C, Cat. 5382000015"], title="QUOTATION REQUEST")
    out.append(("H13", "pdf", "PDF, letter line ids, qty before description",
                [T("A", "Eppendorf", "5405000013", "Centrifuge 5425", "4", ""), T("B", "Eppendorf", "5382000015", "ThermoMixer C", "1", "")]))
    mk.pdf_text(OUT / "H14.pdf", ["01. Biologix serological pipette 10ml, 07-4010 ......... 5 case",
                                  "02. Biologix serological pipette 25ml, 07-4025 ......... 3 case"])
    out.append(("H14", "pdf", "PDF dotted leaders",
                [T("01", "Biologix", "07-4010", "serological pipette 10ml", "5", "Case"), T("02", "Biologix", "07-4025", "serological pipette 25ml", "3", "Case")]))
    mk.pdf_table(OUT / "H15.pdf", [{"line": "1", "description": "Laminar air flow cabinet, vertical, 4 ft", "make": "Esco", "catalog": "AVC-4D1", "qty": "1", "qty_written": "1", "unit": "Unit"},
                                   {"line": "2", "description": "Biosafety cabinet class II A2", "make": "Esco", "catalog": "AC2-4S1", "qty": "1", "qty_written": "1", "unit": "Unit"}],
                 {"line": "No.", "description": "Equipment", "make": "Make", "catalog": "Model", "qty": "Nos", "unit": "Unit"})
    out.append(("H15", "pdf", "PDF table with 'Equipment' / 'Model' / 'Nos' headings",
                [T("1", "Esco", "AVC-4D1", "Laminar air flow cabinet, vertical, 4 ft", "1", "Unit"), T("2", "Esco", "AC2-4S1", "Biosafety cabinet class II A2", "1", "Unit")]))
    return out


def write_xlsx_cases():
    import openpyxl
    out = []
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Our ref: SYN-PR-889"])
    ws.append([])
    ws.append(["Item", "Product details", "", "Quantity required"])
    ws.append(["", "Brand", "Catalogue", ""])
    ws.append([1, "Thermo Scientific", "11804153", 5])
    ws.append([2, "Sigma-Aldrich", "P7949-100G", 2])
    wb.save(OUT / "H16.xlsx")
    out.append(("H16", "xlsx", "Excel two-row header",
                [T("1", "Thermo Scientific", "11804153", "", "5", ""), T("2", "Sigma-Aldrich", "P7949-100G", "", "2", "")]))
    wb = openpyxl.Workbook()
    ws = wb.active
    for r in [["1. Gilson F171703 - 10 Nos"], ["2. Thermo Scientific 368632 - 10 Nos"]]:
        ws.append(r)
    wb.save(OUT / "H17.xlsx")
    out.append(("H17", "xlsx", "Excel, owner enquiry typed into column A",
                [T("1", "Gilson", "F171703", "", "10", "Nos"), T("2", "Thermo Scientific", "368632", "", "10", "Nos")]))
    return out


MORE = [
    ("H18", "txt", "owner enquiry with en-dashes and no full stop", "1. Gilson – F171703 – 10 Nos\n2. Thermo Scientific – 368632 – 10 Nos\n",
     [T("1", "Gilson", "F171703", "", "10", "Nos"), T("2", "Thermo Scientific", "368632", "", "10", "Nos")]),
    ("H19", "txt", "owner enquiry lower case, comma separated", "gilson, f171703, 10 nos\nthermo scientific, 368632, 10 nos\n",
     [T("1", "Gilson", "f171703", "", "10", "Nos"), T("2", "Thermo Scientific", "368632", "", "10", "Nos")]),
    ("H20", "txt", "forwarded e-mail with signature containing numbers", """-----Original Message-----
From: buyer@example.invalid
Sent: Monday, 23 November 2026 09:14
Subject: RFQ for pipettes

Hi,
Please quote 6 Nos Gilson PIPETMAN P1000 (Cat F144059M) and 6 Nos Gilson P200 (Cat F144058M).
Thanks
Ahmed | Mob: 050 000 0000 | P.O. Box 12345
""", [T("1", "Gilson", "F144059M", "PIPETMAN P1000", "6", "Nos"), T("2", "Gilson", "F144058M", "P200", "6", "Nos")]),
]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for f in OUT.glob("*"):
        f.unlink()
    index = []
    for cid, ext, kind, text, truth in CASES + MORE:
        (OUT / f"{cid}.{ext}").write_text(text, encoding="utf-8")
        index.append((cid, ext, kind, truth))
    index += [(a, b, c, d) for a, b, c, d in write_docx_cases() + write_pdf_cases() + write_xlsx_cases()]
    for cid, ext, kind, truth in index:
        (OUT / f"{cid}.truth.json").write_text(json.dumps({"id": cid, "kind": kind, "items": truth}, indent=1, ensure_ascii=False), encoding="utf-8")
    (OUT / "INDEX.json").write_text(json.dumps([{"id": a, "file": f"{a}.{b}", "kind": c} for a, b, c, d in sorted(index)], indent=1), encoding="utf-8")
    print(len(index), "held-out RFQs written")


if __name__ == "__main__":
    main()
