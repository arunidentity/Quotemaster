"""QuoteMaster 2.6.0 - plain-English quotation amendments with preview, confirmation, undo / redo and approval invalidation.

Only instructions that match a known pattern become operations; anything else is returned as 'not understood' - nothing is guessed.
Nothing is changed until the operator confirms the preview. A FINAL quotation is never edited in place (a revision is needed).
"""
import json
import re
from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


class NeedsRevision(Exception):
    pass


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


NUM = r"(?:AED\s*)?([\d][\d,]*(?:\.\d+)?)"
TERM_FIELDS = {"delivery": "delivery", "payment": "payment", "validity": "validity", "warranty": "warranty", "freight": "freight", "supplier": "supplier"}


def _term_value(v):
    v = v.strip().strip(".").strip()
    m = re.fullmatch(r"(\d+(?:\s*-\s*\d+)?)\s*(days?|weeks?|months?)", v, re.I)
    if m:
        return f"{re.sub(r'\s+', '', m.group(1))} {m.group(2).upper().rstrip('S')}S" if not m.group(1).strip() == "1" else f"1 {m.group(2).upper().rstrip('S')}"
    return v.upper() if len(v) < 40 else v


def _find_item(job, ref):
    ref = str(ref).strip()
    for it in job.get("items", []):
        if str(it.get("id", "")).strip() == ref and it.get("offer_role", "main") == "main":
            return it
    try:
        i = int(ref) - 1
        mains = [x for x in job.get("items", []) if x.get("offer_role", "main") == "main"]
        return mains[i] if 0 <= i < len(mains) else None
    except ValueError:
        return None


def plan(job, text, db=None):
    """Turn instructions into operations. Returns {'ops','unrecognised','material','preview'}; the job is not modified."""
    ops, bad, preview = [], [], []
    material = False
    parts = [p.strip() for p in re.split(r"[\n;]+|(?<=[a-z0-9%])\.\s+(?=[A-Z])", text or "") if p.strip()]
    for s in parts:
        low = s.lower().rstrip(". ")
        m = (re.search(rf"(?:change|set|make|update)\s+(?:the\s+)?(?:price|rate)\s+(?:of\s+)?(?:item|line)\s*(?:no\.?\s*)?(\w+)\s+(?:to|=)\s*{NUM}", s, re.I)
             or re.search(rf"(?:item|line)\s*(?:no\.?\s*)?(\w+)\s+(?:price|rate)\s+(?:to|=)\s*{NUM}", s, re.I))
        if m:
            it = _find_item(job, m.group(1))
            if not it:
                bad.append((s, f"item {m.group(1)} not found"))
                continue
            val = m.group(2).replace(",", "")
            ops.append({"kind": "set_item", "row_id": it["row_id"], "ref": m.group(1), "field": "price", "value": f"{Decimal(val):.2f}"})
            material = True
            continue
        m = re.search(rf"(?:change|set|make|update)\s+(?:the\s+)?(?:quantity|qty)\s+(?:of\s+)?(?:item|line)\s*(\w+)\s+(?:to|=)\s*([\d.]+)", s, re.I)
        if m:
            it = _find_item(job, m.group(1))
            if not it:
                bad.append((s, f"item {m.group(1)} not found"))
                continue
            ops.append({"kind": "set_item", "row_id": it["row_id"], "ref": m.group(1), "field": "qty", "value": m.group(2)})
            material = True
            continue
        m = re.search(r"(?:make|set|change|update)\s+(?:the\s+)?(delivery|payment|validity|warranty)(?:\s+(?:term|terms|period))?\s*(?:to|=|:)?\s*(.+)$", s, re.I)
        if m:
            ops.append({"kind": "set_meta", "field": TERM_FIELDS[m.group(1).lower()], "value": _term_value(m.group(2))})
            material = True
            continue
        if re.search(r"remove\s+(?:the\s+)?(?:country of )?origin(?:\s+column)?|hide\s+(?:the\s+)?origin", s, re.I):
            ops.append({"kind": "clear_origin"})
            continue
        m = re.search(r"(?:replace|change)\s+(?:the\s+)?(?:attention|attn)(?:\s+person)?\s+(?:with|to)\s+(.+)$", s, re.I)
        if m:
            ops.append({"kind": "set_meta", "field": "attention", "value": m.group(1).strip().strip(".")})
            material = True
            continue
        m = re.search(r"(?:change|set|replace)\s+(?:the\s+)?customer\s+(?:name\s+)?(?:with|to)\s+(.+)$", s, re.I)
        if m:
            ops.append({"kind": "set_meta", "field": "customer", "value": m.group(1).strip().strip(".")})
            material = True
            continue
        m = re.search(r"(?:change|set|update)\s+(?:the\s+)?rfq\s*(?:ref(?:erence)?|no\.?|number)?\s*(?:to|=)\s*(.+)$", s, re.I)
        if m:
            ops.append({"kind": "set_meta", "field": "rfq_ref", "value": m.group(1).strip().strip(".")})
            continue
        m = re.search(r"(increase|raise|reduce|decrease|lower|discount)\s+(?:all\s+)?(?:the\s+)?(?:selling\s+)?prices?(?:\s+of\s+all\s+items)?\s+by\s+([\d.]+)\s*(?:%|percent|per cent)", s, re.I)
        if m:
            pct = Decimal(m.group(2)) * (1 if m.group(1).lower() in ("increase", "raise") else -1)
            ops.append({"kind": "scale_prices", "pct": str(pct)})
            material = True
            continue
        m = re.search(r"(?:remove|delete)\s+(?:item|line)\s*(?:no\.?\s*)?(\w+)", s, re.I)
        if m:
            it = _find_item(job, m.group(1))
            if not it:
                bad.append((s, f"item {m.group(1)} not found"))
                continue
            ops.append({"kind": "remove_item", "row_id": it["row_id"], "ref": m.group(1)})
            material = True
            continue
        m = re.search(r"duplicate\s+(?:the\s+)?(?:previous|last|latest)\s+(.+?)\s+quotation", s, re.I)
        if m:
            qid = None
            if db is not None:
                from . import intel
                hits = intel.history_search(db, customer=m.group(1), limit=1)
                qid = hits[0]["id"] if hits else None
            if qid is None:
                bad.append((s, f"no earlier quotation found for '{m.group(1)}'"))
                continue
            ops.append({"kind": "replace_from_history", "quote_id": qid, "customer": m.group(1)})
            material = True
            continue
        bad.append((s, "not understood - nothing was changed for this instruction"))
    new, changes = apply_ops(job, ops, db=db)
    for c in changes:
        preview.append(_describe(c))
    return {"ops": ops, "unrecognised": bad, "material": material, "preview": preview, "changes": changes}


def _describe(c):
    k = c["kind"]
    if k == "set":
        return f"{c['label']}: {c['before']!s} -> {c['after']!s}"
    if k == "item_removed":
        return f"Remove item {c['item'].get('id')} ({c['item'].get('title', '')[:40]})"
    if k == "job_replaced":
        return f"Replace the whole quotation with a copy of {c['quote_no']} ({c['n_items']} items; prices are historical and need confirmation)"
    return str(c)


def apply_ops(job, ops, db=None):
    j = deepcopy(job)
    ch = []
    for op in ops:
        k = op["kind"]
        if k == "set_meta":
            before = j["meta"].get(op["field"], "")
            j["meta"][op["field"]] = op["value"]
            ch.append({"kind": "set", "path": ["meta", op["field"]], "label": op["field"].upper(), "before": before, "after": op["value"]})
        elif k == "clear_origin":
            before = j["meta"].get("origin", "")
            j["meta"]["origin"] = ""
            ch.append({"kind": "set", "path": ["meta", "origin"], "label": "COUNTRY OF ORIGIN", "before": before, "after": ""})
            for it in j["items"]:
                if it.get("coo"):
                    ch.append({"kind": "set", "path": ["item", it["row_id"], "coo"], "label": f"item {it.get('id')} origin", "before": it["coo"], "after": ""})
                    it["coo"] = ""
        elif k == "set_item":
            it = next(x for x in j["items"] if x["row_id"] == op["row_id"])
            before = it.get(op["field"], "")
            it[op["field"]] = op["value"]
            if op["field"] == "price":
                it["status"] = "priced"
            ch.append({"kind": "set", "path": ["item", op["row_id"], op["field"]], "label": f"item {op['ref']} {op['field']}", "before": before, "after": op["value"]})
        elif k == "scale_prices":
            f = Decimal(1) + Decimal(op["pct"]) / 100
            for it in j["items"]:
                try:
                    p = Decimal(str(it.get("price", "")).replace(",", ""))
                except InvalidOperation:
                    continue
                if str(it.get("price", "")).strip() == "" or it.get("status") in ("no_quote", "excluded"):
                    continue
                new = (p * f).quantize(Decimal("0.01"), ROUND_HALF_UP)
                ch.append({"kind": "set", "path": ["item", it["row_id"], "price"], "label": f"item {it.get('id')} price", "before": str(it["price"]), "after": f"{new:.2f}"})
                it["price"] = f"{new:.2f}"
        elif k == "remove_item":
            idx = next(i for i, x in enumerate(j["items"]) if x["row_id"] == op["row_id"])
            ch.append({"kind": "item_removed", "index": idx, "item": j["items"].pop(idx)})
        elif k == "replace_from_history":
            from . import intel
            new = intel.job_from_hist(db, op["quote_id"], "duplicate")
            ch.append({"kind": "job_replaced", "quote_no": new["provenance"].get("history_quote_no"), "n_items": len(new["items"]), "before_job": deepcopy(j)})
            j = new
    return j, ch


def invalidate_approval(job, reason):
    wf = job.get("workflow") or {}
    if wf.get("state") == "FINAL":
        raise NeedsRevision("This quotation is FINAL. Create a revision first; a final quotation is never edited in place.")
    flagged = False
    if wf.get("state") in ("REVIEW", "APPROVED"):
        wf["state"] = "DRAFT"
        wf["approvals"], wf["acks"], wf["snapshot_hash"] = [], [], None
        flagged = True
    job.setdefault("audit", []).append({"at": _now(), "event": "amendment", "detail": reason, "approval_invalidated": flagged})
    return flagged


class Session:
    """Undo/redo + revision history for one quotation job, stored in amend_sessions / amend_log."""

    def __init__(self, db, key):
        self.db = db
        r = db.execute("SELECT id FROM amend_sessions WHERE target_key=? ORDER BY id DESC LIMIT 1", (key,)).fetchone()
        self.id = r["id"] if r else db.execute("INSERT INTO amend_sessions(target_key,created_at) VALUES(?,?)", (key, _now())).lastrowid
        db.commit()

    def _seq(self):
        return (self.db.execute("SELECT COALESCE(MAX(seq),0) FROM amend_log WHERE session_id=?", (self.id,)).fetchone()[0]) + 1

    def preview(self, job, text):
        p = plan(job, text, self.db)
        self.db.execute("INSERT INTO amend_log(session_id,seq,instruction,plan_json,state,material,at) VALUES(?,?,?,?,'previewed',?,?)",
                        (self.id, self._seq(), text, json.dumps(p["ops"]), int(p["material"]), _now()))
        self.db.commit()
        return p

    def apply(self, job, text, confirmed=False, actor="operator"):
        p = plan(job, text, self.db)
        if not p["ops"]:
            raise ValueError("Nothing to apply: " + "; ".join(f"{a} ({b})" for a, b in p["unrecognised"]))
        if p["material"] and not confirmed:
            raise PermissionError("This changes prices, quantities, terms or parties: confirm the preview first.")
        new, changes = apply_ops(job, p["ops"], self.db)
        inv = invalidate_approval(new, f"{actor}: {text[:200]}")
        self.db.execute("INSERT INTO amend_log(session_id,seq,instruction,plan_json,before_json,after_json,state,material,invalidates_approval,at) VALUES(?,?,?,?,?,?,'applied',?,?,?)",
                        (self.id, self._seq(), text, json.dumps(p["ops"]), json.dumps(job, default=str), json.dumps(new, default=str), int(p["material"]), int(inv), _now()))
        self.db.commit()
        return new, p, inv

    def undo(self):
        r = self.db.execute("SELECT * FROM amend_log WHERE session_id=? AND state='applied' ORDER BY seq DESC LIMIT 1", (self.id,)).fetchone()
        if not r:
            return None
        self.db.execute("UPDATE amend_log SET state='undone' WHERE id=?", (r["id"],))
        self.db.commit()
        return json.loads(r["before_json"])

    def redo(self):
        r = self.db.execute("SELECT * FROM amend_log WHERE session_id=? AND state='undone' ORDER BY seq DESC LIMIT 1", (self.id,)).fetchone()
        if not r:
            return None
        self.db.execute("UPDATE amend_log SET state='applied' WHERE id=?", (r["id"],))
        self.db.commit()
        return json.loads(r["after_json"])

    def history(self):
        return [dict(r) for r in self.db.execute("SELECT seq,instruction,state,material,invalidates_approval,at FROM amend_log WHERE session_id=? ORDER BY seq", (self.id,))]
