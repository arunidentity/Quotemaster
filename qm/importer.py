"""Previewed, mapped, deduplicated, rollback-able imports of stock / quote history / invoice history.
Rules: unknown source fields stay NULL; nothing is assumed (no default currency, no default reserved=0);
history is append-only (existing records are never overwritten)."""
import csv
import hashlib
import io
import json
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .money import parse_decimal

FIELDS = {
    "stock": ["sku", "manufacturer", "description", "uom", "pack_size", "qty_on_hand", "qty_reserved", "atp",
              "warehouse", "batch_no", "expiry", "last_cost", "landed_cost", "cost_currency", "cost_date", "price_list"],
    "quotes": ["quote_no", "quote_date", "customer", "line_no", "requested_code", "offered_code", "brand", "qty", "uom",
               "unit_price", "currency", "discount", "delivery", "status", "approval", "revision"],
    "invoices": ["invoice_no", "invoice_date", "customer", "line_no", "code", "product", "qty", "uom", "unit_price",
                 "currency", "tax_treatment", "is_credit_note", "is_void"],
}
REQUIRED = {"stock": ["sku"], "quotes": ["quote_no", "offered_code"], "invoices": ["invoice_no", "code"]}
KEYS = {"stock": ["sku", "warehouse", "batch_no"], "quotes": ["quote_no", "line_no", "revision"],
        "invoices": ["invoice_no", "line_no"]}
TABLE = {"stock": "stock_items", "quotes": "quote_history", "invoices": "invoice_history"}
NUMERIC = {"stock": ["qty_on_hand", "qty_reserved", "atp", "last_cost", "landed_cost", "pack_size"],
           "quotes": ["qty", "unit_price", "discount"], "invoices": ["qty", "unit_price"]}
DATES = {"stock": ["expiry", "cost_date"], "quotes": ["quote_date"], "invoices": ["invoice_date"]}
SYN = {
    "sku": ["sku", "code", "item code", "catalogue", "catalogue no", "catalog no", "cat no", "product code", "item no", "part no", "part number"],
    "manufacturer": ["manufacturer", "make", "brand", "supplier"], "description": ["description", "item description", "product", "name"],
    "uom": ["uom", "unit", "unit of measure"], "pack_size": ["pack size", "pack", "pack qty", "units per pack"],
    "qty_on_hand": ["qty on hand", "on hand", "physical stock", "stock", "qty", "quantity"],
    "qty_reserved": ["reserved", "qty reserved", "allocated"], "atp": ["atp", "available", "available to promise", "available qty"],
    "warehouse": ["warehouse", "location", "store"], "batch_no": ["batch", "batch no", "lot", "lot no"],
    "expiry": ["expiry", "expiry date", "exp date"], "last_cost": ["last cost", "unit cost", "cost"],
    "landed_cost": ["landed cost", "landed"], "cost_currency": ["cost currency", "currency"],
    "cost_date": ["cost date", "procurement date", "purchase date"], "price_list": ["price list", "list price"],
    "quote_no": ["quote no", "quotation no", "quote number", "quotation number", "quote"],
    "quote_date": ["quote date", "date"], "customer": ["customer", "client", "company"], "line_no": ["line", "line no", "item no", "rfq no"],
    "requested_code": ["requested code", "rfq code"], "offered_code": ["offered code", "catalogue", "code", "cat no", "catalogue reference"],
    "brand": ["brand", "make", "manufacturer"], "qty": ["qty", "quantity"], "unit_price": ["unit price", "price", "selling price", "rate"],
    "currency": ["currency", "ccy"], "discount": ["discount"], "delivery": ["delivery", "lead time"], "status": ["status"],
    "approval": ["approval", "approved by"], "revision": ["revision", "rev"],
    "invoice_no": ["invoice no", "invoice number", "invoice"], "invoice_date": ["invoice date", "date"],
    "code": ["code", "item code", "catalogue", "sku", "product code"], "product": ["product", "description", "item description"],
    "tax_treatment": ["tax", "tax treatment", "vat"], "is_credit_note": ["credit note", "is credit note"], "is_void": ["void", "is void"],
}


def _norm(h):
    return re.sub(r"[^a-z0-9 ]", "", re.sub(r"[_\-/.]", " ", str(h).strip().lower())).strip()


def read_table(path):
    """-> (headers, rows[list of dict by header], source description). CSV/TSV built in; XLSX needs openpyxl."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext in (".xlsx", ".xlsm"):
        try:
            import openpyxl
        except ImportError as exc:
            raise RuntimeError("Reading .xlsx needs the 'openpyxl' package (bundled with the installed app; for source runs: pip install openpyxl). "
                               "Alternatively export the sheet to CSV.") from exc
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        ws = wb.worksheets[0]
        it = ws.iter_rows(values_only=True)
        headers = [str(h).strip() if h is not None else "" for h in next(it)]
        rows = [{h: ("" if v is None else v) for h, v in zip(headers, r)} for r in it if any(v not in (None, "") for v in r)]
        return headers, rows, f"{path.name}[{ws.title}]"
    data = path.read_bytes()
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252")
    if ext == ".tsv":
        dialect = csv.excel_tab
    elif text.strip():
        try:
            dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
        except csv.Error:                       # e.g. a single-column file has no delimiter to detect
            dialect = csv.excel
    else:
        dialect = csv.excel
    rd = csv.reader(io.StringIO(text), dialect)
    allrows = [r for r in rd]
    headers = [h.strip() for h in allrows[0]]
    rows = [dict(zip(headers, r)) for r in allrows[1:] if any(c.strip() for c in r)]
    return headers, rows, path.name


def suggest_mapping(kind, headers):
    """{target field: source header}. One header is used once; ambiguous guesses are left for the operator."""
    used, mapping = set(), {}
    nh = {h: _norm(h) for h in headers}
    for field in FIELDS[kind]:
        for syn in SYN.get(field, [field.replace("_", " ")]):
            hit = [h for h, n in nh.items() if n == syn and h not in used]
            if len(hit) == 1:
                mapping[field] = hit[0]
                used.add(hit[0])
                break
    return mapping


_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d-%b-%Y", "%d %b %Y", "%d.%m.%Y")


def parse_date(v):
    if v in (None, ""):
        return None
    if hasattr(v, "strftime"):
        return v.strftime("%Y-%m-%d")
    s = str(v).strip()
    for f in _DATE_FORMATS:
        try:
            return datetime.strptime(s, f).strftime("%Y-%m-%d")
        except ValueError:
            pass
    raise ValueError(f"unreadable date {s!r} (day-first d/m/Y or ISO expected)")


def _truthy(v):
    return str(v).strip().lower() in ("1", "y", "yes", "true", "x")


def _clean_num(v, field):
    s = str(v).strip().replace("AED", "").strip()
    if s == "":
        return None
    neg = s.startswith("-")
    d = parse_decimal(s[1:].strip() if neg else s, field, nonnegative=False)
    return format(-d if neg else d, "f")


def normalise_row(kind, raw, mapping):
    out = {}
    for f in FIELDS[kind]:
        src = mapping.get(f)
        val = raw.get(src, "") if src else ""
        out[f] = None if val is None or str(val).strip() == "" else (val if hasattr(val, "strftime") else str(val).strip())
    for f in REQUIRED[kind]:
        if not out[f]:
            raise ValueError(f"missing required field '{f}'")
    for f in NUMERIC[kind]:
        if out[f] is not None:
            out[f] = _clean_num(out[f], f)
    for f in DATES[kind]:
        out[f] = parse_date(out[f])
    if kind == "stock":
        if out["pack_size"] is not None:
            if Decimal(out["pack_size"]) != Decimal(out["pack_size"]).to_integral() or Decimal(out["pack_size"]) <= 0:
                raise ValueError("pack_size must be a positive whole number")
            out["pack_size"] = str(int(Decimal(out["pack_size"])))
        for f in ("qty_on_hand", "qty_reserved", "atp"):
            if out[f] is not None and Decimal(out[f]) < 0:
                raise ValueError(f"{f} cannot be negative")
        # available-to-promise is only DERIVED when both operands are present; never assume reserved = 0
        if out["atp"] is None and out["qty_on_hand"] is not None and out["qty_reserved"] is not None:
            out["atp"] = format(Decimal(out["qty_on_hand"]) - Decimal(out["qty_reserved"]), "f")
        if out["landed_cost"] is not None and Decimal(out["landed_cost"]) < 0:
            raise ValueError("landed_cost cannot be negative")
    if kind == "invoices":
        out["is_credit_note"] = 1 if out["is_credit_note"] and _truthy(out["is_credit_note"]) else 0
        out["is_void"] = 1 if out["is_void"] and _truthy(out["is_void"]) else 0
        if out["unit_price"] is not None and Decimal(out["unit_price"]) < 0 and not out["is_credit_note"]:
            raise ValueError("negative unit_price on a non-credit-note line")
    if kind in ("quotes",) and out["unit_price"] is not None and Decimal(out["unit_price"]) < 0:
        raise ValueError("negative unit_price")
    return out


def preview(kind, path, mapping=None, db=None):
    """Dry run. Nothing is written. Returns valid rows, per-row errors, in-file and in-database duplicates."""
    headers, rows, source = read_table(path)
    mapping = mapping or suggest_mapping(kind, headers)
    missing = [f for f in REQUIRED[kind] if f not in mapping]
    if missing:
        return {"kind": kind, "source": source, "headers": headers, "mapping": mapping, "ok": False,
                "fatal": f"Required field(s) not mapped: {', '.join(missing)}", "valid": [], "errors": [],
                "dup_in_file": [], "dup_in_db": [], "rows_total": len(rows)}
    valid, errors, dup_file, dup_db, seen = [], [], [], [], {}
    for n, raw in enumerate(rows, start=2):  # row 1 is the header
        try:
            r = normalise_row(kind, raw, mapping)
        except (ValueError, InvalidOperation) as exc:
            errors.append({"row": n, "reason": str(exc), "raw": {k: str(v) for k, v in raw.items()}})
            continue
        r["source_ref"] = f"{source}#row{n}"
        key = tuple((r[k] or "").casefold() for k in KEYS[kind])
        if key in seen:
            same = all(valid[seen[key]].get(f) == r.get(f) for f in FIELDS[kind])
            dup_file.append({"row": n, "first_row": seen[key] + 2, "key": key, "identical": same})
            continue
        if db is not None and _exists(db, kind, r):
            dup_db.append({"row": n, "key": key})
            continue
        seen[key] = len(valid)
        valid.append(r)
    return {"kind": kind, "source": source, "headers": headers, "mapping": mapping, "ok": True, "valid": valid,
            "errors": errors, "dup_in_file": dup_file, "dup_in_db": dup_db, "rows_total": len(rows)}


def _exists(db, kind, r):
    if kind == "stock":
        return False  # stock is a dated snapshot; the same SKU may legitimately appear in a new snapshot
    cols = KEYS[kind]
    sql = f"SELECT 1 FROM {TABLE[kind]} t JOIN import_batches b ON b.id=t.batch_id WHERE b.status='committed' AND " \
          + " AND ".join(f"COALESCE(LOWER(t.{c}),'')=?" for c in cols)
    return db.execute(sql, [(r[c] or "").casefold() for c in cols]).fetchone() is not None


def commit(db, pv, filename, snapshot_asof=None, note="", actor="operator"):
    """Write a validated preview. Stock requires an as-of date (no silent 'today')."""
    if not pv["ok"]:
        raise ValueError(pv["fatal"])
    kind = pv["kind"]
    if kind == "stock" and not snapshot_asof:
        raise ValueError("A stock import needs an explicit snapshot as-of date (YYYY-MM-DD).")
    if snapshot_asof:
        parse_date(snapshot_asof)
    sha = hashlib.sha256(Path(filename).read_bytes()).hexdigest() if Path(filename).is_file() else None
    cur = db.execute(
        "INSERT INTO import_batches(kind,filename,sha256,imported_at,snapshot_asof,mapping_json,rows_total,rows_ok,rows_error,rows_dup,note)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (kind, Path(filename).name, sha, datetime.now(timezone.utc).isoformat(timespec="seconds"), snapshot_asof,
         json.dumps(pv["mapping"]), pv["rows_total"], len(pv["valid"]), len(pv["errors"]),
         len(pv["dup_in_file"]) + len(pv["dup_in_db"]), note))
    bid = cur.lastrowid
    cols = FIELDS[kind] + ["source_ref"]
    for r in pv["valid"]:
        db.execute(f"INSERT INTO {TABLE[kind]}(batch_id,{','.join(cols)},raw_json) VALUES(?,{','.join('?'*len(cols))},?)",
                   [bid] + [r.get(c) for c in cols] + [json.dumps(r, ensure_ascii=False)])
    for e in pv["errors"]:
        db.execute("INSERT INTO import_errors VALUES(?,?,?,?)", (bid, e["row"], e["reason"], json.dumps(e["raw"], ensure_ascii=False)))
    db.execute("INSERT INTO audit_log(at,actor,action,detail_json) VALUES(?,?,?,?)",
               (datetime.now(timezone.utc).isoformat(timespec="seconds"), actor, "import_commit",
                json.dumps({"batch": bid, "kind": kind, "ok": len(pv["valid"]), "errors": len(pv["errors"])})))
    db.commit()
    return bid


def rollback_batch(db, batch_id, actor="operator"):
    """Remove a batch's rows and mark it rolled back (the batch record and its audit trail remain)."""
    b = db.execute("SELECT kind,status FROM import_batches WHERE id=?", (batch_id,)).fetchone()
    if not b or b["status"] != "committed":
        raise ValueError("Batch not found or already rolled back.")
    n = db.execute(f"DELETE FROM {TABLE[b['kind']]} WHERE batch_id=?", (batch_id,)).rowcount
    db.execute("UPDATE import_batches SET status='rolled_back' WHERE id=?", (batch_id,))
    db.execute("INSERT INTO audit_log(at,actor,action,detail_json) VALUES(?,?,?,?)",
               (datetime.now(timezone.utc).isoformat(timespec="seconds"), actor, "import_rollback",
                json.dumps({"batch": batch_id, "rows_removed": n})))
    db.commit()
    return n
