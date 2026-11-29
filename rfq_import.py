"""Local RFQ readers. Detect explicitly labelled tables for user review."""
import csv
import io
from pathlib import Path
import re
import subprocess
import tempfile
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from quotemaster import HERE, number, parse_rfq

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
LABELS = {
    "id": {"no", "sno", "slno", "srno", "rfqno", "rfqline", "line", "lineno", "lineitem", "item", "itemno", "itemnumber"},
    "title": {"name", "itemname", "description", "itemdescription", "titledescription", "titleddescription",
              "descriptiontechnicaldetails", "materialdescription", "productdescription", "product", "item"},
    "uom": {"unit", "uom", "unitofmeasure", "unitofmeasurement"},
    "qty": {"qty", "quantity", "requestedqty", "requestedquantity", "requiredqty", "requiredquantity"},
    "spec": {"internalnote", "specification", "specifications", "detaileddescription", "technicaldetails", "notes", "remarks", "itemdetails"},
}
CORE = ("id", "title", "uom", "qty")


def make_item(no, title, uom, qty, spec="", material=""):
    no, title, uom, qty, spec, material = [s.strip() for s in (no, title, uom, qty, spec, material)]
    if not all((no, title, uom, qty)):
        raise ValueError("Each RFQ line needs an item number, description, unit and quantity.")
    if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", qty):
        qty = qty.replace(",", "")
    number(qty, f"Item {no} quantity", 4, positive=True)
    return {"id": no, "title": title, "rfq_title": title, "rfq_uom": uom, "rfq_qty": qty,
            "uom": uom, "qty": qty, "rfq_spec": spec, "rfq_material": material}


def mapped_table(rows):
    items, unparsed, columns = [], 0, None
    for row in rows:
        labels = [re.sub(r"[^a-z0-9]", "", cell.lower()) for cell in row]
        header = {}
        for key in (*CORE, "spec"):
            candidates = [i for i, label in enumerate(labels) if label in LABELS[key] and i not in header.values()]
            # If both Item and a more explicit line-number label are present, use the explicit one.
            if key == "id" and len(candidates) > 1:
                candidates = [i for i in candidates if labels[i] != "item"]
            if len(candidates) == 1:
                header[key] = candidates[0]
        if all(k in header for k in CORE):
            columns = header
            continue
        if columns is None or not any(row):
            continue
        if len(row) <= max(columns.values()):
            unparsed += 1
            continue
        try:
            items.append(make_item(*(row[columns[k]] for k in CORE), row[columns["spec"]] if "spec" in columns else ""))
        except ValueError:
            unparsed += 1
    return items, unparsed


def text_rows(raw):
    raw = raw.replace("\r\n", "\n").replace("\r", "\n")
    try:
        return parse_rfq(raw), 0
    except ValueError:
        pass
    candidates = []
    for delimiter in ("\t", "|", ",", ";"):
        try:
            table = list(csv.reader(io.StringIO(raw), delimiter=delimiter, strict=True))
        except csv.Error:
            continue
        if delimiter == "|":
            table = [row[1:-1] if len(row) > 2 and not (row[0].strip() or row[-1].strip()) else row for row in table]
            table = [row for row in table if not all(re.fullmatch(r"[:\s-]*", cell) for cell in row)]
        candidates.append(mapped_table(table))
    spaced = [re.split(r" {2,}", line.strip()) for line in raw.splitlines()]
    candidates.append(mapped_table(spaced))
    best = max(candidates, key=lambda x: (len(x[0]), -x[1]))
    if best[0]:
        return best
    # Accept a numbered email list when each line states both quantity and unit.
    numbered = re.compile(r"^\s*(\d+)[.)]\s+(.+?)\s+(?:[-–—]|\|)\s+"
                          r"(?:qty\s*[:=]?\s*)?(\d[\d,.]*)\s+"
                          r"(ea|each|pcs?|pieces?|packs?|boxes?|sets?|bottles?|kits?|units?|kg|g|l|ml)\s*$", re.I)
    items, skipped = [], 0
    for line in raw.splitlines():
        match = numbered.fullmatch(line)
        if match:
            no, title, qty, uom = match.groups()
            try:
                items.append(make_item(no, title, uom, qty))
            except ValueError:
                skipped += 1
        elif re.match(r"^\s*\d+[.)]\s+", line):
            skipped += 1
    return (items, skipped) if items else best


def word_content(path):
    with ZipFile(path) as doc:
        body = ET.fromstring(doc.read("word/document.xml")).find(W + "body")
    if body is None:
        raise ValueError("The Word file has no readable document body.")

    def paragraphs(node):
        token = {W + "tab": "\t", W + "br": "\n", W + "cr": "\n"}
        return "\n".join("".join((n.text or "") if n.tag == W + "t" else token.get(n.tag, "")
                                  for n in p.iter()) for p in node.iter(W + "p"))

    blocks, all_items, skipped = [], [], 0
    for child in body:
        if child.tag == W + "tbl":
            table = [[paragraphs(cell) for cell in row.findall(W + "tc")] for row in child.findall(W + "tr")]
            blocks.extend("\t".join(cell.replace("\n", " / ") for cell in row) for row in table)
            items, warnings = mapped_table(table)
            all_items.extend(items)
            skipped += warnings
        elif child.tag == W + "p":
            blocks.append(paragraphs(child))
    raw = "\n".join(blocks).strip()
    if not all_items:
        all_items, skipped = text_rows(raw)
    return raw, all_items, skipped


def convert_with_word(path):
    with tempfile.TemporaryDirectory(prefix="quotemaster-import-", ignore_cleanup_errors=True) as temp:
        docx = Path(temp) / "rfq.docx"
        command = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                   "-File", str(HERE / "Read RFQ in Word.ps1"), str(path.resolve()), str(docx)]
        result = subprocess.run(command, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW, timeout=90)
        if result.returncode or not docx.is_file():
            raise ValueError("Word could not open this file. Open it in desktop Word and copy the readable text into Paste from email.")
        return word_content(docx)


def read_file(path):
    path = Path(path)
    ext = path.suffix.lower()
    if ext in {".txt", ".csv", ".tsv"}:
        data = path.read_bytes()
        if data.startswith((b"\xff\xfe", b"\xfe\xff")):
            raw = data.decode("utf-16")
        else:
            try:
                raw = data.decode("utf-8-sig")
            except UnicodeDecodeError:
                raw = data.decode("cp1252")
        items, skipped = text_rows(raw)
        return raw, items, skipped
    if ext in {".docx", ".docm"}:
        return word_content(path)
    if ext in {".doc", ".rtf"}:
        return convert_with_word(path)
    if ext == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError:
            return convert_with_word(path)
        from pypdf.errors import PdfReadError
        try:
            reader = PdfReader(path)
            if reader.is_encrypted:
                raise ValueError("Open the protected PDF and copy its text into Paste from email.")
            raw = "\n\n".join(page.extract_text(extraction_mode="layout") or "" for page in reader.pages).strip()
        except PdfReadError as exc:
            raise ValueError("This PDF could not be read. Try copying the RFQ text from your PDF viewer.") from exc
        if not raw:
            raise ValueError("This PDF has no selectable text. Run OCR first or enter the RFQ lines manually.")
        items, skipped = text_rows(raw)
        return raw, items, skipped
    raise ValueError("Choose a Word, PDF, RTF or text (.txt, .csv or .tsv) file.")

