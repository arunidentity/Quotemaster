"""Job schema V2 and migration from V1.1 jobs. V1.1 keys are never removed or rewritten."""
import hashlib
import json
from copy import deepcopy

SCHEMA_VERSION = 2
STATUSES = ("priced", "pending_price", "no_quote", "discontinued", "declined", "excluded", "foc")
ROLES = ("main", "alternative")
STATES = ("DRAFT", "REVIEW", "APPROVED", "FINAL")

V2_META_DEFAULTS = {"subject": "", "title": "", "rfq_ref": "", "rfq_header": "RFQ NO.",
                    "details_order": "number_first", "show_subject": "auto"}


def new_workflow():
    return {"state": "DRAFT", "version": 1, "approvals": [], "waivers": [], "acks": [],
            "snapshot_hash": None, "finalized_at": None}


def migrate_job(job):
    """Return a V2 job. Idempotent. Records the origin so a V1.1 job round-trips without loss."""
    j = deepcopy(job)
    ver = j.get("schema_version", 1)
    if ver > SCHEMA_VERSION:
        raise ValueError(f"Job schema {ver} is newer than this QuoteMaster ({SCHEMA_VERSION}).")
    j.setdefault("meta", {})
    j.setdefault("items", [])
    j.setdefault("review", "")
    j.setdefault("reference_test", False)
    if ver == 1:
        j["_migrated_from"] = 1
        j.setdefault("layout", "v11")              # V1.1 jobs keep the V1.1 page layout
    j.setdefault("layout", "family_b")
    j.setdefault("groups", [])
    j.setdefault("rfq_lines_expected", [])
    j.setdefault("rfq_lines_excluded", [])
    j.setdefault("workflow", new_workflow())
    j.setdefault("audit", [])
    for k, v in V2_META_DEFAULTS.items():
        j["meta"].setdefault(k, v)
    seen = set()
    for n, it in enumerate(j["items"], 1):
        rid = it.get("row_id") or f"r{n}"
        while rid in seen:
            rid += "x"
        seen.add(rid)
        it["row_id"] = rid
        it.setdefault("offer_role", "main")
        if "status" not in it:
            it["status"] = "priced" if str(it.get("price", "")).strip() != "" else "pending_price"
    j["schema_version"] = SCHEMA_VERSION
    return j


def canonical_hash(job):
    """Hash of everything customer- or commercially-relevant; excludes workflow and audit so that
    approving does not itself change the hash. Any later edit changes it -> approval is stale."""
    body = {k: v for k, v in job.items() if k not in ("workflow", "audit")}
    blob = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def eff_status(item):
    """Effective line status. 'priced' with a blank price is really pending."""
    st = item.get("status") or ("priced" if str(item.get("price", "")).strip() != "" else "pending_price")
    if st == "priced" and str(item.get("price", "")).strip() == "":
        return "pending_price"
    return st


def new_job():
    """A new V2 quotation (Family-B layout). Standing signatory/TRN defaults come from V1.1's blank()."""
    from .legacy_v11 import blank
    j = blank()
    j["meta"]["intro"] = "Thank you for your enquiry. We are pleased to submit our quotation as follows."
    j["schema_version"] = SCHEMA_VERSION
    j["layout"] = "family_b"
    return migrate_job(j)
