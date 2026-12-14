"""QuoteMaster 2.6.0 - audited import of historical documents into the private history tables.

Rules enforced here (see docs/HISTORY_AUDIT_2.6.md):
* originals are only ever read;  * every import is one batch with a pre-import backup and can be rolled back;
* identical files are detected by SHA-256 and recorded as duplicates, never double counted;
* the MIQS numbering ledger is NEVER written during import - numbers are only reconciled in hist_number_audit;
* values that cannot be read stay NULL; heuristic (PDF) lines that do not reconcile are kept but excluded from price history.
"""
import hashlib
import json
import os
import re
import shutil
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from . import customers as cust
from . import hist_extract as X

SKIP_NAMES = {".saved-uploads.jsonl"}
GENERIC_ATTN = re.compile(r"(?i)\b(procurement|purchas\w*|supply|team|department|dept|section|division|laborator\w*|lab|unit|office|accounts?|buyer|tender|committee|contracts?)\b")
PERSON_RE = re.compile(r"(?i)^(mr|mrs|ms|miss|dr|eng|prof)\b\.?\s")
CITY_RE = re.compile(r"(?i)^(dubai|abu dhabi|sharjah|ajman|fujairah|ras al khaimah|umm al quwain|al ain|u\.?a\.?e\.?|uae|dubai,? u\.?a\.?e\.?|abu dhabi,? u\.?a\.?e\.?|sharjah,? u\.?a\.?e\.?)[\s,.]*$")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def strip_id(name):
    return re.sub(r"^[0-9a-f]{8}-", "", name)


# ------------------------------------------------------------ classification
def classify_name(name):
    n = strip_id(name).lower()
    ext = Path(n).suffix
    if "dropped_items" in n or "churned_customers" in n or "by_customer_-_invoiced" in n or "by_supplier_-_invoiced" in n:
        return "derived_report"
    if "item_wise_sales" in n or "sales_2026_ytd" in n:
        return "sales_history"
    if "customer_list" in n:
        return "customer_list"
    if "stock_list" in n or "inventory_movement" in n:
        return "inventory"
    if "pending_pos" in n or "due_customer_payment" in n:
        return "ledger_report"
    if re.search(r"price[_ ]?list|pricelist|\bpl\b|price_entry|pricing|gbepricelist|prices list", n) or ("price" in n and ext in (".xlsx", ".xlsb", ".pdf")):
        return "supplier_price_list"
    if re.match(r"^(po[-_]|po\d)", n) or "purchase_order" in n:
        return "customer_po"
    if re.search(r"undertak|letter", n):
        return "letter"
    if re.search(r"rfq|rfx|boq|requirements|summary\.rfq|order_list|final_rfq_list|raf-req|tender|public", n):
        return "customer_rfq"
    if ext in (".jpg", ".jpeg", ".png"):
        return "image"
    if "miqs" in n or "offer" in n or "quotation" in n or "quote" in n:
        return "quotation"
    return "other"


def derive_status(name, parsed):
    n = strip_id(name).upper()
    rev = 0
    m = re.search(r"(?:^|[_ .-])R(\d{1,2})(?:[_ .-]|$)", n)
    if m:
        rev = int(m.group(1))
    else:
        m = re.search(r"DRAFT(\d)", n)
        if m:
            rev = int(m.group(1))
    if "DRAFT" in n or parsed.get("number_state") != "assigned" or (parsed.get("date_text") or "").upper() == "DRAFT":
        st = "revised" if rev and "DRAFT" not in n else "draft"
    elif m and re.search(r"(?:^|[_ .-])R\d", n):
        st = "revised"
    else:
        st = "final"
    return st, rev


def classify_attn(attn):
    """-> ('person'|'department'|None, text)."""
    a = (attn or "").strip()
    if not a:
        return None, ""
    if PERSON_RE.match(a) or (not GENERIC_ATTN.search(a) and re.search(r"[A-Za-z]{2,}\s+[A-Za-z]{2,}", a)):
        return "person", a
    return "department", a


# ------------------------------------------------------------ import
def _already(db, sha):
    return db.execute("SELECT id FROM hist_documents WHERE sha256=? AND doc_state<>'duplicate'", (sha,)).fetchone()


def _add_doc(db, batch, path, name, doc_class, state="unique", dup=None, parse="ok", flags=None, note=None, sha=None, size=None):
    cur = db.execute("INSERT INTO hist_documents(batch_id,sha256,path,name,ext,size,doc_class,doc_state,duplicate_of,parse_state,flags_json,note,imported_at) "
                     "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     (batch, sha, str(path), name, Path(name).suffix.lower(), size, doc_class, state, dup, parse, json.dumps(flags or [], ensure_ascii=False), note, now()))
    return cur.lastrowid


def _fp(parsed, cust_key):
    base = "|".join([cust_key or "", (parsed.get("rfq_ref") or "").upper(), (parsed.get("subject") or "").upper()])
    return hashlib.sha1(base.encode()).hexdigest()[:10].upper()


def _insert_quote(db, doc_id, name, p):
    cname = p.get("customer_name")
    ckey = cust.name_key(cname) if cname else None
    status, rev = derive_status(name, p)
    qkey = p["quote_no"] if p.get("quote_no") else "UNNUMBERED:" + _fp(p, ckey)
    kind, attn = classify_attn(p.get("attn"))
    dept = None
    extra = [x for x in (p.get("address_lines") or []) if not CITY_RE.match(x.strip()) and not re.match(r"(?i)^attn", x)]
    if kind == "department":
        dept = attn
    if extra:
        dept = (dept + " / " if dept else "") + " / ".join(extra)
    contact = attn if kind == "person" else None
    flags = list(p.get("flags") or [])
    cur = db.execute(
        "INSERT INTO hist_quotes(doc_id,quote_key,quote_no,number_state,revision,status,quote_date,date_text,customer_name,customer_key,department,contact_name,"
        "rfq_ref,trn,subject,title,currency,subtotal_fils,vat_fils,total_fils,supplier_text,delivery,payment,validity,warranty,line_count,priced_lines,flags_json,header_raw,created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (doc_id, qkey, p.get("quote_no"), p.get("number_state", "placeholder"), rev, status, p.get("date"), p.get("date_text"), cname, ckey, dept, contact,
         p.get("rfq_ref"), p.get("trn"), p.get("subject"), p.get("title"), p.get("currency"), X.fils(p.get("subtotal")), X.fils(p.get("vat")), X.fils(p.get("total")),
         p.get("supplier"), p.get("delivery"), p.get("payment"), p.get("validity"), p.get("warranty"),
         len(p["lines"]), sum(1 for L in p["lines"] if L.get("priced")), json.dumps(flags, ensure_ascii=False), json.dumps({"quote_no_raw": p.get("quote_no_raw"), "attn": p.get("attn"), "customer_lines": p.get("customer_lines")}, ensure_ascii=False), now()))
    qid = cur.lastrowid
    for i, L in enumerate(p["lines"], start=1):
        heur = bool(L.get("heuristic"))
        trusted = 1
        lflags = list(L.get("flags") or [])
        if heur and not L.get("verified_arith"):
            trusted = 0
        if L.get("priced") and L.get("amount") is None and not L.get("is_alt") and not heur:
            lflags.append("amount missing")
        cat = L.get("catalogue")
        if cat and cat.strip().upper() in ("N/A", "NA", "-", "NO QUOTE", ""):
            cat = None if cat.strip().upper() in ("N/A", "NA", "-", "") else cat
        catk = re.sub(r"\s+", "", cat.upper()) if cat else None
        db.execute(
            "INSERT INTO hist_lines(quote_id,line_no,rfq_no,is_alt,section,uom,qty_text,qty_num,title,brand,coo,pack,spec,catalogue,cat_key,unit_price_fils,unit_price_text,amount_fils,"
            "currency,priced,no_quote,confidence,trusted,flags_json,src_ref,raw_json) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (qid, i, L.get("rfq_no"), int(bool(L.get("is_alt"))), L.get("section"), L.get("uom"), L.get("qty"), L.get("qty_num"), L.get("title"), L.get("brand"), L.get("coo"),
             L.get("pack"), L.get("spec"), cat, catk, X.fils(L.get("unit_price")), L.get("unit_price_text"), X.fils(L.get("amount")), L.get("currency"),
             int(bool(L.get("priced"))), int(bool(L.get("no_quote"))), "heuristic" if heur else "exact", trusted, json.dumps(lflags), L.get("src"), json.dumps(L.get("raw"), ensure_ascii=False)))
    return qid


def import_paths(db, paths, kind="import", folder=None, backup_fn=None, ocr=True, keep_dir=None, record_duplicates=True):
    """Import a list of files. Returns the batch id. `backup_fn()` is called once before the first write.
    record_duplicates=False (used by private-data activation): an already-imported file is only counted, no document row is written, and a batch
    that adds nothing new is removed again - so repeating an activation never grows the tables. Returns None for such a no-op."""
    backup = backup_fn() if backup_fn else None
    cur = db.execute("INSERT INTO hist_batches(kind,started_at,folder,backup_path) VALUES(?,?,?,?)", (kind, now(), folder, str(backup) if backup else None))
    batch = cur.lastrowid
    tmp = Path(tempfile.mkdtemp(prefix="qm_hist_"))
    counts = {"files": 0, "unique": 0, "duplicate": 0, "quotations": 0, "rejected": 0, "lines": 0, "uncertain": 0}
    work = []
    try:
        for p in paths:
            p = Path(p)
            if p.name in SKIP_NAMES or not p.is_file():
                continue
            if p.suffix.lower() == ".zip":
                try:
                    with zipfile.ZipFile(p) as z:
                        members = [m for m in z.infolist() if not m.is_dir()]
                        base = _already_zip(db, p)
                        if base and not record_duplicates:
                            counts["files"] += 1
                            counts["duplicate"] += 1
                            continue
                        d = _add_doc(db, batch, p, p.name, "container", "unique" if not base else "duplicate", dup=base, parse="not_parsed",
                                     note=f"zip with {len(members)} files", sha=X.sha256_file(p), size=p.stat().st_size)
                        counts["files"] += 1
                        counts["duplicate" if base else "unique"] += 1
                        if base:
                            continue
                        for m in members:
                            if m.file_size > 60 * 1024 * 1024 or ".." in m.filename:
                                continue
                            dest = tmp / (hashlib.md5((str(p) + m.filename).encode()).hexdigest() + "_" + Path(m.filename).name)
                            with z.open(m) as src, open(dest, "wb") as out:
                                shutil.copyfileobj(src, out)
                            work.append((dest, f"{p.name}!{m.filename}", Path(m.filename).name))
                except zipfile.BadZipFile:
                    _add_doc(db, batch, p, p.name, "container", "rejected", parse="rejected", flags=["not a valid zip"], sha=X.sha256_file(p), size=p.stat().st_size)
                    counts["files"] += 1
                    counts["rejected"] += 1
            else:
                work.append((p, str(p), p.name))
        for real, shown, name in work:
            counts["files"] += 1
            sha = X.sha256_file(real)
            size = real.stat().st_size
            prev = _already(db, sha)
            if prev and not record_duplicates:
                counts["duplicate"] += 1
                continue
            if prev:
                _add_doc(db, batch, shown, name, "duplicate", "duplicate", dup=prev["id"], parse="not_parsed", sha=sha, size=size, note="identical content (SHA-256) already imported")
                counts["duplicate"] += 1
                continue
            if keep_dir:          # keep a private copy so "Open original document" still works after the temp/extract folder is gone
                kd = Path(keep_dir)
                kd.mkdir(parents=True, exist_ok=True)
                kept = kd / f"{sha[:12]}_{re.sub(r'[^A-Za-z0-9._ -]', '_', name)}"
                if not kept.exists():
                    shutil.copy2(real, kept)
                shown = f"{kept}" + (f"   [from {shown.split('!')[0]}]" if "!" in shown else "")
                shown_path = str(kept)
            else:
                shown_path = shown
            cls = classify_name(name)
            ext = real.suffix.lower()
            parsed = None
            flags, parse_state, note = [], "not_parsed", None
            if ext in (".docx", ".pdf") and cls in ("quotation", "customer_rfq", "other", "letter", "customer_po"):
                try:
                    parsed = X.extract(real)
                except Exception as e:      # a corrupt file must not stop the batch
                    parsed = None
                    flags.append(f"read error: {type(e).__name__}")
                    parse_state = "rejected"
                if parsed and parsed.get("is_quotation"):
                    cls = "quotation"
                    parse_state = "ok"
                    if parsed.get("flags"):
                        parse_state = "partial" if any("heuristic" in f or "verified" in f for f in parsed["flags"]) else "ok"
                    flags += parsed.get("flags", [])
                elif parsed is not None and cls == "quotation":
                    cls = "other"
                    flags.append("named like a quotation but no MILAB quotation layout found")
                    parse_state = "uncertain"
            elif cls == "image" and ocr:
                txt = _ocr(real)
                note = ("OCR text sample: " + re.sub(r"\s+", " ", txt)[:160]) if txt else "no OCR text"
                parse_state = "uncertain"
                flags.append("image: needs manual verification")
                if re.search(r"(?i)purchase order|\bLPO\b", txt or ""):
                    cls = "customer_po"
                elif re.search(r"(?i)\brfq\b|request for quot|tender|quotation", txt or ""):
                    cls = "customer_rfq"
            elif ext == ".txt":
                t = real.read_text(errors="ignore")[:4000]
                note = "text sample: " + re.sub(r"\s+", " ", t)[:140]
                parse_state = "not_parsed"
            doc = _add_doc(db, batch, shown_path, name, cls, "unique", parse=parse_state, flags=flags, note=((note + "; ") if note else "") + ("original: " + shown if shown != shown_path else ""), sha=sha, size=size)
            counts["unique"] += 1
            if parsed and parsed.get("is_quotation"):
                qid = _insert_quote(db, doc, name, parsed)
                counts["quotations"] += 1
                counts["lines"] += len(parsed["lines"])
                counts["uncertain"] += sum(1 for L in parsed["lines"] if L.get("heuristic") and not L.get("verified_arith"))
        counts["rejected"] += db.execute("SELECT COUNT(*) FROM hist_documents WHERE batch_id=? AND doc_state='rejected'", (batch,)).fetchone()[0]
        if not record_duplicates and counts["unique"] == 0 and counts["rejected"] == 0:
            db.execute("DELETE FROM hist_batches WHERE id=?", (batch,))      # nothing new: leave no empty / duplicate-only batch behind
            db.commit()
            return None
        rebuild_derived(db)
        db.execute("UPDATE hist_batches SET status='done', finished_at=?, counts_json=? WHERE id=?", (now(), json.dumps(counts), batch))
        db.commit()
    except Exception:
        db.rollback()
        db.execute("INSERT OR IGNORE INTO hist_batches(id,kind,started_at,status) VALUES(?,?,?,?)", (batch, kind, now(), "failed"))
        db.execute("UPDATE hist_batches SET status='failed', finished_at=? WHERE id=?", (now(), batch))
        db.commit()
        raise
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return batch


def _already_zip(db, p):
    r = _already(db, X.sha256_file(p))
    return r["id"] if r else None


def _ocr(path):
    import subprocess
    try:
        return subprocess.run(["tesseract", str(path), "-", "--psm", "6"], capture_output=True, text=True, timeout=90).stdout
    except Exception:
        return ""


def scan_folder(folder, recursive=True):
    out = []
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for f in sorted(files):
            p = Path(root) / f
            if f.startswith(("~$", ".")) or f in SKIP_NAMES or not p.is_file():
                continue
            out.append(p)
        if not recursive:
            break
    return out


# ------------------------------------------------------------ derived data
def _sortkey(r, ext_of=None):
    rank = {"final": 3, "revised": 2, "draft": 1}[r["status"]]
    exact = 1 if (ext_of or {}).get(r["doc_id"]) == ".docx" else 0      # a Word original beats a PDF rendering of the same quotation
    return (rank, r["revision"], r["priced_lines"], r["line_count"], exact, r["id"])


def rebuild_derived(db):
    """Recompute canonical versions, products, prices, search index, candidates and the number audit from the stored lines (idempotent)."""
    db.execute("DELETE FROM hist_prices WHERE kind='quoted_selling'")
    db.execute("DELETE FROM hist_fts")
    db.execute("UPDATE hist_lines SET product_id=NULL")
    db.execute("DELETE FROM hist_products")
    db.execute("DELETE FROM hist_conflicts WHERE kind IN ('multiple_versions','number_reused')")
    rows = db.execute("SELECT * FROM hist_quotes").fetchall()
    groups = {}
    for r in rows:
        groups.setdefault(r["quote_key"], []).append(r)
    canon = set()
    ext_of = {r["id"]: r["ext"] for r in db.execute("SELECT id, ext FROM hist_documents")}
    for key, g in groups.items():
        g.sort(key=lambda r: _sortkey(r, ext_of), reverse=True)
        canon.add(g[0]["id"])
        custs = {x["customer_key"] for x in g if x["customer_key"]}
        same_content = len({(x["line_count"], x["priced_lines"], x["total_fils"], x["status"]) for x in g}) == 1
        if len(g) > 1 and not same_content:
            diff = [{"quote_id": x["id"], "doc": x["doc_id"], "status": x["status"], "rev": x["revision"], "lines": x["line_count"], "priced": x["priced_lines"], "total_fils": x["total_fils"]} for x in g]
            db.execute("INSERT INTO hist_conflicts(kind,ref,detail_json,created_at) VALUES('multiple_versions',?,?,?)", (key, json.dumps(diff), now()))
        if len(custs) > 1 and not key.startswith("UNNUMBERED"):
            db.execute("INSERT INTO hist_conflicts(kind,ref,detail_json,created_at) VALUES('number_reused',?,?,?)", (key, json.dumps(sorted(custs)), now()))
    db.execute("UPDATE hist_quotes SET is_canonical=0")
    if canon:
        db.execute(f"UPDATE hist_quotes SET is_canonical=1 WHERE id IN ({','.join(map(str, canon))})")
    # customers link
    db.execute("UPDATE hist_quotes SET customer_id=(SELECT id FROM customers c WHERE c.name_key=hist_quotes.customer_key AND c.status='active')")
    # products / prices / fts from canonical, trusted, catalogued lines
    lines = db.execute("SELECT l.*, q.quote_date, q.customer_key, q.customer_name, q.status qstatus, q.currency qcur, q.doc_id FROM hist_lines l JOIN hist_quotes q ON q.id=l.quote_id "
                       "WHERE q.is_canonical=1 ORDER BY q.quote_date, l.id").fetchall()
    for l in lines:
        pid = None
        if l["cat_key"]:
            bk = X.norm_key(l["brand"]) if l["brand"] else ""
            pk = X.norm_key(l["pack"]) if l["pack"] else ""
            r = db.execute("SELECT id FROM hist_products WHERE cat_key=? AND brand_key=? AND pack_key=?", (l["cat_key"], bk, pk)).fetchone()
            if r:
                pid = r["id"]
                db.execute("UPDATE hist_products SET last_seen=MAX(COALESCE(last_seen,''),COALESCE(?,'')), times_quoted=times_quoted+1, description=COALESCE(?,description) WHERE id=?", (l["quote_date"], l["title"], pid))
            else:
                pid = db.execute("INSERT INTO hist_products(cat_key,catalogue,brand,brand_key,pack,pack_key,description,first_seen,last_seen,times_quoted) VALUES(?,?,?,?,?,?,?,?,?,1)",
                                 (l["cat_key"], l["catalogue"], l["brand"], bk, l["pack"], pk, l["title"], l["quote_date"], l["quote_date"])).lastrowid
            db.execute("UPDATE hist_lines SET product_id=? WHERE id=?", (pid, l["id"]))
        if l["priced"] and l["trusted"] and l["unit_price_fils"] is not None and not l["no_quote"]:
            db.execute("INSERT INTO hist_prices(product_id,line_id,kind,price_fils,currency,qty,as_of,customer_key,customer_name,doc_id,src_ref,verified) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                       (pid, l["id"], "quoted_selling", l["unit_price_fils"], l["currency"] or l["qcur"] or "AED", l["qty_num"], l["quote_date"], l["customer_key"], l["customer_name"], l["doc_id"],
                        l["src_ref"], int(l["qstatus"] == "final")))
        db.execute("INSERT INTO hist_fts(rowid,title,spec,catalogue,brand,customer) VALUES(?,?,?,?,?,?)", (l["id"], l["title"] or "", l["spec"] or "", l["catalogue"] or "", l["brand"] or "", l["customer_name"] or ""))
    _rebuild_candidates(db)
    reconcile_numbers(db)


def _rebuild_candidates(db):
    keep = {r["customer_key"]: r["state"] for r in db.execute("SELECT customer_key,state FROM hist_customer_candidates WHERE state IN ('activated','skipped')")}
    db.execute("DELETE FROM hist_customer_candidates")
    db.execute("DELETE FROM hist_contact_candidates WHERE state='new'")
    qs = db.execute("SELECT customer_key, MIN(customer_name) name, COUNT(*) n, MIN(quote_date) d0, MAX(quote_date) d1, MAX(customer_id) cid FROM hist_quotes WHERE is_canonical=1 AND customer_key IS NOT NULL GROUP BY customer_key").fetchall()
    loose = {}
    for q in qs:
        loose.setdefault(cust.loose_key(q["name"]), []).append(q["customer_key"])
    for q in qs:
        state = keep.get(q["customer_key"]) or ("matched" if q["cid"] else "new")
        same = [k for k in loose[cust.loose_key(q["name"])] if k != q["customer_key"]]
        db.execute("INSERT INTO hist_customer_candidates(customer_key,name,loose_key,customer_id,quotes,first_date,last_date,state,possible_same_as) VALUES(?,?,?,?,?,?,?,?,?)",
                   (q["customer_key"], q["name"], cust.loose_key(q["name"]), q["cid"], q["n"], q["d0"], q["d1"], state, ",".join(same) or None))
    for r in db.execute("SELECT customer_key, contact_name, department, COUNT(*) n, MAX(quote_date) d FROM hist_quotes WHERE is_canonical=1 AND customer_key IS NOT NULL GROUP BY customer_key, contact_name, department"):
        for nm, kind in ((r["contact_name"], "person"), (r["department"], "department")):
            if nm:
                db.execute("INSERT INTO hist_contact_candidates(customer_key,name,kind,quotes,last_date) VALUES(?,?,?,?,?) ON CONFLICT(customer_key,name) DO UPDATE SET quotes=quotes+excluded.quotes, last_date=MAX(COALESCE(last_date,''),COALESCE(excluded.last_date,''))",
                           (r["customer_key"], nm, kind, r["n"], r["d"]))


def reconcile_numbers(db):
    """Audit only: report each historical MIQS number against the numbering ledger. Never writes to numbering_ledger."""
    nums = db.execute("SELECT quote_no, COUNT(*) n FROM hist_quotes WHERE quote_no IS NOT NULL GROUP BY quote_no").fetchall()
    have_ledger = db.execute("SELECT name FROM sqlite_master WHERE name='numbering_ledger'").fetchone()
    for r in nums:
        st = "ledger_unavailable"
        if have_ledger:
            n = r["quote_no"]
            hit = db.execute("SELECT 1 FROM numbering_ledger WHERE event IN ('issued','adopted','legacy') AND (number=? OR number LIKE ?)", (n, n + "/%")).fetchone()
            lib = db.execute("SELECT 1 FROM quote_library WHERE number=? OR number LIKE ?", (n, n + "/%")).fetchone() if db.execute("SELECT name FROM sqlite_master WHERE name='quote_library'").fetchone() else None
            st = "in_ledger" if hit else ("in_library_not_ledger" if lib else "not_in_ledger")
        db.execute("INSERT INTO hist_number_audit(quote_no,found_in_docs,ledger_state) VALUES(?,?,?) ON CONFLICT(quote_no) DO UPDATE SET found_in_docs=excluded.found_in_docs, ledger_state=excluded.ledger_state", (r["quote_no"], r["n"], st))


def adopt_numbers(db, quote_nos, actor):
    """Explicit, operator-driven: record historical numbers in the ledger as 'adopted'. Never called by import."""
    from . import numbering
    done = []
    with numbering.txn(db):
        for n in quote_nos:
            row = db.execute("SELECT * FROM hist_number_audit WHERE quote_no=?", (n,)).fetchone()
            if not row or row["ledger_state"] == "in_ledger":
                continue
            numbering.record(db, "adopted", n + "/26/AV", "hist:" + n, None, actor, {"source": "history reconciliation"})
            db.execute("UPDATE hist_number_audit SET decision='adopted', decided_at=?, actor=?, ledger_state='in_ledger' WHERE quote_no=?", (now(), actor, n))
            done.append(n)
    return done


def rollback_batch(db, batch_id):
    """Remove everything one import batch added. Customer Master rows activated from candidates are NOT touched (restore the backup for that)."""
    b = db.execute("SELECT * FROM hist_batches WHERE id=?", (batch_id,)).fetchone()
    if not b or b["status"] == "rolled_back":
        return False
    docs = [r["id"] for r in db.execute("SELECT id FROM hist_documents WHERE batch_id=?", (batch_id,))]
    if docs:
        ids = ",".join(map(str, docs))
        qids = [r["id"] for r in db.execute(f"SELECT id FROM hist_quotes WHERE doc_id IN ({ids})")]
        if qids:
            q = ",".join(map(str, qids))
            db.execute(f"DELETE FROM hist_prices WHERE line_id IN (SELECT id FROM hist_lines WHERE quote_id IN ({q}))")
            db.execute(f"DELETE FROM hist_lines WHERE quote_id IN ({q})")
            db.execute(f"DELETE FROM hist_quotes WHERE id IN ({q})")
        db.execute(f"UPDATE hist_documents SET duplicate_of=NULL WHERE duplicate_of IN ({ids})")
        db.execute(f"DELETE FROM hist_documents WHERE id IN ({ids})")
    db.execute("UPDATE hist_batches SET status='rolled_back', finished_at=? WHERE id=?", (now(), batch_id))
    rebuild_derived(db)
    db.commit()
    return True
