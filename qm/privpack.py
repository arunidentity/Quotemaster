"""QuoteMaster 2.6.0 - private MILAB data package and one-click activation.

A package is ONE zip (.qmdata) that holds the owner's own source files (Tally exports, historical quotations) plus a manifest with a SHA-256 for
every file. Activation takes a backup, then loads the files through the SAME validated importers the Data Center uses, so it is incremental and
safe to repeat: files already imported are recognised and skipped, nothing is overwritten, customers are only proposed (never silently merged).
The package is private business data: it is built on the owner's machine / delivered privately and is never committed to the public repository.
"""
import hashlib
import json
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from . import bizload, hist_import

PACKAGE_EXT = ".qmdata"
FORMAT = "milab-private-data/1"


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def build_package(files, dest, owner="MILAB Scientific", note="", expected=None):
    """files: iterable of (path, role) with role in business|quotation|reference. Writes dest.qmdata. Source files are only read."""
    dest = Path(dest)
    man = {"format": FORMAT, "built_at": _now(), "owner": owner, "note": note, "files": [], "expected": expected or {}}
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for p, role in files:
            p = Path(p)
            arc = f"{role}/{hist_import.strip_id(p.name)}"
            i = 1
            while any(f["arc"] == arc for f in man["files"]):
                arc = f"{role}/{i}_{hist_import.strip_id(p.name)}"
                i += 1
            z.write(p, arc)
            man["files"].append({"arc": arc, "role": role, "name": p.name, "size": p.stat().st_size, "sha256": _sha(p)})
        z.writestr("MANIFEST.json", json.dumps(man, indent=1, ensure_ascii=False))
    return dest


def read_manifest(pkg):
    with zipfile.ZipFile(pkg) as z:
        man = json.loads(z.read("MANIFEST.json"))
    if man.get("format") != FORMAT:
        raise ValueError("This is not a MILAB private data package (wrong format).")
    return man


def verify(pkg):
    """Check every file's SHA-256 against the manifest. Returns list of problems (empty = intact)."""
    bad = []
    man = read_manifest(pkg)
    with zipfile.ZipFile(pkg) as z:
        for f in man["files"]:
            try:
                h = hashlib.sha256(z.read(f["arc"])).hexdigest()
            except KeyError:
                bad.append(f"missing: {f['arc']}")
                continue
            if h != f["sha256"]:
                bad.append(f"checksum mismatch: {f['arc']}")
    return bad


def activate(db, pkg, currency="AED", backup_fn=None, progress=None, actor="activation", keep_dir=None):
    """Load a verified package into `db`. Returns a result dict (also what the wizard shows). Safe to run twice."""
    say = progress or (lambda m: None)
    problems = verify(pkg)
    if problems:
        raise ValueError("The package is damaged or was altered: " + "; ".join(problems[:3]))
    man = read_manifest(pkg)
    backup = backup_fn() if backup_fn else None
    say("Backup taken" if backup else "No backup needed (empty database)")
    res = {"package": str(pkg), "backup": str(backup) if backup else None, "business": [], "quotation_batch": None, "skipped": [], "started": _now()}
    tmp = Path(tempfile.mkdtemp(prefix="qm_act_"))
    try:
        with zipfile.ZipFile(pkg) as z:
            z.extractall(tmp)
        business = [tmp / f["arc"] for f in man["files"] if f["role"] == "business"]
        quotes = [tmp / f["arc"] for f in man["files"] if f["role"] == "quotation"]
        # keep original names for recognition (arc already has the id prefix stripped)
        for p in sorted(business):
            say(f"Loading {p.name} ...")
            res["business"] += bizload.load(db, p, currency, actor=actor, supersede=True, backup=False)
        if quotes:
            say(f"Reading {len(quotes)} historical quotation documents ...")
            from . import paths as _paths
            res["quotation_batch"] = hist_import.import_paths(db, quotes, kind="activation", folder=str(pkg), keep_dir=keep_dir or (_paths.data_dir() / "history_sources"))
            from . import intel_mirror
            res["mirrored_to_quote_history"] = intel_mirror.mirror_quote_history(db)
        db.execute("INSERT INTO audit_log(at,actor,action,detail_json) VALUES(?,?,?,?)", (_now(), actor, "private_data_activation",
                   json.dumps({"package": Path(pkg).name, "built_at": man.get("built_at"), "backup": res["backup"], "files": len(man["files"])})))
        db.commit()
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
    res["finished"] = _now()
    res["summary"] = summary(db)
    exp = man.get("expected") or {}
    res["checks"] = [{"what": k, "expected": v, "actual": res["summary"].get(k), "ok": res["summary"].get(k) == v} for k, v in exp.items()]
    return res


def summary(db):
    def n(sql):
        try:
            return db.execute(sql).fetchone()[0]
        except Exception:
            return None
    return {
        "invoice_lines": n("SELECT COUNT(*) FROM invoice_history t JOIN import_batches b ON b.id=t.batch_id WHERE b.status='committed'"),
        "stock_records": n("SELECT COUNT(*) FROM stock_items t JOIN import_batches b ON b.id=t.batch_id WHERE b.status IN ('committed')"),
        "stock_valuation_records": n("SELECT COUNT(*) FROM stock_control_items t JOIN import_batches b ON b.id=t.batch_id WHERE b.status IN ('committed')"),
        "tally_customers": n("SELECT COUNT(*) FROM ledger_customers t JOIN import_batches b ON b.id=t.batch_id WHERE b.status IN ('committed')"),
        "pending_order_lines": n("SELECT COUNT(*) FROM pending_po_lines t JOIN import_batches b ON b.id=t.batch_id WHERE b.status IN ('committed')"),
        "receivable_balances": n("SELECT COUNT(*) FROM ar_balances t JOIN import_batches b ON b.id=t.batch_id WHERE b.status IN ('committed')"),
        "mi_sales_lines": n("SELECT COUNT(*) FROM sales_mi_lines t JOIN import_batches b ON b.id=t.batch_id WHERE b.status='committed'"),
        "historical_quotations": n("SELECT COUNT(*) FROM hist_quotes WHERE is_canonical=1"),
        "quotation_lines": n("SELECT COUNT(*) FROM hist_lines l JOIN hist_quotes q ON q.id=l.quote_id WHERE q.is_canonical=1"),
        "historical_quoted_prices": n("SELECT COUNT(*) FROM hist_prices WHERE kind='quoted_selling'"),
        "product_master_entries": n("SELECT COUNT(*) FROM hist_products"),
    }


def collect_sources(folders, exclude_names=("QuoteMaster-2.5", "PRICE_LIST"), recursive=True):
    """Sort files into package roles by CONTENT (not just name): recognised Tally/MI workbooks -> business; Word/PDF/zip that parse as MILAB
    quotations -> quotation. Returns (files, skipped) with a reason per skipped file. Identical content is included once."""
    from . import hist_extract as X
    seen, files, skipped = set(), [], []
    for folder in folders:
        for p in hist_import.scan_folder(folder, recursive):
            if any(x.upper() in p.name.upper() for x in exclude_names) or p.name.startswith("~$"):
                continue
            sha = _sha(p)
            if sha in seen:
                skipped.append((p.name, "identical content already selected"))
                continue
            ext = p.suffix.lower()
            role = None
            try:
                if ext in (".xlsx", ".xlsm"):
                    rec = bizload.recognise(p)
                    role = "business" if rec and not rec[0].get("refused") else None
                    if rec and rec[0].get("refused"):
                        skipped.append((p.name, rec[0]["reason"]))
                        continue
                elif ext in (".docx", ".pdf"):
                    r = X.extract(p)
                    role = "quotation" if r.get("is_quotation") else None
                elif ext == ".zip" and "RAF-REQ" in p.name.upper():
                    role = "quotation"
            except Exception as e:
                skipped.append((p.name, f"unreadable: {type(e).__name__}"))
                continue
            if role:
                seen.add(sha)
                files.append((p, role))
            elif not any(s[0] == p.name for s in skipped):
                skipped.append((p.name, "not a recognised business report or MILAB quotation (catalogued only)"))
    return files, skipped
