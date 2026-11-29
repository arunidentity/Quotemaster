"""Real-data activation of the Customer Master (V2.4.0).

Sources: the Tally customer list already loaded through the Data Center (table ledger_customers) and the 2027 prospect workbook.
Rules (agreed with the owner):
* An EXACT name match to an existing customer never creates a second record: only EMPTY fields are filled, a manually entered or
  edited value is never overwritten, contacts are never changed.
* An UNCERTAIN match (same name once legal forms are ignored, shared TRN, same code) NEVER merges: a separate record is created and the
  pair is put in the review queue. A person decides: keep separate, or merge (the old name stays as an alias).
* Tally customers are customer_type 'existing'; the 2027 workbook rows are 'prospect' (not customers, never mixed with invoices).
* Repeating an import creates no duplicates (names and aliases are checked first)."""
import re
from datetime import datetime, timezone

from . import customers as C

REVIEW_OPEN, REVIEW_SEPARATE, REVIEW_MERGED = "open", "kept_separate", "merged"


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _s(v):
    return C._s(v)


# ------------------------------------------------------------------ aliases
def add_alias(db, cid, alias, source="manual", batch=None, _commit=True):
    key = C.name_key(alias)
    if not key or key == C.name_key(C.get(db, cid)["name"]):
        return False
    if db.execute("SELECT 1 FROM customer_aliases WHERE alias_key=?", (key,)).fetchone():
        return False
    db.execute("INSERT INTO customer_aliases(customer_id,alias,alias_key,source,source_batch,created_at) VALUES(?,?,?,?,?,?)",
               (cid, _s(alias), key, source, batch, _now()))
    if _commit:
        db.commit()
    return True


def aliases(db, cid):
    return [r["alias"] for r in db.execute("SELECT alias FROM customer_aliases WHERE customer_id=? ORDER BY alias", (cid,))]


def resolve(db, name):
    """Customer (dict) a free-text name belongs to: exact name, then an approved alias. None when unknown (never guesses)."""
    key = C.name_key(name)
    if not key:
        return None
    r = db.execute("SELECT * FROM customers WHERE name_key=? AND status='active' ORDER BY id LIMIT 1", (key,)).fetchone()
    if r is None:
        r = db.execute("SELECT c.* FROM customer_aliases a JOIN customers c ON c.id=a.customer_id WHERE a.alias_key=? AND c.status='active'", (key,)).fetchone()
    return dict(r) if r else None


# ------------------------------------------------------------------ review queue
def _queue(db, cid, other, reason):
    a, b = sorted((cid, other))
    return db.execute("INSERT OR IGNORE INTO customer_review(customer_id,other_id,reason,created_at) VALUES(?,?,?,?)", (a, b, reason, _now())).rowcount


def review_list(db, status=REVIEW_OPEN):
    out = []
    for r in db.execute("SELECT * FROM customer_review WHERE status=? ORDER BY id", (status,)):
        a, b = C.get(db, r["customer_id"]), C.get(db, r["other_id"])
        if a and b:
            out.append({"id": r["id"], "reason": r["reason"], "a": a, "b": b})
    return out


def review_resolve(db, review_id, decision):
    """decision: 'separate' keeps both records; 'merge' folds the SECOND record into the FIRST (its name becomes an alias, contacts move)."""
    r = db.execute("SELECT * FROM customer_review WHERE id=?", (review_id,)).fetchone()
    if r is None:
        raise ValueError("Unknown review item.")
    if decision == "separate":
        db.execute("UPDATE customer_review SET status='kept_separate', resolved_at=? WHERE id=?", (_now(), review_id))
    elif decision == "merge":
        keep, drop = C.get(db, r["customer_id"]), C.get(db, r["other_id"])
        add_alias(db, keep["id"], drop["name"], "merged", _commit=False)
        for al in db.execute("SELECT id FROM customer_aliases WHERE customer_id=?", (drop["id"],)).fetchall():
            db.execute("UPDATE customer_aliases SET customer_id=? WHERE id=?", (keep["id"], al["id"]))
        have = {C.name_key(c["name"]) for c in C.contacts(db, keep["id"], include_archived=True)}
        for c in C.contacts(db, drop["id"], include_archived=True):
            if C.name_key(c["name"]) not in have:
                db.execute("UPDATE customer_contacts SET customer_id=? WHERE id=?", (keep["id"], c["id"]))
        fill = {k: drop[k] for k in C.FIELDS if k != "name" and _s(drop.get(k)) and not _s(keep.get(k))}
        if fill:
            C.update(db, keep["id"], _commit=False, **fill)
        if keep["customer_type"] != "existing" and drop["customer_type"] == "existing":
            db.execute("UPDATE customers SET customer_type='existing' WHERE id=?", (keep["id"],))
        db.execute("UPDATE customers SET status='archived', updated_at=? WHERE id=?", (_now(), drop["id"]))
        db.execute("UPDATE customer_review SET status='merged', resolved_at=? WHERE id=?", (_now(), review_id))
    else:
        raise ValueError("decision must be 'separate' or 'merge'")
    db.commit()


# ------------------------------------------------------------------ core upsert
def _upsert(db, ix, rec, ctype, source, batch, res):
    """One customer row. Returns the customer id."""
    name = _s(rec.get("name"))
    if not name:
        res["invalid"] += 1
        return None
    hit = resolve(db, name)
    fields = {k: _s(rec.get(k)) for k in C.FIELDS if k not in ("name", "notes") and _s(rec.get(k))}
    extra = {k: _s(rec.get(k)) for k in ("branch", "ledger_group", "website") if _s(rec.get(k))}
    if hit:                                                    # same customer again: fill only the blanks
        fill = {k: v for k, v in fields.items() if not _s(hit.get(k))}
        ex = {k: v for k, v in extra.items() if not _s(hit.get(k))}
        if fill:
            C.update(db, hit["id"], _commit=False, **fill)
        for k, v in ex.items():
            db.execute(f"UPDATE customers SET {k}=? WHERE id=?", (v, hit["id"]))
        if ctype == "existing" and hit["customer_type"] != "existing":
            db.execute("UPDATE customers SET customer_type='existing' WHERE id=?", (hit["id"],))
        res["filled" if (fill or ex) else "unchanged"] += 1
        return hit["id"]
    dup = C.find_duplicates(db, name, fields.get("code", ""), fields.get("trn", ""), index=ix)
    if dup["exact"]:                                           # same customer code: same record
        d = dup["exact"][0]
        res["unchanged"] += 1
        return d["id"]
    cid = C.add(db, name, _index=ix, _commit=False, **fields)
    db.execute("UPDATE customers SET customer_type=?, source=?, source_batch=?, branch=?, ledger_group=?, website=? WHERE id=?",
               (ctype, source, batch, extra.get("branch", ""), extra.get("ledger_group", ""), extra.get("website", ""), cid))
    res["added"] += 1
    trn_seen = False
    for d in dup["possible"]:
        if d["why"].startswith("same TRN"):                    # a group sharing a TRN is queued once (against its first member), not pairwise
            if trn_seen:
                continue
            trn_seen = True
        res["review"] += _queue(db, d["id"], cid, d["why"])
    return cid


def _new_res():
    return {"added": 0, "filled": 0, "unchanged": 0, "invalid": 0, "review": 0, "contacts": 0, "aliases": 0}


def customers_from_ledger(db, batch_id=None):
    """Promote the Tally customer list (Data Center table ledger_customers) to the Customer Master. Idempotent; one transaction."""
    q = "SELECT * FROM ledger_customers" + (" WHERE batch_id=?" if batch_id else " WHERE batch_id IN (SELECT id FROM import_batches WHERE status='committed')")
    rows = [dict(r) for r in db.execute(q, (batch_id,) if batch_id else ())]
    res = _new_res()
    ix = C._Index(db)
    try:
        for r in rows:
            _upsert(db, ix, r, "existing", "Tally customer list", r["batch_id"], res)
        db.commit()
    except BaseException:
        db.rollback()
        raise
    res["rows"] = len(rows)
    return res


def prospects_from_workbook(db, path, batch=None):
    """2027 MILAB prospect workbook ('Site Master' + 'Contacts'). Sites are PROSPECTS, not customers. A site whose Tally match is EXACT
    is recorded as an alias of the existing customer; approximate matches create a prospect plus a review item. Contacts are added
    once (named persons with a published e-mail); e-mail/phone values only fill empty fields. -> summary."""
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        sm = list(wb["Site Master"].iter_rows(values_only=True))
        ct = list(wb["Contacts"].iter_rows(values_only=True)) if "Contacts" in wb.sheetnames else []
    finally:
        wb.close()
    hdr = [_s(h) for h in sm[0]]
    ix_ = {h: i for i, h in enumerate(hdr)}

    def g(r, h):
        i = ix_.get(h)
        return _s(r[i]) if i is not None and i < len(r) and r[i] is not None else ""
    res = _new_res()
    ix = C._Index(db)
    by_site = {}
    try:
        for r in sm[1:]:
            name = g(r, "Account / lab site")
            if not name or g(r, "Record status").lower().startswith(("excluded", "duplicate")):
                if name:
                    res["invalid"] += 1
                continue
            mt, tn = g(r, "Tally match type"), g(r, "Tally customer name (matched)")
            emails = [e.strip() for e in re.split(r"[;,\s]+", g(r, "Published emails")) if "@" in e]
            rec = {"name": name, "address": g(r, "Address"), "city": g(r, "City / area"), "emirate": g(r, "Emirate"), "country": "UAE",
                   "phone": (re.split(r"[;,]", g(r, "Published phones")) or [""])[0].strip(), "email": emails[0] if emails else "",
                   "ledger_group": g(r, "Organisation group"), "website": g(r, "Website")}
            existing = resolve(db, tn) if tn else None
            if existing and mt == "Exact":
                if add_alias(db, existing["id"], name, "2027 prospect workbook", batch, _commit=False):
                    res["aliases"] += 1
                by_site[g(r, "Site ID")] = existing["id"]
                res["unchanged"] += 1
                continue
            cid = _upsert(db, ix, rec, "prospect", "2027 prospect workbook", batch, res)
            by_site[g(r, "Site ID")] = cid
            if cid and existing and existing["id"] != cid:
                res["review"] += _queue(db, existing["id"], cid, f"2027 workbook matched Tally customer '{tn}' ({mt})")
        for r in ct[1:]:
            if not r or _s(r[2]) != "Named person" or not _s(r[3]):
                continue
            cid = by_site.get(_s(r[0]))
            if not cid:
                continue
            if C.find_contact(db, cid, _s(r[3])):
                continue
            C.add_contact(db, cid, _s(r[3]), _s(r[4]), "", _s(r[5]), _commit=False)
            db.execute("UPDATE customer_contacts SET source_batch=? WHERE id=last_insert_rowid()", (batch,))
            res["contacts"] += 1
        db.commit()
    except BaseException:
        db.rollback()
        raise
    res["rows"] = len(sm) - 1
    return res


def unmatched_invoice_customers(db):
    """Customer names on invoices that match no master customer (name or alias). Nothing is guessed."""
    out = []
    for r in db.execute("SELECT customer, COUNT(*) n FROM invoice_history WHERE batch_id IN (SELECT id FROM import_batches WHERE status='committed') "
                        "AND customer IS NOT NULL AND customer<>'' GROUP BY customer ORDER BY n DESC"):
        if resolve(db, r["customer"]) is None:
            out.append({"customer": r["customer"], "lines": r["n"]})
    return out


# ------------------------------------------------------------------ GUI / CLI entry points (backup first, audit trail)
def _backup(db):
    from . import datacenter as dc, maintenance
    f = dc._db_file(db)
    if f:
        db.commit()
        b = maintenance.backup_now("auto-preimport", f)
        return str(b) if b else None
    return None


def _audit(db, action, detail):
    db.execute("INSERT INTO audit_log(at,actor,action,detail_json) VALUES(?,?,?,?)", (_now(), "operator", action, __import__("json").dumps(detail)))
    db.commit()


def run_ledger_activation(db):
    b = _backup(db)
    res = customers_from_ledger(db)
    _audit(db, "customers_activated", dict(res, source="ledger", backup=b))
    return dict(res, backup=b)


def run_prospect_import(db, path):
    b = _backup(db)
    res = prospects_from_workbook(db, path)
    _audit(db, "prospects_imported", dict(res, backup=b))
    return dict(res, backup=b)
