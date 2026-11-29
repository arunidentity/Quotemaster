"""Customer Master (V2.3.1): permanent local customers and their contacts ('Attention / Concerned Person').

* Only the name is mandatory. Everything else may be filled in later.
* Duplicate detection: EXACT (same name after case / punctuation / spacing normalisation, or same customer code)
  blocks creation; POSSIBLE (same name once legal suffixes such as LLC / FZE / Ltd are ignored, or the same TRN, which branches and group
  companies share) is reported as a warning and never merged automatically.
* Contacts always belong to ONE customer; nothing here ever links a contact to another customer.
* Bulk import (CSV / Excel) is a two-step operation: preview (nothing written) then commit.
* No customer data is ever invented or shipped: the database starts empty."""
import re
from datetime import datetime, timezone

from . import importer

FIELDS = ("name", "code", "address", "city", "emirate", "country", "phone", "email", "trn", "payment_terms", "notes")
CONTACT_FIELDS = ("name", "role", "phone", "email", "notes")
_LEGAL = {"llc", "l", "c", "fze", "fzc", "fzco", "fz", "ltd", "limited", "inc", "co", "company", "pjsc", "psc", "pvt", "private",
          "est", "establishment", "sole", "proprietorship", "the", "and", "of", "branch", "dubai", "abu", "dhabi", "uae"}
EMIRATES = ("Abu Dhabi", "Dubai", "Sharjah", "Ajman", "Umm Al Quwain", "Ras Al Khaimah", "Fujairah")


class DuplicateCustomer(ValueError):
    def __init__(self, message, existing):
        super().__init__(message)
        self.existing = existing


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _s(v):
    return re.sub(r"[ \t]+", " ", str(v if v is not None else "")).strip()


def name_key(name):
    """Strict key: case, punctuation and spacing ignored ('Al Noor L.L.C.' == 'AL NOOR LLC')."""
    s = _s(name).casefold().replace("&", " and ")
    s = re.sub(r"[^\w\s]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def loose_key(name):
    """Loose key: also ignores legal-form words and generic place words, so 'Al Noor Trading LLC' ~ 'Al Noor Trading'."""
    toks = [t for t in re.sub(r"[^\w\s]", " ", _s(name).casefold().replace("&", " and ")).split() if t not in _LEGAL]
    return " ".join(toks)


def _row(r):
    return dict(r) if r is not None else None


def _clean(fields):
    out = {k: _s(fields.get(k)) for k in FIELDS if k in fields}
    if "notes" in fields:
        out["notes"] = str(fields.get("notes") or "").strip()
    return out


# ------------------------------------------------------------------ lookup
def get(db, cid):
    return _row(db.execute("SELECT * FROM customers WHERE id=?", (cid,)).fetchone())


class _Index:
    """Lookup tables over the ACTIVE customers, built once so a large import does not rescan the table for every row."""

    def __init__(self, db):
        self.rows = [dict(r) for r in db.execute("SELECT * FROM customers WHERE status='active'")]
        self.by_name, self.by_code, self.by_trn, self.by_loose = {}, {}, {}, {}
        for r in self.rows:
            self.by_name.setdefault(r["name_key"], []).append(r)
            if _s(r["code"]):
                self.by_code.setdefault(_s(r["code"]).casefold(), []).append(r)
            if _s(r["trn"]):
                self.by_trn.setdefault(_s(r["trn"]).replace(" ", ""), []).append(r)
            lk = loose_key(r["name"])
            if len(lk) >= 3:
                self.by_loose.setdefault(lk, []).append(r)


    def add_row(self, r):
        r = dict(r)
        self.rows.append(r)
        self.by_name.setdefault(r["name_key"], []).append(r)
        if _s(r["code"]):
            self.by_code.setdefault(_s(r["code"]).casefold(), []).append(r)
        if _s(r["trn"]):
            self.by_trn.setdefault(_s(r["trn"]).replace(" ", ""), []).append(r)
        lk = loose_key(r["name"])
        if len(lk) >= 3:
            self.by_loose.setdefault(lk, []).append(r)


def find_duplicates(db, name="", code="", trn="", email="", exclude_id=None, index=None):
    """-> {'exact': [customer...], 'possible': [customer...]} among ACTIVE customers (archived ones are ignored)."""
    ix = index or _Index(db)
    exact, possible, seen = [], [], set()

    def take(rows, why, into):
        for r in rows:
            if (exclude_id and r["id"] == exclude_id) or r["id"] in seen:
                continue
            seen.add(r["id"])
            into.append(dict(r, why=why))
    nk, lk = name_key(name), loose_key(name)
    if nk:
        take(ix.by_name.get(nk, []), "same name", exact)
    if _s(code):
        take(ix.by_code.get(_s(code).casefold(), []), "same customer code", exact)
    if _s(trn):
        # a TRN is shared by branches / group companies: it is a reason to REVIEW, never to block or merge
        take(ix.by_trn.get(_s(trn).replace(" ", ""), []), "same TRN (branch or group company?)", possible)
    if lk and len(lk) >= 3:
        take(ix.by_loose.get(lk, []), "similar name (legal form ignored)", possible)
    return {"exact": exact, "possible": possible}


def search(db, query="", include_archived=False, limit=None):
    """Alphabetical (case-insensitive). Partial words match anywhere in name, code, city, emirate, phone, email, TRN or contact
    names; every word typed must match, in any order ('noor dub' finds 'Al Noor Trading, Dubai')."""
    where = "" if include_archived else "WHERE c.status='active'"
    rows = [dict(r) for r in db.execute(f"SELECT c.* FROM customers c {where} ORDER BY c.name COLLATE NOCASE, c.id")]
    q = [t for t in re.split(r"\s+", _s(query).casefold()) if t]
    if not q:
        return rows[:limit] if limit else rows
    contacts = {}
    for r in db.execute("SELECT customer_id, name FROM customer_contacts WHERE status='active'"):
        contacts.setdefault(r["customer_id"], []).append(r["name"])
    alias = {}
    for r in db.execute("SELECT customer_id, alias FROM customer_aliases"):
        alias.setdefault(r["customer_id"], []).append(r["alias"])
    out = []
    for r in rows:
        hay = " ".join([r["name"], r["code"] or "", r["city"] or "", r["emirate"] or "", r["trn"] or "", r["email"] or "", r.get("branch") or "",
                        r["phone"] or ""] + contacts.get(r["id"], []) + alias.get(r["id"], [])).casefold()
        if all(t in hay for t in q):
            # names that START with what was typed come first, then alphabetical
            r["_rank"] = (0 if r["name"].casefold().startswith(q[0]) else 1) + (2 if r.get("customer_type") == "prospect" else 0)
            out.append(r)
    out.sort(key=lambda r: (r["_rank"], r["name"].casefold()))
    for r in out:
        r.pop("_rank", None)
    return out[:limit] if limit else out


def counts(db):
    r = db.execute("SELECT SUM(status='active'), SUM(status='archived') FROM customers").fetchone()
    return {"active": r[0] or 0, "archived": r[1] or 0}


# ------------------------------------------------------------------ customers
def add(db, name, allow_possible_duplicate=True, _index=None, _commit=True, **fields):
    """Create a customer. Only `name` is mandatory. Raises DuplicateCustomer on an exact duplicate."""
    name = _s(name)
    if not name:
        raise ValueError("Enter the customer name.")
    f = _clean(fields)
    dup = find_duplicates(db, name, f.get("code", ""), f.get("trn", ""), index=_index)
    if dup["exact"]:
        d = dup["exact"][0]
        raise DuplicateCustomer(f"'{d['name']}' is already in the customer list ({d['why']}).", d)
    if dup["possible"] and not allow_possible_duplicate:
        d = dup["possible"][0]
        raise DuplicateCustomer(f"'{d['name']}' looks like the same customer ({d['why']}).", d)
    now = _now()
    cur = db.execute("INSERT INTO customers(name,name_key,code,address,city,emirate,country,phone,email,trn,payment_terms,notes,status,created_at,updated_at) "
                     "VALUES(?,?,?,?,?,?,?,?,?,?,?,?, 'active', ?, ?)",
                     (name, name_key(name), f.get("code", ""), f.get("address", ""), f.get("city", ""), f.get("emirate", ""), f.get("country", ""),
                      f.get("phone", ""), f.get("email", ""), f.get("trn", ""), f.get("payment_terms", ""), f.get("notes", ""), now, now))
    if _index is not None:
        _index.add_row({"id": cur.lastrowid, "name": name, "name_key": name_key(name), "code": f.get("code", ""), "trn": f.get("trn", "")})
    if _commit:
        db.commit()
    return cur.lastrowid


def update(db, cid, _commit=True, **fields):
    cur = get(db, cid)
    if cur is None:
        raise ValueError("Customer not found.")
    f = _clean(fields)
    if "name" in f:
        if not f["name"]:
            raise ValueError("The customer name cannot be empty.")
        dup = find_duplicates(db, f["name"], f.get("code", ""), f.get("trn", ""), exclude_id=cid)
        if cur["status"] == "active" and dup["exact"]:
            d = dup["exact"][0]
            raise DuplicateCustomer(f"'{d['name']}' is already in the customer list ({d['why']}).", d)
        f["name_key"] = name_key(f["name"])
    if not f:
        return cur
    f["updated_at"] = _now()
    db.execute("UPDATE customers SET " + ",".join(f"{k}=?" for k in f) + " WHERE id=?", (*f.values(), cid))
    if _commit:
        db.commit()
    return get(db, cid)


def archive(db, cid):
    db.execute("UPDATE customers SET status='archived', updated_at=? WHERE id=?", (_now(), cid))
    db.commit()


def restore(db, cid):
    cur = get(db, cid)
    dup = find_duplicates(db, cur["name"], cur["code"] or "", cur["trn"] or "", exclude_id=cid)
    if dup["exact"]:
        raise DuplicateCustomer(f"Cannot restore: '{dup['exact'][0]['name']}' is already active ({dup['exact'][0]['why']}).", dup["exact"][0])
    db.execute("UPDATE customers SET status='active', updated_at=? WHERE id=?", (_now(), cid))
    db.commit()


# ------------------------------------------------------------------ contacts
def contacts(db, cid, include_archived=False):
    """Contacts of ONE customer, most recently used first, then alphabetical."""
    w = "" if include_archived else "AND status='active'"
    return [dict(r) for r in db.execute(f"SELECT * FROM customer_contacts WHERE customer_id=? {w} "
                                        "ORDER BY COALESCE(last_used_at,'') DESC, name COLLATE NOCASE", (cid,))]


def add_contact(db, cid, name, role="", phone="", email="", notes="", _commit=True):
    """Add a contact to a customer. The name is stored exactly as typed (titles, spelling, capitalisation)."""
    name = _s(name)
    if not name:
        raise ValueError("Enter the contact's name.")
    if get(db, cid) is None:
        raise ValueError("Customer not found.")
    ex = db.execute("SELECT * FROM customer_contacts WHERE customer_id=? AND status='active' AND LOWER(name)=LOWER(?)", (cid, name)).fetchone()
    if ex:
        raise DuplicateCustomer(f"'{ex['name']}' is already a contact of this customer.", dict(ex))
    cur = db.execute("INSERT INTO customer_contacts(customer_id,name,role,phone,email,notes,status,created_at) VALUES(?,?,?,?,?,?,'active',?)",
                     (cid, name, _s(role), _s(phone), _s(email), str(notes or "").strip(), _now()))
    if _commit:
        db.commit()
    return cur.lastrowid


def update_contact(db, contact_id, **fields):
    f = {k: (_s(v) if k != "notes" else str(v or "").strip()) for k, v in fields.items() if k in CONTACT_FIELDS}
    if "name" in f and not f["name"]:
        raise ValueError("The contact's name cannot be empty.")
    if f:
        db.execute("UPDATE customer_contacts SET " + ",".join(f"{k}=?" for k in f) + " WHERE id=?", (*f.values(), contact_id))
        db.commit()


def archive_contact(db, contact_id):
    db.execute("UPDATE customer_contacts SET status='archived' WHERE id=?", (contact_id,))
    db.commit()


def find_contact(db, cid, name):
    return _row(db.execute("SELECT * FROM customer_contacts WHERE customer_id=? AND status='active' AND LOWER(name)=LOWER(?)", (cid, _s(name))).fetchone())


def touch_contact(db, cid, name):
    """Remember that this contact was used on a quotation (suggestion order). Only for the customer's OWN contact."""
    db.execute("UPDATE customer_contacts SET last_used_at=? WHERE customer_id=? AND LOWER(name)=LOWER(?) AND status='active'", (_now(), cid, _s(name)))
    db.commit()


# ------------------------------------------------------------------ quotation helpers
def address_block(c):
    """Address text for the quotation: street, then city / emirate / country without repeating a place name."""
    parts, seen = [], set()
    for v in (c.get("address"), c.get("city"), c.get("emirate"), c.get("country")):
        v = _s(v)
        if v and v.casefold() not in seen and not any(v.casefold() in p.casefold() for p in parts):
            parts.append(v)
            seen.add(v.casefold())
    return ", ".join(parts)


def apply_to_meta(meta, c, keep_attention=True):
    """Copy a customer's details into a quotation's meta (the operator can still edit every field afterwards).
    Only fields the customer record actually has are filled; nothing is invented."""
    meta["customer"] = c["name"]
    meta["customer_id"] = str(c["id"])
    meta["address"] = address_block(c)
    meta["footer"] = c["name"].upper()[:40]
    if _s(c.get("payment_terms")):
        meta["payment"] = _s(c["payment_terms"])
    if not keep_attention:
        meta["attention"] = ""
    return meta


# ------------------------------------------------------------------ bulk import
SYN = {
    "name": ["customer", "customer name", "company", "company name", "name", "client", "client name", "account", "account name", "party", "party name",
             "organisation", "organization", "institution", "buyer"],
    "code": ["customer code", "code", "cust code", "customer id", "customer no", "customer number", "account no", "account code", "client code", "ledger code"],
    "address": ["address", "street", "street address", "location", "address line 1", "billing address", "postal address"],
    "city": ["city", "town", "area"],
    "emirate": ["emirate", "state", "region", "province"],
    "country": ["country"],
    "phone": ["phone", "telephone", "tel", "phone number", "contact number", "contact no", "company phone", "office phone", "landline", "mobile"],
    "email": ["email", "e mail", "email address", "company email", "mail"],
    "trn": ["trn", "tax registration number", "tax reg no", "vat number", "vat no", "vat reg no", "tax id", "tax number", "gst no"],
    "payment_terms": ["payment terms", "payment", "terms", "credit terms", "credit period", "payment term"],
    "notes": ["notes", "note", "remarks", "remark", "comments", "comment"],
    "contact_name": ["attention", "attn", "concerned person", "contact person", "contact name", "contact", "person", "contact person name",
                     "concerned", "representative", "kind attention"],
    "contact_role": ["designation", "title", "position", "role", "job title", "contact role"],
    "contact_phone": ["contact phone", "person phone", "direct line", "contact mobile", "contact tel", "mobile no", "contact person phone"],
    "contact_email": ["contact email", "person email", "contact e mail", "contact person email", "direct email"],
}


def suggest_mapping(headers):
    norm = {h: re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", "", re.sub(r"[_\-/.]", " ", str(h).strip().lower()))).strip() for h in headers}
    used, mapping = set(), {}
    for field in ("contact_phone", "contact_email", "contact_role", "contact_name", "name", "code", "trn", "payment_terms", "email", "phone",
                  "address", "city", "emirate", "country", "notes"):
        for syn in SYN[field]:
            hit = [h for h, n in norm.items() if n == syn and h not in used]
            if hit:
                mapping[field] = hit[0]
                used.add(hit[0])
                break
    return mapping


def preview(db, path, mapping=None):
    """Read a CSV/Excel file and classify every row WITHOUT writing anything.
    Row statuses: NEW | DUPLICATE (exact, in the database) | POSSIBLE (similar name in the database) | FILE_DUPLICATE (same customer
    repeated in the file: merged, its contacts are added) | INVALID (no name).
    -> {'ok','headers','mapping','rows','counts','source'}"""
    try:
        headers, rows, source = importer.read_table(path)
    except Exception as exc:
        return {"ok": False, "error": str(exc), "rows": [], "headers": [], "mapping": {}, "counts": {}, "source": str(path)}
    mapping = mapping or suggest_mapping(headers)
    if "name" not in mapping:
        return {"ok": False, "error": "No column holds the customer name. Name the column 'Customer' or 'Company'.", "headers": headers,
                "mapping": mapping, "rows": [], "counts": {}, "source": source}
    out, by_key, counts = [], {}, {}
    ix = _Index(db)
    for n, raw in enumerate(rows, 2):
        rec = {f: _s(raw.get(mapping[f], "")) for f in mapping if f != "notes"}
        if "notes" in mapping:
            rec["notes"] = str(raw.get(mapping["notes"], "") or "").strip()
        contact = {"name": rec.pop("contact_name", ""), "role": rec.pop("contact_role", ""), "phone": rec.pop("contact_phone", ""),
                   "email": rec.pop("contact_email", "")}
        item = {"row": n, "customer": rec, "contact": contact if contact["name"] else None, "status": "NEW", "match": None, "message": ""}
        if not rec.get("name"):
            item.update(status="INVALID", message="No customer name")
        else:
            k = name_key(rec["name"])
            if k in by_key:
                first = by_key[k]
                item.update(status="FILE_DUPLICATE", message=f"Same customer as row {first['row']}: merged (contact added)")
                item["merge_into"] = first["row"]
            else:
                dup = find_duplicates(db, rec["name"], rec.get("code", ""), rec.get("trn", ""), index=ix)
                if dup["exact"]:
                    item.update(status="DUPLICATE", match=dup["exact"][0], message=f"Already exists: {dup['exact'][0]['name']} ({dup['exact'][0]['why']})")
                elif dup["possible"]:
                    item.update(status="POSSIBLE", match=dup["possible"][0], message=f"Looks like: {dup['possible'][0]['name']}")
                by_key[k] = item
        counts[item["status"]] = counts.get(item["status"], 0) + 1
        out.append(item)
    return {"ok": True, "headers": headers, "mapping": mapping, "rows": out, "counts": counts, "source": source}


def commit(db, pv, duplicates="skip", import_possible=False):
    """Write a previewed import in ONE transaction (all or nothing).
    duplicates: 'skip' (existing customers untouched) or 'fill' (only EMPTY fields of an existing customer are filled; nothing overwritten).
    POSSIBLE rows are imported as new customers only if import_possible=True. Contacts are added to the right customer; an existing
    contact is never changed. -> summary dict. The caller should take a backup first."""
    if not pv.get("ok"):
        raise ValueError(pv.get("error") or "Nothing to import.")
    res = {"added": 0, "skipped": 0, "filled": 0, "contacts": 0, "invalid": 0, "possible_skipped": 0}
    target = {}                                       # row number -> customer id (for merged rows)
    ix = _Index(db)
    try:
        for item in pv["rows"]:
            _import_row(db, item, duplicates, import_possible, res, target, ix)
        db.commit()
    except BaseException:
        db.rollback()
        raise
    return res


def _import_row(db, item, duplicates, import_possible, res, target, ix):
    st, rec, ct = item["status"], item["customer"], item["contact"]
    cid = None
    if st == "INVALID":
        res["invalid"] += 1
        return
    if st == "FILE_DUPLICATE":
        cid = target.get(item["merge_into"])
    elif st == "DUPLICATE":
        cid = item["match"]["id"]
        if duplicates == "fill":
            cur = get(db, cid)
            fill = {k: v for k, v in rec.items() if k in FIELDS and k != "name" and v and not _s(cur.get(k))}
            if fill:
                update(db, cid, _commit=False, **fill)
                res["filled"] += 1
            else:
                res["skipped"] += 1
        else:
            res["skipped"] += 1
    elif st == "POSSIBLE" and not import_possible:
        res["possible_skipped"] += 1
        return
    else:
        try:
            cid = add(db, rec["name"], _index=ix, _commit=False, **{k: v for k, v in rec.items() if k in FIELDS and k != "name"})
            res["added"] += 1
        except DuplicateCustomer as d:              # e.g. same code/TRN appeared in an earlier row of this very import
            cid = d.existing["id"]
            res["skipped"] += 1
    target[item["row"]] = cid
    if cid and ct and ct["name"]:
        try:
            add_contact(db, cid, ct["name"], ct["role"], ct["phone"], ct["email"], _commit=False)
            res["contacts"] += 1
        except DuplicateCustomer:
            pass
