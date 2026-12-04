"""Build the private MILAB setup pack. Never put the output or the input workbooks in Git."""
import csv
import io
import json
import sys
from collections import defaultdict
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from openpyxl import load_workbook
from build_customer_seed import build

from qm import datacenter, starter


def make(customers, dated_stock, movement, output):
    cust = build(str(customers))
    w = load_workbook(movement, read_only=True, data_only=True)
    s = next(s for s in w if s.title.strip() == "Export")
    norm = lambda v: " ".join(str(v or "").casefold().split())
    codes = defaultdict(set)
    rows = s.values
    next(rows)
    for desc, original_desc, code, alt, *_ in rows:
        if norm(desc):
            c = (str(alt or code or "").strip())
            if c and c.casefold() not in {"na", "n/a", "none", "-"}:
                for label in (desc, original_desc):
                    if norm(label):
                        codes[norm(label)].add(c)
    w.close()
    w = load_workbook(dated_stock, read_only=True, data_only=True)
    s = w["Stock Group Summary"]
    if "31-Oct-26" not in str(s.cell(9, 1).value):
        raise ValueError("This builder expects the dated October workbook.")
    data = []
    linked = 0
    for desc, qty, _, _ in s.iter_rows(min_row=14, values_only=True):
        if not norm(desc) or norm(desc).rstrip(":") in {"total", "grand total", "closing balance"}:
            continue
        if qty is None or not isinstance(qty, (int, float, str)):
            continue
        if datacenter.parse_dec(qty) is None:
            continue
        c = codes[norm(desc)]
        sku = next(iter(c)) if len(c) == 1 else ""
        linked += bool(sku)
        data.append([str(desc).strip(), sku, qty, ""])
    w.close()
    csv_out = io.StringIO(newline="")
    csv.writer(csv_out).writerows([["Description", "Catalogue No", "Closing Qty", "Unit"], *data])
    pv = datacenter.preview("inventory_movement", Path(dated_stock), header_row=1,
                            rows=list(csv.reader(io.StringIO(csv_out.getvalue()))),
                            mapping={"description": 0, "sku": 1, "qty_on_hand": 2, "uom": 3})
    if not pv["valid"] or pv["errors"] or pv["dup_in_file"]:
        raise ValueError(f"Pack validation failed: {len(pv['errors'])} invalid and {len(pv['dup_in_file'])} duplicate stock rows.")
    meta = {"format": "QuoteMaster-MILAB-1", "stock_asof": starter.DATE, "stock_rows": len(data), "customer_rows": cust["count"]}
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(meta))
        z.writestr("customers_seed.json", json.dumps(cust, ensure_ascii=False))
        z.writestr("stock.csv", csv_out.getvalue())
    print(json.dumps({**meta, "stock_catalogue_links": linked}))


if __name__ == "__main__":
    make(*sys.argv[1:])
