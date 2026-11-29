"""Local RFQ readers (V2.3). Each reader turns a document into BLOCKS for qm.rfq_extract, which finds the RFQ lines
independently of the table layout. Supported: Word (.docx/.docm; .doc/.rtf via Word or LibreOffice), PDF with a text
layer, Excel (.xlsx/.xlsm), CSV/TSV/TXT, e-mail (.eml incl. attachments) and pasted text.

Public API kept from V2.2: read_file(path) -> (raw_text, rows, skipped), text_rows(raw) -> (rows, skipped),
make_item(...), mapped_table(rows), word_content(path)."""
import csv
import email
import io
import re
import shutil
import subprocess
import tempfile
from email import policy as email_policy
from html import unescape
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from quotemaster import HERE, number, parse_rfq
from qm import rfq_extract

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
SUPPORTED = (".docx", ".docm", ".doc", ".rtf", ".pdf", ".xlsx", ".xlsm", ".txt", ".csv", ".tsv", ".eml", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp")
OCR_NOTE = "read by OCR from a scanned image: check every field against the original"
# V2.2 names kept for compatibility
LABELS = {k: set(v.replace(" ", "") for v in rfq_extract.HEADER_SYNONYMS[k2]) for k, k2 in
          (("id", "line"), ("title", "description"), ("uom", "unit"), ("qty", "qty"), ("spec", "spec"))}
CORE = ("id", "title", "uom", "qty")


# ------------------------------------------------------------------------------------------------ rows
def make_item(no, title, uom, qty, spec="", material="", make="", catalog=""):
    """One reviewed RFQ line. Needs a line number, a quantity and at least a description or a catalogue number.
    A missing unit is left blank in the REQUESTED unit (rfq_uom) and offered as 'EA' for you to confirm."""
    no, title, uom, qty, spec, material, make, catalog = [str(s or "").strip() for s in (no, title, uom, qty, spec, material, make, catalog)]
    if not no or not qty or not (title or catalog):
        raise ValueError("Each RFQ line needs an item number, a quantity and a description or catalogue number.")
    if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", qty):
        qty = qty.replace(",", "")
    number(qty, f"Item {no} quantity", 4, positive=True)
    return {"id": no, "title": title, "rfq_title": title, "rfq_uom": uom, "rfq_qty": qty,
            "uom": uom or "EA", "qty": qty, "rfq_spec": spec, "rfq_material": material,
            "rfq_make": make, "rfq_catalog": catalog}


def to_rows(result):
    """Engine items -> review rows (the V2.2 row keys plus make/catalogue and the extraction record)."""
    rows, skipped = [], 0
    for it in result["items"]:
        if not it["qty"]:
            skipped += 0      # kept for review: the operator can type the quantity
        row = {"id": it["line"], "title": it["description"], "rfq_title": it["description"], "rfq_uom": it["unit"],
               "rfq_qty": it["qty"], "uom": it["unit"] or ("EA" if it["qty"] else ""), "qty": it["qty"], "rfq_spec": it["spec"],
               "rfq_material": "", "rfq_make": it["make"], "rfq_catalog": it["catalog"],
               "extraction": {"confidence": it["confidence"], "fields": it["conf"], "notes": it["notes"], "source": it["source"],
                              "needs_review": it["review"], "strategy": result["strategy"]}}
        rows.append(row)
    return rows, skipped


def _extra_brands():
    """Manufacturer names known from the local stock database (recognition only)."""
    try:
        from qm import db as qdb, paths
        p = paths.db_path()
        if not p.exists():
            return ()
        c = qdb.connect(p)
        try:
            return tuple(r[0] for r in c.execute("SELECT DISTINCT manufacturer FROM stock_items WHERE manufacturer IS NOT NULL AND LENGTH(manufacturer)>=3 LIMIT 3000"))
        finally:
            c.close()
    except Exception:
        return ()


def extract_blocks(blocks):
    return rfq_extract.extract(blocks, _extra_brands())


def mapped_table(rows):
    """V2.2 API: table rows -> (items, unparsed)."""
    return to_rows({"items": rfq_extract._finish(rfq_extract.table_items(rows)), "strategy": "table"})


def text_rows(raw):
    raw = (raw or "").replace("\r\n", "\n").replace("\r", "\n")
    try:
        legacy = parse_rfq(raw)          # V1.1 'no|title|uom|qty' format stays exact
        if legacy:
            return legacy, 0
    except ValueError:
        pass
    return to_rows(rfq_extract.extract_text(raw, _extra_brands()))


# ------------------------------------------------------------------------------------------------ Word
def _docx_blocks(path):
    with ZipFile(path) as doc:
        body = ET.fromstring(doc.read("word/document.xml")).find(W + "body")
    if body is None:
        raise ValueError("The Word file has no readable document body.")
    counters = {}

    def ptext(p):
        token = {W + "tab": "\t", W + "br": "\n", W + "cr": "\n"}
        return "".join((n.text or "") if n.tag == W + "t" else token.get(n.tag, "") for n in p.iter())

    def number_prefix(p):
        pr = p.find(W + "pPr")
        num = pr.find(W + "numPr") if pr is not None else None
        if num is None:
            return ""
        nid = num.find(W + "numId")
        lvl = num.find(W + "ilvl")
        key = (nid.get(W + "val") if nid is not None else "0", lvl.get(W + "val") if lvl is not None else "0")
        if key[0] == "0":
            return ""
        counters[key] = counters.get(key, 0) + 1
        return f"{counters[key]}. " if key[1] == "0" else ""

    text, blocks = [], []

    def cell_text(tc):
        return "\n".join(ptext(p) for p in tc.iter(W + "p")).strip()

    def walk(node):
        for child in node:
            if child.tag == W + "p":
                t = ptext(child)
                if t.strip():
                    text.extend((number_prefix(child) + t).split("\n"))
            elif child.tag == W + "tbl":
                rows = []
                for tr in child.findall(W + "tr"):
                    row = []
                    for tc in tr.findall(W + "tc"):
                        row.append(cell_text(tc))
                        pr = tc.find(W + "tcPr")
                        span = pr.find(W + "gridSpan") if pr is not None else None
                        if span is not None:
                            row.extend([""] * (int(span.get(W + "val", "1")) - 1))
                    rows.append(row)
                blocks.append(("table", rows))
                for r in rows:          # a one-column 'table' used as a frame is really text
                    if sum(1 for c in r if c.strip()) == 1:
                        text.extend(next(c for c in r if c.strip()).split("\n"))
            elif child.tag in (W + "sdt", W + "sdtContent", W + "customXml", W + "smartTag"):
                walk(child)
    walk(body)
    raw_parts = list(text)
    for kind, rows in blocks:
        raw_parts += ["\t".join(c.replace("\n", " / ") for c in r) for r in rows]
    return [("text", text)] + blocks, "\n".join(raw_parts).strip()


def word_content(path):
    blocks, raw = _docx_blocks(path)
    rows, skipped = to_rows(extract_blocks(blocks))
    return raw, rows, skipped


def _convert_legacy_word(path):
    """.doc/.rtf -> .docx with Microsoft Word, else LibreOffice (both local)."""
    from qm import converters
    tmp = Path(tempfile.mkdtemp(prefix="quotemaster-import-"))
    try:
        docx = tmp / "rfq.docx"
        if converters.word_available():
            command = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                       "-File", str(HERE / "Read RFQ in Word.ps1"), str(Path(path).resolve()), str(docx)]
            subprocess.run(command, capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=90)
        if not docx.is_file() and converters.libreoffice():
            subprocess.run([converters.libreoffice(), "--headless", "--convert-to", "docx", "--outdir", str(tmp), str(Path(path).resolve())],
                           capture_output=True, timeout=120, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            got = list(tmp.glob("*.docx"))
            if got:
                docx = got[0]
        if not docx.is_file():
            raise ValueError("This old Word/RTF file needs Microsoft Word or LibreOffice to open. Save it as .docx or paste the text.")
        return word_content(docx)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


convert_with_word = _convert_legacy_word


# ------------------------------------------------------------------------------------------------ PDF
def _pdf_blocks(path):
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError
    try:
        reader = PdfReader(str(path))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception:
                raise ValueError("This PDF is password protected. Open it and copy the text into Paste enquiry.")
        plain = "\n".join(p.extract_text() or "" for p in reader.pages)
        try:
            layout = "\n".join(p.extract_text(extraction_mode="layout") or "" for p in reader.pages)
        except Exception:
            layout = ""
    except PdfReadError as exc:
        raise ValueError("This PDF could not be read. Try copying the RFQ text from your PDF viewer.") from exc
    if not plain.strip() and not layout.strip():
        raise ScannedDocument(path)
    blocks = [("text", plain.split("\n"))]
    if layout.strip():
        blocks.append(("layout", layout.split("\n")))
    if re.search(r"\S {2,}\S", plain):              # the plain text keeps column gaps of some PDF writers
        blocks.append(("layout", plain.split("\n")))
    return blocks, (layout if layout.strip() else plain).strip()


# ------------------------------------------------------------------------------------------------ Excel / CSV / text
def _cell(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def _xlsx_blocks(path):
    try:
        import openpyxl
    except ImportError as exc:
        raise ValueError("Excel import needs the openpyxl component.") from exc
    wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
    blocks, raw, text = [], [], []
    for ws in wb.worksheets:
        rows = [[_cell(v) for v in r] for r in ws.iter_rows(values_only=True)]
        rows = [r for r in rows if any(r)]
        if not rows:
            continue
        blocks.append(("table", rows))
        for r in rows:
            vals = [c for c in r if c]
            raw.append("\t".join(r).rstrip())
            if len(vals) == 1:                # text typed into one cell per row (e-mail pasted into Excel)
                text.append(vals[0])
    wb.close()
    return [("text", text)] + blocks, "\n".join(raw).strip()


def _decode(data):
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _text_blocks(raw, delimited=None):
    blocks = rfq_extract.text_blocks(raw)
    if delimited and not any(k == "table" for k, _ in blocks):
        try:
            rows = list(csv.reader(io.StringIO(raw), delimiter=delimited))
            blocks.append(("table", rows))
        except csv.Error:
            pass
    return blocks


def _html_to_text(html):
    html = re.sub(r"(?is)<(script|style).*?</\1>", " ", html)
    html = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>", "\n", html)
    html = re.sub(r"(?i)</t[dh]>", "\t", html)
    html = re.sub(r"(?i)</tr>", "\n", html)
    return unescape(re.sub(r"<[^>]+>", "", html))


def _eml_blocks(path):
    msg = email.message_from_bytes(Path(path).read_bytes(), policy=email_policy.default)
    blocks, raw = [], []
    for pref in (("html",), ("plain",)):
        body = msg.get_body(preferencelist=pref)
        if body is None:
            continue
        content = body.get_content()
        if body.get_content_type() == "text/html":
            for t in re.findall(r"(?is)<table.*?</table>", content):
                rows = [[_html_to_text(c).strip() for c in re.findall(r"(?is)<t[dh][^>]*>(.*?)</t[dh]>", tr)] for tr in re.findall(r"(?is)<tr.*?</tr>", t)]
                blocks.append(("table", rows))
            content = _html_to_text(content)
        raw.append(content)
        blocks += _text_blocks(content, "\t" if content.count("\t") >= 4 else None)
    for part in msg.iter_attachments():
        name = part.get_filename() or ""
        ext = Path(name).suffix.lower()
        if ext in SUPPORTED and ext != ".eml":
            tmp = Path(tempfile.mkdtemp(prefix="quotemaster-att-"))
            try:
                f = tmp / ("attachment" + ext)
                f.write_bytes(part.get_content() if isinstance(part.get_content(), bytes) else part.get_content().encode("utf-8"))
                b, r = _blocks_for(f)
                blocks += b
                raw.append(f"--- attachment: {name} ---\n{r}")
            except ValueError:
                raw.append(f"--- attachment {name} could not be read ---")
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
    return blocks, "\n".join(raw).strip()


def _blocks_for(path):
    path = Path(path)
    ext = path.suffix.lower()
    if ext in (".docx", ".docm"):
        return _docx_blocks(path)
    if ext == ".pdf":
        return _pdf_blocks(path)
    if ext in (".xlsx", ".xlsm"):
        return _xlsx_blocks(path)
    if ext in (".txt", ".csv", ".tsv"):
        raw = _decode(path.read_bytes())
        delim = {".csv": None, ".tsv": "\t"}.get(ext)
        if ext == ".csv":
            try:
                delim = csv.Sniffer().sniff(raw[:4000], delimiters=",;\t|").delimiter
            except csv.Error:
                delim = ","
        return _text_blocks(raw, delim), raw.strip()
    if ext == ".eml":
        return _eml_blocks(path)
    raise ValueError("Choose a Word, PDF, Excel, e-mail (.eml), RTF or text (.txt, .csv, .tsv) file.")


class ScannedDocument(Exception):
    """A PDF without a text layer (or an image): handled by OCR."""


def ocr_extract(path):
    """OCR a scanned PDF / image with two page modes and keep the better extraction. Every field is marked for review."""
    from qm import ocr
    best = None
    texts = ocr.ocr_texts(path)
    for mode, text in texts:
        res = rfq_extract.extract(rfq_extract.text_blocks(text), _extra_brands())
        score = rfq_extract._score(res["items"])
        if best is None or score > best[0]:
            best = (score, mode, res, text)
    _, mode, res, text = best
    res["strategy"] = mode + " / " + res["strategy"]
    for it in res["items"]:
        it["confidence"] = min(it["confidence"], 0.7)
        it["review"] = True
        it["notes"].insert(0, OCR_NOTE)
    rows, skipped = to_rows(res)
    return "[Text read by OCR - check it against the original]\n\n" + text.strip(), rows, skipped


def read_file(path):
    """-> (raw_text_for_preview, review_rows, skipped)."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext in (".doc", ".rtf"):
        return _convert_legacy_word(path)
    if ext in (".xls",):
        raise ValueError("Old .xls workbooks: open in Excel and 'Save As' .xlsx, then import again.")
    if ext == ".msg":
        raise ValueError("Outlook .msg files: in Outlook use File > Save As > 'Text only' or copy the e-mail text into Paste enquiry.")
    if ext in (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"):
        return ocr_extract(path)
    try:
        blocks, raw = _blocks_for(path)
    except ScannedDocument:
        return ocr_extract(path)
    if ext in (".txt",):
        try:
            legacy = parse_rfq(raw)
            if legacy:
                return raw, legacy, 0
        except ValueError:
            pass
    rows, skipped = to_rows(extract_blocks(blocks))
    return raw, rows, skipped
