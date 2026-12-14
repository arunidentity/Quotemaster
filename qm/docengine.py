"""MILAB 'family B' document engine (NRC / Khalifa / GMSC style).

Header banner, footers, logos, signature block and styles come from the supplied reference package
(assets/milab_family_b_base.docx). The body is REBUILT per job (rows, groups, set components, alternatives),
not patched, so any number of lines and any pagination is supported. Rows are 'cantSplit' (as in the
references) unless a single row is too long to fit a page. Internal data (cost, margin, review notes,
findings) is never written to the customer document."""
import re
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape
from zipfile import ZipFile, ZIP_DEFLATED

from xml.dom import minidom

from . import docmeta as DM
from .calc import compute
from .money import fmt, fmt_qty
from .workflow import release_label

from .paths import app_root
ASSET = app_root() / "assets" / "milab_family_b_base.docx"
WNS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NAVY, ORANGE = "1A3046", "EF7E22"
LONG_ROW_LINES = 34           # rows with more description lines than this are allowed to split across pages
COLS = (662, 620, 560, 4663, 1483, 1238, 1240)          # reference column grid (unchanged for short units)
COLS_LONG_UOM = (662, 860, 580, 4403, 1483, 1238, 1240)  # V2.2: used when a unit such as packs/boxes/bottles would wrap
HEADERS = ("RFQ NO.", "UOM", "QTY", "DESCRIPTION / TECHNICAL DETAILS", "CATALOGUE REFERENCE", "UNIT PRICE (AED)", "AMOUNT (AED)")


def _x(xml):
    """Parse an XML snippet using the w: prefix into a detached element (standard-library minidom only)."""
    return minidom.parseString(f'<root xmlns:w="{WNS}">{xml}</root>').documentElement.firstChild


def _kids(node, name=None):
    return [n for n in node.childNodes if n.nodeType == 1 and (name is None or n.nodeName == name)]


def _first_t(node):
    return node.getElementsByTagName("w:t")[0]


def _set(t, text):
    while t.firstChild:
        t.removeChild(t.firstChild)
    t.setAttribute("xml:space", "preserve")
    t.appendChild(t.ownerDocument.createTextNode(text))


def _run(text, bold=False, color="000000", sz=24, preserve=True):
    rpr = ("<w:b/><w:bCs/>" if bold else "") + (f'<w:color w:val="{color}"/>' if color else "") + f'<w:sz w:val="{sz}"/><w:szCs w:val="{sz}"/>'
    return f'<w:r><w:rPr>{rpr}</w:rPr><w:t xml:space="preserve">{escape(text)}</w:t></w:r>'


def _p(runs, jc=None, after=None, before=None, keep_next=False, sz=24):
    ppr = ("<w:keepNext/>" if keep_next else "")
    if after is not None or before is not None:
        ppr += "<w:spacing" + (f' w:before="{before}"' if before is not None else "") + (f' w:after="{after}"' if after is not None else "") + "/>"
    if jc:
        ppr += f'<w:jc w:val="{jc}"/>'
    ppr += f'<w:rPr><w:sz w:val="{sz}"/><w:szCs w:val="{sz}"/></w:rPr>'
    return f"<w:p><w:pPr>{ppr}</w:pPr>{runs}</w:p>"


_B = lambda c="293D50", sz=8: "".join(f'<w:{s} w:val="single" w:sz="{sz}" w:space="0" w:color="{c}"/>' for s in ("top", "left", "bottom", "right"))


def _tc(width, paras, span=None, fill=None, borders=None, mar=(60, 90, 60, 90)):
    pr = f'<w:tcW w:w="{width}" w:type="dxa"/>' + (f'<w:gridSpan w:val="{span}"/>' if span else "")
    pr += f"<w:tcBorders>{borders or _B()}</w:tcBorders>" + (f'<w:shd w:val="clear" w:color="auto" w:fill="{fill}"/>' if fill else "")
    pr += f'<w:tcMar><w:top w:w="{mar[0]}" w:type="dxa"/><w:left w:w="{mar[1]}" w:type="dxa"/><w:bottom w:w="{mar[2]}" w:type="dxa"/><w:right w:w="{mar[3]}" w:type="dxa"/></w:tcMar>'
    return f"<w:tc><w:tcPr>{pr}</w:tcPr>{''.join(paras)}</w:tc>"


def _tr(cells, cant_split=True, header=False):
    pr = ("<w:cantSplit/>" if cant_split else "") + ("<w:tblHeader/>" if header else "")
    return f"<w:tr>{'<w:trPr>'+pr+'</w:trPr>' if pr else ''}{''.join(cells)}</w:tr>"


def _lines(it):
    """Description cell lines as (text, style) with style in title|make|bold|plain."""
    out = []
    st = it.get("status")
    out.append((it.get("title", ""), "title"))
    label = {"no_quote": "NO QUOTE", "discontinued": "DISCONTINUED", "declined": "DECLINED", "excluded": "NOT INCLUDED"}.get(st)
    if label and label not in it.get("title", "").upper():
        out.append((label, "bold"))
    if it.get("make"):
        out.append((it["make"], "make"))
    for raw in (it.get("spec") or "").splitlines():
        if raw.strip():
            out.append((raw[2:].strip(), "bold") if raw.startswith("**") else (raw.strip(), "plain"))
    for c in it.get("components") or []:
        head = f"{c.get('qty', '1')} × {c.get('title', '')}" + (f" ({c['catalog']})" if c.get("catalog") else "")
        out.append((head, "bold"))
        for raw in (c.get("spec") or "").splitlines():
            if raw.strip():
                out.append((raw.strip(), "plain"))
    for raw in (it.get("spec_after") or "").splitlines():
        if raw.strip():
            out.append((raw[2:].strip(), "bold") if raw.startswith("**") else (raw.strip(), "plain"))
    if it.get("note"):
        out.append((it["note"], "plain"))
    if it.get("status_note"):
        out.append((it["status_note"], "plain"))
    return out


def _desc_paras(lines):
    ps = []
    for text, style in lines:
        if style == "title":
            ps.append(_p(_run(text, True, NAVY)))
        elif style in ("make", "bold"):
            ps.append(_p(_run(text, True, "000000")))
        else:
            ps.append(_p(_run(text, False, "000000")))
    return ps


def _catalog_lines(it):
    if it.get("catalogs"):
        return [str(c) for c in it["catalogs"]]
    return [c.strip() for c in (it.get("catalog") or "").splitlines() if c.strip()]


def _uom_sz(u):
    """Half-points. Long units (packs, boxes, bottles, cartridges) step down so they never wrap in the UOM column."""
    n = len((u or "").strip())
    return 24 if n <= 4 else 20 if n <= 7 else 17


def _row(ln, header_variant, COLS=COLS):
    it, st = ln["item"], ln["status"]
    no = it.get("display_no") or ("ALT" if ln["role"] == "alternative" else ln["id"])
    lines = _lines(it)
    if ln.get("discount"):
        lines.append((f"Discount {ln['discount'].normalize():f}% applied to list price AED {fmt(ln['list_price'])}", "plain"))
    price = "FOC" if st == "foc" else fmt(ln["price"]) if ln["price"] is not None else ""
    amount = "" if st == "foc" else fmt(ln["amount"]) if ln["amount"] is not None else ""
    cat = [_p(_run(c, True, NAVY), jc="center") for c in _catalog_lines(it)] or [_p("", jc="center")]
    cells = [
        _tc(COLS[0], [_p(_run(no, True, ORANGE), jc="center")]),
        _tc(COLS[1], [_p(_run(it.get("uom", ""), True, sz=_uom_sz(it.get("uom", ""))), jc="center", sz=_uom_sz(it.get("uom", "")))], mar=(60, 40, 60, 40)),
        _tc(COLS[2], [_p(_run(fmt_qty(ln["qty"]) if ln["qty"] is not None else "", True), jc="center")]),
        _tc(COLS[3], _desc_paras(lines), mar=(50, 90, 70, 90)),
        _tc(COLS[4], cat),
        _tc(COLS[5], [_p(_run(price, True, None), jc="center")]),
        _tc(COLS[6], [_p(_run(amount, True, None), jc="center")]),
    ]
    wrapped = sum(max(1, -(-len(text) // 44)) for text, _ in lines)          # a long paragraph wraps onto many lines: count the wrapped lines, not the paragraphs
    return _tr(cells, cant_split=wrapped + len(it.get("components") or []) * 2 <= LONG_ROW_LINES)


def _group_row(label):
    gb = _B("D9C6B0", 6)
    return _tr([_tc(sum(COLS), [_p(_run(label, True, NAVY), keep_next=True)], span=7, fill="FDF1E5", borders=gb, mar=(60, 90, 60, 90))])


def _header_row(first, COLS=COLS):
    hb = lambda: ('<w:top w:val="single" w:sz="12" w:space="0" w:color="EF7E22"/>' +
                  "".join(f'<w:{s} w:val="single" w:sz="8" w:space="0" w:color="{NAVY}"/>' for s in ("left", "bottom", "right")))
    cells = []
    for i, (w, h) in enumerate(zip(COLS, (first,) + HEADERS[1:])):
        cells.append(_tc(w, [_p(_run(h, True, "FFFFFF"), jc=None if i == 3 else "center")], fill=NAVY, borders=hb(), mar=(60, 40, 60, 40)))
    return _tr(cells, header=True)


def _two_col_row(label, value, summary=False, fill=None, white=False):
    """Terms rows: bold black value, left aligned. Summary rows: bold navy value, right aligned, optional fill."""
    kb = _B("000000", 10)
    val = _p(_run(value, True, "FFFFFF" if white else NAVY if summary else "000000"), jc="right" if summary else None)
    lab = _p(_run(label, True, "FFFFFF" if white else NAVY))
    return _tr([_tc(5233, [lab], fill=NAVY if white else "F5F8FA", borders=kb, mar=(55, 110, 55, 110)),
                _tc(5233, [val], fill=fill, borders=kb, mar=(55, 110, 55, 110))])


def _table(rows, grid):
    pr = (f'<w:tblPr><w:tblW w:w="{sum(grid)}" w:type="dxa"/><w:tblBorders>' +
          "".join(f'<w:{s} w:val="single" w:sz="4" w:space="0" w:color="auto"/>' for s in ("top", "left", "bottom", "right", "insideH", "insideV")) +
          '</w:tblBorders><w:tblCellMar><w:left w:w="10" w:type="dxa"/><w:right w:w="10" w:type="dxa"/></w:tblCellMar>'
          '<w:tblLook w:val="0000" w:firstRow="0" w:lastRow="0" w:firstColumn="0" w:lastColumn="0" w:noHBand="0" w:noVBand="0"/></w:tblPr>')
    return _x(f"<w:tbl>{pr}<w:tblGrid>{''.join(f'<w:gridCol w:w=\"{g}\"/>' for g in grid)}</w:tblGrid>{''.join(rows)}</w:tbl>")


def _box(meta, variant):
    sz = int(meta.get("box_sz") or 26)    # references use 26 (NRC, GMSC) or 28 (Khalifa)
    kb = _B("000000", 10)
    mar = (80, 110, 80, 110)
    left = [_p(_run("PREPARED FOR", True, ORANGE, sz), after=40, sz=sz),
            _p(_run(meta.get("customer") or "[CUSTOMER NAME TO BE CONFIRMED]", False, "000000", sz), after=40, sz=sz)]
    if meta.get("address"):
        left.append(_p(_run(meta["address"], False, "000000", sz), after=40, sz=sz))
    att = (meta.get("attention") or "").strip()
    if att:
        att = att if att.lower().startswith("attn") else "Attn: " + att
        left.append(_p(_run(att, True, "000000", sz), sz=sz))
    right = [_p(_run("QUOTE DETAILS", True, ORANGE, sz), after=40, sz=sz)]
    num, date = DM.display_number(meta), meta.get("date") or "[DATE PENDING]"
    if variant == "legacy_date_first":                       # legacy order, kept for quotations that ask for it explicitly
        seq = [f"Date: {date}", f"Quotation No.: {num}"]
    else:
        seq = [num, f"Date: {date}"]
    if meta.get("rfq_ref"):
        seq.append(f"RFQ: {meta['rfq_ref']}")
    seq.append(f"TRN: {meta.get('trn') or '[TO BE CONFIRMED]'}")
    right += [_p(_run(s, True, "000000", sz), sz=sz) for s in seq]
    return _table([_tr([_tc(5233, left, fill="F5F8FA", borders=kb, mar=mar), _tc(5233, right, fill="F5F8FA", borders=kb, mar=mar)], cant_split=False)], (5233, 5233))


COMPACT_MAX_DESC_LINES = 14


def _desc_line_estimate(calc):
    """Rough count of description lines (about 44 characters per line in the description column)."""
    n = 0
    for ln in calc["lines"]:
        for text, _ in _lines(ln["item"]):
            n += max(1, -(-len(text) // 44))
    return n


def _compact_tail(doc, sumh_p, termh_p, tail):
    """V2.2: for short quotations the sign-off (closing line, name, logos, stamp) used to spill onto an almost
    empty second page. Tighten heading gaps, set the closing block in 11 pt and put the stamp on the logo line.
    Only applied to simple one-offer quotations; multi-page or grouped quotations keep the reference layout."""
    for p, before in ((sumh_p, "100"), (termh_p, "80")):
        for sp in p.getElementsByTagName("w:spacing"):
            sp.setAttribute("w:before", before)
    for p in tail:
        for tag in ("w:sz", "w:szCs"):
            for e in p.getElementsByTagName(tag):
                if e.getAttribute("w:val") == "26":
                    e.setAttribute("w:val", "22")
        for sp in p.getElementsByTagName("w:spacing"):
            sp.setAttribute("w:after", "40")
    if tail:
        for sp in tail[0].getElementsByTagName("w:spacing"):
            sp.setAttribute("w:before", "140")
    if len(tail) >= 6:
        logos, stamp = tail[4], tail[5]
        run = [r for r in _kids(stamp, "w:r")]
        for r in run:
            logos.appendChild(r)
        stamp.parentNode.removeChild(stamp)


def build(job, out_path, label=None, asset=ASSET):
    """Write the customer-facing DOCX. `label` overrides the release label ('DRAFT' or '')."""
    label = release_label(job) if label is None else label
    calc = compute(job)
    meta = job["meta"]
    groups = {g["key"]: g for g in job.get("groups", [])}
    with ZipFile(asset) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    doc = minidom.parseString(parts["word/document.xml"])
    body = doc.getElementsByTagName("w:body")[0]

    def put(node):                      # adopt a detached element into the document
        return doc.importNode(node, True)

    def replace(old, new):
        new = put(new)
        body.replaceChild(new, old)
        return new

    kids = _kids(body)
    title_p, box_t, subj_p, intro_p, sched_t, sumh_p, sum_t, termh_p, terms_t = kids[:9]
    # --- title
    tail = (meta.get("title") or "").upper()
    suffix = (f"   |   {tail}" if tail else "") + (f"   -   {label}" if label else "")
    runs = _kids(title_p, "w:r")
    if suffix:
        _set(_first_t(runs[1]), suffix)
    else:
        title_p.removeChild(runs[1])
    # --- box
    replace(box_t, _box(meta, meta.get("details_order") or "number_first"))
    # --- subject / intro
    if meta.get("subject") and meta.get("show_subject", "auto") != "no":
        _set(_first_t(_kids(subj_p, "w:r")[1]), meta["subject"])
    else:
        body.removeChild(subj_p)
    if meta.get("intro"):
        _set(_first_t(intro_p), meta["intro"])
    else:
        body.removeChild(intro_p)
    # --- schedule
    cols = COLS_LONG_UOM if any(len((ln["item"].get("uom") or "").strip()) > 4 for ln in calc["lines"]) else COLS
    rows = [_header_row(DM.header_label(meta), cols)]
    cur = None
    for ln in calc["lines"]:
        g = ln["item"].get("group", "")
        if g and g != cur and g in groups:
            rows.append(_group_row(groups[g]["label"]))
        cur = g or cur
        rows.append(_row(ln, meta.get("details_order"), cols))
    replace(sched_t, _table(rows, cols))
    # --- summary
    prefix = _kids(sumh_p, "w:r")
    if groups:
        _set(_first_t(prefix[0]), f"{len(groups) + 1:02d}  /  ")
    else:
        sumh_p.removeChild(prefix[0])
    m = calc["main"]
    vat = calc["vat_rate"]
    vtxt = f"{vat.normalize():f}" if vat is not None else None
    if DM.totals_mode(meta) == "vat_note":            # price-list quotation: one line instead of the summary table
        body.removeChild(sum_t)
        sum_new = replace(sumh_p, _x(_p(_run(DM.vat_note(calc), True, ORANGE, 24), jc="center", before=80, after=60, sz=24)))
    else:
        srows = [_two_col_row("Subtotal (AED)", fmt(m["subtotal"]) or "Pending", summary=True),
                 _two_col_row(f"VAT ({vtxt}%)" if vtxt is not None else "VAT (rate pending)", fmt(m["vat"]) or "Pending", summary=True),
                 _two_col_row("Total including VAT (AED)", fmt(m["total"]) or "Pending", summary=True, fill=NAVY, white=True)]
        sum_new = replace(sum_t, _table(srows, (5233, 5233)))
    if calc["alternatives"]:
        note = ("This summary reflects the MAIN OFFER only. The alternative offer is priced separately and is not included in these totals."
                if len(calc["alternatives"]) == 1 else
                "This summary reflects the MAIN OFFER only. Alternative offers are priced separately and are not included in these totals.")
        body.insertBefore(put(_x(_p(_run(note, False, "000000", 19), before=60, after=60, sz=19))), sum_new.nextSibling)
    # --- terms
    trows = []
    terms = [("SUPPLIER / MANUFACTURER", meta.get("supplier")), ("DELIVERY", meta.get("delivery")),
             ("SHELF LIFE", meta.get("shelf_life")), ("WARRANTY", meta.get("warranty")), ("PAYMENT", meta.get("payment")),
             ("VALIDITY", meta.get("validity")), ("FREIGHT / SHIPPING", meta.get("freight")), ("COUNTRY OF ORIGIN", meta.get("origin"))]
    for lab, val in terms:
        if val or lab in ("DELIVERY", "PAYMENT", "VALIDITY"):
            trows.append(_two_col_row(lab, val or "To be confirmed"))
    replace(terms_t, _table(trows, (5233, 5233)))
    # --- compact sign-off for short, simple quotations (avoids an almost empty last page)
    simple = not groups and not calc["alternatives"] and not any(ln["item"].get("components") for ln in calc["lines"])
    if simple and _desc_line_estimate(calc) <= COMPACT_MAX_DESC_LINES:
        _compact_tail(doc, sumh_p, termh_p, kids[9:15])
    # --- footer short name: never the quotation number
    short = DM.footer_short(meta)
    num = (meta.get("number") or "").strip()
    for name in ("word/footer1.xml", "word/footer2.xml"):
        f = minidom.parseString(parts[name])
        for t in f.getElementsByTagName("w:t"):
            if t.firstChild and t.firstChild.data.startswith("MILAB SCIENTIFIC"):
                _set(t, "MILAB SCIENTIFIC  /  " + short.upper() if short else "MILAB SCIENTIFIC")
        parts[name] = f.toxml(encoding="UTF-8")
    # --- document properties: rewrite (the reference package carries another customer's title)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    core = (b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            b'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
            b'<dc:title>' + escape(("DRAFT " if label else "") + "Quotation " + num).encode() + b'</dc:title><dc:creator>MILAB Scientific</dc:creator>'
            b'<dcterms:created xsi:type="dcterms:W3CDTF">' + now.encode() + b'</dcterms:created><dcterms:modified xsi:type="dcterms:W3CDTF">' + now.encode() + b'</dcterms:modified></cp:coreProperties>')
    parts["docProps/core.xml"] = core
    if "docProps/app.xml" in parts:
        app = parts["docProps/app.xml"].decode("utf-8")
        app = re.sub(r"<TitlesOfParts>.*?</TitlesOfParts>", "", app, flags=re.S)
        app = re.sub(r"<HeadingPairs>.*?</HeadingPairs>", "", app, flags=re.S)
        parts["docProps/app.xml"] = app.encode("utf-8")
    parts["word/document.xml"] = doc.toxml(encoding="UTF-8")
    out_path = Path(out_path)
    with ZipFile(out_path, "w", ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", parts.pop("[Content_Types].xml"))
        for n, d in parts.items():
            z.writestr(n, d)
    return out_path
