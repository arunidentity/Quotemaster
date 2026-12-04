"""Local MILAB setup pack: customers plus a dated physical inventory snapshot."""
import io
import json
from contextlib import closing
from datetime import date
from pathlib import Path
from zipfile import ZipFile

from . import datacenter, db as qdb, maintenance, seed

PACK = "MILAB-QuoteMaster-Data.zip"
DATE = "2026-10-31"
MAX_BYTES = 16_000_000


def _read(z, name):
    if z.getinfo(name).file_size > MAX_BYTES:
        raise ValueError("Data pack is too large.")
    return z.read(name)


def install(path, db_path):
    import csv
    with ZipFile(path) as z:
        if sorted(z.namelist()) != ["customers_seed.json", "manifest.json", "stock.csv"]:
            raise ValueError("Not a QuoteMaster MILAB data pack.")
        meta = json.loads(_read(z, "manifest.json"))
        if meta.get("format") != "QuoteMaster-MILAB-1":
            raise ValueError("Unsupported MILAB data pack.")
        asof = date.fromisoformat(meta["stock_asof"]).isoformat()
        rows = list(csv.reader(io.StringIO(_read(z, "stock.csv").decode("utf-8"))))
        cust = _read(z, "customers_seed.json")
    if not rows or rows[0] != ["Description", "Catalogue No", "Closing Qty", "Unit"]:
        raise ValueError("Invalid stock data columns.")
    pv = datacenter.preview("inventory_movement", Path("Stock List Oct2026.xlsx"), sheet="Stock Group Summary",
                            header_row=1, rows=rows, mapping={"description": 0, "sku": 1, "qty_on_hand": 2, "uom": 3})
    if not pv["ok"] or not pv["valid"] or pv["errors"] or len(pv["valid"]) != meta["stock_rows"]:
        raise ValueError("The stock pack did not pass validation.")
    from tempfile import TemporaryDirectory
    with TemporaryDirectory() as tmp, closing(qdb.connect(db_path)) as conn:
        p = Path(tmp) / "customers_seed.json"
        p.write_bytes(cust)
        doc = seed.load(p)
        if doc["count"] != len(doc["customers"]) or doc["count"] != meta["customer_rows"] or not doc["count"]:
            raise ValueError("The customer pack did not pass validation.")
        # The existing date wins, including a same-date report the operator already imported.
        newest = conn.execute("SELECT snapshot_asof FROM import_batches WHERE kind='stock' AND status='committed' ORDER BY snapshot_asof DESC,id DESC LIMIT 1").fetchone()
        add_stock = not newest or (newest["snapshot_asof"] or "") < asof
        if add_stock or doc["sha256"] not in seed.applied_hashes(conn):
            maintenance.backup_now("auto-pre-milab-pack", db_path)
        customers = seed.apply(conn, p)
        if add_stock:
            datacenter.commit(conn, pv, snapshot_asof=asof, currency="UNKNOWN", backup=False, actor="MILAB data pack",
                              note="Dated physical book stock only. Catalogue codes added only on unambiguous exact-description matches. Reservations are not supplied.")
        return {"customers_added": customers["added"], "stock_rows_added": len(pv["valid"]) if add_stock else 0, "stock_asof": asof}


def search_stock(conn, query, limit=40):
    """Search the newest dated snapshot. No implicit substring wildcard from what the user types."""
    from .recommend import _latest_batch
    b = _latest_batch(conn)
    q = " ".join(query.casefold().split())
    if not b or len(q) < 2:
        return (b["snapshot_asof"] if b else None), []
    def like(s):
        return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    tokens = q.split()[:8]
    pred = " AND ".join(["LOWER(COALESCE(sku,'')||' '||COALESCE(alt_code,'')||' '||COALESCE(description,'')) LIKE ? ESCAPE '\\'"] * len(tokens))
    sql = """SELECT sku, manufacturer, description, uom, qty_on_hand FROM stock_items WHERE batch_id=? AND (""" + pred + """)
             ORDER BY CASE WHEN LOWER(sku)=? THEN 0 WHEN LOWER(alt_code)=? THEN 1
                           WHEN LOWER(sku) LIKE ? ESCAPE '\\' THEN 2 ELSE 3 END,
                      CASE WHEN CAST(qty_on_hand AS REAL)>0 THEN 0 ELSE 1 END, description, id LIMIT ?"""
    rows = conn.execute(sql, [b["id"], *("%" + like(t) + "%" for t in tokens), q, q, like(q) + "%", limit])
    return b["snapshot_asof"], [dict(r) for r in rows]
