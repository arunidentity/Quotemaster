"""Submission and approval workflow (V2.5.0).

Preparers (Coordinator, Sales Engineer; Managers too) SUBMIT a quotation: it has no MIQS number and cannot be exported as final.
A Manager / Administrator reviews it on the dashboard and APPROVES (= releases: number issue + approval + FINAL, atomically, by the
same code path as the single-quotation release) or RETURNS it with comments.

Rules that can not be bypassed, bulk or not
* RED findings (missing RFQ line, margin below the floor, unapproved substitution, quantity/unit mismatch, ...) are never approved in bulk.
* AMBER findings (commercial exceptions) are approved in bulk only when the manager ticks the acknowledgement; each acknowledgement is recorded.
* What is approved is exactly what was submitted: the content hash is compared at approval time; a changed quotation is refused.
* Any material edit after submission or approval withdraws it (library._invalidate_if_edited).
* Nobody approves their own submission unless an Administrator enabled that for the site."""
import json
from decimal import Decimal

from . import docmeta
from . import accounts, activity, finish, library, numbering, release
from .calc import compute
from .money import fmt
from .policy import load_policy
from .pricing import quote_margin
from .schema import canonical_hash

STATES = ("", "submitted", "returned", "approved")


class ApprovalError(Exception):
    pass


def _now():
    return library._now()


def self_approval_allowed(db):
    r = db.execute("SELECT value FROM site_info WHERE key='allow_self_approval'").fetchone()
    return bool(r and r["value"] == "1")


def set_self_approval(db, acting, allowed):
    accounts.require(db, acting, "manage_users")
    with numbering.txn(db):
        db.execute("INSERT INTO site_info(key,value) VALUES('allow_self_approval',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", ("1" if allowed else "0",))
        activity.record(db, "self_approval_setting", acting["username"], acting["role"], detail={"allowed": bool(allowed)})


def _stored_hash(db, key):
    return canonical_hash(library.load_job(db, key))


# ------------------------------------------------------------------ submit
def submit(db, user, job, policy=None):
    """Save the quotation and put it in the manager's queue. Returns {'key','hash'}. Raises ApprovalError with a plain sentence."""
    accounts.require(db, user, "submit")
    if not (job.get("meta", {}).get("customer") or "").strip():
        raise ApprovalError("Choose the customer before submitting.")
    if not job.get("items"):
        raise ApprovalError("The quotation has no items.")
    red, _ = finish.problems(job, policy)
    if red:
        raise ApprovalError("Fix these before submitting:\n- " + "\n- ".join(red[:8]))
    docmeta.stamp_initials(job, user, overwrite=True)
    with numbering.txn(db):
        key = library.key_of(job) or None
        row = db.execute("SELECT status, submit_state FROM quote_library WHERE quote_key=?", (key,)).fetchone() if key else None
        if row and row["submit_state"] == "approved":
            raise ApprovalError("This quotation is already approved. Edit it to start a new revision before submitting again.")
        k = library.save_draft(db, job)
        h = mark_submitted(db, k, user["display_name"] if user else "", user["username"] if user else "", user["role"] if user else "", "submitted")
    return {"key": k, "hash": h}


def mark_submitted(db, key, display_name, username, role, event, detail=None):
    """Put the stored quotation into the manager's queue (inside the caller's transaction). Returns its content hash."""
    h = _stored_hash(db, key)
    db.execute("UPDATE quote_library SET submit_state='submitted', submitted_by=?, prepared_by=?, submitted_at=?, submitted_hash=?, decision_comment='', decided_by='', decided_at='' WHERE quote_key=?",
               (display_name, display_name, _now(), h, key))
    row = db.execute("SELECT number, revision FROM quote_library WHERE quote_key=?", (key,)).fetchone()
    activity.record(db, event, username, role, key, row["number"] or "", row["revision"], h, "", detail)
    return h


# ------------------------------------------------------------------ dashboard data
def _economics(job, policy):
    try:
        c = compute(job)
        total = c["main"]["total"]
        q = quote_margin(c, policy.min_gp)
        return (fmt(total) if total is not None else ""), q["gp"], q["unverified_lines"]
    except Exception:
        return "", None, 0


def _row_info(db, r, policy):
    job = library.load_job(db, r["quote_key"])
    chk = finish.problems(job, policy)[1]          # a submitted quotation has no number yet: checked as if it had one
    total, gp, unverified = _economics(job, policy)
    exc = [{"severity": f["severity"], "code": f["code"], "message": release.plain(f)} for f in chk["red"] + chk["amber"]]
    return {"key": r["quote_key"], "customer": r["customer"], "prepared_by": r["prepared_by"] or r["submitted_by"], "submitted_at": r["submitted_at"],
            "total": total, "margin": (None if gp is None else float(gp)), "unverified_lines": unverified, "exceptions": exc,
            "red": len(chk["red"]), "amber": len(chk["amber"]), "revision": r["revision"], "rfq_ref": r["rfq_ref"], "stale": canonical_hash(job) != r["submitted_hash"]}


def pending(db, user=None, policy=None, state="submitted"):
    accounts.require(db, user, "view_dashboard")
    policy = policy or load_policy()
    rows = db.execute("SELECT * FROM quote_library WHERE submit_state=? ORDER BY submitted_at, id", (state,)).fetchall()
    return [_row_info(db, r, policy) for r in rows]


def preview(db, user, key, policy=None):
    """Plain text of one submitted quotation: header, every line with price, totals, margin and the exceptions."""
    accounts.require(db, user, "view_dashboard")
    policy = policy or load_policy()
    row = library.get(db, key)
    if not row:
        raise ApprovalError("That quotation is no longer in the library.")
    job = library.load_job(db, key)
    info = _row_info(db, db.execute("SELECT * FROM quote_library WHERE quote_key=?", (key,)).fetchone(), policy)
    m = job["meta"]
    out = ["Customer: %s%s" % (m.get("customer", ""), ("   Attn: " + m["attention"]) if m.get("attention") else ""),
           "Enquiry: %s    Date: %s    Prepared by: %s    Submitted: %s" % (m.get("rfq_ref", ""), m.get("date", ""), info["prepared_by"], (info["submitted_at"] or "")[:16]),
           "Terms: payment %s | validity %s | delivery %s" % (m.get("payment", ""), m.get("validity", ""), m.get("delivery", "")), ""]
    for it in job["items"]:
        out.append("%s. %s %s - %s %s @ %s" % (it.get("id"), it.get("make", ""), it.get("catalog", ""), it.get("qty", ""), it.get("uom", ""), it.get("price", "") or "price not set"))
        if it.get("title"):
            out.append("      " + it["title"])
    out += ["", "Total incl. VAT: AED %s" % (info["total"] or "n/a"),
            "Margin: %s" % ("%.1f%% on verified lines (%d line(s) without verified cost)" % (info["margin"] * 100, info["unverified_lines"]) if info["margin"] is not None else "cannot be verified")]
    if info["exceptions"]:
        out += ["", "Commercial exceptions:"] + ["  [%s] %s" % (e["severity"], e["message"]) for e in info["exceptions"]]
    if row.get("decision_comment"):
        out += ["", "Last comment: " + row["decision_comment"]]
    return "\n".join(out)


# ------------------------------------------------------------------ approve / return
def approve_selected(db, user, keys, folder=None, ack_amber=False, formats=None, report_dir=None, policy=None):
    """Approve several quotations in one operation. Each one is checked and released on its own (a problem with one never blocks or
    undoes another). Returns a list of {'key','ok','number','reason'}."""
    accounts.require(db, user, "approve")
    policy = policy or load_policy()
    results = []
    for key in dict.fromkeys(keys):
        results.append(_approve_one(db, user, key, folder, ack_amber, formats, report_dir, policy))
    return results


def _approve_one(db, user, key, folder, ack_amber, formats, report_dir, policy):
    res = {"key": key, "ok": False, "number": "", "reason": ""}
    try:
        row = db.execute("SELECT * FROM quote_library WHERE quote_key=?", (key,)).fetchone()
        if row is None:
            res["reason"] = "No longer in the library."
            return res
        res["customer"] = row["customer"]
        if row["submit_state"] != "submitted":
            res["reason"] = "Not waiting for approval (state: %s)." % (row["submit_state"] or "draft")
            return res
        if user and not self_approval_allowed(db) and row["submitted_by"] == user["display_name"]:
            res["reason"] = "You submitted this quotation yourself; another Manager must approve it."
            return res
        job = library.load_job(db, key)
        if canonical_hash(job) != row["submitted_hash"]:
            res["reason"] = "The quotation changed after it was submitted; it must be submitted again."
            return res
        chk = finish.problems(job, policy)[1]
        if chk["red"]:
            res["reason"] = "Blocked by mandatory checks: " + "; ".join(release.plain(f) for f in chk["red"][:3])
            return res
        if chk["amber"] and not ack_amber:
            res["reason"] = "Has commercial exceptions that need your acknowledgement: " + "; ".join(f["code"] for f in chk["amber"][:4]) + ". Review it individually or tick the acknowledgement."
            return res
        acked = sorted({f["code"] for f in chk["amber"]})
        submitter = row["submitted_by"]

        def inside(conn, released):
            h = (released.get("workflow") or {}).get("snapshot_hash") or ""
            conn.execute("UPDATE quote_library SET submit_state='approved', decided_by=?, decided_at=?, decision_comment='' WHERE quote_key=?", (user["display_name"] if user else "", _now(), key))
            activity.record(conn, "approved", user["username"] if user else "", user["role"] if user else "", key, released["meta"]["number"], int(released.get("revision", 1)), h,
                            "", {"acknowledged": acked, "submitted_by": submitter, "bulk": True})

        finish.release_job(db, job, user["display_name"] if user else "", "commercial_approver", policy, inside=inside)
        res.update(ok=True, number=job["meta"]["number"])
        if folder:
            try:
                finish._write_files(db, job, folder, formats or ("pdf", "docx", "xlsx"), report_dir or finish.paths.reports_dir(), policy, chk, [])
            except Exception as exc:                                      # approved and numbered; files can be finished later (export pending)
                res["reason"] = "Approved as %s, but the files were not written yet (%s). Use 'Finish export'." % (job["meta"]["number"], exc)
    except accounts.PermissionDenied:
        raise
    except Exception as exc:
        res["reason"] = str(exc) or exc.__class__.__name__
    return res


def return_for_correction(db, user, key, comment):
    accounts.require(db, user, "return")
    comment = (comment or "").strip()
    if len(comment) < 3:
        raise ApprovalError("Write what needs to be corrected so the preparer knows what to change.")
    with numbering.txn(db):
        row = db.execute("SELECT submit_state, submitted_hash, number, revision FROM quote_library WHERE quote_key=?", (key,)).fetchone()
        if row is None or row["submit_state"] != "submitted":
            raise ApprovalError("This quotation is not waiting for approval.")
        db.execute("UPDATE quote_library SET submit_state='returned', decided_by=?, decided_at=?, decision_comment=? WHERE quote_key=?",
                   (user["display_name"] if user else "", _now(), comment, key))
        activity.record(db, "returned", user["username"] if user else "", user["role"] if user else "", key, row["number"] or "", row["revision"], row["submitted_hash"], comment)


def my_returned(db, user):
    """Quotations returned to this preparer, with the comment."""
    return [dict(r) for r in db.execute("SELECT quote_key, customer, rfq_ref, decision_comment, decided_by, decided_at FROM quote_library WHERE submit_state='returned' AND (submitted_by=? OR ?='')",
                                        (user["display_name"] if user else "", "" if not user else "x"))]


def audit_history(db, user, key=None):
    accounts.require(db, user, "view_audit")
    return activity.history(db, key, events=("submitted", "returned", "approved", "approval_invalidated", "submission_withdrawn", "package_imported", "package_rejected", "decision_exported"))
