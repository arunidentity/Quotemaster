"""BLIND synthetic RFQs (V2.3), written after the extractor was tuned, to estimate accuracy on unseen layouts.
All content is invented. Output: tests/rfq_blind/<id>.<ext> + truth + INDEX.json"""
import json
import sys
from email.message import EmailMessage
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_rfq_corpus as mk  # noqa: E402
from make_rfq_holdout import T  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "tests" / "rfq_blind"

TEXT = [
    ("B01", "txt", "supplier-portal export with price columns to ignore", """Line;Material No.;Short text;Manufacturer;Order qty;OUn;Net price;Currency
1;5430000060;Centrifuge tubes 5 mL;Eppendorf;4;PAC;;AED
2;3120000909;Research plus 0.5-10 uL;Eppendorf;2;EA;;AED
""", [T("1", "Eppendorf", "5430000060", "Centrifuge tubes 5 mL", "4", "PAC"), T("2", "Eppendorf", "3120000909", "Research plus 0.5-10 uL", "2", "EA")]),
    ("B02", "txt", "lines with pack dimensions and 'x' inside description", """Pls quote:
1. Test tubes 16 x 150 mm, Borosil 9800U06 - 500 nos
2. Cover glass 22 x 22 mm, 100/pk - 50 pk
3. Screw cap bottle 2 x 500 ml set - 3 sets
""", [T("1", "Borosil", "9800U06", "Test tubes 16 x 150 mm", "500", "Nos"), T("2", "", "", "Cover glass 22 x 22 mm, 100/pk", "50", "Pack"),
      T("3", "", "", "Screw cap bottle 2 x 500 ml set", "3", "Set")]),
    ("B03", "txt", "catalogue numbers with dots and slashes", """Request for quotation - chemicals
1) Merck 1.07209.0500 Potassium dihydrogen phosphate - 2 bottles
2) Sigma-Aldrich 34860-1L-R Methanol HPLC grade - 6 bottles
3) Honeywell 32201/2.5L Acetonitrile - 4 bottles
""", [T("1", "Merck", "1.07209.0500", "Potassium dihydrogen phosphate", "2", "Bottle"), T("2", "Sigma-Aldrich", "34860-1L-R", "Methanol HPLC grade", "6", "Bottle"),
      T("3", "Honeywell", "32201/2.5L", "Acetonitrile", "4", "Bottle")]),
    ("B04", "txt", "quantity column labelled 'Nos.' and unit inside description", """S/N   Item                                   Nos.
1     Gloves latex medium (box of 100)       40
2     Face masks 3-ply (box of 50)           20
3     Shoe covers (pack of 100)              10
""", [T("1", "", "", "Gloves latex medium (box of 100)", "40", ""), T("2", "", "", "Face masks 3-ply (box of 50)", "20", ""), T("3", "", "", "Shoe covers (pack of 100)", "10", "")]),
    ("B05", "txt", "one line per item, manufacturer after catalogue in brackets", """Hello,
Could you please quote for the below:
F123601 (Gilson) - 3 pcs
F123602 (Gilson) - 3 pcs
4642010 (Thermo Scientific) - 1 pc
Thanks!
""", [T("1", "Gilson", "F123601", "", "3", "Pcs"), T("2", "Gilson", "F123602", "", "3", "Pcs"), T("3", "Thermo Scientific", "4642010", "", "1", "Pcs")]),
    ("B06", "txt", "lot / service lines", """1. Annual calibration of 12 pipettes (Gilson) - 1 lot
2. Preventive maintenance, Hettich Rotina 380R centrifuge - 1 job
""", [T("1", "Gilson", "", "Annual calibration of 12 pipettes", "1", "Lot"), T("2", "Hettich", "", "Preventive maintenance, Rotina 380R centrifuge", "1", "job")]),
    ("B07", "txt", "items with alternative brand wording", """Item 1: Magnetic stirrer with hot plate, IKA C-MAG HS 7 or equivalent, Qty 2 Nos
Item 2: Water bath 22 L, Memmert WNB22 or equivalent, Qty 1 No
""", [T("1", "IKA", "C-MAG HS 7", "Magnetic stirrer with hot plate, or equivalent", "2", "Nos"), T("2", "Memmert", "WNB22", "Water bath 22 L, or equivalent", "1", "Nos")]),
    ("B08", "txt", "the owner enquiry with extra spaces and tabs", "1.\tGilson\t—\tF171703\t—\t10 Nos.\n2.\tThermo Scientific\t—\t368632\t—\t10 Nos.\n",
     [T("1", "Gilson", "F171703", "", "10", "Nos"), T("2", "Thermo Scientific", "368632", "", "10", "Nos")]),
]


def binary_cases():
    out = []
    import docx
    import openpyxl
    # B09: Word document, items as a table INSIDE a bordered layout, header row repeated after a page note
    d = docx.Document()
    d.add_paragraph("LABORATORY SUPPLIES ENQUIRY")
    t = d.add_table(rows=1, cols=5)
    for c, h in zip(t.rows[0].cells, ["No", "Catalogue #", "Item", "Brand", "Qty Req."]):
        c.text = h
    for r in [["1", "11520596", "Kimwipes delicate task wipers", "Kimtech", "30"], ["2", "Z613231", "Spatula with scoop, 210 mm", "BRAND", "10"]]:
        for c, v in zip(t.add_row().cells, r):
            c.text = v
    d.save(OUT / "B09.docx")
    out.append(("B09", "docx", "Word table, 'Catalogue #' / 'Qty Req.' headings, no unit",
                [T("1", "Kimtech", "11520596", "Kimwipes delicate task wipers", "30", ""), T("2", "Brand", "Z613231", "Spatula with scoop, 210 mm", "10", "")]))
    # B10: Word paragraphs with tab-separated columns (no table)
    d = docx.Document()
    d.add_paragraph("No.\tDescription\tQty\tUnit")
    d.add_paragraph("1\tSafety goggles, anti-fog\t15\tPcs")
    d.add_paragraph("2\tFirst aid kit, 50 person\t2\tSets")
    d.save(OUT / "B10.docx")
    out.append(("B10", "docx", "Word paragraphs separated by tabs (no table)",
                [T("1", "", "", "Safety goggles, anti-fog", "15", "Pcs"), T("2", "", "", "First aid kit, 50 person", "2", "Set")]))
    # B11: Excel with merged-looking blank cells and a notes column
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["RFQ - Biology department", None, None, None, None])
    ws.append(["Sl.", "Product name", "Brand / Cat. No.", "Qty", "Notes"])
    ws.append([1, "Agarose, molecular grade, 100 g", "Bio-Rad 1613101", "2 bottles", "for electrophoresis"])
    ws.append([2, "DNA ladder 1 kb", "Thermo Scientific SM0311", "1 kit", None])
    wb.save(OUT / "B11.xlsx")
    out.append(("B11", "xlsx", "Excel, brand and catalogue number in one cell, qty with unit",
                [T("1", "Bio-Rad", "1613101", "Agarose, molecular grade, 100 g", "2", "Bottle"), T("2", "Thermo Scientific", "SM0311", "DNA ladder 1 kb", "1", "Kit")]))
    # B12: HTML e-mail with a table
    m = EmailMessage()
    m["From"], m["Subject"] = "buyer@example.invalid", "RFQ"
    m.set_content("see html")
    m.add_alternative("<p>Dear Sir,</p><p>Please quote:</p><table><tr><th>#</th><th>Description</th><th>Make</th><th>Part No</th><th>Qty</th></tr>"
                      "<tr><td>1</td><td>Vortex mixer</td><td>Scilogex</td><td>MX-S</td><td>2</td></tr>"
                      "<tr><td>2</td><td>Mini centrifuge</td><td>Scilogex</td><td>D1008</td><td>2</td></tr></table><p>Regards</p>", subtype="html")
    (OUT / "B12.eml").write_bytes(bytes(m))
    out.append(("B12", "eml", "HTML e-mail with a table",
                [T("1", "Scilogex", "MX-S", "Vortex mixer", "2", ""), T("2", "Scilogex", "D1008", "Mini centrifuge", "2", "")]))
    # B13: two-page PDF numbered list with a page header repeated
    texts = [f"{i}. Starlab TipOne {v} tips, Cat S1111-{3000 + i} - {i * 2} racks" for i, v in enumerate(["10 µL", "20 µL", "200 µL", "1000 µL"] * 9, 1)]
    mk.pdf_text(OUT / "B13.pdf", texts)
    out.append(("B13", "pdf", "two-page PDF, 36 numbered lines",
                [T(str(i), "Starlab", f"S1111-{3000 + i}", f"TipOne {v} tips", str(i * 2), "Rack") for i, v in enumerate(["10 µL", "20 µL", "200 µL", "1000 µL"] * 9, 1)]))
    # B14: PDF table with Qty before description and no unit column
    mk.pdf_table(OUT / "B14.pdf", [{"line": "1", "description": "Pipette controller, rechargeable", "make": "Brand", "catalog": "26300", "qty": "3", "qty_written": "3", "unit": ""},
                                   {"line": "2", "description": "Bottle-top dispenser 1-10 mL", "make": "Brand", "catalog": "4630131", "qty": "2", "qty_written": "2", "unit": ""}],
                 {"line": "Item", "description": "Description", "make": "Brand", "catalog": "Cat.No.", "qty": "Qty", "unit": "Unit"},
                 order=["line", "qty", "description", "make", "catalog"])
    out.append(("B14", "pdf", "PDF table, quantity column before description, no unit column",
                [T("1", "Brand", "26300", "Pipette controller, rechargeable", "3", ""), T("2", "Brand", "4630131", "Bottle-top dispenser 1-10 mL", "2", "")]))
    # B15: Word, owner enquiry inside a one-cell bordered box
    d = docx.Document()
    t = d.add_table(rows=1, cols=1)
    t.rows[0].cells[0].text = "1. Gilson — F171703 — 10 Nos.\n2. Thermo Scientific — 368632 — 10 Nos."
    d.save(OUT / "B15.docx")
    out.append(("B15", "docx", "owner enquiry inside a one-cell Word box",
                [T("1", "Gilson", "F171703", "", "10", "Nos"), T("2", "Thermo Scientific", "368632", "", "10", "Nos")]))
    return out


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for f in OUT.glob("*"):
        f.unlink()
    index = []
    for cid, ext, kind, text, truth in TEXT:
        (OUT / f"{cid}.{ext}").write_text(text, encoding="utf-8")
        index.append((cid, ext, kind, truth))
    index += binary_cases()
    for cid, ext, kind, truth in index:
        (OUT / f"{cid}.truth.json").write_text(json.dumps({"id": cid, "kind": kind, "items": truth}, indent=1, ensure_ascii=False), encoding="utf-8")
    (OUT / "INDEX.json").write_text(json.dumps([{"id": a, "file": f"{a}.{b}", "kind": c} for a, b, c, d in sorted(index)], indent=1), encoding="utf-8")
    print(len(index), "blind RFQs written")


if __name__ == "__main__":
    main()
