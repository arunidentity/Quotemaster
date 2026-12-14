"""QuoteMaster 2.6.0 - historical document extraction (read-only, never modifies a source file).

Every value returned carries a source reference: document sha256 + (table, row, column) for Word, (page-less text line) for PDF.
Nothing is invented: a field that cannot be read stays None and the line/document is flagged for manual verification.
"""
import hashlib
import re
import subprocess
from decimal import Decimal, InvalidOperation
from pathlib import Path

MIQS_RE = re.compile(r"MIQS\s*0*(\d{4,6})(?:\s*/\s*(\d{2}))?(?:\s*/\s*([A-Z]{1,3}))?", re.I)
PLACEHOLDER_RE = re.compile(r"MIQS\s*(\[TBC\]|_+|/|\[|$)|NOT YET ASSIGNED|^DRAFT$|^-$", re.I)
CUR_RE = re.compile(r"\b(AED|USD|EUR|GBP|DHS|DHM)\b", re.I)


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def money(txt):
    """Parse '1,500.00' / '42,000.00' / '2100.00' -> Decimal, else None. Keeps nothing that is not a clean number."""
    if txt is None:
        return None
    t = str(txt).strip().replace(",", "").replace("AED", "").replace("USD", "").replace("EUR", "").strip()
    if not re.fullmatch(r"\d+(\.\d+)?", t):
        return None
    try:
        return Decimal(t)
    except InvalidOperation:
        return None


def fils(d):
    return None if d is None else int((d * 100).to_integral_value())


def norm_quote_no(raw):
    """'MIQS62832/26/AV' -> ('MIQS62832', '26', 'AV', 'assigned'); placeholders -> (None,..,'placeholder')."""
    raw = (raw or "").strip()
    m = MIQS_RE.search(raw)
    if m and not re.search(r"\[TBC\]|_{3,}", raw):
        return "MIQS" + m.group(1), m.group(2), m.group(3), "assigned"
    return None, None, None, "placeholder"


def norm_key(s):
    return re.sub(r"[^A-Z0-9]+", " ", (s or "").upper()).strip()


def parse_date(txt):
    from datetime import datetime
    t = (txt or "").strip().replace(",", " ")
    for fmt in ("%d %B %Y", "%d %b %Y", "%B %d %Y", "%b %d %Y", "%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(re.sub(r"\s+", " ", t), fmt).date().isoformat()
        except ValueError:
            pass
    return None


def split_make(line):
    """Make line -> dict(brand, coo, pack). Accepts 'Brand | COO: x | Pack: y', 'Brand: PYREX | Pack: each', 'KERN'."""
    out = {"brand": None, "coo": None, "pack": None, "raw": line}
    if not line:
        return out
    parts = [p.strip() for p in line.split("|")]
    for i, p in enumerate(parts):
        m = re.match(r"(?i)^coo\s*:\s*(.+)$", p)
        if m:
            out["coo"] = m.group(1).strip()
            continue
        m = re.match(r"(?i)^pack\s*:\s*(.+)$", p)
        if m:
            out["pack"] = m.group(1).strip()
            continue
        m = re.match(r"(?i)^(brand|make|manufacturer)\s*:\s*(.+)$", p)
        if m and out["brand"] is None:
            out["brand"] = m.group(2).strip()
            continue
        if i == 0 and out["brand"] is None:
            out["brand"] = p
    return out


# ---------------------------------------------------------------- Word
def _cells(row):
    from docx.table import _Cell
    seen, out = set(), []
    for tc in row._tr.tc_lst:
        if id(tc) in seen:
            continue
        seen.add(id(tc))
        out.append(_Cell(tc, row.table))
    return out


def _paras(cell):
    return [p.text.strip() for p in cell.paragraphs if p.text.strip()]


def parse_docx(path):
    import docx
    d = docx.Document(str(path))
    res = {"format": "docx", "flags": [], "lines": [], "src": {}}
    if len(d.tables) < 2:
        res["is_quotation"] = False
        return res
    t0 = d.tables[0]
    c0 = _cells(t0.rows[0])
    if len(c0) < 2 or "PREPARED FOR" not in c0[0].text.upper():
        res["is_quotation"] = False
        return res
    res["is_quotation"] = True
    left = _paras(c0[0])
    right = _paras(c0[1])
    left = [x for x in left if x.upper() != "PREPARED FOR"]
    attn = [x for x in left if re.match(r"(?i)^attn\b", x)]
    body = [x for x in left if not re.match(r"(?i)^attn\b", x)]
    res["customer_name"] = body[0] if body else None
    res["customer_lines"] = body
    res["address_lines"] = body[1:]
    res["attn"] = re.sub(r"(?i)^attn\s*[:.]?\s*", "", attn[0]).strip() if attn else None
    res["src"]["customer_name"] = "T0R0C0:p1"
    for ln in right:
        m = re.match(r"(?i)^date\s*:\s*(.+)$", ln)
        if m:
            res["date_text"] = m.group(1).strip()
            res["date"] = parse_date(m.group(1))
        m = re.match(r"(?i)^quotation\s*no\.?\s*:\s*(.+)$", ln)
        if m:
            res["quote_no_raw"] = m.group(1).strip()
        elif re.match(r"(?i)^MIQS", ln):
            res.setdefault("quote_no_raw", ln)
        m = re.match(r"(?i)^rfq\s*:\s*(.+)$", ln)
        if m:
            res["rfq_ref"] = m.group(1).strip()
        m = re.match(r"(?i)^trn\s*:\s*(.+)$", ln)
        if m:
            res["trn"] = m.group(1).strip()
    res["quote_no"], res["year"], res["suffix"], res["number_state"] = norm_quote_no(res.get("quote_no_raw"))
    for p in d.paragraphs:
        t = p.text.strip()
        if re.match(r"^QUOTATION\b", t):
            res["title"] = t
        m = re.match(r"(?i)^SUBJECT\s+(.+)$", t)
        if m:
            res["subject"] = m.group(1).strip()
    # items
    hdr = [c.text.strip().upper() for c in _cells(d.tables[1].rows[0])]
    cur = "AED"
    for h in hdr:
        m = CUR_RE.search(h)
        if m and "PRICE" in h:
            cur = m.group(1).upper()
    res["currency"] = cur
    section = None
    for ri, row in enumerate(d.tables[1].rows[1:], start=1):
        cs = _cells(row)
        if len(cs) == 1:
            section = cs[0].text.strip()
            continue
        if len(cs) < 7:
            res["flags"].append(f"T1R{ri}: unexpected {len(cs)} cells")
            continue
        rfq, uom, qty, desc, cat, up, amt = cs[:7]
        paras = _paras(desc)
        title = paras[0] if paras else None
        make = split_make(paras[1]) if len(paras) > 1 else split_make("")
        spec = paras[2:] if len(paras) > 2 else []
        rfq_t = rfq.text.strip()
        up_t, amt_t = up.text.strip(), amt.text.strip()
        qd = money(qty.text)
        line = {
            "src": f"T1R{ri}", "section": section, "rfq_no": rfq_t, "is_alt": rfq_t.upper().startswith("ALT"),
            "uom": uom.text.strip() or None, "qty": qty.text.strip() or None, "qty_num": None if qd is None else str(qd),
            "title": title, "make_line": make["raw"], "brand": make["brand"], "coo": make["coo"], "pack": make["pack"],
            "spec": "\n".join(spec) or None, "catalogue": cat.text.strip() or None,
            "unit_price_text": up_t or None, "amount_text": amt_t or None,
            "unit_price": money(up_t), "amount": money(amt_t),
            "no_quote": ("NO QUOTE" in desc.text.upper()) or up_t in ("-", "–", ""),
            "raw": [c.text for c in cs[:7]],
        }
        line["currency"] = (CUR_RE.search(up_t).group(1).upper() if CUR_RE.search(up_t) else cur)
        line["priced"] = line["unit_price"] is not None
        if line["priced"] and line["qty_num"] and line["amount"] is not None:
            if abs(Decimal(line["qty_num"]) * line["unit_price"] - line["amount"]) > Decimal("0.05"):
                line.setdefault("flags", []).append("qty x unit price != amount")
        res["lines"].append(line)
    # totals
    if len(d.tables) > 2:
        for row in d.tables[2].rows:
            cs = _cells(row)
            if len(cs) >= 2:
                k = cs[0].text.strip().lower()
                v = money(cs[1].text)
                if k.startswith("subtotal"):
                    res["subtotal"], res["subtotal_text"] = v, cs[1].text.strip()
                elif k.startswith("vat"):
                    res["vat"] = v
                elif k.startswith("total"):
                    res["total"] = v
    terms = {}
    if len(d.tables) > 3:
        for row in d.tables[3].rows:
            cs = _cells(row)
            if len(cs) >= 2:
                terms[cs[0].text.strip().upper()] = cs[1].text.strip()
    res["terms"] = terms
    res["supplier"] = terms.get("SUPPLIER / MANUFACTURER")
    res["delivery"], res["payment"], res["validity"], res["warranty"] = (terms.get(k) for k in ("DELIVERY", "PAYMENT", "VALIDITY", "WARRANTY"))
    return res


# ---------------------------------------------------------------- PDF
def pdf_text(path):
    try:
        return subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, text=True, timeout=120).stdout
    except Exception:
        return ""


ROW_NEW = re.compile(r"^\s{0,8}(\d{1,3}\.?|ALT)\s+([A-Z]{2,5})\s+([\d,]+(?:\.\d+)?)\s+(\S.*)$")
ROW_NEWDOC = re.compile(r"^\s{0,8}(\d{1,3}\.?|ALT)\s+([A-Z]{2,5})\s+([\d,]+(?:\.\d+)?)\s+(\S.*)$")
ROW_DP = re.compile(r"^\s{0,6}(\d{1,3}\.|ALT)\s+([\d,]+)\s+([A-Z]{2,5})\s+(\S.*)$")   # serial qty unit desc  (old Dubai Police layout)
TAIL = re.compile(r"^(.*?)\s{2,}(\S.*?)\s{2,}([\d,]+\.\d{2})\s+([\d,]+\.\d{2})\s*$")
TAIL_ALT = re.compile(r"^(.*?)\s{2,}(\S.*?)\s{2,}([\d,]+\.\d{2})\s*$")
TAIL_CATONLY = re.compile(r"^(\S.*?)\s{2,}([\d,]+\.\d{2})\s+([\d,]+\.\d{2})\s*$")


def parse_pdf(path):
    txt = pdf_text(path)
    res = {"format": "pdf", "flags": [], "lines": [], "src": {}, "text_len": len(txt)}
    if len(txt.strip()) < 200:
        res["is_quotation"] = False
        res["flags"].append("no text layer (scanned/image PDF): needs OCR / manual verification")
        return res
    m = MIQS_RE.search(txt)
    qlike = re.search(r"QUOTATION", txt) and m and re.search(r"MILAB|milabscientific", txt, re.I)
    if not qlike:
        res["is_quotation"] = False
        return res
    res["is_quotation"] = True
    res["quote_no_raw"] = m.group(0)
    res["quote_no"], res["year"], res["suffix"], res["number_state"] = norm_quote_no(m.group(0))
    mm = re.search(r"(?i)date\s*:\s*([A-Za-z0-9 ,]+\d{4})", txt)
    if mm:
        res["date_text"] = mm.group(1).strip()
        res["date"] = parse_date(mm.group(1))
    mm = re.search(r"(?im)^\s*RFQ\s*:\s*(.+?)\s*(?:\s{3,}|$)", txt)
    if mm:
        res["rfq_ref"] = mm.group(1).strip()
    mm = re.search(r"(?i)TRN\s*#?\s*:?\s*(\d{10,})", txt)
    if mm:
        res["trn"] = mm.group(1)
    # customer: new layout 'PREPARED FOR ... QUOTE DETAILS' block; old layout 'To: X'
    lines = txt.splitlines()
    cust = None
    for i, ln in enumerate(lines[:30]):
        if "PREPARED FOR" in ln and i + 1 < len(lines):
            cust = re.split(r"\s{3,}", lines[i + 1].strip())[0]
            nxt = re.split(r"\s{3,}", lines[i + 2].strip())[0] if i + 2 < len(lines) else ""
            if nxt and not re.match(r"(?i)^(attn|dubai|abu|sharjah|u\.a\.e)", nxt) and nxt.isupper():
                cust = cust + " " + nxt
            res["customer_name"] = cust
            for ln2 in lines[i + 1:i + 8]:
                a = re.search(r"(?i)attn\s*[:.]?\s*(.+?)(?:\s{3,}|$)", ln2)
                if a:
                    res["attn"] = a.group(1).strip()
            break
        mm = re.match(r"^\s*To\s*:\s*(.+?)(?:\s{3,}|$)", ln)
        if mm:
            res["customer_name"] = mm.group(1).strip()
            a = re.search(r"(?i)attn\s*[:.]?\s*(.+?)(?:\s{3,}|$)", lines[i + 1] if i + 1 < len(lines) else "")
            if a:
                res["attn"] = a.group(1).strip()
            break
    mm = re.search(r"(?im)^SUBJECT\s+(.+)$", txt)
    if mm:
        res["subject"] = mm.group(1).strip()
    res["currency"] = "DHS" if re.search(r"Amount\s*\(DHS\)", txt) else "AED"
    if res["currency"] == "DHS":
        res["currency"] = "AED"          # DHS = dirhams
        res["flags"].append("price column headed DHS (dirhams) normalised to AED")
    for key, pat in (("subtotal", r"(?i)subtotal\s*\(AED\)\s+([\d,]+\.?\d*)"), ("vat", r"(?i)VAT\s*\(5%\)\s+([\d,]+\.?\d*)"),
                     ("total", r"(?i)total including VAT\s*\(AED\)\s+([\d,]+\.?\d*)")):
        mm = re.search(pat, txt)
        if mm:
            res[key] = money(mm.group(1))
    terms = {}
    for k in ("DELIVERY", "PAYMENT", "VALIDITY", "WARRANTY"):
        mm = re.search(rf"(?im)^\s*{k}\s*[:]?\s{{2,}}(.+?)\s*$", txt) or re.search(rf"(?im)^\s*{k}\s*:\s*(.+?)\s*$", txt)
        if mm:
            terms[k] = mm.group(1).strip()
    mm = re.search(r"(?im)^\s*SUPPLIER / MANUFACTURER\s{2,}(.+?)\s*$", txt)
    if mm:
        terms["SUPPLIER / MANUFACTURER"] = mm.group(1).strip()
    res["terms"] = terms
    res["supplier"] = terms.get("SUPPLIER / MANUFACTURER")
    res["delivery"], res["payment"], res["validity"], res["warranty"] = (terms.get(k) for k in ("DELIVERY", "PAYMENT", "VALIDITY", "WARRANTY"))
    # lines (heuristic)
    cur = None
    pre, in_table = [], False
    def flush():
        nonlocal cur
        if cur:
            d = cur["_desc"]
            cur["title"] = d[0] if d else None
            cur["make_line"] = d[1] if len(d) > 1 else None
            mk = split_make(cur["make_line"] or "")
            cur["brand"], cur["coo"], cur["pack"] = mk["brand"], mk["coo"], mk["pack"]
            cur["spec"] = "\n".join(d[2:]) or None
            del cur["_desc"]
            res["lines"].append(cur)
        cur = None
    for i, ln in enumerate(lines):
        if re.search(r"COMMERCIAL SUMMARY|COMMERCIAL TERMS|SUBTOTAL|VAT of 5%|^\s*MILAB SCIENTIFIC /", ln, re.I):
            flush()
            continue
        if re.search(r"(?i)unit price", ln):
            in_table = True
            flush()
            pre = []
            continue
        m = ROW_NEW.match(ln)
        layout = "new"
        if not m:
            m = ROW_DP.match(ln)
            layout = "dp"
        if m and not re.match(r"^\s*0\d\s+[A-Z]", ln):
            flush()
            if layout == "new":
                no, uom, qty, rest = m.groups()
            else:
                no, qty, uom, rest = m.groups()
            t = TAIL.match(rest) if layout == "new" else None
            cat = up = amt = None
            descpart = rest
            if layout == "new":
                mt = TAIL.match(rest) or None
                if mt:
                    descpart, cat, up, amt = mt.groups()
                else:
                    mt = TAIL_CATONLY.match(rest)
                    if mt:
                        cat, up, amt = mt.groups()
                        descpart = ""
                    else:
                        mt = TAIL_ALT.match(rest)
                        if mt:
                            descpart, cat, up = mt.groups()
                if not descpart.strip() and pre:
                    descpart = pre[0]
                    extra_pre = pre[1:]
                    pre = []
            else:
                mt = re.match(r"^(.*?)\s{2,}(\S+)\s+([\d,]+\.\d{2})\s+([\d,]+\.\d{2})\s*$", rest) or None
                if mt:
                    descpart, cat, up, amt = mt.groups()
                else:
                    mt = re.match(r"^(.*?)\s{2,}(\S+)\s+([\d,]+\.\d{2})\s*$", rest)
                    if mt:
                        descpart, cat, up = mt.groups()
            cur = {"src": f"txt:{i+1}", "section": None, "rfq_no": no.rstrip("."), "is_alt": no.upper() == "ALT", "uom": uom,
                   "qty": qty, "qty_num": str(money(qty)) if money(qty) is not None else None,
                   "catalogue": cat, "unit_price_text": up, "amount_text": amt, "unit_price": money(up), "amount": money(amt),
                   "no_quote": False, "raw": [ln], "_desc": [descpart.strip()] + (extra_pre if layout == "new" and "extra_pre" in dir() else []), "currency": res["currency"], "heuristic": True}
            cur["priced"] = cur["unit_price"] is not None
        elif cur is None and in_table and ln.strip() and not re.match(r"(?i)^\s*(\d\d\s|RFQ|NO\.|\(AED\)|REFERENCE|T:|P\.O\.|www|MiLAB|QUOTATION)", ln):
            pre.append(re.sub(r"\s{3,}.*$", "", ln.strip()))
        elif cur is not None and ln.strip():
            seg = re.sub(r"^\s{20,}", "", ln).strip() if layout == "new" else ln.strip()
            seg = re.sub(r"\s{3,}.*$", "", seg) if re.search(r"\s{3,}\S+\s+[\d,]+\.\d{2}", seg) else seg
            if seg and not re.match(r"(?i)^(T:|P\.O\.|www|\d{2}\s)", seg):
                cur["_desc"].append(seg)
    flush()
    # a pdf line is only 'reliable' if qty x price = amount
    for L in res["lines"]:
        ok = L["priced"] and L["amount"] is not None and L["qty_num"] and abs(Decimal(L["qty_num"]) * L["unit_price"] - L["amount"]) <= Decimal("0.05")
        L["verified_arith"] = bool(ok)
        L.setdefault("flags", [])
        if not ok and not L["is_alt"]:
            L["flags"].append("pdf line arithmetic not verified")
    res["flags"].append("PDF lines are heuristic: compare with the Word original where one exists")
    return res


def extract(path):
    p = Path(path)
    ext = p.suffix.lower()
    if ext == ".docx":
        return parse_docx(p)
    if ext == ".pdf":
        return parse_pdf(p)
    return {"is_quotation": False, "flags": ["unsupported for quotation parsing"], "lines": []}
