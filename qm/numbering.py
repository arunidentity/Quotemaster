"""MIQS numbering authority (V2.5.0): atomic issue, append-only hash-chained ledger, transaction helper.

* A number exists only because a ledger row says it was issued (or knowingly adopted / carried over as legacy) for ONE quotation.
* Every issue happens inside the same BEGIN IMMEDIATE transaction as the release that uses it, so a failed approval rolls the
  number back and nothing is burned; two windows or computers sharing one database file cannot be given the same number.
* The ledger can be appended to but never updated or deleted (database triggers), and each row is chained to the previous one."""
import hashlib
import json
import re
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

PREFIX = "MIQS"
_NUM = re.compile(r"MIQS\s*[-_ ]?\s*(\d{3,})", re.I)
OWNING = ("issued", "adopted", "legacy")          # events that bind a number to a quotation


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def number_value(text):
    m = _NUM.search(text or "")
    return int(m.group(1)) if m else None


@contextmanager
def txn(db):
    """One atomic unit of work. Takes the database write lock up front (BEGIN IMMEDIATE) so number issue is serialised across
    processes; nests as a SAVEPOINT when the caller already holds a transaction. Any exception rolls everything back."""
    if db.in_transaction:
        name = "sp_" + uuid.uuid4().hex[:8]
        db.execute(f"SAVEPOINT {name}")
        try:
            yield db
        except BaseException:
            db.execute(f"ROLLBACK TO {name}")
            db.execute(f"RELEASE {name}")
            raise
        db.execute(f"RELEASE {name}")
    else:
        db.execute("BEGIN IMMEDIATE")
        try:
            yield db
        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
        db.commit()


# ------------------------------------------------------------------ ledger
def _digest(prev, at, event, number, key, revision, actor, detail):
    blob = json.dumps([prev, at, event, number, key, revision, actor, detail], ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def record(db, event, number="", key="", revision=None, actor="", detail=None):
    """Append one ledger row (call inside txn). Returns its hash."""
    last = db.execute("SELECT hash FROM numbering_ledger ORDER BY id DESC LIMIT 1").fetchone()
    prev = last["hash"] if last else "GENESIS"
    at = _now()
    dj = json.dumps(detail or {}, ensure_ascii=False, sort_keys=True)
    h = _digest(prev, at, event, number, key, revision, actor, dj)
    db.execute("INSERT INTO numbering_ledger(at,event,number,quote_key,revision,actor,detail_json,prev_hash,hash) VALUES(?,?,?,?,?,?,?,?,?)",
               (at, event, number, key, revision, actor, dj, prev, h))
    return h


def record_now(db, *a, **kw):
    """Append a ledger row in its own transaction (for events that must survive a rolled-back operation, e.g. a refused substitution)."""
    with txn(db):
        return record(db, *a, **kw)


def verify(db):
    """Walk the chain. Returns {'ok': bool, 'rows': n, 'broken_at': id or None}."""
    prev, n = "GENESIS", 0
    for r in db.execute("SELECT * FROM numbering_ledger ORDER BY id"):
        n += 1
        if r["prev_hash"] != prev or r["hash"] != _digest(prev, r["at"], r["event"], r["number"], r["quote_key"], r["revision"], r["actor"], r["detail_json"]):
            return {"ok": False, "rows": n, "broken_at": r["id"]}
        prev = r["hash"]
    return {"ok": True, "rows": n, "broken_at": None}


def history(db, number=None, key=None, limit=1000):
    """Complete numbering audit trail, oldest first, optionally for one number or one quotation."""
    where, args = [], []
    if number:
        where.append("number=?"); args.append(number)
    if key:
        where.append("quote_key=?"); args.append(key)
    q = "SELECT id,at,event,number,quote_key,revision,actor,detail_json FROM numbering_ledger" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY id LIMIT ?"
    out = []
    for r in db.execute(q, (*args, limit)):
        d = dict(r)
        d["detail"] = json.loads(d.pop("detail_json") or "{}")
        out.append(d)
    return out


def sync_legacy(db):
    """Bring numbers that pre-date the ledger (or arrived through folder import) under it. Idempotent; call inside txn."""
    rows = db.execute("SELECT quote_key, number, revision FROM quote_library WHERE number<>'' AND quote_key NOT IN "
                      "(SELECT quote_key FROM numbering_ledger WHERE event IN ('issued','adopted','legacy')) "
                      "AND number NOT IN (SELECT number FROM numbering_ledger WHERE event IN ('issued','adopted','legacy')) "
                      "AND status='final' ORDER BY id").fetchall()
    for r in rows:
        record(db, "legacy", r["number"], r["quote_key"], r["revision"], "system", {"note": "number existed before the numbering ledger"})
    return len(rows)


def number_for_key(db, key):
    r = db.execute("SELECT number FROM numbering_ledger WHERE quote_key=? AND event IN ('issued','adopted','legacy')", (key,)).fetchone()
    return r["number"] if r else None


def key_for_number(db, number):
    r = db.execute("SELECT quote_key FROM numbering_ledger WHERE number=? AND event IN ('issued','adopted','legacy')", (number,)).fetchone()
    return r["quote_key"] if r else None


def _max_in(db, table, col, extra=""):
    """Highest MIQS value in table.col. Canonical 'MIQS<digits>' numbers are taken in SQL (fast at 10,000+ rows); anything else is parsed in Python."""
    r = db.execute(f"SELECT MAX(CAST(substr({col},5) AS INTEGER)) FROM {table} WHERE {col} GLOB 'MIQS[0-9][0-9][0-9]*' AND {col} NOT GLOB 'MIQS*[^0-9]*' {extra}").fetchone()[0]
    best = int(r or 0)
    for (n,) in db.execute(f"SELECT {col} FROM {table} WHERE {col} IS NOT NULL AND {col}<>'' AND NOT ({col} GLOB 'MIQS[0-9][0-9][0-9]*' AND {col} NOT GLOB 'MIQS*[^0-9]*') {extra}"):
        best = max(best, number_value(n) or 0)
    return best


def highest_number(db):
    best = max(_max_in(db, "quote_library", "number"), _max_in(db, "quote_history", "quote_no"), _max_in(db, "numbering_ledger", "number"))
    r = db.execute("SELECT detail_json FROM audit_log WHERE action='miqs_baseline' ORDER BY id DESC LIMIT 1").fetchone()
    if r:
        best = max(best, int(json.loads(r["detail_json"]).get("last", 0)))
    r = db.execute("SELECT detail_json FROM numbering_ledger WHERE event='baseline' ORDER BY id DESC LIMIT 1").fetchone()
    if r:
        best = max(best, int(json.loads(r["detail_json"]).get("last", 0)))
    return best
