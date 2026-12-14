"""Cross-computer approval exchange (V2.5.0): signed approval packages between preparers and the AUTHORITY computer.

Architecture (decided with the owner): ONE computer - the authority, normally the Manager's - owns MIQS numbering and approval.
Preparers on other computers work fully offline and move quotations as small signed files (`.qmpkg`) by shared folder, e-mail or USB:

    preparer  --submission.qmpkg-->  authority   (imports, queues for the manager)
    preparer  <--decision.qmpkg----  authority   (approved + MIQS number, or returned with comments)

* MIQS uniqueness: numbers are issued only on the authority, inside its atomic release. A package never carries an issued number
  into the authority's sequence (a number inside a submission is stripped), so two preparers can never collide.
* Authenticity: every package is signed (HMAC-SHA256) with a per-user key that the Administrator issues in a pairing file. A package
  from an unknown site, an unknown or disabled user, a tampered file or a wrong key is refused and logged. (A pairing file is a secret.)
* Conflicts: nothing is ever overwritten silently - see import_package() for the rules; replaced versions are archived.
* Re-importing the same package is harmless (idempotent)."""
import hashlib
import hmac
import json
import shutil
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from . import accounts, activity, approvals, library, numbering
from .schema import canonical_hash

FORMAT = "qm-package-1"
MAX_JOB_BYTES = 20 * 1024 * 1024
EXT = ".qmpkg"


class ExchangeError(Exception):
    pass


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def ensure_site_id(db):
    with numbering.txn(db):
        r = db.execute("SELECT value FROM site_info WHERE key='site_id'").fetchone()
        if r:
            return r["value"]
        sid = uuid.uuid4().hex
        db.execute("INSERT INTO site_info(key,value) VALUES('site_id',?)", (sid,))
        return sid


# ------------------------------------------------------------------ pairing (authority side)
def issue_pairing(db, acting, username):
    """The Administrator gives a preparer's computer a pairing file for ONE user. Treat the file as a password."""
    accounts.require(db, acting, "manage_users")
    r = db.execute("SELECT username, display_name, role, exchange_key, active FROM users WHERE username=?", (username,)).fetchone()
    if r is None or not r["active"]:
        raise ExchangeError("No active user with that name.")
    sid = ensure_site_id(db)
    activity.record_now(db, "pairing_issued", acting["username"], acting["role"], detail={"user": r["username"]})
    return {"format": "qm-pairing-1", "site_id": sid, "username": r["username"], "display_name": r["display_name"], "role": r["role"], "key": r["exchange_key"]}


def write_pairing(pairing, path):
    Path(path).write_text(json.dumps(pairing, indent=2), encoding="utf-8")
    return Path(path)


def read_pairing(path):
    p = json.loads(Path(path).read_text(encoding="utf-8"))
    if p.get("format") != "qm-pairing-1" or not all(p.get(k) for k in ("site_id", "username", "key")):
        raise ExchangeError("That is not a QuoteMaster pairing file.")
    return p


# ------------------------------------------------------------------ package write / read
def _sign(key, manifest_bytes, job_bytes):
    msg = manifest_bytes + b"\n" + hashlib.sha256(job_bytes).hexdigest().encode()
    return hmac.new(bytes.fromhex(key), msg, hashlib.sha256).hexdigest()


def _write(path, pairing, kind, job, extra=None):
    job_bytes = json.dumps(job, ensure_ascii=False, sort_keys=True).encode("utf-8")
    manifest = {"format": FORMAT, "kind": kind, "package_id": uuid.uuid4().hex, "site_id": pairing["site_id"], "username": pairing["username"],
                "created_at": _now(), "quote_key": job.get("library_key", ""), "revision": int(job.get("revision", 1)),
                "content_hash": canonical_hash(job), "customer": (job.get("meta") or {}).get("customer", ""), **(extra or {})}
    mb = json.dumps(manifest, sort_keys=True, ensure_ascii=False).encode("utf-8")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", mb)
        z.writestr("job.json", job_bytes)
        z.writestr("signature.txt", _sign(pairing["key"], mb, job_bytes))
    return Path(path)


def _read(path):
    try:
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
            if names != {"manifest.json", "job.json", "signature.txt"}:
                raise ExchangeError("This file is not a QuoteMaster package.")
            if z.getinfo("job.json").file_size > MAX_JOB_BYTES or z.getinfo("manifest.json").file_size > 65536:
                raise ExchangeError("The package is unreasonably large.")
            mb, jb, sig = z.read("manifest.json"), z.read("job.json"), z.read("signature.txt").decode("ascii", "replace").strip()
        manifest = json.loads(mb)
        job = json.loads(jb)
    except (zipfile.BadZipFile, ValueError, OSError) as exc:
        raise ExchangeError("This file is not a readable QuoteMaster package.") from exc
    if manifest.get("format") != FORMAT:
        raise ExchangeError("This package was made by an incompatible QuoteMaster version.")
    return manifest, job, mb, jb, sig


def export_submission(job, pairing, folder):
    """Preparer: write the quotation as a signed submission file. The MIQS number (if any) is not trusted and is removed."""
    j = json.loads(json.dumps(job))
    j.setdefault("meta", {})
    if not j.get("library_key"):
        j["library_key"] = uuid.uuid4().hex
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    name = "QM-submit-%s-%s-%s%s" % (pairing["username"], j["library_key"][:8], datetime.now().strftime("%Y%m%d-%H%M%S"), EXT)
    return _write(folder / name, pairing, "submission", j)


# ------------------------------------------------------------------ authority: import
def _reject(db, reason, manifest=None, path=None):
    m = manifest or {}
    activity.record_now(db, "package_rejected", m.get("username", ""), "", m.get("quote_key", ""), "", m.get("revision"), m.get("content_hash", ""), reason,
                        {"file": Path(path).name if path else "", "package_id": m.get("package_id", "")})
    raise ExchangeError(reason)


def _verify(db, path):
    manifest, job, mb, jb, sig = _read(path)
    sid = ensure_site_id(db)
    if manifest.get("site_id") != sid:
        _reject(db, "This package was made for a different QuoteMaster installation.", manifest, path)
    u = db.execute("SELECT * FROM users WHERE username=?", (manifest.get("username", ""),)).fetchone()
    if u is None or not u["active"]:
        _reject(db, "The sender is not an active user here.", manifest, path)
    if not hmac.compare_digest(_sign(u["exchange_key"], mb, jb), sig):
        _reject(db, "The package signature is not valid: the file was changed or was not made with this user's pairing.", manifest, path)
    if canonical_hash(job) != manifest.get("content_hash") or job.get("library_key") != manifest.get("quote_key"):
        _reject(db, "The package content does not match its description.", manifest, path)
    return manifest, job, u


def import_package(db, path):
    """Authority: import one submission. Returns {'status','key','message'}. status: imported | duplicate | superseded.
    Conflict rules (nothing is lost; replaced drafts are archived in the revision history):
      * the same content again                          -> duplicate (harmless)
      * quotation already released (approved + MIQS)    -> a higher revision is accepted as a new revision keeping the number;
                                                           the same or lower revision is refused as stale
      * waiting for approval, sent by someone else      -> refused as a conflict (the two colleagues must reconcile)
      * waiting, same sender                            -> the newer package replaces it (older one archived)
      * draft / returned                                -> replaced (older one archived)"""
    manifest, job, u = _verify(db, path)
    pid = manifest["package_id"]
    if db.execute("SELECT 1 FROM activity_log WHERE event='package_imported' AND detail_json LIKE ?", ('%"package_id": "' + pid + '"%',)).fetchone():
        return {"status": "duplicate", "key": manifest["quote_key"], "message": "This package was already imported."}
    if manifest.get("kind") != "submission":
        _reject(db, "This is not a submission package.", manifest, path)
    try:
        return _import(db, manifest, job, u, pid)
    except _Conflict as exc:
        activity.record_now(db, "package_rejected", u["username"], u["role"], manifest["quote_key"], exc.number, manifest["revision"], manifest["content_hash"], str(exc), {"package_id": pid})
        raise


def _import(db, manifest, job, u, pid):
    key = manifest["quote_key"]
    job.setdefault("meta", {})
    status = "imported"
    with numbering.txn(db):
        row = db.execute("SELECT * FROM quote_library WHERE quote_key=?", (key,)).fetchone()
        held = numbering.number_for_key(db, key)
        if row is not None:
            if row["submit_state"] != "" and canonical_hash(library.load_job(db, key)) == manifest["content_hash"] and row["submit_state"] in ("submitted", "approved"):
                return {"status": "duplicate", "key": key, "message": "That version is already here."}
            if row["status"] == "final" or row["submit_state"] == "approved":
                if manifest["revision"] <= row["revision"]:
                    raise _Conflict("This quotation was already approved as %s (revision %s). Open the returned copy and revise it before submitting again." % (row["number"], row["revision"]), row["number"] or "")
            elif row["submit_state"] == "submitted" and row["submitted_by"] not in ("", u["display_name"]):
                raise _Conflict("%s already submitted a different version of this quotation. Reconcile the two versions before submitting again." % row["submitted_by"])
            if row["job_json"]:
                library._archive_revision(db, key, row, "replaced by a package from %s" % u["display_name"])
                status = "superseded"
        if held:
            job["meta"]["number"] = held                                    # a number is never taken from a package
        else:
            job["meta"]["number"] = ""
        job["revision"] = max(int(job.get("revision", 1)), (row["revision"] if row else 1) + (1 if row and (row["status"] == "final") else 0))
        library.save_draft(db, job)
        approvals.mark_submitted(db, key, u["display_name"], u["username"], u["role"], "package_imported", {"package_id": pid, "status": status})
    return {"status": status, "key": key, "message": "Imported from %s." % u["display_name"]}


class _Conflict(ExchangeError):
    def __init__(self, message, number=""):
        super().__init__(message)
        self.number = number


def import_folder(db, folder):
    """Import every *.qmpkg in `folder`; accepted files move to 'imported', refused ones to 'refused' (with the reason in a .txt)."""
    folder = Path(folder)
    out = []
    for p in sorted(folder.glob("*" + EXT)):
        try:
            r = import_package(db, p)
            dest = folder / "imported"
        except ExchangeError as exc:
            r = {"status": "refused", "key": "", "message": str(exc)}
            dest = folder / "refused"
        dest.mkdir(exist_ok=True)
        shutil.move(str(p), str(dest / p.name))
        if r["status"] == "refused":
            (dest / (p.name + ".txt")).write_text(r["message"], encoding="utf-8")
        r["file"] = p.name
        out.append(r)
    return out


# ------------------------------------------------------------------ authority: decisions back to the preparer
def _submitter(db, key):
    r = db.execute("SELECT actor FROM activity_log WHERE quote_key=? AND event IN ('submitted','package_imported') ORDER BY id DESC LIMIT 1", (key,)).fetchone()
    if not r:
        raise ExchangeError("Nobody submitted this quotation.")
    u = db.execute("SELECT * FROM users WHERE username=?", (r["actor"],)).fetchone()
    if u is None:
        raise ExchangeError("The preparer's account no longer exists.")
    return u


def export_decision(db, acting, key, folder):
    """Authority: write the manager's decision for the preparer - approved (with the released quotation and its MIQS number) or returned with comments."""
    accounts.require(db, acting, "view_dashboard")
    row = db.execute("SELECT * FROM quote_library WHERE quote_key=?", (key,)).fetchone()
    if row is None or row["submit_state"] not in ("approved", "returned"):
        raise ExchangeError("There is no decision to send for this quotation yet.")
    u = _submitter(db, key)
    pairing = {"site_id": ensure_site_id(db), "username": u["username"], "key": u["exchange_key"]}
    job = library.load_job(db, key)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = _write(folder / ("QM-decision-%s-%s-%s%s" % (u["username"], key[:8], datetime.now().strftime("%Y%m%d-%H%M%S"), EXT)), pairing, "decision", job,
                  {"decision": row["submit_state"], "number": row["number"] or "", "comment": row["decision_comment"], "decided_by": row["decided_by"], "decided_at": row["decided_at"]})
    activity.record_now(db, "decision_exported", acting["username"], acting["role"], key, row["number"] or "", row["revision"], row["submitted_hash"], row["decision_comment"], {"to": u["username"]})
    return path


# ------------------------------------------------------------------ preparer: apply a decision
def apply_decision(db, path, pairing):
    """Preparer's computer: verify and apply a decision. The released quotation and its MIQS number are stored as issued BY THE AUTHORITY
    (recorded as 'adopted'); a returned quotation keeps the preparer's own edits and gets the manager's comment. Returns {'decision','key','number','comment'}."""
    manifest, job, mb, jb, sig = _read(path)
    if manifest.get("site_id") != pairing["site_id"] or manifest.get("username") != pairing["username"] or manifest.get("kind") != "decision":
        raise ExchangeError("This decision is not for this computer or user.")
    if not hmac.compare_digest(_sign(pairing["key"], mb, jb), sig) or canonical_hash(job) != manifest.get("content_hash"):
        raise ExchangeError("The decision file is not valid (it was changed or belongs to another pairing).")
    key = manifest["quote_key"]
    with numbering.txn(db):
        if manifest["decision"] == "approved":
            library.finalize(db, job, "authority:" + manifest.get("decided_by", ""), adopt=True, commit=False, revise=False)
            db.execute("UPDATE quote_library SET submit_state='approved', decided_by=?, decided_at=?, decision_comment='' WHERE quote_key=?", (manifest.get("decided_by", ""), manifest.get("decided_at", ""), key))
        else:
            if db.execute("SELECT 1 FROM quote_library WHERE quote_key=?", (key,)).fetchone() is None:
                library.save_draft(db, job)
            db.execute("UPDATE quote_library SET submit_state='returned', decided_by=?, decided_at=?, decision_comment=? WHERE quote_key=?",
                       (manifest.get("decided_by", ""), manifest.get("decided_at", ""), manifest.get("comment", ""), key))
        activity.record(db, "decision_applied", pairing["username"], "", key, manifest.get("number", ""), manifest["revision"], manifest["content_hash"], manifest.get("comment", ""), {"decision": manifest["decision"]})
    return {"decision": manifest["decision"], "key": key, "number": manifest.get("number", ""), "comment": manifest.get("comment", "")}
