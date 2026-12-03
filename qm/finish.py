"""Generate and Save (step 4, V2.4.0): the whole customer-ready flow behind one button.

    valid quotation  -> MIQS number issued ONCE (kept on re-export) -> released in the signed-in user's name -> saved FINAL in the library
                     -> PDF / Word / Excel written to the folder the user chose -> archived as QUOTED history
    RED findings     -> nothing is released and NO number is used; the user gets a plain list, and may still save a DRAFT-labelled copy.
Pure logic (no Tk) so it is unit-tested."""
from pathlib import Path

from . import exports, library, paths, release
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


def run(db, job, folder, formats=exports.FORMATS, actor="", role="commercial_approver", report_dir=None, policy=None, draft_copy=False, baseline=None):
    """Returns {'files', 'number', 'draft', 'light', 'notes'}. Raises Blocked, library.NeedBaseline or GateError.
    draft_copy=True saves DRAFT-labelled files without a number (used when the user accepts a copy while problems remain)."""
    report_dir = report_dir or paths.reports_dir()      # the internal cost / margin report never goes into the customer's folder
    formats = tuple(f for f in exports.FORMATS if f in formats)
    if not formats:
        raise ValueError("Choose at least one file type.")
    notes = []
    red, chk = problems(job, policy)
    if red and not draft_copy:
        raise Blocked(red)
    if draft_copy or red:
        library.save_draft(db, job)
        res = exports.save_formats(job, folder, formats, report_dir=report_dir, policy=policy)
        return {"files": res["files"], "number": job["meta"].get("number", ""), "draft": True, "light": chk["light"], "notes": notes + ["Saved as a DRAFT copy. No quotation number was used."]}
    if baseline:
        library.set_baseline(db, baseline)
    had = (job["meta"].get("number") or "").strip()
    library.finalize(db, job)                      # may raise NeedBaseline (nothing has been changed yet)
    try:
        release.release(job, actor, role, policy)
    except GateError:
        if not had:
            job["meta"]["number"] = ""             # do not keep a number for a quotation that was not released
        raise
    library.finalize(db, job)                      # store the released version
    res = exports.save_formats(job, folder, formats, report_dir=report_dir, policy=policy)
    library.mark_exported(db, job, sorted(res["files"]))
    try:
        from . import crosswalk
        crosswalk.archive_quote(db, job)
    except Exception:
        notes.append("The quotation was saved but could not be added to price history.")
    return {"files": res["files"], "number": job["meta"]["number"], "draft": bool(res["label"]), "light": chk["light"], "notes": notes}
