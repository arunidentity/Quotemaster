"""QuoteMaster Data Center (V2.2): profile-driven, previewed, deduplicated, rollback-able import of MILAB business data.

Design rules (from the 2.2 audit):
* The operator picks the workbook SHEET and the real HEADER ROW; nothing assumes row 1 / first sheet.
* Every column mapping is suggested but editable; required fields must be mapped before anything can be committed.
* Embedded Total / Grand Total rows are excluded from the data and kept ONLY as control totals.
* Catalogue numbers are TEXT and are preserved exactly (hyphens, leading zeros). A numeric cell is never reformatted.
* Source dates, currency and snapshot date are explicit operator choices; there is no silent default currency.
* Nothing is merged across economic concepts: each source type lands in its own table with its own meaning.
* Commit = automatic database backup + one transaction; any batch can be rolled back; repeated import is idempotent.
* A derived report (churn / dropped-item views) is refused as transactions: it is computed from invoice history."""
import csv
import hashlib
import io
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

from . import specs

HEADER_SCAN_ROWS = 40
_TOTAL_CELL = re.compile(r"^\s*(?:grand\s*)?totals?\s*:?\s*$", re.I)


@dataclass
class F:
    name: str
    typ: str = "text"            # text | code | dec | date | int | bool
    required: bool = False
    syn: tuple = ()
    label: str = ""
    control: bool = False        # numeric column compared with the file's own Total row


@dataclass
class Profile:
    key: str
    label: str
    description: str
    table: str
    fields: list
    cols: list                   # table columns written (besides batch_id)
    kind: str = ""               # legacy import_batches.kind for tables V2.1 already reads
    snapshot: bool = False       # point-in-time snapshot: needs an as-of date; repeats across batches are legitimate
    key_fields: tuple = ()
    dup_policy: str = "occurrence"   # occurrence: keep repeated identical lines (numbered) | drop: repeated key is a duplicate
    finalize: object = None
    explode: object = None
    derived: bool = False
    has_raw: bool = True
    internal: bool = False       # finance / internal-only data: never shown to customers
    notes: str = ""


# ------------------------------------------------------------------ cell parsing
def norm(h):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", str(h if h is not None else "").lower())).strip()


def col_letter(i):
    s, i = "", i + 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def _is_blank(v):
    return v is None or (isinstance(v, str) and v.strip() == "")


def as_text(v):
    if _is_blank(v):
        return None
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() else repr(v)
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d")
    return re.sub(r"\s+", " ", str(v)).strip() or None


def as_code(v):
    """Catalogue numbers: text exactly as written. Numeric cells lose any leading zeros before we ever see them -> flag."""
    if _is_blank(v):
        return None, []
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return (str(int(v)) if float(v).is_integer() else repr(v)), ["NUMERIC_CODE_CELL"]
    return str(v).strip(), []


def parse_dec(v, label="value"):
    if _is_blank(v):
        return None
    if isinstance(v, bool):
        raise ValueError(f"{label}: not a number ({v!r})")
    if isinstance(v, Decimal):
        d = v
    elif isinstance(v, (int, float)):
        d = Decimal(repr(float(v))) if isinstance(v, float) else Decimal(v)
    else:
        s = str(v).strip().replace("AED", "").replace(" ", " ").strip()
        if s in ("", "-", "--", "—"):
            return None
        neg = False
        m = re.search(r"\s*(dr|cr)\.?$", s, re.I)
        if m:
            neg = m.group(1).lower() == "cr"
            s = s[:m.start()].strip()
        if s.startswith("(") and s.endswith(")"):
            neg, s = True, s[1:-1]
        s = s.replace(",", "").replace(" ", "")
        if s.startswith("-"):
            neg, s = (not neg), s[1:]
        elif s.startswith("+"):
            s = s[1:]
        if not re.fullmatch(r"\d+(?:\.\d+)?|\.\d+", s):
            raise ValueError(f"{label}: not a number ({str(v)!r})")
        d = Decimal(s)
        d = -d if neg else d
    return d


def dec_text(d):
    if d is None:
        return None
    s = format(d, "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s in ("", "-0") else s


_DATE_FMTS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d-%b-%Y", "%d %b %Y", "%d.%m.%Y", "%d-%b-%y", "%d/%m/%y", "%d %B %Y", "%d-%B-%Y", "%b %d, %Y")


def parse_date(v, label="date"):
    if _is_blank(v):
        return None
    if isinstance(v, datetime):
        d = v
    elif hasattr(v, "year") and hasattr(v, "month"):
        d = datetime(v.year, v.month, v.day)
    elif isinstance(v, (int, float)) and not isinstance(v, bool):
        if 36526 <= float(v) <= 73050:
            d = datetime(1899, 12, 30) + timedelta(days=float(v))
        else:
            raise ValueError(f"{label}: unreadable number used as a date ({v!r})")
    else:
        s = str(v).strip()
        d = None
        for f in _DATE_FMTS:
            try:
                d = datetime.strptime(s, f)
                break
            except ValueError:
                pass
        if d is None:
            raise ValueError(f"{label}: unreadable date {s!r} (day-first d/m/Y, d-Mon-Y or ISO expected)")
    if not (2000 <= d.year <= 2100):
        raise ValueError(f"{label}: implausible year {d.year}")
    return d.strftime("%Y-%m-%d")


def _truthy(v):
    return str(v).strip().lower() in ("1", "y", "yes", "true", "x")


# ------------------------------------------------------------------ source reading
def list_sheets(path):
    """[{name, rows, cols}] for an .xlsx/.xlsm workbook; a CSV/TSV/TXT file is one pseudo-sheet."""
    path = Path(path)
    if path.suffix.lower() in (".xlsx", ".xlsm"):
        import openpyxl
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        out = []
        for ws in wb.worksheets:
            n = c = 0
            for row in ws.iter_rows(values_only=True):
                n += 1
                c = max(c, len(row))
            out.append({"name": ws.title, "rows": n, "cols": c})
        wb.close()
        return out
    rows = read_rows(path)
    return [{"name": "(file)", "rows": len(rows), "cols": max((len(r) for r in rows), default=0)}]


def read_rows(path, sheet=None):
    """All rows as lists of raw values. List index + 1 is the spreadsheet row number."""
    path = Path(path)
    if path.suffix.lower() in (".xlsx", ".xlsm"):
        import openpyxl
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        ws = wb[sheet] if sheet else wb.worksheets[0]
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
        wb.close()
        return rows
    data = path.read_bytes()
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = data.decode("utf-16")
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252")
    if path.suffix.lower() == ".tsv":
        dialect = csv.excel_tab
    else:
        try:
            dialect = csv.Sniffer().sniff(text[:8192], delimiters=",;\t|") if text.strip() else csv.excel
        except csv.Error:
            dialect = csv.excel
    return [list(r) for r in csv.reader(io.StringIO(text), dialect)]


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ------------------------------------------------------------------ header + mapping
def _year_header(h):
    m = re.fullmatch(r"(?:fy\s*|year\s*|cy\s*)?(20\d\d)(?:\s*(?:fy|total|sales|invoiced|amount))?", norm(h))
    return int(m.group(1)) if m else None


def _syn_hits(profile, cells):
    names = [norm(c) for c in cells]
    hits = 0
    for f in profile.fields:
        if any(n in (norm(s) for s in f.syn) or n == norm(f.name) for n in names):
            hits += 1
    if profile.key in ("customer_rollup", "supplier_rollup"):
        hits += min(2, sum(1 for c in cells if _year_header(c)))
    return hits


def detect_header_row(rows, profile=None):
    """1-based row number of the most header-like row within the first rows (title banners are skipped)."""
    best, best_score = 1, -1
    for i, row in enumerate(rows[:HEADER_SCAN_ROWS]):
        texts = [c for c in row if isinstance(c, str) and c.strip()]
        if len(texts) < 2:
            continue
        score = (_syn_hits(profile, row) * 10 if profile else 0) + len(texts)
        nxt = rows[i + 1] if i + 1 < len(rows) else []
        if sum(1 for c in nxt if not _is_blank(c)) < 2:
            score -= 5
        if score > best_score:
            best, best_score = i + 1, score
    return best


def effective_headers(rows, hr):
    """Header texts of row `hr` (1-based). A BLANK header cell borrows the nearest text in the up-to-3 rows above in the same column, so
    two-line headings (Tally: 'Particulars' above a blank cell, then 'Quantity / Rate / Value') still map. Non-blank cells are never changed."""
    if not (0 < hr <= len(rows)):
        return []
    out = [as_text(c) or "" for c in rows[hr - 1]]
    for j, h in enumerate(out):
        if h:
            continue
        for back in (1, 2, 3):
            if hr - 1 - back < 0:
                break
            row = rows[hr - 1 - back]
            above = as_text(row[j]) if j < len(row) else ""
            if above and len(above) <= 40 and not re.search(r"\d{1,2}-[A-Za-z]{3}-\d\d", above):    # not a date-range banner
                out[j] = above
                break
    return out


def suggest_mapping(profile, headers):
    """{field: column index}. Exact synonym first, then unique word-subset match. Unclear columns stay unmapped."""
    nh = [norm(h) for h in headers]
    used, mapping = set(), {}
    for f in profile.fields:
        syns = [norm(f.name)] + [norm(s) for s in f.syn]
        pick = None
        for s in syns:
            hit = [i for i, n in enumerate(nh) if n == s and i not in used]
            if hit:
                pick = hit[0]
                break
        if pick is None:
            for s in syns:
                words = set(s.split())
                hit = [i for i, n in enumerate(nh) if n and i not in used and words and words <= set(n.split())]
                if len(hit) == 1:
                    pick = hit[0]
                    break
        if pick is not None:
            mapping[f.name] = pick
            used.add(pick)
    if profile.key in ("customer_rollup", "supplier_rollup"):
        for i, h in enumerate(headers):
            y = _year_header(h)
            if y and i not in used:
                mapping[f"year:{y}"] = i
    return mapping


def guess_profile(rows):
    """Rank source types for a sheet by how many of their field names appear in the best header row."""
    out = []
    for key, p in PROFILES.items():
        if p.derived:
            continue
        hr = detect_header_row(rows, p)
        out.append((_syn_hits(p, rows[hr - 1] if rows and hr <= len(rows) else []), key))
    out.sort(reverse=True)
    return [k for h, k in out if h >= 2][:3]


# ------------------------------------------------------------------ row normalisation
def is_total_row(values):
    cells = [c for c in values[:6] if isinstance(c, str) and c.strip()]
    return any(_TOTAL_CELL.match(c) for c in cells)


def _get(values, idx):
    return values[idx] if idx is not None and idx < len(values) else None


def normalise(profile, values, mapping):
    rec, flags = {}, []
    for f in profile.fields:
        v = _get(values, mapping.get(f.name))
        try:
            if f.typ == "code":
                rec[f.name], fl = as_code(v)
                flags += fl
            elif f.typ == "dec":
                rec[f.name] = parse_dec(v, f.label or f.name)
            elif f.typ == "date":
                rec[f.name] = parse_date(v, f.label or f.name)
            elif f.typ == "int":
                d = parse_dec(v, f.label or f.name)
                rec[f.name] = None if d is None else int(d)
            elif f.typ == "bool":
                rec[f.name] = 1 if (not _is_blank(v) and _truthy(v)) else 0
            else:
                rec[f.name] = as_text(v)
        except InvalidOperation:
            raise ValueError(f"{f.label or f.name}: not a number ({v!r})")
    missing = [f for f in profile.fields if f.required and (rec.get(f.name) in (None, ""))]
    if missing:
        numeric = any(isinstance(x, (int, float)) and not isinstance(x, bool) for x in values)
        extra = " (row looks like a sub-total or note)" if numeric and all(rec.get(f.name) in (None, "") for f in profile.fields if f.typ in ("text", "code")) else ""
        raise ValueError("missing required field '%s'%s" % (missing[0].label or missing[0].name, extra))
    rec["_flags"] = flags
    return rec


def _base_key(profile, rec):
    parts = []
    for k in profile.key_fields:
        v = rec.get(k)
        parts.append("" if v is None else (dec_text(v) if isinstance(v, Decimal) else str(v)).casefold())
    return "|".join(parts)


def _hash(s):
    return hashlib.sha1(s.encode("utf-8")).hexdigest()


# ------------------------------------------------------------------ preview
def preview(profile_key, path, sheet=None, header_row=None, mapping=None, db=None, rows=None):
    """Dry run: nothing is written. `rows` may be supplied to avoid re-reading a large workbook."""
    p = PROFILES[profile_key]
    path = Path(path)
    if p.derived:
        return {"ok": False, "profile": profile_key, "fatal": p.notes, "valid": [], "errors": [], "total_rows": []}
    rows = rows if rows is not None else read_rows(path, sheet)
    hr = header_row or detect_header_row(rows, p)
    headers = effective_headers(rows, hr)
    mapping = dict(mapping) if mapping is not None else suggest_mapping(p, headers)
    missing = [f.name for f in p.fields if f.required and f.name not in mapping]
    pv = {"ok": True, "profile": profile_key, "file": path.name, "sheet": sheet or "(file)", "header_row": hr, "headers": headers,
          "mapping": mapping, "rows_after_header": max(0, len(rows) - hr), "valid": [], "errors": [], "total_rows": [],
          "dup_in_file": [], "dup_in_db": [], "blank_rows": 0, "warnings": {}, "control": {}, "date_range": None,
          "same_file_batches": [], "same_snapshot_batches": [], "fatal": "", "sha256": None, "missing_required": missing}
    if missing:
        pv["ok"] = False
        pv["fatal"] = "Required field(s) not mapped: " + ", ".join(next(f.label or f.name for f in p.fields if f.name == m) for m in missing)
        return pv
    existing = _existing_keys(db, p) if (db is not None and p.dup_policy == "occurrence" and not p.snapshot) else set()
    seen, occ, flags = {}, Counter(), Counter()
    ctrl = [f for f in p.fields if f.control and f.name in mapping]
    for n in range(hr + 1, len(rows) + 1):
        vals = rows[n - 1]
        if all(_is_blank(c) for c in vals):
            pv["blank_rows"] += 1
            continue
        if is_total_row(vals):
            pv["total_rows"].append({"row": n, "raw": [as_text(c) for c in vals]})
            continue
        try:
            rec = normalise(p, vals, mapping)
            outs = p.explode(rec, vals, mapping) if p.explode else [rec]
            for r in outs:
                if p.finalize:
                    p.finalize(r)
                r["_row"] = n
                r["source_ref"] = f"{path.name}[{pv['sheet']}]#row{n}"
                base = _base_key(p, r) if p.key_fields else ""
                if p.dup_policy == "drop" and base:
                    if base in seen:
                        pv["dup_in_file"].append({"row": n, "first_row": seen[base], "key": base})
                        continue
                    seen[base] = n
                    r["dedupe_key"] = _hash(base)
                elif base:
                    occ[base] += 1
                    r["dedupe_key"] = _hash(base) + "#" + str(occ[base])
                    if occ[base] > 1:
                        flags["REPEATED_IDENTICAL_LINE"] += 1
                if r.get("dedupe_key") in existing:
                    pv["dup_in_db"].append({"row": n, "key": r["dedupe_key"]})
                    continue
                for fl in r.get("_flags", []):
                    flags[fl] += 1
                pv["valid"].append(r)
        except ValueError as exc:
            pv["errors"].append({"row": n, "reason": str(exc), "raw": [as_text(c) for c in vals]})
    pv["warnings"] = dict(flags)
    for f in ctrl:
        got = sum((r[f.name] for r in pv["valid"] if isinstance(r.get(f.name), Decimal)), Decimal(0))
        tot = None
        if pv["total_rows"]:
            try:
                tot = parse_dec(_get(rows[pv["total_rows"][-1]["row"] - 1], mapping[f.name]))
            except ValueError:
                tot = None
        pv["control"][f.name] = {"sum_imported": dec_text(got), "file_total_row": dec_text(tot),
                                  "difference": dec_text(got - tot) if tot is not None else None}
    for f in p.fields:
        if f.typ == "date" and f.name in mapping:
            ds = sorted(r[f.name] for r in pv["valid"] if r.get(f.name))
            if ds:
                pv["date_range"] = (ds[0], ds[-1], f.name)
            break
    if path.is_file():
        pv["sha256"] = file_sha256(path)
    if db is not None and pv["sha256"]:
        pv["same_file_batches"] = [dict(r) for r in db.execute(
            "SELECT id,imported_at,sheet_name,status FROM import_batches WHERE sha256=? AND source_type=? AND COALESCE(sheet_name,'')=? AND status='committed'",
            (pv["sha256"], profile_key, sheet or "(file)"))]
    return pv


def _existing_keys(db, p):
    try:
        return {r[0] for r in db.execute(
            f"SELECT t.dedupe_key FROM {p.table} t JOIN import_batches b ON b.id=t.batch_id WHERE b.status='committed' AND t.dedupe_key IS NOT NULL")}
    except Exception:
        return set()


def describe(pv):
    """Plain-language preview summary for the GUI/log."""
    p = PROFILES[pv["profile"]]
    if not pv.get("ok"):
        return "CANNOT IMPORT: " + pv["fatal"]
    lines = [f"{p.label}: sheet '{pv['sheet']}', header on row {pv['header_row']}",
             f"Rows after header: {pv['rows_after_header']}   ready to import: {len(pv['valid'])}   rejected: {len(pv['errors'])}   "
             f"Total/Grand-Total rows excluded: {len(pv['total_rows'])}   blank: {pv['blank_rows']}",
             f"Duplicates inside file: {len(pv['dup_in_file'])}   already in database: {len(pv['dup_in_db'])}"]
    if pv["date_range"]:
        lines.append(f"Dates {pv['date_range'][0]} to {pv['date_range'][1]} ({pv['date_range'][2]})")
    for k, v in pv["control"].items():
        lines.append(f"Control total {k}: imported {v['sum_imported']} vs file Total row {v['file_total_row'] or 'n/a'}"
                     + (f" (difference {v['difference']})" if v["difference"] not in (None, "0") else (" - agrees" if v["difference"] == "0" else "")))
    if pv["warnings"]:
        lines.append("Flags: " + ", ".join(f"{k} x{v}" for k, v in sorted(pv["warnings"].items())))
    if pv["same_file_batches"]:
        lines.append("WARNING: this exact file/sheet was already imported as batch(es) " + ", ".join(str(b["id"]) for b in pv["same_file_batches"]) + ".")
    return "\n".join(lines)


# ------------------------------------------------------------------ commit / rollback
def _db_file(db):
    try:
        f = db.execute("PRAGMA database_list").fetchone()[2]
        return f or None
    except Exception:
        return None


def commit(db, pv, *, snapshot_asof=None, currency=None, note="", actor="operator", supersede=False, allow_reimport=False, backup=True, defaults=None):
    """Write a validated preview in ONE transaction after an automatic database backup. Returns the batch id."""
    p = PROFILES[pv["profile"]]
    if not pv.get("ok"):
        raise ValueError(pv.get("fatal") or "This preview cannot be imported.")
    cur = (currency or "").strip().upper()
    if not cur:
        raise ValueError("Choose the currency of this file (or UNKNOWN). QuoteMaster never assumes one.")
    if p.snapshot and not snapshot_asof:
        raise ValueError("This source is a point-in-time snapshot: enter its as-of date.")
    if snapshot_asof:
        snapshot_asof = parse_date(snapshot_asof, "snapshot as-of date")
    if pv.get("same_file_batches") and not allow_reimport:
        raise ValueError("This exact file and sheet was already imported (batch %s). Roll that batch back first, or confirm re-import."
                         % pv["same_file_batches"][0]["id"])
    older = []
    if p.snapshot and snapshot_asof:
        older = [r["id"] for r in db.execute("SELECT id FROM import_batches WHERE source_type=? AND snapshot_asof=? AND status='committed'", (p.key, snapshot_asof))]
        if older and not supersede:
            raise ValueError("A %s snapshot dated %s already exists (batch %s). Tick 'replace the earlier snapshot' to supersede it."
                             % (p.label, snapshot_asof, older[0]))
    backup_file = None
    dbf = _db_file(db)
    if backup and dbf:
        from . import maintenance
        db.commit()
        b = maintenance.backup_now("auto-preimport", dbf)
        backup_file = str(b) if b else None
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        db.execute("BEGIN")
        bid = db.execute(
            "INSERT INTO import_batches(kind,filename,sha256,imported_at,snapshot_asof,mapping_json,rows_total,rows_ok,rows_error,rows_dup,note,"
            "source_type,sheet_name,header_row,currency,rows_excluded_total,pre_import_backup,control_json) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (p.kind or p.key, pv["file"], pv.get("sha256"), now, snapshot_asof, json.dumps(pv["mapping"]), pv["rows_after_header"], len(pv["valid"]),
             len(pv["errors"]), len(pv["dup_in_file"]) + len(pv["dup_in_db"]), note, p.key, pv["sheet"], pv["header_row"], cur,
             len(pv["total_rows"]), backup_file, json.dumps(pv["control"]))).lastrowid
        cols = list(p.cols)
        sql = f"INSERT INTO {p.table}(batch_id,{','.join(cols)}) VALUES(?,{','.join('?' * len(cols))})"
        out = []
        for r in pv["valid"]:
            row = dict(r)
            if "currency" in cols and not row.get("currency"):
                row["currency"] = cur
            for k, v in (defaults or {}).items():           # file-level values the sheet does not carry (e.g. manufacturer, list version)
                if k in cols and v and not row.get(k):
                    row[k] = v
            if "raw_json" in cols:
                row["raw_json"] = json.dumps({k: (dec_text(v) if isinstance(v, Decimal) else v) for k, v in r.items() if not k.startswith("_")}, ensure_ascii=False, default=str)
            out.append([bid] + [(dec_text(row.get(c)) if isinstance(row.get(c), Decimal) else row.get(c)) for c in cols])
        db.executemany(sql, out)
        for e in pv["errors"]:
            db.execute("INSERT INTO import_errors VALUES(?,?,?,?)", (bid, e["row"], e["reason"], json.dumps(e["raw"], ensure_ascii=False)))
        for old in older:
            db.execute("UPDATE import_batches SET status='superseded' WHERE id=?", (old,))
        db.execute("INSERT INTO audit_log(at,actor,action,detail_json) VALUES(?,?,?,?)",
                   (now, actor, "import_commit", json.dumps({"batch": bid, "source_type": p.key, "ok": len(pv["valid"]), "errors": len(pv["errors"]),
                                                              "superseded": older, "backup": backup_file})))
        db.commit()
    except Exception:
        db.rollback()
        raise
    return bid


def rollback_batch(db, batch_id, actor="operator"):
    """Delete the rows of one batch (record + audit trail remain). A superseded earlier snapshot is re-activated."""
    b = db.execute("SELECT * FROM import_batches WHERE id=?", (batch_id,)).fetchone()
    if not b or b["status"] != "committed":
        raise ValueError("Batch not found or already rolled back.")
    p = PROFILES.get(b["source_type"] or "")
    table = p.table if p else {"stock": "stock_items", "quotes": "quote_history", "invoices": "invoice_history"}.get(b["kind"])
    if not table:
        raise ValueError("This batch type cannot be rolled back automatically.")
    try:
        db.execute("BEGIN")
        n = db.execute(f"DELETE FROM {table} WHERE batch_id=?", (batch_id,)).rowcount
        db.execute("UPDATE import_batches SET status='rolled_back' WHERE id=?", (batch_id,))
        revived = []
        if p and p.snapshot and b["snapshot_asof"]:
            for r in db.execute("SELECT id FROM import_batches WHERE source_type=? AND snapshot_asof=? AND status='superseded' ORDER BY id DESC LIMIT 1",
                                (p.key, b["snapshot_asof"])):
                db.execute("UPDATE import_batches SET status='committed' WHERE id=?", (r["id"],))
                revived.append(r["id"])
        db.execute("INSERT INTO audit_log(at,actor,action,detail_json) VALUES(?,?,?,?)",
                   (datetime.now(timezone.utc).isoformat(timespec="seconds"), actor, "import_rollback",
                    json.dumps({"batch": batch_id, "rows_removed": n, "reactivated": revived})))
        db.commit()
    except Exception:
        db.rollback()
        raise
    return n


def batch_list(db):
    """Provenance / coverage view for the Data Center."""
    out = []
    for r in db.execute("SELECT * FROM import_batches ORDER BY id DESC"):
        out.append({"id": r["id"], "source_type": r["source_type"] or r["kind"], "file": r["filename"], "sheet": r["sheet_name"],
                    "header_row": r["header_row"], "snapshot": r["snapshot_asof"], "currency": r["currency"], "status": r["status"],
                    "imported_at": r["imported_at"], "rows_ok": r["rows_ok"], "rows_error": r["rows_error"], "rows_dup": r["rows_dup"],
                    "totals_excluded": r["rows_excluded_total"], "backup": r["pre_import_backup"]})
    return out


def export_rejects(db, batch_id, dest):
    """Rejected-row audit: one CSV line per rejected source row with the reason."""
    with open(dest, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["batch", "source_row", "reason", "raw_values"])
        for r in db.execute("SELECT * FROM import_errors WHERE batch_id=? ORDER BY row_no", (batch_id,)):
            w.writerow([batch_id, r["row_no"], r["reason"], r["raw_json"]])
    return dest


def save_mapping(db, profile_key, sheet, header_row, mapping, headers):
    named = {k: headers[i] for k, i in mapping.items() if i < len(headers)}
    db.execute("INSERT OR REPLACE INTO mapping_profiles VALUES(?,?,?,?,?)",
               (profile_key, sheet, header_row, json.dumps(named), datetime.now(timezone.utc).isoformat(timespec="seconds")))
    db.commit()


def load_mapping(db, profile_key, headers):
    r = db.execute("SELECT * FROM mapping_profiles WHERE source_type=?", (profile_key,)).fetchone()
    if not r:
        return None
    saved, used, out = json.loads(r["mapping_json"]), set(), {}
    for field, header in saved.items():
        for i, h in enumerate(headers):
            if i not in used and norm(h) == norm(header):
                out[field] = i
                used.add(i)
                break
    return out or None


# ------------------------------------------------------------------ profiles
def _fin_inventory(r):
    fl = list(r.get("_flags", []))
    r["sku"] = r.get("sku") or ""
    if not r["sku"]:
        fl.append("NO_CATALOGUE_CODE")
    q = r.get("qty_on_hand")
    if isinstance(q, Decimal) and q < 0:
        fl.append("NEGATIVE_QTY")
    if all(isinstance(r.get(k), Decimal) for k in ("opening_qty", "qty_in", "qty_out", "qty_on_hand")):
        if r["opening_qty"] + r["qty_in"] - r["qty_out"] != r["qty_on_hand"]:
            fl.append("MOVEMENT_MISMATCH")
    r["_flags"] = fl
    r["qty_flag"] = ",".join(dict.fromkeys(fl)) or None
    r["atp"] = None                      # reserved/committed quantity is unknown: physical closing quantity is NOT available-to-promise
    r["qty_reserved"] = None
    if not r.get("source_product_id"):
        r["source_product_id"] = None


def _fin_invoice(r):
    fl = []
    vt = (r.get("voucher_type") or "").lower()
    qty, rate, val = r.get("qty"), r.get("unit_price"), r.get("sales_value")
    r["is_credit_note"] = 1 if ("credit" in vt or "return" in vt or (isinstance(qty, Decimal) and qty < 0) or (isinstance(val, Decimal) and val < 0)) else 0
    r["is_void"] = 1 if ("cancel" in vt or "void" in vt) else 0
    if r["is_credit_note"]:
        fl.append("RETURN_OR_CREDIT")
    if rate is None:
        fl.append("NO_RATE")
    if not r.get("uom"):
        fl.append("NO_UOM")
    if qty is None:
        fl.append("NO_QTY")
    r["code"] = None
    r["product_key"] = specs.normalize_key(r.get("product"))
    r["data_flags"] = ",".join(fl) or None
    r["_flags"] = fl
    r["line_no"] = None


def _fin_mi(r):
    fl = []
    if isinstance(r.get("net_sales"), Decimal) and r["net_sales"] < 0:
        fl.append("NEGATIVE_NET")
    r["_flags"] = fl


def _fin_po(r):
    fl, q, a = [], r.get("pending_qty"), r.get("pending_amount")
    if isinstance(q, Decimal):
        if q == 0:
            fl.append("ZERO_PENDING_QTY")
        elif q < 0:
            fl.append("NEGATIVE_PENDING_QTY")
        if q <= 0 and isinstance(a, Decimal) and a > 0:
            fl.append("AMOUNT_ON_NONPOSITIVE_QTY")
    r["flag"] = ",".join(fl) or None
    r["_flags"] = fl


def _fin_stock_summary(r):
    fl = []
    if r.get("value") is not None and r.get("qty") is None and r.get("rate") is None:
        fl.append("POSSIBLE_GROUP_SUBTOTAL")
    r["_flags"] = fl


def _fin_ledger(r):
    fl = []
    trn = r.get("trn")
    if trn and not re.fullmatch(r"\d{15}", re.sub(r"\D", "", trn) if re.sub(r"\D", "", trn) else "x"):
        fl.append("MALFORMED_TRN")
    r["_flags"] = fl


def _pct(text):
    """Discount text -> percentage Decimal. '20%' / 20 -> 20 ; 0.2 (no % sign) -> 20 (fraction, flagged)."""
    s = str(text).strip()
    pct = s.endswith("%")
    d = parse_dec(s.rstrip("%"), "discount")
    if d is None:
        return None, False
    if not pct and abs(d) <= 1 and d != 0:
        return d * 100, True
    return d, False


def _fin_price_list(r):
    fl = []
    lp, net = r.get("list_price"), r.get("net_price")
    disc = r.get("discount")
    if lp is None and net is None:
        raise ValueError("neither a list price nor a net price")
    if disc not in (None, ""):
        pc, assumed = _pct(disc)
        r["discount"] = dec_text(pc) if pc is not None else None
        if assumed:
            fl.append("DISCOUNT_READ_AS_FRACTION")
        if net is None and lp is not None and pc is not None:
            r["net_price"] = (lp * (Decimal(100) - pc) / Decimal(100)).quantize(Decimal("0.0001"))
            fl.append("NET_COMPUTED_FROM_DISCOUNT")
    if net is None and r.get("net_price") is None:
        fl.append("NO_NET_PRICE")
    r["sku"] = r.get("sku") or ""
    r["_flags"] = fl


def _explode_year(profile_dim):
    def fn(rec, vals, mapping):
        out = []
        for k, idx in mapping.items():
            if k.startswith("year:"):
                amt = parse_dec(_get(vals, idx), k)
                if amt is not None:
                    out.append({"dimension": profile_dim, "name": rec["name"], "year": int(k[5:]), "amount": amt, "_flags": []})
        if not out:
            raise ValueError("no yearly amounts on this row")
        return out
    return fn


def _qf(name, typ, syn, **kw):
    return F(name, typ, syn=tuple(syn), **kw)


PROFILES = {}


def _reg(p):
    PROFILES[p.key] = p


_reg(Profile(
    "inventory_movement", "Inventory movement (Tally item-wise stock)", "Per-product opening, inward, outward, closing quantity and value, last sale.",
    "stock_items",
    [F("source_product_id", "code", False, ("product id", "item id", "id", "sl no", "s no", "sno"), "Product ID"),
     F("sku", "code", False, ("cat no 2", "cat no", "catalogue no", "catalog no", "catalogue number", "part no", "part number", "item code", "product code", "code"), "Catalogue no. (Cat No 2)"),
     F("alt_code", "code", False, ("cat no 1", "cat no", "alias", "alternate code", "alt code", "alias code", "part no 2"), "Alternate code"),
     F("description", "text", True, ("description", "item name1", "item description", "name of item", "item name", "particulars", "item", "product", "product name", "name"), "Description"),
     F("uom", "text", False, ("uom", "unit", "units"), "Unit"),
     F("opening_qty", "dec", False, ("opening quantity", "opening qty", "opening stock", "opening"), "Opening qty"),
     F("qty_in", "dec", False, ("inward quantity", "inwards quantity", "inwards qty", "inward qty", "inwards", "inward", "purchases qty", "received qty"), "Inward qty"),
     F("qty_out", "dec", False, ("outward quantity", "outwards quantity", "outwards qty", "outward qty", "outwards", "outward", "sales qty", "issued qty"), "Outward qty"),
     F("qty_on_hand", "dec", False, ("closing quantity", "closing qty", "closing stock", "closing balance quantity", "closing", "qty on hand", "stock on hand"), "Closing qty (physical)", control=False),
     F("closing_value", "dec", False, ("closing value", "closing amt", "closing amount", "closing balance value", "stock value", "value"), "Closing value (book)", control=True),
     F("last_purchase_date", "date", False, ("last purchase date", "last purch date", "last purchased on", "last purchase"), "Last purchase date"),
     F("last_sale_date", "date", False, ("last sale date", "last sold date", "last sold on", "last sale"), "Last sale date"),
     F("last_sale_rate", "dec", False, ("last sale rate", "last sold rate", "last sold price", "last sale price", "last selling rate"), "Last sold rate"),
     F("last_sale_customer", "text", False, ("last sale customer", "last sold customer", "last sold to", "last customer"), "Last sold customer")],
    ["sku", "description", "uom", "qty_on_hand", "atp", "qty_reserved", "source_product_id", "alt_code", "opening_qty", "qty_in", "qty_out", "closing_value",
     "last_purchase_date", "last_sale_date", "last_sale_rate", "last_sale_customer", "qty_flag", "dedupe_key", "source_ref", "raw_json"],
    kind="stock", snapshot=True, key_fields=("source_product_id", "sku", "description"), dup_policy="drop", finalize=_fin_inventory, internal=True,
    notes="Closing quantity is PHYSICAL book stock. Reserved/committed quantity is unknown, so available-to-promise is never derived."))

_reg(Profile(
    "stock_summary", "Stock control snapshot (Tally Stock Group Summary)", "Dated item valuation control list. Kept apart from inventory movement; never summed with it.",
    "stock_control_items",
    [F("item_name", "text", True, ("particulars", "item name", "name of item", "description", "item", "stock item"), "Item name"),
     F("code", "code", False, ("cat no", "catalogue no", "item code", "part no", "code"), "Code (if any)"),
     F("uom", "text", False, ("uom", "unit"), "Unit"),
     F("qty", "dec", False, ("closing quantity", "quantity", "qty", "closing qty"), "Quantity"),
     F("rate", "dec", False, ("rate", "closing rate", "avg rate", "average rate"), "Rate"),
     F("value", "dec", False, ("closing value", "value", "amount"), "Value", control=True)],
    ["item_name", "code", "uom", "qty", "rate", "value", "dedupe_key", "source_ref", "raw_json"],
    snapshot=True, key_fields=("item_name", "uom", "qty", "value"), dup_policy="occurrence", finalize=_fin_stock_summary, internal=True,
    notes="Item names rarely carry catalogue codes: matching against this list is advisory only."))

_reg(Profile(
    "invoice_items", "Invoice items (Tally item-wise sales)", "Actual invoiced lines: date, customer, voucher, item description, quantity, unit, rate.",
    "invoice_history",
    [F("invoice_date", "date", True, ("date", "voucher date", "invoice date"), "Date"),
     F("customer", "text", False, ("customer", "party name", "particulars", "party", "ledger"), "Customer"),
     F("lpo_no", "text", False, ("lpo no", "lpo", "po no", "order no", "customer po"), "LPO no."),
     F("voucher_type", "text", False, ("voucher type", "vch type"), "Voucher type"),
     F("invoice_no", "text", True, ("voucher no", "voucher number", "invoice no", "invoice number", "vch no", "vch no."), "Voucher no."),
     F("product", "text", True, ("item", "item name", "stock item", "description", "item description", "name of item"), "Item description"),
     F("qty", "dec", False, ("quantity", "qty", "billed quantity"), "Quantity"),
     F("uom", "text", False, ("uom", "unit", "units"), "Unit"),
     F("unit_price", "dec", False, ("rate", "unit rate", "unit price", "price"), "Rate"),
     F("sales_value", "dec", False, ("sales value", "amount", "value", "net sales", "taxable value"), "Sales value", control=True),
     F("level1", "text", False, ("level 1", "level1", "category", "stock group"), "Level 1"),
     F("sales_name", "text", False, ("sales name", "salesman", "sales person", "salesperson"), "Sales name"),
     F("division", "text", False, ("division", "dept", "department"), "Division")],
    ["invoice_no", "invoice_date", "customer", "line_no", "code", "product", "qty", "uom", "unit_price", "currency", "tax_treatment", "is_credit_note", "is_void",
     "voucher_type", "lpo_no", "sales_name", "division", "level1", "sales_value", "product_key", "dedupe_key", "data_flags", "source_ref", "raw_json"],
    kind="invoices", key_fields=("invoice_no", "invoice_date", "product", "qty", "uom", "unit_price", "sales_value"), dup_policy="occurrence", finalize=_fin_invoice,
    notes="No catalogue number is supplied. Product identity comes only from the approved crosswalk. Invoiced rate is not a quoted price."))

_reg(Profile(
    "sales_mi", "Sales & cost analytics (Sales YTD MI)", "Management sales / recorded cost / profit lines. Not an invoice history (no quantity, no code).",
    "sales_mi_lines",
    [F("sale_date", "date", False, ("date", "voucher date"), "Date"),
     F("voucher_no", "text", False, ("voucher no", "voucher number", "invoice no", "vch no", "inv number", "inv no", "invoice number"), "Voucher no."),
     F("customer", "text", True, ("customer", "party name", "particulars", "party"), "Customer"),
     F("item", "text", False, ("item", "item name", "description", "stock item", "material", "material description"), "Item"),
     F("net_sales", "dec", True, ("net sales", "sales", "net amount", "net", "sales value", "amount", "net amt"), "Net sales", control=True),
     F("recorded_cost", "dec", False, ("cost", "recorded cost", "cost of sales", "total cost", "cogs", "cost value"), "Recorded cost", control=True),
     F("gross_profit", "dec", False, ("gross profit", "profit", "gp", "gross margin"), "Gross profit", control=True),
     F("sales_name", "text", False, ("sales name", "salesman", "sales person", "salesperson"), "Sales name"),
     F("division", "text", False, ("division", "dept"), "Division")],
    ["sale_date", "voucher_no", "customer", "item", "net_sales", "recorded_cost", "gross_profit", "sales_name", "division", "dedupe_key", "source_ref", "raw_json"],
    key_fields=("sale_date", "voucher_no", "customer", "item", "net_sales", "recorded_cost"), dup_policy="occurrence", finalize=_fin_mi, internal=True,
    notes="Recorded cost on a line is NOT a verified current landed unit cost of any stock item."))

_reg(Profile(
    "customer_rollup", "Customer invoiced value by year", "Customer revenue per year (one column per year).", "year_rollups",
    [F("name", "text", True, ("customer", "customer name", "particulars", "party", "party name", "ledger"), "Customer")],
    ["dimension", "name", "year", "amount", "dedupe_key", "source_ref"], snapshot=True, key_fields=("dimension", "name", "year"), dup_policy="drop",
    explode=_explode_year("customer"), has_raw=False, internal=True,
    notes="Roll-up for reconciliation and repeat-order analysis. Not invoice lines."))

_reg(Profile(
    "supplier_rollup", "Supplier / brand invoiced value by year", "Sales revenue ATTRIBUTED to a supplier/brand. NOT a purchase or cost ledger.", "year_rollups",
    [F("name", "text", True, ("supplier", "supplier name", "manufacturer", "brand", "particulars", "principal", "party", "ledger"), "Supplier / brand")],
    ["dimension", "name", "year", "amount", "dedupe_key", "source_ref"], snapshot=True, key_fields=("dimension", "name", "year"), dup_policy="drop",
    explode=_explode_year("supplier"), has_raw=False, internal=True,
    notes="Revenue by supplier. Never subtract from sales to get margin; never use as landed cost."))

_reg(Profile(
    "pending_po", "Pending purchase orders", "Open order obligations (follow-up only; not reservations, not sales).", "pending_po_lines",
    [F("po_date", "date", False, ("date", "order date", "po date"), "Order date"),
     F("po_no", "text", False, ("order no", "po no", "order number", "ref no", "voucher no", "po number"), "Order no."),
     F("party", "text", False, ("party name", "party", "supplier", "customer", "particulars"), "Party"),
     F("item", "text", True, ("item", "item name", "name of item", "description", "stock item"), "Item"),
     F("code", "code", False, ("cat no", "catalogue no", "item code", "part no", "code"), "Code (if any)"),
     F("uom", "text", False, ("uom", "unit"), "Unit"),
     F("ordered_qty", "dec", False, ("ordered qty", "ordered", "order qty", "quantity", "qty"), "Ordered qty"),
     F("pending_qty", "dec", False, ("pending qty", "pending quantity", "balance qty", "balance", "pending", "balance quantity"), "Pending qty"),
     F("rate", "dec", False, ("rate", "unit rate", "price"), "Rate"),
     F("pending_amount", "dec", False, ("pending amount", "balance amount", "amount", "value", "pending value"), "Pending amount", control=True),
     F("due_date", "date", False, ("due on", "due date", "delivery date", "expected date"), "Due date")],
    ["po_date", "po_no", "party", "item", "code", "uom", "ordered_qty", "pending_qty", "rate", "pending_amount", "due_date", "flag", "dedupe_key", "source_ref", "raw_json"],
    snapshot=True, key_fields=("po_date", "po_no", "party", "item", "ordered_qty", "pending_qty", "pending_amount"), dup_policy="occurrence", finalize=_fin_po, internal=True,
    notes="Lines with zero/negative pending quantity are flagged, never dropped."))

_reg(Profile(
    "ar_due", "Customer payments due (receivables snapshot)", "Point-in-time due / not-due balance by customer. Internal advisory only.", "ar_balances",
    [F("customer", "text", True, ("customer", "party name", "particulars", "party", "ledger"), "Customer"),
     F("net_balance", "dec", False, ("net balance", "closing balance", "balance", "total", "outstanding"), "Net balance", control=True),
     F("due", "dec", False, ("due", "net due", "overdue", "due amount", "total due", "due amt"), "Due", control=True),
     F("not_due", "dec", False, ("not due", "net not due", "not yet due", "not due amount"), "Not due", control=True)],
    ["customer", "net_balance", "due", "not_due", "dedupe_key", "source_ref", "raw_json"],
    snapshot=True, key_fields=("customer",), dup_policy="drop", internal=True,
    notes="Never used to assert overdue days, default, or commission eligibility."))

_reg(Profile(
    "customer_list", "Customer list (Tally address book)", "Ledger customers: name, address, phone, e-mail, TRN. Identifiers kept as text.", "ledger_customers",
    [F("name", "text", True, ("name", "ledger name", "party name", "customer", "customer name", "particulars"), "Name"),
     F("address", "text", False, ("address", "mailing address", "address 1"), "Address"),
     F("phone", "text", False, ("phone", "telephone", "mobile", "contact no", "phone no", "tel"), "Phone"),
     F("email", "text", False, ("email", "e mail", "email id", "mail"), "E-mail"),
     F("trn", "text", False, ("trn", "tax registration number", "vat no", "gstin", "tax no"), "TRN")],
    ["name", "address", "phone", "email", "trn", "dedupe_key", "source_ref"], snapshot=True, key_fields=("name",), dup_policy="drop", finalize=_fin_ledger,
    has_raw=False, internal=True, notes="Contains personal data: local use only; never used for outreach without authorisation."))

_reg(Profile(
    "site_master", "Laboratory site master (lead database)", "Laboratory sites / opportunities. A lead is NOT a customer until linked and approved.", "lab_sites",
    [F("site_name", "text", True, ("site name", "site", "laboratory", "lab name", "facility", "name"), "Site name"),
     F("group_name", "text", False, ("group", "group name", "parent", "organisation", "organization"), "Group"),
     F("emirate", "text", False, ("emirate", "state", "region"), "Emirate"),
     F("city", "text", False, ("city", "location", "area"), "City"),
     F("technology", "text", False, ("technology", "lab technology", "lab type", "type"), "Technology"),
     F("tally_ledger_name", "text", False, ("tally ledger name", "ledger name", "tally name", "ledger"), "Tally ledger link")],
    ["site_name", "group_name", "emirate", "city", "technology", "tally_ledger_name", "dedupe_key", "source_ref"], snapshot=True, key_fields=("site_name", "city"),
    dup_policy="drop", has_raw=False, internal=True))

_reg(Profile(
    "quote_register", "Quotation register (past quotes)", "Historic MILAB quotation lines. Quoted prices are shown separately from invoiced prices.", "quote_history",
    [F("quote_no", "text", True, ("quote no", "quotation no", "quote number", "quotation number", "quote", "ref no"), "Quotation no."),
     F("quote_date", "date", False, ("quote date", "quotation date", "date"), "Quote date"),
     F("customer", "text", False, ("customer", "client", "company"), "Customer"),
     F("line_no", "text", False, ("line", "line no", "item no", "rfq no", "sl no"), "Line"),
     F("requested_code", "code", False, ("requested code", "rfq code"), "Requested code"),
     F("offered_code", "code", True, ("offered code", "catalogue", "cat no", "catalogue no", "code", "catalogue reference"), "Offered code"),
     F("brand", "text", False, ("brand", "make", "manufacturer"), "Brand"),
     F("qty", "dec", False, ("qty", "quantity"), "Quantity"),
     F("uom", "text", False, ("uom", "unit"), "Unit"),
     F("unit_price", "dec", False, ("unit price", "price", "selling price", "rate"), "Unit price"),
     F("currency", "text", False, ("currency", "ccy"), "Currency"),
     F("discount", "dec", False, ("discount",), "Discount"),
     F("delivery", "text", False, ("delivery", "lead time"), "Delivery"),
     F("status", "text", False, ("status",), "Status"),
     F("approval", "text", False, ("approval", "approved by"), "Approval"),
     F("revision", "text", False, ("revision", "rev"), "Revision")],
    ["quote_no", "quote_date", "customer", "line_no", "requested_code", "offered_code", "brand", "qty", "uom", "unit_price", "currency", "discount", "delivery",
     "status", "approval", "revision", "dedupe_key", "source_ref", "raw_json"],
    kind="quotes", key_fields=("quote_no", "line_no", "revision", "offered_code"), dup_policy="occurrence", internal=True,
    notes="A real quotation register was not supplied with the 2.2 data room. Quotes created in QuoteMaster are archived separately."))

_reg(Profile(
    "supplier_quote", "Supplier price list / quote", "Current supplier prices. Becomes verified landed cost ONLY if a landed-cost column is mapped.", "supplier_prices",
    [F("supplier", "text", False, ("supplier", "vendor", "manufacturer"), "Supplier"),
     F("quote_ref", "text", False, ("quote ref", "quote no", "quotation no", "reference"), "Quote ref"),
     F("quote_date", "date", False, ("quote date", "date", "price date"), "Quote date"),
     F("valid_until", "date", False, ("valid until", "validity", "valid till", "expiry"), "Valid until"),
     F("sku", "code", True, ("cat no", "catalogue no", "catalogue number", "part no", "item code", "sku", "code", "product code"), "Catalogue no."),
     F("description", "text", False, ("description", "item description", "product"), "Description"),
     F("uom", "text", False, ("uom", "unit"), "Unit"),
     F("pack_size", "text", False, ("pack size", "pack", "pack qty"), "Pack size"),
     F("unit_price", "dec", False, ("unit price", "price", "list price", "net price"), "Unit price"),
     F("currency", "text", False, ("currency", "ccy"), "Currency"),
     F("price_basis", "text", False, ("price basis", "incoterm", "basis"), "Price basis"),
     F("landed_cost", "dec", False, ("landed cost", "landed", "landed unit cost"), "Landed unit cost (AED)")],
    ["supplier", "quote_ref", "quote_date", "valid_until", "sku", "description", "uom", "pack_size", "unit_price", "currency", "price_basis", "landed_cost",
     "dedupe_key", "source_ref"], key_fields=("supplier", "quote_ref", "sku", "unit_price", "pack_size"), dup_policy="occurrence", has_raw=False, internal=True))

_reg(Profile(
    "price_list", "Manufacturer price list", "Reusable list-price import for ANY manufacturer: catalogue no., pack, currency, list price, discount, net price, effective date, version.",
    "price_list_items",
    [F("manufacturer", "text", False, ("manufacturer", "brand", "make", "supplier"), "Manufacturer"),
     F("sku", "code", True, ("cat no", "catalogue no", "catalog no", "catalogue number", "catalog number", "part no", "part number", "item code", "product code", "order no", "order number", "sku", "code"), "Catalogue no."),
     F("description", "text", False, ("description", "item description", "product", "product name", "title", "name"), "Description"),
     F("pack_size", "text", False, ("pack size", "pack", "pack qty", "pkg", "packaging", "qty per pack", "unit size"), "Pack size"),
     F("uom", "text", False, ("uom", "unit", "unit of measure"), "Unit"),
     F("currency", "text", False, ("currency", "ccy"), "Currency"),
     F("list_price", "dec", False, ("list price", "price", "unit price", "catalogue price", "catalog price", "rrp", "msrp"), "List price"),
     F("discount", "text", False, ("discount", "discount %", "disc", "disc %", "discount percent"), "Discount (%)"),
     F("net_price", "dec", False, ("net price", "net purchase price", "our price", "purchase price", "dealer price", "cost price", "net"), "Net purchase price"),
     F("effective_date", "date", False, ("effective date", "valid from", "price date", "date"), "Effective date"),
     F("list_version", "text", False, ("version", "price list version", "revision", "list version"), "List version")],
    ["manufacturer", "sku", "description", "pack_size", "uom", "currency", "list_price", "discount", "net_price", "effective_date", "list_version", "dedupe_key", "source_ref"],
    key_fields=("manufacturer", "sku", "pack_size", "list_price", "net_price"), dup_policy="occurrence", finalize=_fin_price_list, has_raw=False, internal=True,
    notes="A price list is COST/LIST evidence. It is never a verified landed cost and never a selling price. Catalogue numbers are kept exactly as written."))

_reg(Profile(
    "derived_report", "Churned / Dropped-item reports (derived views)", "Derived subsets of invoice history.", "invoice_history", [], [], derived=True,
    notes="These Churned-customer and Dropped-item reports are DERIVED from the invoice history. Importing them would count the same sales twice. "
          "Import the primary 'Invoice items' file instead; QuoteMaster computes dormant-customer and dropped-item views from it (Data Center > Analytics)."))
