"""DRAFT -> REVIEW -> APPROVED -> FINAL workflow with hash-chained audit log and stale-approval detection."""
import hashlib
import json
from copy import deepcopy
from datetime import datetime, timezone

from .gates import evaluate, traffic, waiver_valid, RED, AMBER
from .policy import load_policy, APPROVER_ROLES
from .schema import canonical_hash, new_workflow


class GateError(Exception):
    def __init__(self, message, findings=()):
        super().__init__(message)
        self.findings = list(findings)


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def audit(job, actor, action, detail=None):
    log = job.setdefault("audit", [])
    prev = log[-1]["hash"] if log else "GENESIS"
    entry = {"at": _now(), "actor": actor, "action": action, "detail": detail or {}, "prev": prev}
    entry["hash"] = hashlib.sha256(json.dumps({k: entry[k] for k in ("at", "actor", "action", "detail", "prev")},
                                              sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    log.append(entry)
    return entry


def verify_audit(job):
    prev = "GENESIS"
    for e in job.get("audit", []):
        h = hashlib.sha256(json.dumps({k: e[k] for k in ("at", "actor", "action", "detail", "prev")},
                                      sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        if e["prev"] != prev or e["hash"] != h:
            return False
        prev = e["hash"]
    return True


def effective_state(job):
    """The stored state, unless an APPROVED/FINAL job was edited afterwards -> it reverts to DRAFT."""
    w = job.get("workflow") or new_workflow()
    if w["state"] in ("APPROVED", "FINAL") and w.get("snapshot_hash") != canonical_hash(job):
        return "DRAFT"
    return w["state"]


def stale_approval(job):
    w = job.get("workflow") or {}
    return w.get("state") in ("APPROVED", "FINAL") and w.get("snapshot_hash") != canonical_hash(job)


def release_label(job):
    """'' for a customer-ready copy (APPROVED/FINAL) else 'DRAFT' (REVIEW copies are also labelled DRAFT)."""
    return "" if effective_state(job) in ("APPROVED", "FINAL") else "DRAFT"


def request_review(job, actor):
    if effective_state(job) == "FINAL":
        raise GateError("A FINAL quotation is frozen; create a new version.")
    job["workflow"]["state"] = "REVIEW"
    job["workflow"]["snapshot_hash"] = None
    audit(job, actor, "request_review")
    return job


def _check_actor(actor, role, policy):
    if role not in APPROVER_ROLES:
        raise GateError(f"Role {role!r} cannot approve (allowed: {', '.join(APPROVER_ROLES)}).")
    reg = policy.get("approvers") or {}
    if reg and role not in reg.get(actor, []):
        raise GateError(f"{actor!r} is not registered as {role}.")
    return not reg   # True -> self-attested (no registry configured)


def approve(job, actor, role, waivers=(), ack_all=False, ack_keys=(), policy=None, note="", today=None):
    policy = policy or load_policy()
    if effective_state(job) == "FINAL":
        raise GateError("A FINAL quotation is frozen; create a new version.")
    attested = _check_actor(actor, role, policy)
    findings = evaluate(job, policy, today)
    ws = []
    for w in waivers:
        rec = {"key": w["key"], "role": w.get("role", role), "reason": w.get("reason", ""), "by": actor, "at": _now()}
        if not waiver_valid(rec, findings):
            raise GateError(f"Waiver for {w['key']} is not valid (finding not waivable, wrong role, or no reason).", findings)
        if rec["role"] != role and policy.get("approvers") and rec["role"] not in policy["approvers"].get(actor, []):
            raise GateError(f"{actor!r} is not registered as {rec['role']}.", findings)
        ws.append(rec)
    wk = {w["key"] for w in ws}
    open_red = [f for f in findings if f["severity"] == RED and f["key"] not in wk]
    if open_red:
        raise GateError(f"{len(open_red)} RED finding(s) block approval.", open_red)
    amber = [f for f in findings if f["severity"] == AMBER]
    acks = [{"key": f["key"], "by": actor, "at": _now(), "note": note}
            for f in amber if ack_all or f["key"] in set(ack_keys)]
    open_amber = [f for f in amber if f["key"] not in {a["key"] for a in acks}]
    if open_amber:
        raise GateError(f"{len(open_amber)} AMBER finding(s) need acknowledgement.", open_amber)
    w = job["workflow"]
    w["waivers"], w["acks"] = ws, acks
    w["state"] = "APPROVED"
    w["snapshot_hash"] = canonical_hash(job)
    w["approvals"].append({"by": actor, "role": role, "at": _now(), "self_attested": attested,
                           "waived": sorted(wk), "acknowledged": sorted(a["key"] for a in acks),
                           "snapshot_hash": w["snapshot_hash"], "version": w["version"]})
    audit(job, actor, "approve", {"role": role, "waived": sorted(wk), "acked": len(acks), "self_attested": attested})
    return job


def finalize(job, actor):
    st = effective_state(job)
    if st != "APPROVED":
        raise GateError(f"Only an APPROVED quotation can be finalised (current: {st}).")
    if traffic(evaluate(job), job["workflow"]["waivers"], job["workflow"]["acks"]) == "RED":
        raise GateError("RED findings re-appeared after approval; re-approve.")
    job["workflow"]["state"] = "FINAL"
    job["workflow"]["finalized_at"] = _now()
    audit(job, actor, "finalize", {"hash": job["workflow"]["snapshot_hash"]})
    return job


def new_version(job, actor, reason):
    """Any change to an approved/final quotation starts a new DRAFT version; history is retained."""
    if not str(reason).strip():
        raise GateError("A new version needs a reason.")
    j = deepcopy(job)
    w = j["workflow"]
    j["workflow"] = {**new_workflow(), "version": w["version"] + 1,
                     "previous": {"version": w["version"], "snapshot_hash": w.get("snapshot_hash"),
                                  "state": w["state"], "approvals": w["approvals"]}}
    audit(j, actor, "new_version", {"from": w["version"], "reason": reason})
    return j


def record_price_edit(job, row_id, new_price, actor, reason):
    """Price edits are logged with author/reason/time; they invalidate any approval via the hash."""
    it = next(i for i in job["items"] if i["row_id"] == row_id)
    old = it.get("price", "")
    it["price"] = str(new_price)
    it.setdefault("price_log", []).append({"from": old, "to": str(new_price), "by": actor, "reason": reason, "at": _now()})
    audit(job, actor, "price_edit", {"row": row_id, "from": old, "to": str(new_price), "reason": reason})
