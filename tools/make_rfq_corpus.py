"""Generate the SYNTHETIC RFQ corpus used to measure extraction accuracy (V2.3).

Every RFQ is invented: fictitious customers, synthetic catalogue numbers in realistic manufacturer formats, no prices.
Output: tests/rfq_corpus/<id>.<ext> + <id>.truth.json  (ground truth = exactly what the document states).
Mandatory regression: R001 (Word) and R002 (PDF) contain the owner's enquiry
    1. Gilson — F171703 — 10 Nos.
    2. Thermo Scientific — 368632 — 10 Nos.
Run: python tools/make_rfq_corpus.py   (needs python-docx, reportlab, openpyxl; QA tooling only, not shipped)"""
import json
import random
import sys
from email.message import EmailMessage
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "tests" / "rfq_corpus"

PRODUCTS = [  # (make, catalogue, description)  -- synthetic codes in plausible formats
    ("Eppendorf", "3123000063", "Research plus micropipette, single channel, 100-1000 µL"),
    ("Eppendorf", "0030 120.094", "Safe-Lock tubes 1.5 mL, colourless, 1000 pcs"),
    ("Gilson", "F144059M", "PIPETMAN Classic P200, 20-200 µL"),
    ("Gilson", "F171703", "Diamond tips D1000, bulk"),
    ("Thermo Scientific", "368632", "Nalgene wide-mouth bottle, HDPE, 500 mL"),
    ("Thermo Scientific", "4628", "Finnpipette F1 multichannel 8-ch, 30-300 µL"),
    ("Corning", "430829", "Falcon conical centrifuge tubes 50 mL, sterile"),
    ("Corning", "CLS3599", "Costar 96-well cell culture plate, flat bottom, TC-treated"),
    ("Duran", "21 106 44", "Beaker low form, borosilicate glass 3.3, 600 mL"),
    ("Duran", "21 801 54", "Laboratory bottle with GL45 screw cap, 1000 mL"),
    ("Sartorius", "BSA224S-CW", "Analytical balance 220 g x 0.1 mg"),
    ("Mettler Toledo", "30216623", "pH electrode InLab Expert Pro-ISM"),
    ("Merck", "1.09535.0001", "Methanol for analysis EMSURE, 1 L"),
    ("Sigma-Aldrich", "A9418-100G", "Albumin from bovine serum, lyophilized powder"),
    ("Whatman", "1001-125", "Qualitative filter paper Grade 1, 125 mm"),
    ("Bio-Rad", "1610747", "4x Laemmli sample buffer, 10 mL"),
    ("Qiagen", "69504", "DNeasy Blood & Tissue Kit (50)"),
    ("Greiner Bio-One", "227261", "Cellstar 15 mL tubes, sterile, PP"),
    ("Sarstedt", "72.690.001", "Micro tube 2 mL, PP, with lid"),
    ("Hettich", "1701-01", "Universal 320 benchtop centrifuge"),
    ("Hermle", "Z446", "Universal centrifuge Z 446, without rotor"),
    ("Heidolph", "036110010", "Magnetic stirrer Hei-Mix S"),
    ("IKA", "0003810000", "Vortex shaker MS 3 basic"),
    ("Memmert", "UN55", "Universal oven, natural convection, 53 L"),
    ("Kartell", "1565", "Wash bottle LDPE 500 mL, wide neck"),
    ("Brand", "703310", "Transferpette S single channel 10-100 µL"),
    ("Isolab", "025.01.250", "Graduated cylinder PP 250 mL"),
    ("Axygen", "T-1000-B", "Universal pipette tips 1000 µL, blue, bulk"),
    ("Agilent", "5190-1599", "Screw cap vials 2 mL, amber, certified"),
    ("Waters", "186002350", "XBridge C18 column 3.5 µm, 4.6 x 150 mm"),
    ("Ohaus", "PX224", "Pioneer analytical balance 220 g"),
    ("Hamilton", "80365", "Microliter syringe 10 µL, model 701 N"),
    ("Pall", "4612", "Acrodisc syringe filter 0.2 µm, 25 mm"),
    ("Labnet", "P3960-SK4", "BioPette A starter kit, 4 pipettes"),
    ("Borosil", "1000D29", "Volumetric flask class A, 100 mL"),
    ("Starlab", "S1111-6801", "TipOne filter tips 200 µL, sterile, racked"),
    ("Biologix", "07-1500", "Microcentrifuge tubes 1.5 mL, natural"),
    ("Ansell", "92-670", "TouchNTuff nitrile gloves, size M, 100 pcs"),
    ("Macherey-Nagel", "740609.50", "NucleoSpin Plasmid kit, 50 preps"),
    ("Cytiva", "28-9036-43", "Amicon spin column holder"),
]
NO_MAKE = [("", "", "Nitrile examination gloves, powder free, size L"), ("", "", "Lab coat, white cotton, size XL"),
           ("", "", "Glass test tubes 16 x 150 mm, rimless"), ("", "", "Aluminium foil roll, 30 cm x 75 m"),
           ("", "", "Sealing film roll 4 in x 125 ft"), ("", "", "Spatula stainless steel double ended 150 mm"),
           ("", "", "Petri dish 90 mm, sterile, disposable"), ("", "", "Ethanol absolute AR grade, 2.5 L")]
UNITS = ["Nos", "Pcs", "EA", "Pack", "Box", "Set", "Bottle", "Kit"]
CUSTOMERS = ["Synthetic University Lab", "Demo Water Testing LLC", "Example Hospital Pathology", "Sample Research Institute",
             "Fictional Food Lab FZE", "Test Polytechnic College"]


def lines_for(rng, n, mode):
    pool = PRODUCTS + (NO_MAKE if mode != "codes" else [])
    picks = rng.sample(pool, n)
    out = []
    for i, (mk, cat, desc) in enumerate(picks, 1):
        q = rng.choice(["1", "2", "3", "5", "10", "12", "20", "25", "50", "100", "1,000", "2.5"]) if mode != "int" else str(rng.randint(1, 40))
        u = rng.choice(UNITS)
        if mode == "codes" and mk:
            desc = ""
        out.append({"line": str(i), "make": mk, "catalog": cat, "description": desc, "qty": q.replace(",", ""), "qty_written": q, "unit": u})
    return out


def truth(lines, fields=("line", "make", "catalog", "description", "qty", "unit")):
    return [{k: (l[k] if k in fields else "") for k in ("line", "make", "catalog", "description", "qty", "unit")} for l in lines]


# ---------------------------------------------------------------- writers
def docx_table(path, lines, headers, title=True, header_row=True, merged_desc=False, order=None):
    import docx
    d = docx.Document()
    if title:
        d.add_paragraph("REQUEST FOR QUOTATION")
        d.add_paragraph("Customer: " + random.choice(CUSTOMERS))
        d.add_paragraph("RFQ Ref: SYN-%04d   Date: 15/11/2026" % random.randint(1, 9999))
        d.add_paragraph("Please submit your best offer for the items below.")
    keys = order or ["line", "description", "make", "catalog", "qty", "unit"]
    t = d.add_table(rows=0, cols=len(keys))
    if header_row:
        cells = t.add_row().cells
        for c, k in zip(cells, keys):
            c.text = headers[k]
    for l in lines:
        cells = t.add_row().cells
        for c, k in zip(cells, keys):
            c.text = l["qty_written"] if k == "qty" else l[k]
        if merged_desc and l["description"]:
            words = l["description"].split(", ", 1)
            if len(words) == 2:
                # first part in the row, remainder in a continuation row (common in exported RFQs)
                for c, k in zip(cells, keys):
                    if k == "description":
                        c.text = words[0] + ","
                cont = t.add_row().cells
                for c, k in zip(cont, keys):
                    c.text = words[1] if k == "description" else ""
    d.add_paragraph("Delivery: Abu Dhabi. Payment: 30 days.")
    d.add_paragraph("Regards, Procurement")
    d.save(path)


def docx_paragraphs(path, texts, numbered_style=False, preface=True):
    import docx
    d = docx.Document()
    if preface:
        d.add_paragraph("Dear Sir/Madam,")
        d.add_paragraph("Kindly quote your best price and delivery for the following items:")
    for t in texts:
        d.add_paragraph(t, style="List Number" if numbered_style else None)
    d.add_paragraph("Thank you and best regards,")
    d.add_paragraph("Purchasing Department")
    d.save(path)


def pdf_text(path, texts, title="REQUEST FOR QUOTATION"):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas
    font = _font(pdfmetrics, TTFont)
    c = canvas.Canvas(str(path), pagesize=A4)
    y = 800
    c.setFont(font, 13)
    c.drawString(50, y, title)
    y -= 30
    c.setFont(font, 10)
    for t in ["Customer: " + random.choice(CUSTOMERS), "Date: 20 November 2026", "", "Please quote for:"] + texts + ["", "Regards,", "Stores & Purchase"]:
        c.drawString(50, y, t)
        y -= 16
        if y < 60:
            c.showPage()
            c.setFont(font, 10)
            y = 800
    c.save()


def pdf_table(path, lines, headers, order=None, header_row=True):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    font = _font(pdfmetrics, TTFont)
    st = ParagraphStyle("n", fontName=font, fontSize=9, leading=11)
    keys = order or ["line", "description", "make", "catalog", "qty", "unit"]
    data = [[headers[k] for k in keys]] if header_row else []
    for l in lines:
        data.append([Paragraph(l[k], st) if k == "description" else (l["qty_written"] if k == "qty" else l[k]) for k in keys])
    widths = {"line": 30, "description": 200, "make": 90, "catalog": 85, "qty": 40, "unit": 45}
    t = Table(data, colWidths=[widths[k] for k in keys])
    t.setStyle(TableStyle([("FONT", (0, 0), (-1, -1), font, 9), ("GRID", (0, 0), (-1, -1), 0.5, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    doc = SimpleDocTemplate(str(path), pagesize=A4)
    doc.build([Paragraph("REQUEST FOR QUOTATION - " + random.choice(CUSTOMERS), st), Spacer(1, 12), t, Spacer(1, 12),
               Paragraph("Delivery required within 2 weeks. Regards, Lab Manager", st)])


def _font(pdfmetrics, TTFont):
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "C:/Windows/Fonts/arial.ttf"):
        if Path(p).exists():
            try:
                pdfmetrics.registerFont(TTFont("QMSans", p))
                return "QMSans"
            except Exception:
                pass
    return "Helvetica"


def xlsx(path, lines, headers, order=None, title_rows=2, header_row=True):
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "RFQ"
    if title_rows:
        ws.append(["Request for quotation", "", "", random.choice(CUSTOMERS)])
        for _ in range(title_rows - 1):
            ws.append([])
    keys = order or ["line", "description", "make", "catalog", "qty", "unit"]
    if header_row:
        ws.append([headers[k] for k in keys])
    for l in lines:
        ws.append([(float(l["qty"]) if "." in l["qty"] else int(l["qty"])) if k == "qty" else (int(l["line"]) if k == "line" else l[k]) for k in keys])
    wb.save(path)


HEADERS = [
    {"line": "S.No", "description": "Description", "make": "Make", "catalog": "Cat No", "qty": "Qty", "unit": "Unit"},
    {"line": "Item", "description": "Item Description", "make": "Brand", "catalog": "Part Number", "qty": "Quantity", "unit": "UOM"},
    {"line": "Sl No.", "description": "Particulars", "make": "Manufacturer", "catalog": "Catalogue No.", "qty": "Req. Qty", "unit": "U/M"},
    {"line": "#", "description": "Product", "make": "Mfr", "catalog": "Code", "qty": "QTY", "unit": "Units"},
    {"line": "Line", "description": "Material Description", "make": "Preferred Make", "catalog": "Ref.", "qty": "Required Qty", "unit": "Unit of Measure"},
    {"line": "Sr.", "description": "Item Name", "make": "Make/Brand", "catalog": "Product Code", "qty": "Qnty", "unit": "Pack"},
]
ORDERS = [None, ["line", "make", "catalog", "description", "qty", "unit"], ["line", "catalog", "description", "make", "unit", "qty"],
          ["line", "description", "qty", "unit", "make", "catalog"]]
SEPS = [" — ", " - ", " | ", ", ", "  ", " – "]


def text_line(l, style, sep):
    q = f"{l['qty_written']} {l['unit']}"
    if style == 0:
        parts = [l["make"], l["catalog"], l["description"], q]
    elif style == 1:
        parts = [l["description"], l["make"], ("Cat No: " + l["catalog"]) if l["catalog"] else "", "Qty: " + q]
    elif style == 2:
        parts = [l["make"], l["description"], l["catalog"], q]
    else:
        parts = [l["description"], ("(" + l["make"] + " " + l["catalog"] + ")").replace("( )", "").strip() if l["make"] or l["catalog"] else "", q]
    return sep.join(p for p in parts if p)


def main():
    rng = random.Random(23)
    random.seed(23)
    OUT.mkdir(parents=True, exist_ok=True)
    for f in OUT.glob("*"):
        f.unlink()
    cases = []

    def add(cid, ext, kind, t, note=""):
        cases.append({"id": cid, "file": f"{cid}.{ext}", "kind": kind, "note": note})
        (OUT / f"{cid}.truth.json").write_text(json.dumps({"id": cid, "kind": kind, "note": note, "items": t}, indent=1, ensure_ascii=False), encoding="utf-8")

    owner = [{"line": "1", "make": "Gilson", "catalog": "F171703", "description": "", "qty": "10", "unit": "Nos"},
             {"line": "2", "make": "Thermo Scientific", "catalog": "368632", "description": "", "qty": "10", "unit": "Nos"}]
    owner_text = ["1. Gilson — F171703 — 10 Nos.", "2. Thermo Scientific — 368632 — 10 Nos."]
    docx_paragraphs(OUT / "R001.docx", owner_text)
    add("R001", "docx", "owner enquiry (Word)", owner, "MANDATORY regression")
    pdf_text(OUT / "R002.pdf", owner_text)
    add("R002", "pdf", "owner enquiry (PDF)", owner, "MANDATORY regression")
    docx_paragraphs(OUT / "R003.docx", [t[3:] for t in owner_text], numbered_style=True)
    add("R003", "docx", "owner enquiry, Word automatic numbering", owner, "regression variant")
    (OUT / "R004.txt").write_text("Hi,\n\nPlease send quotation for\n\nGilson F171703 - 10 Nos\nThermo Scientific 368632 - 10 Nos\n\nThanks\n", encoding="utf-8")
    add("R004", "txt", "owner enquiry, un-numbered email text", owner, "regression variant")

    n = 5
    # Word tables: header synonyms x column orders, some with continuation rows
    for i in range(10):
        lines = lines_for(rng, rng.randint(3, 8), "mixed")
        cid = f"R{n:03d}"
        docx_table(OUT / f"{cid}.docx", lines, HEADERS[i % len(HEADERS)], order=ORDERS[i % len(ORDERS)], merged_desc=(i % 3 == 2))
        add(cid, "docx", "Word table, header set %d, order %d%s" % (i % len(HEADERS), i % len(ORDERS), ", continuation rows" if i % 3 == 2 else ""), truth(lines))
        n += 1
    # Word tables without header row
    for i in range(4):
        lines = lines_for(rng, rng.randint(3, 6), "mixed")
        cid = f"R{n:03d}"
        docx_table(OUT / f"{cid}.docx", lines, HEADERS[0], order=ORDERS[i % len(ORDERS)], header_row=False)
        add(cid, "docx", "Word table WITHOUT headings, order %d" % (i % len(ORDERS)), truth(lines))
        n += 1
    # Word free text, numbered, several styles / separators; catalogue-only
    for i in range(8):
        mode = "codes" if i % 4 == 0 else "mixed"
        lines = lines_for(rng, rng.randint(2, 6), mode)
        style, sep = i % 4, SEPS[i % len(SEPS)]
        texts = [f"{l['line']}. " + text_line(l, style, sep) for l in lines]
        cid = f"R{n:03d}"
        docx_paragraphs(OUT / f"{cid}.docx", texts)
        add(cid, "docx", "Word numbered text, style %d, sep %r%s" % (style, sep, ", catalogue numbers only" if mode == "codes" else ""), truth(lines))
        n += 1
    # Word multi-line items
    for i in range(3):
        lines = lines_for(rng, rng.randint(2, 4), "mixed")
        texts = []
        for l in lines:
            texts.append(f"{l['line']}. {l['description'] or l['make'] + ' product'}")
            if l["make"]:
                texts.append(f"    Make: {l['make']}, Cat No: {l['catalog']}")
            texts.append(f"    Qty: {l['qty_written']} {l['unit']}")
        cid = f"R{n:03d}"
        docx_paragraphs(OUT / f"{cid}.docx", texts)
        t = truth(lines)
        for x, l in zip(t, lines):
            x["description"] = l["description"] or l["make"] + " product"
        add(cid, "docx", "Word multi-line items with labelled fields", t)
        n += 1
    # PDF tables
    for i in range(8):
        lines = lines_for(rng, rng.randint(3, 7), "mixed")
        cid = f"R{n:03d}"
        pdf_table(OUT / f"{cid}.pdf", lines, HEADERS[i % len(HEADERS)], order=ORDERS[i % len(ORDERS)], header_row=(i != 7))
        add(cid, "pdf", "PDF table, header set %d, order %d%s" % (i % len(HEADERS), i % len(ORDERS), ", no headings" if i == 7 else ""), truth(lines))
        n += 1
    # PDF numbered text
    for i in range(6):
        mode = "codes" if i % 3 == 0 else "mixed"
        lines = lines_for(rng, rng.randint(2, 6), mode)
        style, sep = (i + 1) % 4, SEPS[(i + 2) % len(SEPS)]
        texts = [f"{l['line']}) " + text_line(l, style, sep) for l in lines]
        cid = f"R{n:03d}"
        pdf_text(OUT / f"{cid}.pdf", texts)
        add(cid, "pdf", "PDF numbered text, style %d, sep %r" % (style, sep), truth(lines))
        n += 1
    # Excel
    for i in range(6):
        lines = lines_for(rng, rng.randint(3, 9), "mixed")
        cid = f"R{n:03d}"
        xlsx(OUT / f"{cid}.xlsx", lines, HEADERS[(i + 2) % len(HEADERS)], order=ORDERS[(i + 1) % len(ORDERS)], title_rows=i % 3, header_row=(i != 5))
        add(cid, "xlsx", "Excel, %d title rows%s" % (i % 3, ", no headings" if i == 5 else ""), truth(lines))
        n += 1
    # CSV / TSV
    for i, d in enumerate([",", ";", "\t", ","]):
        lines = lines_for(rng, rng.randint(3, 6), "mixed")
        h = HEADERS[i % len(HEADERS)]
        keys = ORDERS[i % len(ORDERS)] or ["line", "description", "make", "catalog", "qty", "unit"]
        import csv, io
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=d)
        w.writerow([h[k] for k in keys])
        for l in lines:
            w.writerow([l["qty_written"] if k == "qty" else l[k] for k in keys])
        cid = f"R{n:03d}"
        ext = "tsv" if d == "\t" else "csv"
        (OUT / f"{cid}.{ext}").write_text(buf.getvalue(), encoding="utf-8")
        add(cid, ext, "delimited text %r" % d, truth(lines))
        n += 1
    # pasted emails (txt): un-numbered, bullets, inline sentences
    for i in range(6):
        lines = lines_for(rng, rng.randint(2, 5), "codes" if i == 2 else "mixed")
        if i % 3 == 0:
            body = "\n".join(text_line(l, 0, " - ") for l in lines if l["make"] or l["catalog"])
            lines = [l for l in lines if l["make"] or l["catalog"]]
            for k, l in enumerate(lines, 1):
                l["line"] = str(k)
        elif i % 3 == 1:
            body = "\n".join("- " + text_line(l, 2, ", ") for l in lines)
            for k, l in enumerate(lines, 1):
                l["line"] = str(k)
        else:
            body = "\n".join(f"Item {l['line']}: " + text_line(l, 1, "; ") for l in lines)
        cid = f"R{n:03d}"
        (OUT / f"{cid}.txt").write_text(f"From: buyer@example.invalid\nSubject: RFQ {cid}\n\nDear Team,\n\nRequest you to quote for:\n\n{body}\n\nRegards,\nBuyer\nTel: +971 2 000 0000\n", encoding="utf-8")
        add(cid, "txt", "pasted e-mail, variant %d" % (i % 3), truth(lines))
        n += 1
    # .eml with Word attachment and plain body
    for i in range(2):
        lines = lines_for(rng, rng.randint(2, 5), "mixed")
        att = OUT / "_att.docx"
        docx_table(att, lines, HEADERS[i], order=None)
        m = EmailMessage()
        m["From"], m["To"], m["Subject"] = "buyer@example.invalid", "sales@example.invalid", "RFQ attached"
        m.set_content("Dear Sir,\nPlease find our RFQ attached.\nRegards")
        m.add_attachment(att.read_bytes(), maintype="application", subtype="vnd.openxmlformats-officedocument.wordprocessingml.document", filename="RFQ.docx")
        att.unlink()
        cid = f"R{n:03d}"
        (OUT / f"{cid}.eml").write_bytes(bytes(m))
        add(cid, "eml", "e-mail with Word attachment", truth(lines))
        n += 1
    (OUT / "INDEX.json").write_text(json.dumps(cases, indent=1), encoding="utf-8")
    print(f"{len(cases)} synthetic RFQs written to {OUT}")


if __name__ == "__main__":
    sys.exit(main())
