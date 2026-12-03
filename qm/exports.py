"""One action -> Word, PDF and Excel from the SAME validated quotation record (V2.4.0).

File names: <MIQS number>_<CUSTOMER>.<ext>  e.g. MIQS62890_DUBAI_POLICE.pdf. The three files are generated from `compute(job)` and the same
meta, so number, customer, date, descriptions, catalogue numbers, quantities, prices, discounts, VAT, totals and terms cannot differ.
`verify_consistency` reads the finished files back and compares the figures (used by the tests and shown after Save All Three)."""
import re
from pathlib import Path

from . import docengine, pdfdoc, xlsxdoc
from .calc import compute
from .export import export_job
from .money import fmt

FORMATS = ("pdf", "docx", "xlsx")


def safe_name(job):
    m = job.get("meta", {})
    num = re.sub(r"[^A-Za-z0-9]+", "", m.get("number") or "") or "DRAFT"
    cust = re.sub(r"[^A-Za-z0-9]+", "_", (m.get("customer") or "").upper()).strip("_")[:40] or "CUSTOMER"
    rev = int(job.get("revision", 1))
    return f"{num}_{cust}" + (f"_R{rev}" if rev > 1 else "")


def save_formats(job, folder, formats=FORMATS, report_dir=None, policy=None):
    """Write the chosen formats into `folder`. Returns {'files': {fmt: path}, 'state', 'label', 'traffic', 'report'}.
    The Word file goes through qm.export.export_job (release gates, DRAFT label, separate internal report)."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    stem = safe_name(job)
    files, info = {}, {}
    if "docx" in formats or "pdf" in formats or "xlsx" in formats:
        # the Word step also evaluates the gates and decides the label that all three formats carry
        info = export_job(job, folder / (stem + ".docx"), pdf=False, policy=policy, report_dir=report_dir)
        files["docx"] = info["docx"]
        label = info["label"]
        if "docx" not in formats:
            Path(info["docx"]).unlink(missing_ok=True)
            files.pop("docx")
        if "pdf" in formats:
            files["pdf"] = str(pdfdoc.build(job, folder / (stem + ".pdf"), label=label))
        if "xlsx" in formats:
            files["xlsx"] = str(xlsxdoc.build(job, folder / (stem + ".xlsx"), label=label))
    return {"files": files, "state": info.get("state"), "label": info.get("label"), "traffic": info.get("traffic"), "report": info.get("report")}


def expected_figures(job):
    """Authoritative figures every format must show."""
    c = compute(job)
    m = c["main"]
    return {"subtotal": fmt(m["subtotal"]), "vat": fmt(m["vat"]), "total": fmt(m["total"]),
            "lines": [{"no": ln["id"], "qty": ln["qty"], "price": fmt(ln["price"]), "amount": fmt(ln["amount"])} for ln in c["lines"]]}
