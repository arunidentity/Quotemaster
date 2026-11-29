"""Import a folder of Tally-style workbooks (synthetic or authorised real data) into a scratch database and write the
reconciliation report. Developer/CI tool - the app itself does all of this from the Data Center screen.
usage: python tools/run_reconciliation.py DIR OUT.md [--label SYNTHETIC]"""
import sys, tempfile, argparse
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from qm import db as qdb, datacenter as dc, finance

PLAN = [("*Inventory*Movement*", "inventory_movement", "2026-11-27"), ("*Sales_Data*", "invoice_items", None), ("*Stock_List*", "stock_summary", "2026-10-31"),
        ("*Sales_2026*MI*", "sales_mi", None), ("*By_Customer*", "customer_rollup", None), ("*By_Supplier*", "supplier_rollup", None),
        ("*Pending_PO*", "pending_po", "2026-11-27"), ("*Due_Customer*", "ar_due", "2026-11-27"), ("*Customer_List*", "customer_list", None), ("*Site_Master*", "site_master", None)]


def best_sheet(path):
    s = dc.list_sheets(path)
    return max(s, key=lambda x: x["rows"] * max(1, x["cols"]))["name"]


def import_all(folder, db=None):
    c = db or qdb.connect()
    qdb.migrate(c)
    log = []
    for pat, key, asof in PLAN:
        f = next(iter(sorted(Path(folder).glob(pat + ".xlsx"))), None)
        if f is None:
            log.append(f"- {key}: file not found ({pat})")
            continue
        pv = dc.preview(key, f, best_sheet(f), db=c)
        if not pv["ok"]:
            log.append(f"- {key}: CANNOT IMPORT: {pv['fatal']}")
            continue
        dc.commit(c, pv, snapshot_asof=(asof or "2026-11-27") if dc.PROFILES[key].snapshot else None, currency="AED", backup=False)
        log.append(f"- {key}: {f.name} -> {len(pv['valid'])} rows, {len(pv['errors'])} rejected, {len(pv['total_rows'])} Total rows excluded")
    return c, log


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("folder"); ap.add_argument("out"); ap.add_argument("--label", default="SYNTHETIC DATA")
    a = ap.parse_args()
    c, log = import_all(a.folder)
    rep = finance.reconcile_all(c)
    Path(a.out).write_text("# QuoteMaster 2.2 reconciliation report (%s)\n\nImport log:\n%s\n\n%s\n" % (a.label, "\n".join(log), finance.render_markdown(rep)), encoding="utf-8")
    print("\n".join(log))
