"""Append-only, hash-chained activity log (logins, user changes, submissions, approvals, returns, package exchange)."""
import hashlib
import json
from datetime import datetime, timezone

from . import numbering


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _digest(prev, r):
    return hashlib.sha256(json.dumps([prev] + list(r), ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def record(db, event, actor="", role="", quote_key="", number="", revision=None, snapshot_hash="", comment="", detail=None):
    """Append one row (call inside numbering.txn). Returns its hash."""
    last = db.execute("SELECT hash FROM activity_log ORDER BY id DESC LIMIT 1").fetchone()
    prev = last["hash"] if last else "GENESIS"
    at = _now()
    dj = json.dumps(detail or {}, ensure_ascii=False, sort_keys=True)
    row = (at, event, actor, role, quote_key, number, revision, snapshot_hash, comment, dj)
    h = _digest(prev, row)
    db.execute("INSERT INTO activity_log(at,event,actor,role,quote_key,number,revision,snapshot_hash,comment,detail_json,prev_hash,hash) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
               (*row, prev, h))
    return h


def record_now(db, *a, **kw):
    with numbering.txn(db):
        return record(db, *a, **kw)


def verify(db):
    prev, n = "GENESIS", 0
    for r in db.execute("SELECT * FROM activity_log ORDER BY id"):
        n += 1
        row = (r["at"], r["event"], r["actor"], r["role"], r["quote_key"], r["number"], r["revision"], r["snapshot_hash"], r["comment"], r["detail_json"])
        if r["prev_hash"] != prev or r["hash"] != _digest(prev, row):
            return {"ok": False, "rows": n, "broken_at": r["id"]}
        prev = r["hash"]
    return {"ok": True, "rows": n, "broken_at": None}


def history(db, quote_key=None, events=None, limit=500):
    where, args = [], []
    if quote_key:
        where.append("quote_key=?"); args.append(quote_key)
    if events:
        where.append("event IN (%s)" % ",".join("?" * len(events))); args += list(events)
    q = "SELECT id,at,event,actor,role,quote_key,number,revision,snapshot_hash,comment,detail_json FROM activity_log" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY id DESC LIMIT ?"
    out = []
    for r in db.execute(q, (*args, limit)):
        d = dict(r)
        d["detail"] = json.loads(d.pop("detail_json") or "{}")
        out.append(d)
    return out
