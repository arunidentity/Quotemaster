"""Data Center overview (V2.4.0): what is loaded, how fresh it is, what is wrong with it. Read-only; counts only (no customer data)."""
from datetime import date, datetime

from . import datacenter as dc

STOCK_STALE_DAYS = 45


def _n(db, sql, *a):
    return db.execute(sql, a).fetchone()[0] or 0


def overview(db, today=None):
    today = today or date.today()
    out = {"datasets": [], "warnings": [], "counts": {}}
    for key, p in dc.PROFILES.items():
        if p.derived:
            continue
        b = db.execute("SELECT * FROM import_batches WHERE source_type=? AND status='committed' ORDER BY COALESCE(snapshot_asof,''), id DESC LIMIT 1", (key,)).fetchone()
        n = _n(db, f"SELECT COUNT(*) FROM {p.table} WHERE batch_id IN (SELECT id FROM import_batches WHERE source_type=? AND status='committed')", key) if b else 0
        row = {"profile": key, "label": p.label, "rows": n, "last_import": b["imported_at"][:10] if b else None, "snapshot_asof": b["snapshot_asof"] if b else None,
               "file": b["filename"] if b else None, "rejected": b["rows_error"] if b else 0, "duplicates": b["rows_dup"] if b else 0}
        out["datasets"].append(row)
    c = out["counts"]
    c["customers_existing"] = _n(db, "SELECT COUNT(*) FROM customers WHERE status='active' AND customer_type='existing'")
    c["customers_prospect"] = _n(db, "SELECT COUNT(*) FROM customers WHERE status='active' AND customer_type='prospect'")
    c["customers_manual"] = _n(db, "SELECT COUNT(*) FROM customers WHERE status='active' AND customer_type='manual'")
    c["contacts"] = _n(db, "SELECT COUNT(*) FROM customer_contacts WHERE status='active'")
    c["review_open"] = _n(db, "SELECT COUNT(*) FROM customer_review WHERE status='open'")
    st = db.execute("SELECT id, snapshot_asof FROM import_batches WHERE kind='stock' AND status='committed' ORDER BY COALESCE(snapshot_asof,'') DESC, id DESC LIMIT 1").fetchone()
    if st:
        c["inventory_items"] = _n(db, "SELECT COUNT(*) FROM stock_items WHERE batch_id=?", st["id"])
        c["inventory_positive"] = _n(db, "SELECT COUNT(*) FROM stock_items WHERE batch_id=? AND CAST(qty_on_hand AS REAL)>0", st["id"])
        c["inventory_no_catalogue"] = _n(db, "SELECT COUNT(*) FROM stock_items WHERE batch_id=? AND (sku IS NULL OR sku='')", st["id"])
        c["inventory_snapshot"] = st["snapshot_asof"]
        try:
            age = (today - datetime.strptime(st["snapshot_asof"][:10], "%Y-%m-%d").date()).days
            c["inventory_age_days"] = age
            if age > STOCK_STALE_DAYS:
                out["warnings"].append(f"Inventory snapshot is {age} days old: import the latest stock file before quoting.")
        except (TypeError, ValueError):
            out["warnings"].append("Inventory snapshot has no valid as-of date.")
    else:
        out["warnings"].append("No inventory snapshot imported: every line will show 'no stock data'.")
    c["sales_lines"] = _n(db, "SELECT COUNT(*) FROM invoice_history WHERE batch_id IN (SELECT id FROM import_batches WHERE status='committed' AND source_type='invoice_items')")
    c["sales_last_date"] = db.execute("SELECT MAX(invoice_date) FROM invoice_history WHERE batch_id IN (SELECT id FROM import_batches WHERE status='committed' AND source_type='invoice_items')").fetchone()[0]
    c["price_list_items"] = _n(db, "SELECT COUNT(*) FROM price_list_items WHERE batch_id IN (SELECT id FROM import_batches WHERE status='committed')")
    c["price_list_manufacturers"] = _n(db, "SELECT COUNT(DISTINCT manufacturer) FROM price_list_items WHERE batch_id IN (SELECT id FROM import_batches WHERE status='committed')")
    c["rejected_rows"] = _n(db, "SELECT COUNT(*) FROM import_errors WHERE batch_id IN (SELECT id FROM import_batches WHERE status='committed')")
    if not c["price_list_items"]:
        out["warnings"].append("No manufacturer price lists imported: no supplier list/net price evidence is available.")
    out["warnings"].append("Verified landed costs are not loaded: gross profit stays 'unverifiable' until cost evidence is supplied.")
    if c["review_open"]:
        out["warnings"].append(f"{c['review_open']} possible duplicate customer pair(s) await your decision (Customers > Review).")
    return out


def render(ov):
    L = ["DATA CENTER OVERVIEW", ""]
    for d in ov["datasets"]:
        L.append(f"{d['label']}: {d['rows']:,} rows" + (f" | last import {d['last_import']}" if d["last_import"] else " | not imported") + (f" | as of {d['snapshot_asof']}" if d["snapshot_asof"] else ""))
    L.append("")
    L += [f"{k}: {v}" for k, v in ov["counts"].items()]
    L.append("")
    L += ["WARNING: " + w for w in ov["warnings"]]
    return "\n".join(L)
