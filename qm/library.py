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

from contextlib import nullcontext

from . import numbering
from .calc import compute
from .money import fmt
from .numbering import PREFIX, number_value, highest_number      # noqa: F401  (re-exported: the library API is unchanged)
from .schema import canonical_hash


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ------------------------------------------------------------------ numbering
def set_baseline(db, last_number):
    """The operator states the last MIQS number already used (e.g. 62889). Needed once, only when no history holds one."""
    v = number_value(str(last_number)) or (int(last_number) if str(last_number).strip().isdigit() else None)
    if not v or v < 1:
        raise ValueError("Enter the last quotation number used, for example MIQS62889 or 62889.")
    with numbering.txn(db):
        db.execute("INSERT INTO audit_log(at,actor,action,detail_json) VALUES(?,?,?,?)", (_now(), "operator", "miqs_baseline", json.dumps({"last": v})))
        numbering.record(db, "baseline", "", "", None, "operator", {"last": v})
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
    """Auto-save. Never issues a number. A finalised quotation that is edited again becomes a draft REVISION of itself.
    The number of a quotation that holds an issued number can not be changed by editing the job."""
    key = key_of(job)
    with numbering.txn(db):
        held = numbering.number_for_key(db, key) if key else None
        if held and (job.get("meta", {}).get("number") or "").strip() != held:
            numbering.record(db, "rejected", job.get("meta", {}).get("number", ""), key, None, "", {"reason": "number substitution on save", "restored": held})
            job.setdefault("meta", {})["number"] = held
        row = db.execute("SELECT status, revision, job_json, number FROM quote_library WHERE quote_key=?", (key,)).fetchone() if key else None
        if row and row["status"] == "final":                           # editing a finalised quotation: keep the old version, start the next revision
            _archive_revision(db, key, row, "final version before revision")
            job["revision"] = row["revision"] + 1
            numbering.record(db, "revision", row["number"], key, job["revision"], "", {"from": row["revision"]})
        k = _upsert(db, job, "draft")
        _invalidate_if_edited(db, job, k)
    return k


def _invalidate_if_edited(db, job, key):
    """Any material edit after submission or approval withdraws it: the quotation goes back to the preparer and must be submitted again."""
    from . import activity
    r = db.execute("SELECT submit_state, submitted_hash, number, revision FROM quote_library WHERE quote_key=?", (key,)).fetchone()
    if not r or r["submit_state"] not in ("submitted", "approved"):
        return
    if r["submit_state"] == "submitted" and canonical_hash(json.loads(json.dumps(job))) == r["submitted_hash"]:
        return                                                          # saved again without changing anything
    db.execute("UPDATE quote_library SET submit_state='', decided_by='', decided_at='', decision_comment='' WHERE quote_key=?", (key,))
    activity.record(db, "approval_invalidated" if r["submit_state"] == "approved" else "submission_withdrawn", "", "", key, r["number"] or "", r["revision"],
                    r["submitted_hash"], "edited after " + ("approval" if r["submit_state"] == "approved" else "submission"))


def _material(j):
    """Hash of the commercially relevant content, ignoring the revision counter and the approval/audit blocks."""
    return canonical_hash({k: v for k, v in j.items() if k != "revision"})


def _archive_revision(db, key, row, note):
    db.execute("INSERT INTO quote_revisions(quote_key,revision,number,job_json,saved_at,note) VALUES(?,?,?,?,?,?)",
               (key, row["revision"], row["number"], row["job_json"], _now(), note))


class NeedBaseline(Exception):
    """No MIQS number is known yet: the operator must state the last number used (once)."""


class NumberRefused(ValueError):
    """A number operation was refused. `.refusal` = (number, quote_key, reason, other) for the ledger."""

    def __init__(self, message, number="", key="", why="", other=""):
        super().__init__(message)
        self.refusal = (number, key, why, other)


class NumberNotIssued(NumberRefused):
    """The quotation carries a MIQS number that QuoteMaster never issued for it (typed in, copied, or from another system)."""


def finalize(db, job, actor="", adopt=False, commit=True, revise=True):
    """Store the quotation as FINAL. The number is issued atomically inside the transaction (or re-used when the quotation already has one).
    * a number held by the ledger for this quotation always wins; a different number in the job is refused (substitution)
    * a number the ledger has never seen is refused unless adopt=True (the operator knowingly carries an old number over)
    * editing a quotation that is already FINAL and finalising again keeps the number, raises the revision and archives the old version
    revise=False skips the revision check (used for the second store inside one release, which only adds the approval).
    commit=False lets the caller (finish.run) put finalise + approval + export-state in ONE transaction; the caller must hold txn()."""
    job.setdefault("meta", {})
    try:
        return _finalize(db, job, actor, adopt, commit, revise)
    except NumberRefused as exc:
        if commit:
            record_refusal(db, exc)
        raise


def _finalize(db, job, actor, adopt, commit, revise):
    with (numbering.txn(db) if commit else nullcontext()):
        numbering.sync_legacy(db)
        key = key_of(job)
        if not key:
            key = job["library_key"] = uuid.uuid4().hex
        held = numbering.number_for_key(db, key)
        supplied = (job["meta"].get("number") or "").strip()
        if held:
            if supplied and supplied != held:
                raise NumberNotIssued(f"Quotation number {supplied} was not issued for this quotation (it holds {held}). The number cannot be changed.", supplied, key, "number substitution", held)
            job["meta"]["number"] = held
        elif supplied:
            owner = numbering.key_for_number(db, supplied)
            if owner and owner != key:
                raise NumberRefused(f"Quotation number {supplied} is already used by another saved quotation.", supplied, key, "number already issued to another quotation", owner)
            if not adopt:
                raise NumberNotIssued(f"Quotation number {supplied} was not issued by QuoteMaster for this quotation. Clear the number to receive the next one, or confirm that you are carrying an existing number over.", supplied, key, "number not issued by QuoteMaster", "")
            numbering.record(db, "adopted", supplied, key, int(job.get("revision", 1)), actor, {"note": "number carried over by the operator"})
        else:
            n = next_number(db)
            if n is None:
                raise NeedBaseline("QuoteMaster does not know the last quotation number you used. Enter it once, for example MIQS62889.")
            job["meta"]["number"] = n
            numbering.record(db, "issued", n, key, int(job.get("revision", 1)), actor, {})
        number = job["meta"]["number"]
        clash = db.execute("SELECT quote_key FROM quote_library WHERE number=? AND quote_key<>?", (number, key)).fetchone()
        if clash:
            raise NumberRefused(f"Quotation number {number} is already used by another saved quotation.", number, key, "number already used by another saved quotation", clash["quote_key"])
        row = db.execute("SELECT status, revision, job_json, number FROM quote_library WHERE quote_key=?", (key,)).fetchone()
        if revise and row and row["status"] == "final" and row["job_json"]:
            old = json.loads(row["job_json"])
            if _material(old) != _material(job) and int(job.get("revision", 1)) <= row["revision"]:
                _archive_revision(db, key, row, "final version before revision")
                job["revision"] = row["revision"] + 1
                numbering.record(db, "revision", number, key, job["revision"], actor, {"from": row["revision"]})
        _upsert(db, job, "final")
    return job


def record_refusal(db, exc):
    """Write a refused number operation to the ledger. Call after the failed transaction has been rolled back (it must survive the rollback)."""
    ref = getattr(exc, "refusal", None)
    if ref:
        number, key, why, other = ref
        numbering.record_now(db, "rejected", number, key, None, "", {"reason": why, "other": other})


# ------------------------------------------------------------------ export state (recovery)
def begin_export(db, job, actor=""):
    """Mark a released quotation as 'export pending' (same transaction as the release). Restart recovery finds anything left pending."""
    key = key_of(job)
    prior = db.execute("SELECT export_state FROM quote_library WHERE quote_key=?", (key,)).fetchone()
    if prior and prior["export_state"] == "done":
        numbering.record(db, "reexport", job["meta"]["number"], key, int(job.get("revision", 1)), actor, {})
    db.execute("UPDATE quote_library SET export_state='pending', export_error=NULL WHERE quote_key=?", (key,))
    numbering.record(db, "export_pending", job["meta"]["number"], key, int(job.get("revision", 1)), actor, {})


def mark_exported(db, job, formats):
    key = key_of(job)
    with numbering.txn(db):
        db.execute("UPDATE quote_library SET formats=?, exported_at=?, export_state='done', export_error=NULL WHERE quote_key=?", (",".join(formats), _now(), key))
        numbering.record(db, "export_done", job["meta"].get("number", ""), key, int(job.get("revision", 1)), "", {"formats": list(formats)})


def mark_export_failed(db, job, error):
    key = key_of(job)
    with numbering.txn(db):
        db.execute("UPDATE quote_library SET export_state='failed', export_error=? WHERE quote_key=?", (str(error)[:500], key))
        numbering.record(db, "export_failed", job["meta"].get("number", ""), key, int(job.get("revision", 1)), "", {"error": str(error)[:500]})


def pending_exports(db):
    """Quotations that were released but whose files were never confirmed written (crash, power loss, full disk)."""
    return [dict(r) for r in db.execute("SELECT quote_key, number, customer, revision, export_state, export_error, updated_at FROM quote_library "
                                        "WHERE status='final' AND export_state IN ('pending','failed') ORDER BY id")]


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


_COLS = "quote_key,number,customer,rfq_ref,quote_date,status,revision,total,item_count,exported_at,updated_at,source,submit_state,export_state"


def _where(text, status, date_from, date_to):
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
    return (" WHERE " + " AND ".join(where) if where else ""), args


def search(db, text="", status=None, date_from=None, date_to=None, limit=500, offset=0):
    """Every word must appear (any order, partial words) in number / customer / RFQ ref / catalogue no. / description. Dates are YYYY-MM-DD (updated)."""
    w, args = _where(text, status, date_from, date_to)
    q = f"SELECT {_COLS} FROM quote_library{w} ORDER BY updated_at DESC, id DESC LIMIT ? OFFSET ?"
    return [dict(r) for r in db.execute(q, (*args, limit, offset))]


def matching_count(db, text="", status=None, date_from=None, date_to=None):
    """How many quotations match the same filters (for 'showing 500 of 8,312')."""
    w, args = _where(text, status, date_from, date_to)
    return db.execute(f"SELECT COUNT(*) FROM quote_library{w}", args).fetchone()[0]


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
