"""QuoteMaster 2.6.0 - QUOTEMASTER KNOWLEDGE INBOX and learning from confirmed operator corrections.

A configurable local folder. Files dropped there are scanned (dry run: nothing is written), then imported on request after an automatic backup.
Duplicates are found by SHA-256, revised quotations by quote number, conflicts are queued for review. Nothing here edits application code,
commercial rules or any existing historical record without an explicit operator action that is logged."""
import json
from datetime import datetime, timezone
from pathlib import Path

from . import bizload, hist_extract as X, hist_import as H


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def scan(db, folder):
    """Dry run: classify each file in the inbox and say what importing it would do."""
    out = []
    for p in H.scan_folder(folder):
        sha = X.sha256_file(p)
        known = db.execute("SELECT id,name FROM hist_documents WHERE sha256=? AND doc_state<>'duplicate'", (sha,)).fetchone() or \
            db.execute("SELECT id FROM import_batches WHERE sha256=? AND status IN ('committed','superseded')", (sha,)).fetchone()
        item = {"file": p.name, "path": str(p), "sha256": sha, "size": p.stat().st_size}
        if known:
            item.update(action="skip", why="identical file already imported (SHA-256)")
        elif p.suffix.lower() in (".xlsx", ".xlsm"):
            rec = bizload.recognise(p)
            if rec and rec[0].get("refused"):
                item.update(action="refuse", why=rec[0]["reason"])
            elif rec:
                item.update(action="import_business", why=", ".join(f"{r['label']} (sheet {r['sheet']})" for r in rec))
            else:
                item.update(action="review", why="worksheet type not recognised: use Data Center to map it once")
        elif p.suffix.lower() in (".docx", ".pdf"):
            try:
                r = X.extract(p)
            except Exception as e:
                item.update(action="review", why=f"could not read: {type(e).__name__}")
                out.append(item)
                continue
            if r.get("is_quotation"):
                qn = r.get("quote_no")
                prior = db.execute("SELECT COUNT(*) FROM hist_quotes WHERE quote_no=?", (qn,)).fetchone()[0] if qn else 0
                item.update(action="import_quotation", why=f"quotation {qn or '(unnumbered draft)'}, {len(r['lines'])} lines" + (f"; REVISION of {prior} earlier version(s)" if prior else ""),
                            revised=bool(prior), uncertain=sum(1 for L in r["lines"] if L.get("heuristic") and not L.get("verified_arith")))
            else:
                item.update(action="catalogue_only", why="document is not a MILAB quotation: recorded in the inventory, no values extracted")
        else:
            item.update(action="catalogue_only", why="file type kept in the inventory only")
        out.append(item)
    return out


def import_inbox(db, folder, backup_fn=None, currency="AED"):
    """Import everything scan() marked importable. One backup first; returns a summary and batch ids (each rollback-able)."""
    plan = scan(db, folder)
    res = {"business": [], "quotation_batch": None, "skipped": [p for p in plan if p["action"] in ("skip", "refuse", "review", "catalogue_only")], "backup": None}
    if backup_fn and any(p["action"].startswith("import") for p in plan):
        res["backup"] = str(backup_fn())
    for p in plan:
        if p["action"] == "import_business":
            res["business"] += bizload.load(db, p["path"], currency, backup=False)
    q = [p["path"] for p in plan if p["action"] == "import_quotation"]
    if q:
        res["quotation_batch"] = H.import_paths(db, q, kind="inbox", folder=str(folder))
        from . import intel_mirror
        res["mirrored"] = intel_mirror.mirror_quote_history(db)
    return res


def review_queue(db):
    """Everything that needs a human: uncertain documents, untrusted lines, version conflicts, reused numbers, unreconciled totals."""
    return {
        "uncertain_documents": [dict(r) for r in db.execute("SELECT id,name,doc_class,parse_state,flags_json FROM hist_documents WHERE parse_state IN ('uncertain','rejected','partial') AND doc_state='unique'")],
        "untrusted_lines": [dict(r) for r in db.execute("SELECT l.id,q.quote_no,l.line_no,l.title,l.unit_price_text,l.amount_fils,l.flags_json FROM hist_lines l JOIN hist_quotes q ON q.id=l.quote_id WHERE l.trusted=0 AND q.is_canonical=1")],
        "conflicts": [dict(r) for r in db.execute("SELECT * FROM hist_conflicts WHERE state='open'")],
        "unreconciled_totals": [dict(r) for r in db.execute(
            "SELECT q.id,q.quote_no,q.total_fils,q.subtotal_fils,(SELECT COALESCE(SUM(amount_fils),0) FROM hist_lines l WHERE l.quote_id=q.id AND l.is_alt=0 AND l.priced=1) lines_sum FROM hist_quotes q "
            "WHERE q.is_canonical=1 AND q.subtotal_fils IS NOT NULL AND ABS(q.subtotal_fils-(SELECT COALESCE(SUM(amount_fils),0) FROM hist_lines l WHERE l.quote_id=q.id AND l.is_alt=0 AND l.priced=1))>5")],
    }


def correct_line(db, line_id, field, new_value, actor):
    """Operator-confirmed correction of one extracted value. Logged with old value; the line becomes trusted only if its arithmetic then reconciles."""
    allowed = {"catalogue": "catalogue", "brand": "brand", "title": "title", "pack": "pack", "uom": "uom", "qty_num": "qty_num", "unit_price_fils": "unit_price_fils", "amount_fils": "amount_fils"}
    if field not in allowed:
        raise ValueError("This field cannot be corrected here.")
    old = db.execute(f"SELECT {field} FROM hist_lines WHERE id=?", (line_id,)).fetchone()
    if old is None:
        raise ValueError("Line not found.")
    db.execute(f"UPDATE hist_lines SET {field}=? WHERE id=?", (new_value, line_id))
    if field == "catalogue":
        import re
        db.execute("UPDATE hist_lines SET cat_key=? WHERE id=?", (re.sub(r"\s+", "", str(new_value).upper()) or None, line_id))
    db.execute("INSERT INTO hist_corrections(line_id,field,old_value,new_value,actor,at,confirmed) VALUES(?,?,?,?,?,?,1)", (line_id, field, None if old[0] is None else str(old[0]), str(new_value), actor, _now()))
    r = db.execute("SELECT qty_num, unit_price_fils, amount_fils FROM hist_lines WHERE id=?", (line_id,)).fetchone()
    try:
        if r["qty_num"] and r["unit_price_fils"] is not None and r["amount_fils"] is not None and abs(float(r["qty_num"]) * r["unit_price_fils"] - r["amount_fils"]) <= 5:
            db.execute("UPDATE hist_lines SET trusted=1, confidence='exact' WHERE id=?", (line_id,))
    except ValueError:
        pass
    H.rebuild_derived(db)
    db.commit()


def learned_suggestions(db):
    """What repeated confirmed corrections suggest (shown for review; never applied automatically)."""
    return [dict(r) for r in db.execute("SELECT field, old_value, new_value, COUNT(*) n FROM hist_corrections WHERE confirmed=1 GROUP BY field, old_value, new_value HAVING n>=2 ORDER BY n DESC")]
