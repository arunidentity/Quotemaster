"""Product-identity crosswalk: invoice descriptions (no catalogue code) -> MILAB catalogue code.
Nothing is linked silently: a link is 'suggested' until a person approves it; approval is self-declared (actor name), not
authenticated. Approved links are what lets invoiced prices be treated as evidence for a catalogue code. Reversible."""
import json
from datetime import datetime, timezone

from . import specs


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def suggest(db, code, description, min_overlap=0.6, limit=10):
    """Store (and return) spec-compatible SUGGESTED links for one catalogue item. Re-running is idempotent."""
    cs = specs.extract(description)
    out = []
    rows = db.execute("SELECT product_key, MIN(product) product, COUNT(*) n FROM invoice_history t JOIN import_batches b ON b.id=t.batch_id "
                      "WHERE b.status='committed' AND t.code IS NULL AND t.product_key IS NOT NULL GROUP BY product_key").fetchall()
    for k in rows:
        ov = specs.overlap_score(description, k["product"])
        if ov < min_overlap:
            continue
        cmpr = specs.compare(cs, specs.extract(k["product"]))
        crit = [u["attr"] for u in cmpr["unverified"] if u["attr"] in ("type", "material", "capacity", "sterile", "filter", "size", "powder")]
        if cmpr["conflicts"] or crit:
            continue
        ps = specs.extract(k["product"])
        if cs.get("brands") and ps.get("brands") and not set(cs["brands"]) & set(ps["brands"]):
            continue
        out.append((ov, k, cmpr))
    out.sort(key=lambda x: -x[0])
    saved = []
    for ov, k, cmpr in out[:limit]:
        db.execute("INSERT OR IGNORE INTO product_identity(norm_key,catalogue_code,status,confidence,evidence,specs_json,created_at) VALUES(?,?,?,?,?,?,?)",
                   (k["product_key"], code, "suggested", round(ov, 2), "%s (%d invoice lines)" % (k["product"], k["n"]), json.dumps(cmpr["verified"]), _now()))
        saved.append({"norm_key": k["product_key"], "text": k["product"], "overlap": round(ov, 2), "lines": k["n"]})
    db.commit()
    return saved


def set_status(db, norm_key, code, status, actor, reason=""):
    if status not in ("approved", "rejected", "suggested"):
        raise ValueError("status")
    if status != "suggested" and not (actor or "").strip():
        raise ValueError("A named person is required to approve or reject a product link (self-declared, not authenticated).")
    cur = db.execute("SELECT id,status FROM product_identity WHERE norm_key=? AND catalogue_code=?", (norm_key, code)).fetchone()
    if cur is None:
        db.execute("INSERT INTO product_identity(norm_key,catalogue_code,status,created_at,evidence) VALUES(?,?,?,?,?)", (norm_key, code, "suggested", _now(), reason))
    db.execute("UPDATE product_identity SET status=?, approved_by=?, approved_at=?, evidence=COALESCE(evidence,'')||? WHERE norm_key=? AND catalogue_code=?",
               (status, actor if status != "suggested" else None, _now() if status != "suggested" else None, (" | %s by %s: %s" % (status, actor, reason)) if status != "suggested" else " | revoked", norm_key, code))
    db.commit()


def approve(db, norm_key, code, actor, reason=""):
    set_status(db, norm_key, code, "approved", actor, reason)


def reject(db, norm_key, code, actor, reason=""):
    set_status(db, norm_key, code, "rejected", actor, reason)


def revoke(db, norm_key, code, actor=""):
    """Back to 'suggested' (reversible); prices stop being treated as evidence for the code."""
    set_status(db, norm_key, code, "suggested", actor)


def list_links(db, code=None, status=None):
    q = "SELECT * FROM product_identity WHERE 1=1"
    a = []
    if code:
        q += " AND LOWER(catalogue_code)=?"; a.append(code.casefold())
    if status:
        q += " AND status=?"; a.append(status)
    return [dict(r) for r in db.execute(q + " ORDER BY catalogue_code, confidence DESC", a)]


def archive_quote(db, job, actor="app", source="QuoteMaster"):
    """Archive a finalised app quotation into quote_history (idempotent on quote number + line). Needs a quote number;
    without one nothing is archived. Returns number of lines written."""
    m = job.get("meta", job)
    qn = (m.get("number") or "").strip()
    if not qn:
        return 0
    row = db.execute("SELECT id FROM import_batches WHERE source_type='app_quotes' AND status='committed' ORDER BY id LIMIT 1").fetchone()
    if row is None:
        cur = db.execute("INSERT INTO import_batches(kind,filename,sha256,imported_at,status,source_type,note) VALUES('quotes','QuoteMaster app archive','app-archive',?,?,?,?)",
                         (_now(), "committed", "app_quotes", "quotations issued by this app"))
        bid = cur.lastrowid
    else:
        bid = row["id"]
    n = 0
    for i, it in enumerate(job.get("items", []), 1):
        key = "%s|%s" % (qn, it.get("row_id") or i)
        if db.execute("SELECT 1 FROM quote_history WHERE dedupe_key=?", (key,)).fetchone():
            continue
        db.execute("INSERT INTO quote_history(batch_id,quote_no,quote_date,customer,line_no,requested_code,offered_code,brand,qty,uom,unit_price,currency,status,source_ref,dedupe_key) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (bid, qn, m.get("date"), m.get("customer"), str(i), it.get("rfq_code") or "", it.get("catalog") or "", it.get("make") or "", str(it.get("qty") or ""),
                    it.get("uom") or "", str(it.get("price") or ""), "AED", "issued", "%s %s" % (source, qn), key))
        n += 1
    db.commit()
    return n
