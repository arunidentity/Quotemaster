"""QuoteMaster 2.6.0 - UPDATE BUSINESS DATABASE engine: recognises Tally / MI report files and loads them through the validated Data Center.

Recognition is by file name + worksheet name + column detection (datacenter.guess_profile). A recognised format needs no configuration.
Snapshot reports need an as-of date: taken from the file name when it carries a month ('Oct26', 'Oct2026', '20261125'), otherwise from the
file's modified date - and the result says which, so the operator can correct it. Nothing is ever imported silently with a guessed currency:
the caller passes the currency.
"""
import re
from datetime import date, datetime
from pathlib import Path

from . import datacenter as D

RULES = [   # (file-name regex, preferred sheet regex or None, profile key, label)
    (r"item_wise_sales|invoice_items", r"invoice items", "invoice_items", "Item-wise sales (invoices)"),
    (r"sales_2026_ytd|sales.*_mi", r"sales ytd", "sales_mi", "Sales and cost analytics (MI)"),
    (r"customer_list", None, "customer_list", "Customer list (Tally address book)"),
    (r"stock_list", None, "stock_summary", "Stock list (valuation snapshot)"),
    (r"inventory_movement", r"^export", "inventory_movement", "Item-wise inventory movement"),
    (r"pending_pos?\b|pending_po", r"^export", "pending_po", "Pending purchase orders"),
    (r"due_customer|payment_summary", r"^export", "ar_due", "Customer payments due"),
    (r"by_customer", None, "customer_rollup", "Invoiced value by customer by year"),
    (r"by_supplier", None, "supplier_rollup", "Invoiced value by supplier by year"),
]
REFUSE = re.compile(r"dropped_items|churned_customers", re.I)
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def asof_from_name(name, mtime=None):
    n = name.lower()
    m = re.search(r"(20\d{2})(\d{2})(\d{2})", n)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat(), "file name (full date)"
        except ValueError:
            pass
    m = re.search(r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[_ -]?(20)?(\d{2})\b", n)
    if m:
        import calendar
        y = 2000 + int(m.group(3))
        mo = MONTHS[m.group(1)]
        return date(y, mo, calendar.monthrange(y, mo)[1]).isoformat(), "file name month (end of month assumed)"
    if mtime:
        return datetime.fromtimestamp(mtime).date().isoformat(), "file modified date (no date in the name)"
    return None, "unknown"


def recognise(path):
    """-> list of dict(profile, sheet, label) for each sheet worth loading; [] if refused/unknown."""
    p = Path(path)
    n = re.sub(r"^[0-9a-f]{8}-", "", p.name).lower()
    if p.suffix.lower() not in (".xlsx", ".xlsm", ".csv"):
        return []
    if REFUSE.search(n):
        return [{"refused": True, "reason": "derived report: repeats sales already imported (QuoteMaster refuses it to prevent double counting)"}]
    for rx, sheet_rx, prof, label in RULES:
        if re.search(rx, n):
            sheets = [s["name"] for s in D.list_sheets(p)]
            pick = [s for s in sheets if sheet_rx and re.search(sheet_rx, s.strip(), re.I)] or (sheets[:1] if not sheet_rx else [])
            return [{"profile": prof, "sheet": s, "label": label} for s in pick]
    return []


def load(db, path, currency, actor="operator", supersede=True, backup=False, log=None, asof_override=None):
    """Recognise and import one file. Returns list of per-sheet result dicts (never raises for a single bad sheet)."""
    out = []
    p = Path(path)
    st = p.stat()
    for rec in recognise(p):
        if rec.get("refused"):
            out.append({"file": p.name, "status": "refused", "reason": rec["reason"]})
            continue
        prof = D.PROFILES[rec["profile"]]
        asof, basis = (None, "")
        if prof.snapshot:
            asof, basis = asof_from_name(re.sub(r"^[0-9a-f]{8}-", "", p.name), st.st_mtime)
            if asof_override:                                   # the operator confirmed this date in the activation preview
                asof, basis = asof_override, "confirmed by the operator"
        try:
            pv = D.preview(rec["profile"], p, sheet=rec["sheet"], db=db)
            if not pv.get("ok"):
                out.append({"file": p.name, "sheet": rec["sheet"], "profile": rec["profile"], "status": "not_ok", "reason": pv.get("fatal")})
                continue
            if pv.get("same_file_batches"):
                out.append({"file": p.name, "sheet": rec["sheet"], "profile": rec["profile"], "status": "already_imported", "batch": pv["same_file_batches"][0]["id"]})
                continue
            bid = D.commit(db, pv, snapshot_asof=asof, currency=currency, note=f"{rec['label']}; as-of basis: {basis}", actor=actor, supersede=supersede, backup=backup)
            out.append({"file": p.name, "sheet": rec["sheet"], "profile": rec["profile"], "status": "imported", "batch": bid, "valid": len(pv["valid"]),
                        "errors": len(pv["errors"]), "dups_in_file": len(pv["dup_in_file"]), "asof": asof, "asof_basis": basis, "date_range": pv.get("date_range"),
                        "control": pv.get("control")})
        except Exception as e:
            out.append({"file": p.name, "sheet": rec["sheet"], "profile": rec["profile"], "status": "error", "reason": f"{type(e).__name__}: {e}"})
    return out
