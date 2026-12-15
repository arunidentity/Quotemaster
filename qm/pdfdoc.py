"""Customer PDF quotation (V2.4.0) written directly from the validated quotation record with reportlab.

Why not 'Word -> PDF': the user must not need Microsoft Word or any other program installed. The page follows the approved MILAB layout
(banner, 'QUOTATION' heading, PREPARED FOR / QUOTE DETAILS box, dark-navy table headings repeated on every page, strong table borders,
commercial summary and terms, signature, brand logos after the signature, footer with page numbers). All figures come from
qm.calc.compute - the same numbers the Word and Excel files use. Internal data (cost, margin, notes) is never written."""
import io
import os
from pathlib import Path
from zipfile import ZipFile

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import BaseDocTemplate, Frame, Image, KeepTogether, PageTemplate, Paragraph, Spacer, Table, TableStyle
from xml.sax.saxutils import escape

from . import docengine as DE
from . import docmeta as DM
from .calc import compute
from .money import fmt, fmt_qty
from .workflow import release_label

NAVY, ORANGE, INK = colors.HexColor("#1A3046"), colors.HexColor("#EF7E22"), colors.HexColor("#111111")
PALE, CREAM, EDGE = colors.HexColor("#F5F8FA"), colors.HexColor("#FDF1E5"), colors.HexColor("#293D50")
PAGE_W, PAGE_H = A4
MARGIN_X, TOP_FIRST, TOP_LATER, BOTTOM = 14 * mm, 46 * mm, 24 * mm, 25 * mm
CONTENT_W = PAGE_W - 2 * MARGIN_X
_FONTS = {}


def fonts():
    """(regular, bold): Calibri when Windows/Office provides it, else the bundled Bitstream Vera, else Helvetica."""
    if _FONTS:
        return _FONTS["r"], _FONTS["b"]
    cands = []
    for d in (os.environ.get("WINDIR", r"C:\Windows") + r"\Fonts", "/usr/share/fonts/truetype/crosextra", "/usr/share/fonts/truetype/carlito"):
        cands += [(Path(d) / "calibri.ttf", Path(d) / "calibrib.ttf", "Calibri"), (Path(d) / "Carlito-Regular.ttf", Path(d) / "Carlito-Bold.ttf", "Carlito")]
    try:
        import reportlab
        vd = Path(reportlab.__file__).parent / "fonts"
        cands.append((vd / "Vera.ttf", vd / "VeraBd.ttf", "Vera"))
    except Exception:
        pass
    for r, b, name in cands:
        if r.is_file() and b.is_file():
            try:
                pdfmetrics.registerFont(TTFont(name, str(r)))
                pdfmetrics.registerFont(TTFont(name + "-Bold", str(b)))
                _FONTS.update(r=name, b=name + "-Bold")
                return _FONTS["r"], _FONTS["b"]
            except Exception:
                continue
    _FONTS.update(r="Helvetica", b="Helvetica-Bold")
    return _FONTS["r"], _FONTS["b"]


def _media(asset=DE.ASSET):
    with ZipFile(asset) as z:
        return {n: z.read("word/media/" + n) for n in ("image1.jpg", "image2.png", "image3.jpg", "image4.jpg")}


class _Numbered(rl_canvas.Canvas):
    """Two-pass canvas so the footer can say PAGE x OF y."""
    def __init__(self, *a, footer_name="", **k):
        super().__init__(*a, **k)
        self._saved, self.footer_name = [], footer_name

    def showPage(self):
        self._saved.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._saved)
        for st in self._saved:
            self.__dict__.update(st)
            self._footer(total)
            super().showPage()
        super().save()

    def _footer(self, total):
        reg, bold = fonts()
        y = 14 * mm
        self.setStrokeColor(EDGE)
        self.setLineWidth(0.6)
        self.line(MARGIN_X, y + 8 * mm, PAGE_W - MARGIN_X, y + 8 * mm)
        self.setFillColor(INK)
        self.setFont(bold, 7.5)
        self.drawString(MARGIN_X, y + 4.2 * mm, ("MILAB SCIENTIFIC  /  " + self.footer_name.upper()) if self.footer_name else "MILAB SCIENTIFIC")
        self.drawCentredString(PAGE_W / 2 + 12 * mm, y + 4.2 * mm, "PAGE %d OF %d" % (self._pageNumber, total))
        self.setFont(bold, 7)
        self.drawCentredString(PAGE_W / 2, y + 0.8 * mm, "T: +9714 2588988   |   F: +9714 2588980   |   info@milabscientific.com")
        self.drawCentredString(PAGE_W / 2, y - 2.4 * mm, "P.O. 93328 Dubai, U.A.E   |   www.milabscientific.com")


def _styles():
    reg, bold = fonts()
    S = {}
    S["title"] = ParagraphStyle("t", fontName=bold, fontSize=22, leading=26, textColor=NAVY)
    S["body"] = ParagraphStyle("b", fontName=reg, fontSize=11, leading=12.6, textColor=INK)
    S["bold"] = ParagraphStyle("bb", parent=S["body"], fontName=bold)
    S["navy"] = ParagraphStyle("n", parent=S["bold"], textColor=NAVY)
    S["orange"] = ParagraphStyle("o", parent=S["bold"], textColor=ORANGE)
    S["head"] = ParagraphStyle("h", parent=S["bold"], textColor=colors.white, fontSize=9.5, leading=11.5, alignment=TA_CENTER)
    S["headl"] = ParagraphStyle("hl", parent=S["head"], alignment=0)
    S["c"] = ParagraphStyle("c", parent=S["bold"], alignment=TA_CENTER)
    S["cn"] = ParagraphStyle("cn", parent=S["navy"], alignment=TA_CENTER, fontSize=9.5, leading=11.5)
    S["co"] = ParagraphStyle("co", parent=S["orange"], alignment=TA_CENTER)
    S["r"] = ParagraphStyle("r", parent=S["navy"], alignment=TA_RIGHT)
    S["small"] = ParagraphStyle("s", parent=S["body"], fontSize=9.5, leading=11.5)
    return S


def _p(text, style):
    return Paragraph(escape(str(text)).replace("\n", "<br/>"), style)


def _desc(it, ln, S):
    out = []
    for text, st in DE._lines(it):
        out.append(_p(text, S["navy"] if st == "title" else S["bold"] if st in ("make", "bold") else S["body"]))
    if ln.get("discount"):
        out.append(_p(f"Discount {ln['discount'].normalize():f}% applied to list price AED {fmt(ln['list_price'])}", S["body"]))
    return out


def build(job, out_path, label=None, asset=DE.ASSET):
    """Write the customer PDF. `label` overrides the release label ('DRAFT' or '')."""
    label = release_label(job) if label is None else label
    calc = compute(job)
    meta = job["meta"]
    S = _styles()
    reg, bold = fonts()
    media = _media(asset)
    groups = {g["key"]: g for g in job.get("groups", [])}
    short = DM.footer_short(meta)
    num = (meta.get("number") or "").strip()

    def first_page(c, d):
        c.saveState()
        iw, ih = ImageReader(io.BytesIO(media["image4.jpg"])).getSize()
        h = PAGE_W * ih / iw
        c.drawImage(ImageReader(io.BytesIO(media["image4.jpg"])), 0, PAGE_H - h, width=PAGE_W, height=h, mask="auto")
        c.restoreState()

    def later_page(c, d):
        c.saveState()
        c.setFillColor(NAVY)
        c.setFont(bold, 9.5)
        c.drawString(MARGIN_X, PAGE_H - 14 * mm, "MiLAB")
        c.setFont(bold, 7.5)
        c.drawString(MARGIN_X + 11 * mm, PAGE_H - 14 * mm, "  SCIENTIFIC & LABORATORY EQUIPMENT TRADING L.L.C.")
        c.setFont(bold, 8.5)
        c.drawRightString(PAGE_W - MARGIN_X, PAGE_H - 14 * mm, "QUOTATION" + (" - " + label if label else ""))
        c.setStrokeColor(ORANGE)
        c.setLineWidth(1.4)
        c.line(MARGIN_X, PAGE_H - 16.5 * mm, PAGE_W - MARGIN_X, PAGE_H - 16.5 * mm)
        c.restoreState()

    out_path = Path(out_path)
    doc = BaseDocTemplate(str(out_path), pagesize=A4, leftMargin=MARGIN_X, rightMargin=MARGIN_X, topMargin=TOP_FIRST, bottomMargin=BOTTOM,
                          title=("DRAFT " if label else "") + "Quotation " + num, author="MILAB Scientific", creator="QuoteMaster")
    f1 = Frame(MARGIN_X, BOTTOM, CONTENT_W, PAGE_H - TOP_FIRST - BOTTOM, id="f1", leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    f2 = Frame(MARGIN_X, BOTTOM, CONTENT_W, PAGE_H - TOP_LATER - BOTTOM, id="f2", leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    doc.addPageTemplates([PageTemplate(id="first", frames=[f1], onPage=first_page, autoNextPageTemplate="later"),
                          PageTemplate(id="later", frames=[f2], onPage=later_page)])
    story = []
    # --- title
    story.append(Paragraph("QUOTATION" + (f' <font size="10" color="#EF7E22">&nbsp;-&nbsp; {escape(label)}</font>' if label else ""), S["title"]))
    story.append(Spacer(1, 2 * mm))
    # --- box
    left = [_p("PREPARED FOR", S["orange"]), _p(meta.get("customer") or "[CUSTOMER NAME TO BE CONFIRMED]", S["body"])]
    if meta.get("address"):
        left.append(_p(meta["address"], S["body"]))
    att = (meta.get("attention") or "").strip()
    if att:
        left.append(_p(att if att.lower().startswith("attn") else "Attn: " + att, S["bold"]))
    if (meta.get("details_order") or "number_first") == "legacy_date_first":
        right = [_p("QUOTE DETAILS", S["orange"]), _p("Date: " + (meta.get("date") or "[DATE PENDING]"), S["bold"]),
                 _p("Quotation No.: " + DM.display_number(meta), S["bold"])]
    else:
        right = [_p("QUOTE DETAILS", S["orange"]), _p(DM.display_number(meta), S["bold"]), _p("Date: " + (meta.get("date") or "[DATE PENDING]"), S["bold"])]
    if meta.get("rfq_ref"):
        right.append(_p("RFQ: " + meta["rfq_ref"], S["bold"]))
    right.append(_p("TRN: " + (meta.get("trn") or "[TO BE CONFIRMED]"), S["bold"]))
    box = Table([[left, right]], colWidths=[CONTENT_W / 2] * 2)
    box.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 1.1, INK), ("INNERGRID", (0, 0), (-1, -1), 1.1, INK), ("BACKGROUND", (0, 0), (-1, -1), PALE),
                             ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                             ("LEFTPADDING", (0, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7)]))
    story.append(box)
    story.append(Spacer(1, 2 * mm))
    if meta.get("subject") and meta.get("show_subject", "auto") != "no":
        story.append(_p(meta["subject"], S["navy"]))
    if meta.get("intro"):
        story.append(_p(meta["intro"], S["body"]))
        story.append(Spacer(1, 2 * mm))
    # --- schedule
    cols = DE.COLS_LONG_UOM if any(len((ln["item"].get("uom") or "").strip()) > 4 for ln in calc["lines"]) else DE.COLS
    tot = sum(cols)
    widths = [CONTENT_W * c / tot for c in cols]
    hdr = [DM.header_label(meta)] + list(DE.HEADERS[1:])
    rows = [[_p(h, S["headl"] if i == 3 else S["head"]) for i, h in enumerate(hdr)]]
    style = [("BACKGROUND", (0, 0), (-1, 0), NAVY), ("GRID", (0, 0), (-1, -1), 1.0, EDGE), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
             ("VALIGN", (3, 1), (3, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
             ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4), ("LINEABOVE", (0, 0), (-1, 0), 2.0, ORANGE)]
    cur = None
    for ln in calc["lines"]:
        it = ln["item"]
        g = it.get("group", "")
        if g and g != cur and g in groups:
            rows.append([_p(groups[g]["label"], S["navy"])] + [""] * 6)
            r = len(rows) - 1
            style += [("SPAN", (0, r), (-1, r)), ("BACKGROUND", (0, r), (-1, r), CREAM)]
        cur = g or cur
        st = ln["status"]
        no = it.get("display_no") or ("ALT" if ln["role"] == "alternative" else ln["id"])
        price = "FOC" if st == "foc" else fmt(ln["price"]) if ln["price"] is not None else ""
        amount = "" if st == "foc" else fmt(ln["amount"]) if ln["amount"] is not None else ""
        cat = [_p(c, S["cn"]) for c in DE._catalog_lines(it)] or [""]
        uom_sz = {24: 11, 20: 9.5, 17: 8}[DE._uom_sz(it.get("uom", ""))]
        rows.append([_p(no, S["co"]), Paragraph(escape(it.get("uom", "")), ParagraphStyle("u", parent=S["c"], fontSize=uom_sz, leading=uom_sz + 2)),
                     _p(fmt_qty(ln["qty"]) if ln["qty"] is not None else "", S["c"]), _desc(it, ln, S), cat, _p(price, S["c"]), _p(amount, S["c"])])
    # Let a specification longer than one frame continue on the next page.
    # Narrow headers need the full column width to keep UOM and QTY intact.
    for start, end in ((1, 2), (4, 4)):
        style.extend([("LEFTPADDING", (start, 0), (end, -1), 1), ("RIGHTPADDING", (start, 0), (end, -1), 1)])
    t = Table(rows, colWidths=widths, repeatRows=1, splitByRow=1, splitInRow=1)
    t.setStyle(TableStyle(style))
    story.append(t)
    # --- summary
    m, vat = calc["main"], calc["vat_rate"]
    vtxt = f"{vat.normalize():f}" if vat is not None else None
    story.append(Spacer(1, 1.8 * mm))
    vat_only = DM.totals_mode(meta) == "vat_note"
    sumblock = ([Paragraph(DM.vat_note(calc), ParagraphStyle("vn", parent=S["orange"], alignment=TA_CENTER, fontSize=11))] if vat_only else
                [Paragraph(("%02d  /  " % (len(groups) + 1) if groups else "") + "COMMERCIAL SUMMARY", S["orange"]), Spacer(1, 1.5 * mm)])
    srows = [[_p("Subtotal (AED)", S["navy"]), _p(fmt(m["subtotal"]) or "Pending", S["r"])],
             [_p(f"VAT ({vtxt}%)" if vtxt is not None else "VAT (rate pending)", S["navy"]), _p(fmt(m["vat"]) or "Pending", S["r"])],
             [_p("Total including VAT (AED)", S["head"] if False else ParagraphStyle("tw", parent=S["bold"], textColor=colors.white)),
              _p(fmt(m["total"]) or "Pending", ParagraphStyle("tr", parent=S["r"], textColor=colors.white))]]
    st_ = Table(srows, colWidths=[CONTENT_W / 2] * 2)
    st_.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 1.1, INK), ("INNERGRID", (0, 0), (-1, -1), 1.1, INK), ("BACKGROUND", (0, 0), (0, -1), PALE),
                             ("BACKGROUND", (0, 2), (-1, 2), NAVY), ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                             ("LEFTPADDING", (0, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7)]))
    if not vat_only:
        sumblock.append(st_)
    if calc["alternatives"]:
        sumblock += [Spacer(1, 1.5 * mm), _p("This summary reflects the MAIN OFFER only. " + ("The alternative offer is" if len(calc["alternatives"]) == 1 else "Alternative offers are")
                                              + " priced separately and " + ("is" if len(calc["alternatives"]) == 1 else "are") + " not included in these totals.", S["small"])]
    story.append(KeepTogether(sumblock))
    # --- terms
    terms = [("SUPPLIER / MANUFACTURER", meta.get("supplier")), ("DELIVERY", meta.get("delivery")), ("SHELF LIFE", meta.get("shelf_life")),
             ("WARRANTY", meta.get("warranty")), ("PAYMENT", meta.get("payment")), ("VALIDITY", meta.get("validity")),
             ("FREIGHT / SHIPPING", meta.get("freight")), ("COUNTRY OF ORIGIN", meta.get("origin"))]
    trows = [[_p(lab, S["navy"]), _p(val or "To be confirmed", S["bold"])] for lab, val in terms if val or lab in ("DELIVERY", "PAYMENT", "VALIDITY")]
    tt = Table(trows, colWidths=[CONTENT_W / 2] * 2)
    tt.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 1.1, INK), ("INNERGRID", (0, 0), (-1, -1), 1.1, INK), ("BACKGROUND", (0, 0), (0, -1), PALE),
                            ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 2), ("LEFTPADDING", (0, 0), (-1, -1), 7)]))
    story.append(Spacer(1, 1.8 * mm))
    story.append(KeepTogether([Paragraph("COMMERCIAL TERMS", S["orange"]), Spacer(1, 1.5 * mm), tt]))
    # --- closing, signature and logos (kept together: the signature never sits alone on a page, logos always follow it)
    logos = Table([[Image(io.BytesIO(media["image1.jpg"]), width=38 * mm, height=38 * mm * 58 / 336),
                    Image(io.BytesIO(media["image2.png"]), width=30 * mm, height=30 * mm * 51 / 223),
                    Image(io.BytesIO(media["image3.jpg"]), width=11 * mm, height=11 * mm * 236 / 247)]], colWidths=[46 * mm, 38 * mm, 18 * mm], hAlign="LEFT")
    logos.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    story.append(KeepTogether([Spacer(1, 2 * mm), _p("We trust you will find our offer of interest and look forward to receiving your order.", S["body"]),
                               _p("Kind regards,", S["body"]), Spacer(1, 1 * mm), _p(meta.get("sign_name") or "", S["navy"]),
                               _p(meta.get("sign_detail") or "", S["orange"]), Spacer(1, 1.8 * mm), logos]))
    doc.build(story, canvasmaker=lambda *a, **k: _Numbered(*a, footer_name=short, **k))
    return out_path
