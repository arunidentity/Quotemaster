"""Searchable sales history over the invoice lines already imported through the Data Center (V2.4.0). INTERNAL.

Only actual invoice lines are searched (invoice_history). Churned-customer and dropped-item reports are derived views and are never
loaded as transactions. Statistics use COMPARABLE lines only: same unit kind, AED, not a credit note / return, with a rate."""
import re
from datetime import date
from decimal import Decimal as D
from statistics import median

from . import customers as C, uom, specs

ACTIVE = "t.batch_id IN (SELECT id FROM import_batches WHERE status='committed' AND source_type='invoice_items')"


def _num(x):
    try:
        return D(str(x)) if x not in (None, "") else None
    except Exception:
        return None


def search(db, text="", customer="", invoice_no="", date_from="", date_to="", uom_text="", code="", min_qty=None, max_qty=None, min_rate=None, max_rate=None,
           limit=500):
    """Every word typed must be found in the item description (any order, partial words). Customer search also finds approved aliases.
    -> list of dict rows, newest first."""
    where, args = [ACTIVE], []
    for tok in [t for t in re.split(r"\s+", (text or "").strip().casefold()) if t]:
        where.append("LOWER(t.product) LIKE ?")
        args.append(f"%{tok}%")
    if code:
        where.append("(LOWER(t.code)=? OR t.product_key IN (SELECT norm_key FROM product_identity WHERE status='approved' AND LOWER(catalogue_code)=?) OR LOWER(t.product) LIKE ?)")
        args += [code.casefold(), code.casefold(), f"%{code.casefold()}%"]
    if customer:
        from .priceintel import customer_keys
        keys = customer_keys(db, customer)
        names = [r["customer"] for r in db.execute(f"SELECT DISTINCT t.customer FROM invoice_history t WHERE {ACTIVE}") if C.name_key(r["customer"] or "") in keys]
        if names:
            where.append("t.customer IN (%s)" % ",".join("?" * len(names)))
            args += names
        else:
            where.append("LOWER(t.customer) LIKE ?")
            args.append(f"%{customer.strip().casefold()}%")
    if invoice_no:
        where.append("LOWER(t.invoice_no) LIKE ?")
        args.append(f"%{invoice_no.strip().casefold()}%")
    if date_from:
        where.append("t.invoice_date>=?")
        args.append(date_from)
    if date_to:
        where.append("t.invoice_date<=?")
        args.append(date_to)
    if uom_text:
        where.append("LOWER(t.uom)=?")
        args.append(uom_text.strip().casefold())
    sql = f"SELECT t.* FROM invoice_history t WHERE {' AND '.join(where)} ORDER BY t.invoice_date DESC, t.id DESC"
    out = []
    for r in db.execute(sql, args):
        q, p = _num(r["qty"]), _num(r["unit_price"])
        if (min_qty is not None and (q is None or q < D(str(min_qty)))) or (max_qty is not None and (q is None or q > D(str(max_qty)))):
            continue
        if (min_rate is not None and (p is None or p < D(str(min_rate)))) or (max_rate is not None and (p is None or p > D(str(max_rate)))):
            continue
        out.append(dict(r))
        if limit and len(out) >= limit:
            break
    return out


def stats(rows, req_uom=""):
    """last / min / max / median over COMPARABLE lines (same unit kind as req_uom, or the dominant unit when none is given)."""
    comp = [r for r in rows if not r.get("is_credit_note") and _num(r["unit_price"]) is not None and (r.get("currency") or "AED").upper() == "AED" and (r.get("uom") or "").strip()]
    if not comp:
        return {"n": 0, "lines": len(rows), "note": "no comparable lines (unit blank, not AED, returns, or no rate)"}
    kind = uom.unit_kind(req_uom) if req_uom else None
    if kind is None:
        counts = {}
        for r in comp:
            counts[uom.unit_kind(r["uom"])] = counts.get(uom.unit_kind(r["uom"]), 0) + 1
        kind = max(counts, key=counts.get)
    comp = [r for r in comp if uom.unit_kind(r["uom"]) == kind]
    pr = [_num(r["unit_price"]) for r in comp]
    months = {(r["invoice_date"] or "")[:7] for r in comp}
    return {"n": len(comp), "lines": len(rows), "unit_kind": kind, "last": pr[0], "last_date": comp[0]["invoice_date"], "min": min(pr), "max": max(pr),
            "median": D(str(median(pr))).quantize(D("0.01")), "customers": len({r["customer"] for r in comp}), "active_months": len(months),
            "first_date": comp[-1]["invoice_date"], "excluded_other_units": len(rows) - len(comp)}


def customer_summary(db, customer, limit=10):
    """What this customer bought most (by lines), last invoice date, value. Uses master name + aliases."""
    rows = search(db, customer=customer, limit=0)
    items = {}
    for r in rows:
        k = r["product_key"] or (r["product"] or "")[:60]
        e = items.setdefault(k, {"product": r["product"], "lines": 0, "last_date": r["invoice_date"], "last_rate": r["unit_price"], "uom": r["uom"]})
        e["lines"] += 1
    top = sorted(items.values(), key=lambda e: -e["lines"])[:limit]
    return {"lines": len(rows), "last_invoice": rows[0]["invoice_date"] if rows else None, "top_products": top}
