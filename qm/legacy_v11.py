"""QuoteMaster V1.1 deterministic engine, retained as the compatibility layer.

Differences from the pristine V1.1 file (see docs/CHANGES_FROM_V1_1.md):
  * HERE points at the project root (template + PowerShell helpers live there).
  * render(..., force_draft=False): when True the heading is always "QUOTATION - DRAFT".
  * export_pdf: creationflags only on Windows; LibreOffice fallback when Word is absent.
  * argparse main() removed (the CLI now lives in quotemaster.py).
Calculation, parsing and template behaviour are otherwise unchanged.
"""
from copy import deepcopy
from decimal import Decimal, ROUND_HALF_UP
from html import unescape
from pathlib import Path
from xml.dom import minidom
from zipfile import ZipFile, ZIP_DEFLATED
import argparse
import json
import re
import subprocess

from .paths import app_root
HERE = app_root()   # read-only resources (frozen: PyInstaller _internal folder)
CENT = Decimal("0.01")
META = {
    "customer": "Customer", "address": "Location", "attention": "Attention",
    "number": "Quotation number", "date": "Quotation date", "trn": "MILAB TRN",
    "footer": "Short customer name for footer", "vat": "VAT % (blank if pending)",
    "intro": "Opening line", "supplier": "Supplier / manufacturer",
    "delivery": "Delivery / lead time", "payment": "Payment", "validity": "Validity",
    "freight": "Freight / shipping details", "warranty": "Warranty", "origin": "Country of origin",
    "sign_name": "MILAB contact name", "sign_detail": "MILAB contact role and phone",
}
FIELDS = {
    "id": "RFQ number", "uom": "Offered UOM", "qty": "Offered quantity", "price": "Unit price (AED)",
    "title": "Offered item title", "make": "Offered manufacturer line", "catalog": "Offered catalogue code",
    "spec": "Offered specification", "note": "Offer note shown in Word",
    "rfq_uom": "Requested UOM", "rfq_qty": "Requested quantity",
    "rfq_material": "Requested body material", "offer_material": "Offered body material",
    "review": "Internal technical review",
}
MULTI = {"spec", "review"}
PIECES = {"ea", "each", "pc", "pcs", "piece", "pieces"}


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def blank():
    return {"meta": {"intro": "Thank you for your enquiry. Please find our proposed product selection below.",
                     "trn": "100242769600003", "sign_name": "ARUN VIJAYAN",
                     "sign_detail": "Sales Engineer  |  GSM: 0586222437"},
            "items": [], "review": "", "reference_test": False}


def parse_rfq(raw):
    """Read the pasted Technosys-style RFQ table, with explicit column boundaries."""
    parts = re.split(r"(?m)^\| [^\r\n]*\|\s*\r?\n\| -+ \|[ \t]*$", raw)
    parts = [unescape(s).strip() for s in parts]
    try:
        first = parts.index("InternalNote") + 1
    except ValueError as exc:
        raise ValueError("Expected the five-column RFQ with an InternalNote heading.") from exc
    rows = []
    for i in range(first, len(parts) - 4, 5):
        no, title, uom, qty, details = parts[i:i+5]
        if not no.isdecimal():
            break
        qty = qty.replace(",", "")
        number(qty, "RFQ quantity", 4, positive=True)
        if not title or not uom or not details:
            raise ValueError(f"RFQ item {no} is incomplete.")
        details = details.split("\n\n\n", 1)[0]
        material = re.search(r"\b(HDPE|LDPE|GLS|PP)\b", title)
        rows.append({"id": no, "title": title, "rfq_title": title, "rfq_uom": uom,
                     "rfq_qty": qty, "uom": uom, "qty": qty,
                     "rfq_material": (material.group(1).replace("GLS", "Glass") if material else ""),
                     "rfq_spec": "\n".join(x.strip().rstrip("\\").strip() for x in details.splitlines() if x.strip())})
    if not rows or len({row["id"] for row in rows}) != len(rows):
        raise ValueError("No valid unique RFQ lines found.")
    # Refuse a partial import if another numbered row follows the parsed block.
    if any(s.isdecimal() for s in parts[first + 5 * len(rows):]):
        raise ValueError("The RFQ table has an unexpected structure. Review the remaining lines.")
    return rows


def number(value, label, places, *, positive=False):
    if not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1," + str(places) + r"})?", value):
        raise ValueError(f"{label} must be a number with up to {places} decimal places.")
    result = Decimal(value)
    if positive and not result:
        raise ValueError(f"{label} must be greater than zero.")
    return result


def unit(s):
    return "piece" if s.casefold() in PIECES else s.casefold()


def format_qty(qty):
    return format(qty.normalize(), ",f")


def price_text(value):
    return "" if value is None else f"{value:,.2f}"


def calculate(job):
    meta, items = job["meta"], job["items"]
    if not items:
        raise ValueError("Add at least one quotation line.")
    vat = number(meta["vat"], "VAT rate", 4) if meta.get("vat") else None
    if vat is not None and vat > 100:
        raise ValueError("VAT rate must be between 0 and 100 percent.")
    seen, checks, lines = set(), [], []
    for row in items:
        key = row.get("id", "").strip()
        if not key or key.casefold() in seen:
            raise ValueError(f"RFQ numbers must be present and unique. Check {key or 'the blank line'}.")
        seen.add(key.casefold())
        if not row.get("uom", "").strip() or not row.get("title", "").strip():
            raise ValueError(f"Item {key} needs an offered title and unit.")
        qty = number(row.get("qty", ""), f"Item {key} quantity", 4, positive=True)
        price = number(row["price"], f"Item {key} price", 2) if row.get("price") else None
        amount = (qty * price).quantize(CENT, ROUND_HALF_UP) if price is not None else None
        if row.get("rfq_qty") and row.get("rfq_uom"):
            expected = number(row["rfq_qty"], f"Item {key} requested quantity", 4, positive=True)
            qty_check = "Match" if qty == expected and unit(row["uom"]) == unit(row["rfq_uom"]) else "DIFFERENCE"
        else:
            qty_check = "RFQ quantity or UOM missing"
        asked, offered = row.get("rfq_material", ""), row.get("offer_material", "")
        if asked and offered:
            material = "Match on entered material" if asked.casefold() == offered.casefold() else f"DEVIATION: {asked} requested; {offered} offered"
        else:
            material = "Material comparison pending"
        lines.append((row, qty, price, amount))
        checks.append((key, qty_check, material))
    subtotal = sum(x[3] for x in lines) if all(x[3] is not None for x in lines) else None
    tax = (subtotal * vat / 100).quantize(CENT, ROUND_HALF_UP) if vat is not None and subtotal is not None else None
    total = subtotal + tax if tax is not None else None
    return lines, (subtotal, tax, total), checks


def children(node, tag):
    return [x for x in node.childNodes if x.nodeName == "w:" + tag]


def texts(node):
    return list(node.getElementsByTagName("w:t"))


def text(node):
    return "".join(n.firstChild.data if n.firstChild else "" for n in texts(node))


def set_text(node, value):
    slots = texts(node)
    if text(node) == value:
        return
    for i, slot in enumerate(slots):
        while slot.firstChild:
            slot.removeChild(slot.firstChild)
        slot.setAttribute("xml:space", "preserve")
        if i == 0:
            lines = value.splitlines() or [""]
            slot.appendChild(slot.ownerDocument.createTextNode(lines[0]))
            anchor = slot
            for line in lines[1:]:
                run = slot.parentNode
                br = run.insertBefore(slot.ownerDocument.createElement("w:br"), anchor.nextSibling)
                next_text = slot.cloneNode(False)
                next_text.appendChild(slot.ownerDocument.createTextNode(line))
                anchor = run.insertBefore(next_text, br.nextSibling)
    if not slots:
        raise ValueError("Missing text slot in MILAB template.")


def fill_paragraphs(cell, values, prototypes):
    originals = children(cell, "p")
    for i, value in enumerate(values):
        if i < len(originals):
            p = originals[i]
        else:
            p = prototypes[min(i, len(prototypes) - 1)].cloneNode(True)
            cell.appendChild(p)
        set_text(p, value)
    for p in originals[len(values):]:
        cell.removeChild(p)


def render(job, path, template=HERE / "MILAB Layout.docx", force_draft=False):
    lines, totals, _ = calculate(job)
    meta = job["meta"]
    test = job.get("reference_test", False)
    with ZipFile(template) as src:
        parts = {name: src.read(name) for name in src.namelist()}
    doc = minidom.parseString(parts["word/document.xml"])
    body = doc.getElementsByTagName("w:body")[0]
    recipient, schedule, summary, terms, signature = children(body, "tbl")
    left, right = children(children(recipient, "tr")[0], "tc")
    left_p = children(left, "p")
    right_p = children(right, "p")
    fill_paragraphs(left, ["PREPARED FOR", meta.get("customer") or "Pending",
                           meta.get("address", ""), meta.get("attention", "")], left_p)
    fill_paragraphs(right, ["QUOTE DETAILS", "Quotation No.: " + (meta.get("number") or "Pending"),
                            "Date: " + (meta.get("date") or "Pending"), "TRN: " + (meta.get("trn") or "Pending")], right_p)
    ps = children(body, "p")
    complete = all(meta.get(k) for k in ("customer", "number", "date", "trn")) and all(x is not None for x in totals)
    if not complete or force_draft:
        set_text(ps[1], "QUOTATION - DRAFT")
    set_text(ps[2], meta.get("intro") or "Please find our proposed product selection below.")
    signature_cell = children(children(signature, "tr")[0], "tc")[0]
    for p, key in zip(children(signature_cell, "p"), ("sign_name", "sign_detail")):
        set_text(p, meta.get(key, ""))
    originals = children(schedule, "tr")[1:]
    prototypes = children(children(originals[9], "tc")[3], "p")
    for i, (item, qty, price, amount) in enumerate(lines):
        model = originals[i] if test and i < len(originals) else originals[0]
        row = model.cloneNode(True)
        if not test:
            # New rows can wrap across pages when the user enters long specifications.
            for node in list(row.getElementsByTagName("w:cantSplit")):
                node.parentNode.removeChild(node)
        cells = children(row, "tc")
        for col, val in ((0, item["id"]), (1, item["uom"]), (2, format_qty(qty)),
                         (4, item.get("catalog", "")), (5, price_text(price)), (6, price_text(amount))):
            set_text(cells[col], val)
        desc = [item["title"], item.get("make", ""), item.get("spec", "")]
        if item.get("note"):
            if not test:
                p = prototypes[3].cloneNode(True)
                set_text(p, item["note"])
            else:
                desc.append(item["note"])
        fill_paragraphs(cells[3], desc, prototypes)
        if not test:
            for paragraph, value in zip(children(cells[3], "p")[1:], desc[1:]):
                if not value:
                    cells[3].removeChild(paragraph)
        if item.get("note") and not test:
            cells[3].appendChild(p)
        schedule.appendChild(row)
    for row in originals:
        schedule.removeChild(row)
    if not test:
        for el in list(ps[3].getElementsByTagName("w:pageBreakBefore")):
            el.parentNode.removeChild(el)
    for i, (row, total) in enumerate(zip(children(summary, "tr"), totals)):
        label, value = children(row, "tc")
        if i == 1:
            rate = meta.get("vat")
            set_text(label, f"VAT ({rate}%)" if rate else "VAT (rate pending)")
        set_text(value, price_text(total) or "Pending")
    term_rows = children(terms, "tr")
    for row, key in zip(term_rows, ("supplier", "delivery", "payment", "validity")):
        set_text(children(row, "tc")[1], meta.get(key) or "Pending")
    for key in ("freight", "warranty", "origin"):
        if meta.get(key):
            row = term_rows[-1].cloneNode(True)
            label, value = children(row, "tc")
            set_text(label, META[key].upper())
            set_text(value, meta[key])
            terms.appendChild(row)
    for name in ("word/footer1.xml", "word/footer2.xml"):
        footer = minidom.parseString(parts[name])
        for slot in texts(footer):
            if slot.firstChild and slot.firstChild.data == "[[FOOTER]]":
                slot.firstChild.data = ("  " + meta["footer"]) if meta.get("footer") else ""
                slot.setAttribute("xml:space", "preserve")
            if not meta.get("footer") and slot.firstChild and slot.firstChild.data == "SCIENTIFIC  /":
                slot.firstChild.data = "SCIENTIFIC"
        parts[name] = footer.toxml(encoding="UTF-8")
    parts["word/document.xml"] = doc.toxml(encoding="UTF-8")
    if Path(path).resolve() == Path(template).resolve():
        raise ValueError("Choose a new filename to preserve the MILAB layout.")
    with ZipFile(path, "w", ZIP_DEFLATED) as out:
        for name, data in parts.items():
            out.writestr(name, data)


def validation(job):
    lines, totals, checks = calculate(job)
    rows = [
        "QuoteMaster validation", "======================",
        f"Quotation {job['meta'].get('number') or 'pending'}",
        f"{len(lines)} lines | AED subtotal {price_text(totals[0]) or 'pending'} | "
        f"VAT {price_text(totals[1]) or 'pending'} | total {price_text(totals[2]) or 'pending'}",
        "Calculated from entered values. Technical notes are for internal review.", "",
    ]
    for (item, qty, price, amount), (key, quantity, material) in zip(lines, checks):
        rows.extend([f"Item {key} | {format_qty(qty)} {item['uom']} × {price_text(price) or 'pending'}"
                     f" = {price_text(amount) or 'pending'} AED",
                     f"Quantity and UOM — {quantity}. Material — {material}.",
                     f"Technical review — {item.get('review') or 'Pending'}", ""])
    if job.get("review"):
        rows.extend(["Quotation review", job["review"]])
    return "\n".join(rows) + "\n"


def export_pdf(docx):
    """PDF via desktop Word (Windows). Falls back to LibreOffice if Word is unavailable."""
    import os, shutil
    docx = Path(docx)
    from .maintenance import load_settings
    pref = load_settings().get("pdf_converter", "auto")
    if os.name == "nt" and pref != "libreoffice":
        command = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                   "-File", str(HERE / "Export PDF.ps1"), str(docx.resolve())]
        result = subprocess.run(command, capture_output=True, text=True, creationflags=subprocess.CREATE_NO_WINDOW)
        if not result.returncode:
            return "word"
        word_error = result.stderr.strip() or result.stdout.strip() or "Microsoft Word could not export the PDF."
    else:
        word_error = "Microsoft Word is not available on this system."
    from .converters import libreoffice
    office = libreoffice()
    if not office:
        raise RuntimeError(word_error + " LibreOffice was not found either.")
    result = subprocess.run([office, "--headless", "--convert-to", "pdf", "--outdir", str(docx.parent.resolve()),
                             str(docx.resolve())], capture_output=True, text=True, timeout=240)
    if result.returncode or not docx.with_suffix(".pdf").is_file():
        raise RuntimeError(word_error + " LibreOffice export failed: " + (result.stderr.strip() or result.stdout.strip()))
    return "libreoffice"


