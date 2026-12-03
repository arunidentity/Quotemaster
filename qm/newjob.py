"""Fresh-job creation for a newly received RFQ (V2.2).

V2.1 defect (reproduced in quote(1).docx): importing a pasted RFQ replaced only the item rows of the job that was
open, so the previous customer, quotation number, date, supplier, delivery text, payment/validity wording and
item-specific ex-stock statements were carried into the new quotation.

Rule enforced here: an RFQ ALWAYS starts a brand-new job built from scratch. Only two things survive from
anywhere else: (1) MILAB's own letterhead/signatory defaults (legacy_v11.blank) and (2) the company standard terms
stored in settings.json, which the operator must confirm in the New-quotation dialog. Nothing is copied from the
job that happens to be open."""
import hashlib
import json
import uuid
from datetime import datetime, timezone, date

from .schema import new_job

# Company-level standard terms (not customer data). Operator-editable in settings.json -> "standard_terms".
# Defaults follow MILAB's standing commercial terms; the New-quotation dialog shows them for confirmation.
STANDARD_TERMS_DEFAULT = {"vat": "5", "payment": "30 DAYS", "validity": "90 DAYS", "delivery": ""}

# Item keys that legitimately originate from the RFQ text itself.
RFQ_ITEM_KEYS = ("id", "title", "rfq_title", "rfq_uom", "rfq_qty", "uom", "qty", "rfq_spec", "rfq_material", "rfq_make", "rfq_catalog", "extraction")


def standard_terms(settings=None):
    t = dict(STANDARD_TERMS_DEFAULT)
    if settings:
        t.update({k: str(v) for k, v in (settings.get("standard_terms") or {}).items() if k in t})
    return t


def long_date(d=None):
    d = d or date.today()
    return f"{d.day:02d} {d.strftime('%B %Y')}"


def short_name(customer):
    return (customer or "").strip().upper()[:40]


def build_items(rows, start=1, source=""):
    """RFQ rows -> quotation items (no price, status pending). Only what the RFQ itself states is filled in."""
    items = []
    for n, r in enumerate(rows, start):
        it = {k: r.get(k, "") for k in RFQ_ITEM_KEYS if k in r}
        for k in ("id", "title", "uom", "qty"):
            it.setdefault(k, "")
        it.update({"row_id": f"r{n}", "offer_role": "main", "status": "pending_price", "price": "",
                   "catalog": "", "make": "", "spec": "", "note": ""})
        # V2.3: the manufacturer and catalogue number the CUSTOMER requested are offered as written (not a substitution);
        # identification against stock/history happens afterwards and is shown for review.
        it["make"] = str(r.get("rfq_make") or "").strip()
        it["catalog"] = str(r.get("rfq_catalog") or "").strip()
        if not str(it.get("title") or "").strip():
            it["title"] = " ".join(x for x in (it["make"], it["catalog"]) if x)
        if source or r.get("source"):
            it["source"] = source or r.get("source")
        items.append(it)
    return items


def blank_quote(terms=None, today=None, operator_confirmed_terms=False):
    """A brand-new EMPTY quotation for the New Quote workspace: MILAB letterhead defaults and the company standard terms only."""
    job = new_job()
    m = job["meta"]
    t = standard_terms()
    t.update({k: str(v).strip() for k, v in (terms or {}).items() if k in t})
    m.update({"customer": "", "address": "", "attention": "", "number": "", "date": long_date(today), "footer": "", "rfq_ref": "", "title": "", "subject": "",
              "supplier": "", "freight": "", "warranty": "", "origin": "", "delivery": t["delivery"], "payment": t["payment"], "validity": t["validity"], "vat": t["vat"]})
    job["items"] = []
    job["rfq_lines_expected"] = []
    job["provenance"] = {"created_from": "new_quote", "job_id": uuid.uuid4().hex, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                         "standard_terms_confirmed_by_operator": bool(operator_confirmed_terms), "app_version": _version()}
    job["library_key"] = job["provenance"]["job_id"]
    return job


def append_rows(job, rows, source=""):
    """Add RFQ rows from ANY input method to the quotation being built. Line numbers continue; `rfq_lines_expected` follows."""
    start = len(job["items"]) + 1
    new = build_items(rows, start=start, source=source)
    used = {it.get("row_id") for it in job["items"]}
    for k, it in enumerate(new, start):
        while it["row_id"] in used:
            it["row_id"] += "x"
        used.add(it["row_id"])
        if not str(it.get("id") or "").strip() or str(it["id"]) in {str(i.get("id")) for i in job["items"]}:
            it["id"] = str(k)
    job["items"].extend(new)
    sync_expected(job)
    return new


def sync_price_status(row):
    """A price typed by the user makes the line a priced line; a cleared price makes it pending again. (V2.3.1 left a typed price on a
    'pending price' line, so it was silently left out of the totals.) Lines marked no-quote / declined / FOC etc. are never touched."""
    has = str(row.get("price", "")).strip() != ""
    st = row.get("status")
    if has and st in (None, "", "pending_price"):
        row["status"] = "priced"
    elif not has and st == "priced":
        row["status"] = "pending_price"
    return row


def sync_expected(job):
    job["rfq_lines_expected"] = [str(i.get("id")) for i in job["items"]]
    return job


def fresh_job_from_rfq(rows, customer="", attention="", address="", rfq_ref="", terms=None, rfq_text="", today=None,
                       title="", operator_confirmed_terms=False):
    """Build a NEW V2 job from reviewed RFQ rows. Never reads or mutates any other job.

    customer/attention/address/rfq_ref come from the operator (blank stays blank and is flagged by the release
    gates). `terms` are the confirmed commercial terms; delivery is never defaulted."""
    if not rows:
        raise ValueError("Add at least one RFQ line before creating a quotation.")
    job = new_job()
    m = job["meta"]
    t = standard_terms()
    t.update({k: str(v).strip() for k, v in (terms or {}).items() if k in t})
    m.update({
        "customer": customer.strip(), "address": address.strip(), "attention": attention.strip(),
        "number": "", "date": long_date(today), "footer": short_name(customer), "rfq_ref": rfq_ref.strip(),
        "title": title.strip().upper(), "subject": "", "supplier": "", "freight": "", "warranty": "", "origin": "",
        "delivery": t["delivery"], "payment": t["payment"], "validity": t["validity"], "vat": t["vat"],
    })
    items = build_items(rows)
    job["items"] = items
    job["rfq_lines_expected"] = [i["id"] for i in items]
    text = rfq_text or "\n".join(f"{r.get('id')}|{r.get('title')}|{r.get('uom')}|{r.get('qty')}" for r in rows)
    job["rfq_source"] = {"supplied": True, "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                         "received": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    job["provenance"] = {"created_from": "new_rfq", "job_id": uuid.uuid4().hex,
                         "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                         "standard_terms_confirmed_by_operator": bool(operator_confirmed_terms),
                         "app_version": _version()}
    return job


def _version():
    try:
        from .paths import version
        return version()
    except Exception:
        return "unknown"


def identity_markers(job):
    """Strings that identify a particular customer job (used to prove they did not leak into the next one)."""
    m = (job or {}).get("meta", {})
    out = []
    for k in ("customer", "number", "attention", "address", "supplier", "footer", "rfq_ref", "title", "subject"):
        v = str(m.get(k, "")).strip()
        if len(v) >= 4:
            out.append(v)
    for it in (job or {}).get("items", []):
        for k in ("catalog", "make", "note", "spec", "review"):
            v = str(it.get(k, "")).strip()
            if len(v) >= 6:
                out.append(v)
    delivery = str(m.get("delivery", "")).strip()
    if len(delivery) >= 6:
        out.append(delivery)
    return list(dict.fromkeys(out))


def find_leaks(new_job_obj, previous_job):
    """Markers of `previous_job` that appear anywhere in `new_job_obj` (JSON text). Empty list = isolated."""
    blob = json.dumps(new_job_obj, ensure_ascii=False).casefold()
    return [s for s in identity_markers(previous_job) if s.casefold() in blob]
