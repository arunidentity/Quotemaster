"""Customer-ready release in the simplified workflow (V2.4.0).

The ordinary user presses Generate. QuoteMaster evaluates the existing release gates (unchanged) and:
* RED findings  -> not released: the plain-English list tells the user what to fix; a DRAFT-labelled copy can still be saved.
* AMBER/GREEN   -> the quotation is approved in the name of the signed-in user (role from Settings > Approval) with the AMBER items
                   acknowledged, so the files carry no DRAFT label. The approval is recorded in the job's hash-chained audit log.
Waivers (RED items that a technical / commercial approver may waive) stay in the Approval screen under Settings; nothing here removes them."""
from . import workflow as wf
from .gates import evaluate, traffic
from .schema import migrate_job

PLAIN = {
    "RFQ_LINE_MISSING": "A line from the customer's enquiry is missing from the quotation.",
    "BELOW_MIN_MARGIN": "The margin is below MILAB's minimum.",
    "UNAPPROVED_SUBSTITUTION": "A product is offered in place of the one requested and has not been approved as a substitute.",
    "CRITICAL_DEVIATION": "An offered product differs from the requested specification.",
    "QTY_UOM_MISMATCH": "Quantity or unit differs from the enquiry (for example pieces versus packs).",
}


def plain(f):
    base = PLAIN.get(f["code"])
    return (base + " " if base else "") + f["message"]


def check(job, policy=None):
    job = migrate_job(job)
    fs = evaluate(job, policy)
    w = job["workflow"]
    return {"light": traffic(fs, w["waivers"], w["acks"]), "red": [f for f in fs if f["severity"] == "RED"],
            "amber": [f for f in fs if f["severity"] == "AMBER"], "findings": fs}


def release(job, actor, role="commercial_approver", policy=None):
    """Approve + finalise `job` in place when no RED finding is open. Returns the check dict. Raises wf.GateError when RED items block."""
    if not (actor or "").strip():
        raise wf.GateError("Enter your name in Settings > Approval so the release can be recorded.")
    st = wf.effective_state(job)
    if st == "FINAL":
        return check(job, policy)
    wf.approve(job, actor.strip(), role, ack_all=True, policy=policy, note="released from the quotation workflow")
    wf.finalize(job, actor.strip())
    return check(job, policy)
