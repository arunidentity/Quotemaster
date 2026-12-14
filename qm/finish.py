"""Generate and Save (step 4, V2.4.0): the whole customer-ready flow behind one button.

    valid quotation  -> MIQS number issued ONCE (kept on re-export) -> released in the signed-in user's name -> saved FINAL in the library
                     -> PDF / Word / Excel written to the folder the user chose -> archived as QUOTED history
    RED findings     -> nothing is released and NO number is used; the user gets a plain list, and may still save a DRAFT-labelled copy.
Pure logic (no Tk) so it is unit-tested."""
from copy import deepcopy
from pathlib import Path

from . import docmeta
from . import accounts, exports, library, numbering, paths, release
from . import workflow as wf
from .workflow import GateError


class Blocked(Exception):
    """Release is blocked by RED findings. `.problems` is a list of plain-English sentences."""

    def __init__(self, problems):
        super().__init__("This quotation cannot be released yet.")
        self.problems = problems


def problems(job, policy=None):
    """Plain-English RED findings. A quotation that has no number yet is checked as if it had one (the number is issued only after it passes)."""
    probe = job
    if not (job.get("meta", {}).get("number") or "").strip():
        from copy import deepcopy
        probe = deepcopy(job)
        probe["meta"]["number"] = "MIQS00000"
    chk = release.check(probe, policy)
    return [release.plain(f) for f in chk["red"]], chk


def run(db, job, folder, formats=exports.FORMATS, actor="", role="commercial_approver", report_dir=None, policy=None, draft_copy=False, baseline=None, adopt_number=False, user=None):
    """Returns {'files', 'number', 'draft', 'light', 'notes'}. Raises Blocked, library.NeedBaseline, library.NumberRefused or GateError.
    draft_copy=True saves DRAFT-labelled files without a number (used when the user accepts a copy while problems remain).

    Transactional order (V2.5.0): number issue + approval + FINAL + 'export pending' commit together or not at all. If approval
    fails the database and the job are exactly as before (no number burned). Files are written afterwards; if that is interrupted the
    quotation stays 'export pending' and recover() / resume_export() finish it with the SAME number."""
    report_dir = report_dir or paths.reports_dir()      # the internal cost / margin report never goes into the customer's folder
    formats = tuple(f for f in exports.FORMATS if f in formats)
    if not formats:
        raise ValueError("Choose at least one file type.")
    notes = []
    if not draft_copy:
        accounts.require(db, user, "release")           # a Coordinator / Sales Engineer submits for approval; only a Manager / Administrator releases
        if user:
            actor, role = user["display_name"], "commercial_approver"
            docmeta.stamp_initials(job, user)
    red, chk = problems(job, policy)
    if red and not draft_copy:
        raise Blocked(red)
    if draft_copy or red:
        library.save_draft(db, job)
        res = exports.save_formats(job, folder, formats, report_dir=report_dir, policy=policy)
        return {"files": res["files"], "number": job["meta"].get("number", ""), "draft": True, "light": chk["light"], "notes": notes + ["Saved as a DRAFT copy. No quotation number was used."]}
    if baseline:
        library.set_baseline(db, baseline)
    release_job(db, job, actor, role, policy, adopt_number)
    return _write_files(db, job, folder, formats, report_dir, policy, chk, notes)


def release_job(db, job, actor, role="commercial_approver", policy=None, adopt_number=False, inside=None):
    """The atomic release: number issue + approval + FINAL + 'export pending' (+ `inside(db, job)` for the caller's own bookkeeping) in ONE
    transaction. On any failure the database and the caller's job are exactly as they were."""
    snapshot = deepcopy(job)
    try:
        with numbering.txn(db):
            library.finalize(db, job, actor, adopt_number, commit=False)        # may raise NeedBaseline / NumberRefused
            release.release(job, actor, role, policy)                           # may raise GateError -> everything above is rolled back
            library.finalize(db, job, actor, False, commit=False, revise=False)  # store the released version
            numbering.record(db, "released", job["meta"]["number"], library.key_of(job), int(job.get("revision", 1)), actor.strip(),
                             {"snapshot_hash": (job.get("workflow") or {}).get("snapshot_hash")})
            library.begin_export(db, job, actor)
            if inside:
                inside(db, job)
    except BaseException as exc:
        job.clear()
        job.update(snapshot)                                                    # the caller's job is exactly as it was
        if isinstance(exc, library.NumberRefused):
            library.record_refusal(db, exc)
        raise
    return job


def _write_files(db, job, folder, formats, report_dir, policy, chk, notes):
    try:
        res = exports.save_formats(job, folder, formats, report_dir=report_dir, policy=policy)
    except BaseException as exc:
        library.mark_export_failed(db, job, exc)
        raise
    library.mark_exported(db, job, sorted(res["files"]))
    try:
        from . import crosswalk
        crosswalk.archive_quote(db, job)
    except Exception:
        notes.append("The quotation was saved but could not be added to price history.")
    return {"files": res["files"], "number": job["meta"]["number"], "draft": bool(res["label"]), "light": chk["light"], "notes": notes}


def resume_export(db, key, folder, formats=exports.FORMATS, report_dir=None, policy=None):
    """Finish an interrupted or failed export. Re-uses the number already issued; never issues a new one."""
    job = library.load_job(db, key)
    if wf.effective_state(job) != "FINAL" or not (job.get("meta", {}).get("number") or "").strip():
        raise GateError("This quotation was not released, so there is nothing to finish exporting.")
    row = library.get(db, key)
    if row["status"] != "final":
        raise GateError("This quotation has been edited since it was released; release it again to export it.")
    formats = tuple(f for f in exports.FORMATS if f in formats) or exports.FORMATS
    with numbering.txn(db):
        library.begin_export(db, job)
    chk = release.check(job, policy)
    return _write_files(db, job, folder, formats, report_dir or paths.reports_dir(), policy, chk, [])


def recover(db):
    """Run when the application starts. Brings pre-ledger numbers under the ledger, verifies the chain and lists exports to finish."""
    with numbering.txn(db):
        adopted = numbering.sync_legacy(db)
    return {"pending_exports": library.pending_exports(db), "ledger": numbering.verify(db), "legacy_numbers_registered": adopted}
