"""Saved-quotation library (V2.4.0): drafts, finalised quotations, revisions, duplication, search, MIQS numbering.

* One row per quotation (`quote_key`). A draft is saved automatically while the user works; it has no MIQS number yet.
* The MIQS number is issued ONCE, when the quotation is generated (finalised). Re-exporting a finalised quotation re-uses the same number.
* Revising a finalised quotation keeps its number, raises the revision and stores the previous version in `quote_revisions`.
* Duplicating a quotation for a new enquiry creates a NEW draft (new key, no number, today's date, empty RFQ reference); the number is
  issued only when that copy is finalised.
* Numbers are never invented: the first number must be established by the operator (last number used) unless history already holds MIQS numbers."""
import json
import re
import uuid
from copy import deepcopy
from datetime import date, datetime, timezone

from .calc import compute
from .money import fmt

PREFIX = "MIQS"
_NUM = re.compile(r"MIQS\s*[-_ ]?\s*(\d{3,})", re.I)


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ------------------------------------------------------------------ numbering
def number_value(text):
    m = _NUM.search(text or "")
    return int(m.group(1)) if m else None


def highest_number(db):
    best = 0
    for (n,) in db.execute("SELECT number FROM quote_library WHERE number<>''"):
        v = number_value(n)
        best = max(best, v or 0)
    for (n,) in db.execute("SELECT quote_no FROM quote_history WHERE quote_no IS NOT NULL"):
        v = number_value(n)
        best = max(best, v or 0)
    r = db.execute("SELECT detail_json FROM audit_log WHERE action='miqs_baseline' ORDER BY id DESC LIMIT 1").fetchone()
    if r:
        best = max(best, int(json.loads(r["detail_json"]).get("last", 0)))
    return best


def set_baseline(db, last_number):
    """The operator states the last MIQS number already used (e.g. 62889). Needed once, only when no history holds one."""
    v = number_value(str(last_number)) or (int(last_number) if str(last_number).strip().isdigit() else None)
    if not v or v < 1:
        raise ValueError("Enter the last quotation number used, for example MIQS62889 or 62889.")
    db.execute("INSERT INTO audit_log(at,actor,action,detail_json) VALUES(?,?,?,?)", (_now(), "operator", "miqs_baseline", json.dumps({"last": v})))
    db.commit()
    return v


def next_number(db):
    """Next MIQS number as text, or None when no baseline exists (the operator must say where the sequence stands)."""
    hi = highest_number(db)
    return f"{PREFIX}{hi + 1}" if hi else None


# ------------------------------------------------------------------ helpers
def _search_text(job):
    m = job.get("meta", {})
    parts = [m.get("number"), m.get("customer"), m.get("rfq_ref"), m.get("attention"), m.get("date")]
    for it in job.get("items", []):
        parts += [it.get("catalog"), it.get("title"), it.get("make")]
    return re.sub(r"\s+", " ", " ".join(str(p) for p in parts if p)).casefold()


def _total(job):
    try:
        t = compute(job)["main"]["total"]
        return fmt(t) if t is not None else ""
    except (ValueError, KeyError):
        return ""


def key_of(job):
    return job.get("library_key") or (job.get("provenance") or {}).get("job_id") or ""


def _upsert(db, job, status, source="app"):
    key = key_of(job) or uuid.uuid4().hex
    job["library_key"] = key
    m = job.get("meta", {})
    now = _now()
    row = db.execute("SELECT id, revision, status FROM quote_library WHERE quote_key=?", (key,)).fetchone()
    vals = (m.get("number") or "", m.get("customer") or "", job.get("customer_id") or m.get("customer_id"), m.get("rfq_ref") or "", m.get("date") or "",
            status, int(job.get("revision", 1)), _total(job), len(job.get("items", [])), _search_text(job), json.dumps(job, ensure_ascii=False))
    if row is None:
        db.execute("INSERT INTO quote_library(quote_key,number,customer,customer_id,rfq_ref,quote_date,status,revision,total,item_count,search_text,job_json,"
                   "parent_key,source,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (key, *vals, job.get("parent_key"), source, now, now))
    else:
        db.execute("UPDATE quote_library SET number=?,customer=?,customer_id=?,rfq_ref=?,quote_date=?,status=?,revision=?,total=?,item_count=?,search_text=?,"
                   "job_json=?,updated_at=? WHERE quote_key=?", (*vals, now, key))
    return key


# ------------------------------------------------------------------ drafts / finalise
def save_draft(db, job):
    """Auto-save. Never issues a number. A finalised quotation that is edited again becomes a draft REVISION of itself."""
    key = key_of(job)
    row = db.execute("SELECT status, revision, job_json, number FROM quote_library WHERE quote_key=?", (key,)).fetchone() if key else None
    if row and row["status"] == "final":                           # editing a finalised quotation: keep the old version, start the next revision
        db.execute("INSERT INTO quote_revisions(quote_key,revision,number,job_json,saved_at,note) VALUES(?,?,?,?,?,?)",
                   (key, row["revision"], row["number"], row["job_json"], _now(), "final version before revision"))
        job["revision"] = row["revision"] + 1
        k = _upsert(db, job, "draft")
    else:
        k = _upsert(db, job, "draft")
    db.commit()
    return k


class NeedBaseline(Exception):
    """No MIQS number is known yet: the operator must state the last number used (once)."""


def finalize(db, job):
    """Issue the MIQS number if the quotation has none, store it as FINAL. Returns the job (with number). Re-finalising keeps the number."""
    job.setdefault("meta", {})
    if not (job["meta"].get("number") or "").strip():
        n = next_number(db)
        if n is None:
            raise NeedBaseline("QuoteMaster does not know the last quotation number you used. Enter it once, for example MIQS62889.")
        job["meta"]["number"] = n
    key = key_of(job)
    clash = db.execute("SELECT quote_key FROM quote_library WHERE number=? AND quote_key<>?", (job["meta"]["number"], key)).fetchone()
    if clash:
        raise ValueError(f"Quotation number {job['meta']['number']} is already used by another saved quotation.")
    _upsert(db, job, "final")
    db.commit()
    return job


def mark_exported(db, job, formats):
    key = key_of(job)
    db.execute("UPDATE quote_library SET formats=?, exported_at=? WHERE quote_key=?", (",".join(formats), _now(), key))
    db.commit()


# ------------------------------------------------------------------ read
def get(db, key):
    r = db.execute("SELECT * FROM quote_library WHERE quote_key=?", (key,)).fetchone()
    return dict(r) if r else None


def load_job(db, key):
    r = db.execute("SELECT job_json FROM quote_library WHERE quote_key=?", (key,)).fetchone()
    if r is None:
        raise ValueError("That quotation is no longer in the library.")
    j = json.loads(r["job_json"])
    j["library_key"] = key
    return j


_COLS = "quote_key,number,customer,rfq_ref,quote_date,status,revision,total,item_count,exported_at,updated_at,source"


def search(db, text="", status=None, date_from=None, date_to=None, limit=500, offset=0):
    """Every word must appear (any order, partial words) in number / customer / RFQ ref / catalogue no. / description. Dates are YYYY-MM-DD (updated)."""
    where, args = [], []
    for w in re.split(r"\s+", (text or "").casefold().strip()):
        if w:
            where.append("search_text LIKE ? ESCAPE '\\'")
            args.append("%" + w.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
    if status in ("draft", "final"):
        where.append("status=?")
        args.append(status)
    if date_from:
        where.append("substr(updated_at,1,10)>=?")
        args.append(date_from)
    if date_to:
        where.append("substr(updated_at,1,10)<=?")
        args.append(date_to)
    q = f"SELECT {_COLS} FROM quote_library" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY updated_at DESC, id DESC LIMIT ? OFFSET ?"
    return [dict(r) for r in db.execute(q, (*args, limit, offset))]


def recent(db, n=6):
    return search(db, status="final", limit=n)


def drafts(db, n=20):
    return search(db, status="draft", limit=n)


def count(db):
    r = db.execute("SELECT SUM(status='draft') d, SUM(status='final') f FROM quote_library").fetchone()
    return {"draft": r["d"] or 0, "final": r["f"] or 0}


def revisions(db, key):
    return [dict(r) for r in db.execute("SELECT revision, number, saved_at, note FROM quote_revisions WHERE quote_key=? ORDER BY revision", (key,))]


# ------------------------------------------------------------------ duplicate / revise
def duplicate_job(job, today=None):
    """A NEW draft for a new enquiry built from an old quotation: customer and lines kept, identity (key, number, RFQ ref, approvals,
    audit) cleared, date set to today. The number is issued only when the copy is finalised."""
    from .newjob import long_date
    j = deepcopy(job)
    parent = key_of(job)
    for k in ("library_key", "revision", "provenance", "rfq_source"):
        j.pop(k, None)
    j["parent_key"] = parent
    j["meta"].update({"number": "", "date": long_date(today), "rfq_ref": ""})
    from .schema import new_workflow
    j["workflow"] = new_workflow()
    j["audit"] = []
    j["provenance"] = {"created_from": "duplicate", "job_id": uuid.uuid4().hex, "created_at": _now(), "duplicate_of": parent}
    j["library_key"] = j["provenance"]["job_id"]
    return j


# ------------------------------------------------------------------ folder import (historical JSON quotations)
def import_folder(db, folder):
    """Import QuoteMaster job files (*.json) from a folder. Existing numbers/keys are skipped, never overwritten. -> counts."""
    from pathlib import Path
    from .schema import migrate_job
    res = {"added": 0, "skipped": 0, "unreadable": 0}
    for p in sorted(Path(folder).rglob("*.json")):
        try:
            j = migrate_job(json.loads(p.read_text(encoding="utf-8-sig")))
            if not isinstance(j.get("meta"), dict) or not j.get("items"):
                raise ValueError("not a quotation")
        except (ValueError, OSError, KeyError, TypeError):
            res["unreadable"] += 1
            continue
        num = (j["meta"].get("number") or "").strip()
        key = key_of(j)
        if (key and get(db, key)) or (num and db.execute("SELECT 1 FROM quote_library WHERE number=?", (num,)).fetchone()):
            res["skipped"] += 1
            continue
        if not key:
            j["library_key"] = "imp-" + uuid.uuid5(uuid.NAMESPACE_URL, str(p.resolve())).hex
        _upsert(db, j, "final" if num else "draft", source="folder import")
        res["added"] += 1
    db.commit()
    return res
