"""Editable Excel quotation (V2.4.0) from the same validated quotation record as the Word and PDF files.

Quantity x unit price, discounts, line totals, subtotal, VAT and grand total are WORKING FORMULAS (the operator can change a price and
every total follows). The cached values are also validated by the tests against qm.calc. Printing: A4, fit to one page wide, headings
repeat on every page, footer with page numbers. Internal data (cost, margin, notes) is never written."""
import io
import re
from pathlib import Path

from openpyxl import Workbook
from openpyxl.drawing.image import Image as XLImage
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from . import docengine as DE
from . import docmeta as DM
from .calc import compute
from .money import fmt_qty
from .workflow import release_label

NAVY, ORANGE = "1A3046", "EF7E22"
THICK = Side(style="thin", color="293D50")
BOX = Border(left=THICK, right=THICK, top=THICK, bottom=THICK)
HEAD_FILL, PALE, CREAM = PatternFill("solid", fgColor=NAVY), PatternFill("solid", fgColor="F5F8FA"), PatternFill("solid", fgColor="FDF1E5")
COLS = ("RFQ NO.", "UOM", "QTY", "DESCRIPTION / TECHNICAL DETAILS", "CATALOGUE REFERENCE", "LIST PRICE (AED)", "DISCOUNT %", "UNIT PRICE (AED)", "AMOUNT (AED)", "OFFER")
WIDTHS = (9, 9, 8, 58, 22, 16, 12, 16, 16, 9)
MONEY = '#,##0.00'


def _num(d):
    return float(d) if d is not None else None


def build(job, out_path, label=None):
    label = release_label(job) if label is None else label
    calc = compute(job)
    meta = job["meta"]
    wb = Workbook()
    ws = wb.active
    ws.title = "Quotation"
    for i, w in enumerate(WIDTHS, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.column_dimensions["J"].hidden = True                         # helper column: main / alternative
    ws.sheet_view.showGridLines = False
    ws.sheet_view.zoomScale = 90
    r = 1
    ws.cell(r, 1, "MILAB SCIENTIFIC & LABORATORY EQUIPMENT TRADING L.L.C.").font = Font(name="Calibri", size=12, bold=True, color=NAVY)
    r += 1
    c = ws.cell(r, 1, "QUOTATION" + (f"  -  {label}" if label else ""))
    c.font = Font(name="Calibri", size=26, bold=True, color=NAVY)
    ws.row_dimensions[r].height = 36
    r += 2
    # --- prepared for / details
    left = ["PREPARED FOR", meta.get("customer") or "[CUSTOMER NAME TO BE CONFIRMED]"]
    if meta.get("address"):
        left.append(meta["address"])
    att = (meta.get("attention") or "").strip()
    if att:
        left.append(att if att.lower().startswith("attn") else "Attn: " + att)
    if (meta.get("details_order") or "number_first") == "legacy_date_first":
        right = ["QUOTE DETAILS", "Date: " + (meta.get("date") or "[DATE PENDING]"), "Quotation No.: " + DM.display_number(meta)]
    else:
        right = ["QUOTE DETAILS", DM.display_number(meta), "Date: " + (meta.get("date") or "[DATE PENDING]")]
    if meta.get("rfq_ref"):
        right.append("RFQ: " + meta["rfq_ref"])
    right.append("TRN: " + (meta.get("trn") or "[TO BE CONFIRMED]"))
    top = r
    for i in range(max(len(left), len(right))):
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=4)
        ws.merge_cells(start_row=r, start_column=5, end_row=r, end_column=9)
        a, b = ws.cell(r, 1, left[i] if i < len(left) else ""), ws.cell(r, 5, right[i] if i < len(right) else "")
        for cell, txt in ((a, left[i] if i < len(left) else ""), (b, right[i] if i < len(right) else "")):
            cell.font = Font(name="Calibri", size=11, bold=(i == 0 or cell is b or txt.startswith("Attn")), color=ORANGE if i == 0 else "000000")
            cell.alignment = Alignment(wrap_text=True, vertical="top")
        for col in range(1, 10):
            ws.cell(r, col).fill = PALE
        if i == 1 and meta.get("address") is not None and len(left[1]) > 60:
            ws.row_dimensions[r].height = 30
        r += 1
    for rr in range(top, r):
        for col in range(1, 10):
            ws.cell(rr, col).border = Border(left=THICK if col in (1, 5) else None, right=THICK if col in (4, 9) else None,
                                            top=THICK if rr == top else None, bottom=THICK if rr == r - 1 else None)
    r += 1
    if meta.get("intro"):
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=9)
        ws.cell(r, 1, meta["intro"]).font = Font(name="Calibri", size=11)
        r += 1
    r += 1
    # --- schedule
    hdr = r
    for i, h in enumerate(COLS, 1):
        c = ws.cell(r, i, DM.header_label(meta) if i == 1 else h)
        c.font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
        c.fill = HEAD_FILL
        c.border = BOX
        c.alignment = Alignment(horizontal="left" if i == 4 else "center", vertical="center", wrap_text=True)
    ws.row_dimensions[r].height = 32
    first = r + 1
    r += 1
    groups = {g["key"]: g for g in job.get("groups", [])}
    cur = None
    for ln in calc["lines"]:
        it = ln["item"]
        g = it.get("group", "")
        if g and g != cur and g in groups:
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=9)
            c = ws.cell(r, 1, groups[g]["label"])
            c.font = Font(name="Calibri", size=11, bold=True, color=NAVY)
            for col in range(1, 10):
                ws.cell(r, col).fill = CREAM
                ws.cell(r, col).border = BOX
            r += 1
        cur = g or cur
        st = ln["status"]
        lines = [t for t, _ in DE._lines(it)]
        if ln.get("discount"):
            lines.append(f"Discount {ln['discount'].normalize():f}% applied to list price")
        no = it.get("display_no") or ("ALT" if ln["role"] == "alternative" else ln["id"])
        vals = [no, it.get("uom", ""), _num(ln["qty"]), "\n".join(lines), "\n".join(DE._catalog_lines(it)), None, None, None, None, "alt" if ln["role"] == "alternative" else "main"]
        for i, v in enumerate(vals, 1):
            c = ws.cell(r, i, v)
            c.border = BOX
            c.font = Font(name="Calibri", size=11, bold=i in (1, 2, 3, 5, 6, 7, 8, 9), color=ORANGE if i == 1 else NAVY if i == 5 else "000000")
            c.alignment = Alignment(horizontal="left" if i == 4 else "center", vertical="top" if i == 4 else "center", wrap_text=True)
        ws.cell(r, 3).number_format = "#,##0.####"
        if st == "priced":
            ws.cell(r, 6, _num(ln["list_price"])).number_format = MONEY
            if ln.get("discount"):
                ws.cell(r, 7, _num(ln["discount"])).number_format = "0.##"
            ws.cell(r, 8, f"=ROUND(F{r}*(1-N(G{r})/100),2)").number_format = MONEY
            ws.cell(r, 9, f"=ROUND(C{r}*H{r},2)").number_format = MONEY
        elif st == "foc":
            ws.cell(r, 8, "FOC")
            ws.cell(r, 9, 0).number_format = MONEY
        n_lines = sum(max(1, -(-len(t) // 62)) for t in lines)
        ws.row_dimensions[r].height = max(30, 15 * n_lines + 6)
        r += 1
    last = r - 1
    r += 1
    # --- summary
    ws.cell(r, 1, "COMMERCIAL SUMMARY").font = Font(name="Calibri", size=11, bold=True, color=ORANGE)
    r += 1
    vat = calc["vat_rate"]
    complete = calc["main"]["complete"]
    sub_r = r
    labels = ["Subtotal (AED)", f"VAT ({vat.normalize():f}%)" if vat is not None else "VAT (rate pending)", "Total including VAT (AED)"]
    ws.cell(r + 3, 1, "VAT rate %").font = Font(name="Calibri", size=9, color="666666")
    ws.cell(r + 3, 3, _num(vat) if vat is not None else None).font = Font(name="Calibri", size=9, color="666666")
    for i, lab in enumerate(labels):
        rr = r + i
        ws.merge_cells(start_row=rr, start_column=1, end_row=rr, end_column=7)
        ws.cell(rr, 1, lab).font = Font(name="Calibri", size=11, bold=True, color="FFFFFF" if i == 2 else NAVY)
        ws.merge_cells(start_row=rr, start_column=8, end_row=rr, end_column=9)
        for col in range(1, 10):
            ws.cell(rr, col).border = BOX
            ws.cell(rr, col).fill = PatternFill("solid", fgColor=NAVY) if i == 2 else PALE if col <= 7 else PatternFill()
        v = ws.cell(rr, 8)
        v.font = Font(name="Calibri", size=11, bold=True, color="FFFFFF" if i == 2 else NAVY)
        v.alignment = Alignment(horizontal="right")
        v.number_format = MONEY
    if complete:
        ws.cell(sub_r, 8, f'=ROUND(SUMIF($J${first}:$J${last},"main",$I${first}:$I${last}),2)')
        if vat is not None:
            ws.cell(sub_r + 1, 8, f"=ROUND(H{sub_r}*$C${sub_r + 3}/100,2)")
            ws.cell(sub_r + 2, 8, f"=H{sub_r}+H{sub_r + 1}")
        else:
            ws.cell(sub_r + 1, 8, "Pending")
            ws.cell(sub_r + 2, 8, "Pending")
    else:
        for i in range(3):
            ws.cell(sub_r + i, 8, "Pending")
    r += 4
    if calc["alternatives"]:
        ws.cell(r, 1, "This summary reflects the MAIN OFFER only. Alternative offers are priced separately and are not included in these totals.").font = Font(name="Calibri", size=9)
        r += 1
    r += 1
    # --- terms
    ws.cell(r, 1, "COMMERCIAL TERMS").font = Font(name="Calibri", size=11, bold=True, color=ORANGE)
    r += 1
    terms = [("SUPPLIER / MANUFACTURER", meta.get("supplier")), ("DELIVERY", meta.get("delivery")), ("SHELF LIFE", meta.get("shelf_life")), ("WARRANTY", meta.get("warranty")),
             ("PAYMENT", meta.get("payment")), ("VALIDITY", meta.get("validity")), ("FREIGHT / SHIPPING", meta.get("freight")), ("COUNTRY OF ORIGIN", meta.get("origin"))]
    for lab, val in terms:
        if val or lab in ("DELIVERY", "PAYMENT", "VALIDITY"):
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=4)
            ws.merge_cells(start_row=r, start_column=5, end_row=r, end_column=9)
            ws.cell(r, 1, lab).font = Font(name="Calibri", size=11, bold=True, color=NAVY)
            ws.cell(r, 5, val or "To be confirmed").font = Font(name="Calibri", size=11, bold=True)
            for col in range(1, 10):
                ws.cell(r, col).border = BOX
                if col <= 4:
                    ws.cell(r, col).fill = PALE
            r += 1
    r += 1
    ws.cell(r, 1, "We trust you will find our offer of interest and look forward to receiving your order.").font = Font(name="Calibri", size=11)
    ws.cell(r + 1, 1, "Kind regards,").font = Font(name="Calibri", size=11)
    ws.cell(r + 2, 1, meta.get("sign_name") or "").font = Font(name="Calibri", size=11, bold=True, color=NAVY)
    ws.cell(r + 3, 1, meta.get("sign_detail") or "").font = Font(name="Calibri", size=11, bold=True, color=ORANGE)
    end = r + 3
    # --- print setup
    short = DM.footer_short(meta)
    num = (meta.get("number") or "").strip()
    ws.print_area = f"A1:I{end}"
    ws.print_title_rows = f"{hdr}:{hdr}"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.orientation = "portrait"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_margins.left = ws.page_margins.right = 0.4
    ws.page_margins.top, ws.page_margins.bottom = 0.5, 0.7
    ws.oddFooter.left.text = ("MILAB SCIENTIFIC  /  " + short.upper()) if short else "MILAB SCIENTIFIC"
    ws.oddFooter.center.text = "Page &P of &N"
    ws.oddFooter.right.text = "info@milabscientific.com | www.milabscientific.com"
    ws.oddFooter.left.size = ws.oddFooter.center.size = ws.oddFooter.right.size = 8
    wb.calculation.fullCalcOnLoad = True
    wb.properties.title = ("DRAFT " if label else "") + "Quotation " + num
    wb.properties.creator = "MILAB Scientific"
    out_path = Path(out_path)
    wb.save(out_path)
    return out_path
