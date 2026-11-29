"""Single export entry point: evaluates release gates, labels DRAFT when not approved, writes the customer
DOCX (+ optional PDF) and a SEPARATE internal validation report. The internal report never goes in the DOCX."""
import json
from pathlib import Path

from . import docengine, legacy_v11
from .calc import compute
from .gates import evaluate, traffic
from .money import fmt
from .policy import load_policy
from .pricing import quote_margin
from .schema import migrate_job
from .workflow import effective_state, release_label, stale_approval, verify_audit


def internal_report(job, policy=None, findings=None):
    policy = policy or load_policy()
    findings = findings if findings is not None else evaluate(job, policy)
    w = job["workflow"]
    lines = ["QuoteMaster V2 - INTERNAL validation (not for the customer)", "=" * 60,
             f"Quotation {job['meta'].get('number') or 'pending'}   state: {effective_state(job)}"
             + ("  (approval is STALE: the quotation was edited after approval)" if stale_approval(job) else ""),
             f"Release traffic light: {traffic(findings, w.get('waivers', []), w.get('acks', []))}   audit chain intact: {verify_audit(job)}", ""]
    try:
        c = compute(job)
        m = c["main"]
        lines += [f"MAIN OFFER: {m['priced_count']} priced line(s) | subtotal {fmt(m['subtotal']) or 'pending'} | VAT {fmt(m['vat']) or 'pending'} | total {fmt(m['total']) or 'pending'} AED"]
        for g, b in c["alternatives"].items():
            lines.append(f"ALTERNATIVE ({g}) - kept separate, NOT in the summary: subtotal {fmt(b['subtotal']) or 'pending'} AED")
        if c["excluded"]:
            lines.append("Not priced (no quote / discontinued / declined / excluded): RFQ " + ", ".join(c["excluded"]))
        mg = quote_margin(c, policy.min_gp)
        lines.append("Margin: " + (f"GP {mg['gp']:.1%} on {mg['verified_lines']} verified-cost line(s)" if mg["gp"] is not None else "unverifiable (no verified landed cost)")
                     + (f"; {mg['unverified_lines']} line(s) unverified" if mg["unverified_lines"] else "") + f"; policy minimum {policy.min_gp:.0%}")
    except ValueError as exc:
        lines.append(f"CALCULATION ERROR: {exc}")
    lines += ["", "FINDINGS"]
    if not findings:
        lines.append("  none")
    wk = {x["key"] for x in w.get("waivers", [])}
    ak = {x["key"] for x in w.get("acks", [])}
    for f in sorted(findings, key=lambda x: (x["severity"] != "RED", x["code"])):
        mark = " [WAIVED]" if f["key"] in wk else " [ACKNOWLEDGED]" if f["key"] in ak else ""
        lines.append(f"  {f['severity']:5} {f['code']}: {f['message']}{mark}")
    for it in job["items"]:
        if it.get("review"):
            lines += ["", f"Technical review - line {it.get('id')}: {it['review']}"]
    if job.get("review"):
        lines += ["", "Quotation review", job["review"]]
    return "\n".join(lines) + "\n"


def export_job(job, out_docx, pdf=False, policy=None, report_dir=None):
    """Returns {'docx','report','pdf','state','label','traffic'}. Never raises because of RED findings:
    it exports a clearly labelled DRAFT instead (the gate blocks APPROVED/FINAL, not drafting)."""
    job = migrate_job(job)
    policy = policy or load_policy()
    out_docx = Path(out_docx)
    findings = evaluate(job, policy)
    label = release_label(job)
    if job.get("layout") == "v11":
        c = None
        legacy_v11.render(_legacy_view(job), out_docx, force_draft=bool(label))
    else:
        docengine.build(job, out_docx, label=label)
    report = out_docx.with_suffix(".validation.txt")
    if report_dir:                                   # V2.1 GUI: keep cost/margin findings OUT of the customer folder
        Path(report_dir).mkdir(parents=True, exist_ok=True)
        report = Path(report_dir) / report.name
    report.write_text(internal_report(job, policy, findings), encoding="utf-8")
    res = {"docx": str(out_docx), "report": str(report), "state": effective_state(job), "label": label,
           "traffic": traffic(findings, job["workflow"].get("waivers", []), job["workflow"].get("acks", [])), "pdf": None}
    if pdf:
        res["pdf"] = legacy_v11.export_pdf(out_docx)
    return res


def _legacy_view(job):
    """V1.1 renderer input: original keys only (it is strict about field types)."""
    v1 = {"meta": {k: v for k, v in job["meta"].items() if isinstance(v, str)},
          "items": [{k: v for k, v in it.items() if isinstance(v, str)} for it in job["items"]],
          "review": job.get("review", ""), "reference_test": job.get("reference_test", False)}
    return v1
