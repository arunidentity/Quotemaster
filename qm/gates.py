"""Release gates. RED blocks APPROVED/FINAL; AMBER needs explicit acknowledgement; GREEN = nothing open.
Every finding has a stable key so a waiver/acknowledgement is tied to the exact issue it covers."""
import hashlib
import re
from datetime import date, datetime
from decimal import Decimal

from . import uom
from .calc import compute
from .money import fmt
from .policy import load_policy
from .pricing import assess_line
from .schema import eff_status

RED, AMBER = "RED", "AMBER"
CRITICAL_ATTRS = ("material", "sterility", "volume", "capacity", "voltage", "pack_size", "concentration",
                  "grade", "certification", "dimensions", "shelf_life")
WAIVER_ROLES = {
    "CRITICAL_DEVIATION": ("technical_approver",),
    "UNAPPROVED_SUBSTITUTION": ("technical_approver",),
    "QTY_UOM_MISMATCH": ("technical_approver", "commercial_approver"),
    "BELOW_MIN_MARGIN": ("commercial_approver",),
    "RFQ_LINE_MISSING": ("commercial_approver",),
}
_EQ_WORDS = re.compile(r"\b(exact(?:ly)?\s+equivalent|equivalent\s+to|equivalent|identical|same\s+as|direct\s+replacement)\b", re.I)


def _f(code, sev, msg, row=None, no=None, detail=""):
    key = f"{code}:{row or '-'}:{hashlib.sha1((msg + detail).encode()).hexdigest()[:8]}"
    return {"key": key, "code": code, "severity": sev, "row_id": row, "rfq_no": no, "message": msg,
            "waivable": code in WAIVER_ROLES, "roles": list(WAIVER_ROLES.get(code, ()))}


def _num(s):
    m = re.findall(r"[0-9]+(?:\.[0-9]+)?", (s or "").replace(",", ""))
    return {Decimal(x) for x in m}


def compare_attr(key, req, off):
    """-> 'match' | 'mismatch' | 'unverified' | 'review' (never guesses)."""
    req, off = (req or "").strip(), (off or "").strip()
    if not req:
        return "match"
    if not off:
        return "unverified"
    if key in ("volume", "capacity"):
        rr, orr = uom.volume_range_ml(req), uom.volume_range_ml(off)
        if rr and orr:
            return "match" if orr[0] <= rr[0] and orr[1] >= rr[1] else "mismatch"
        a, b = uom.volume_ml(req), uom.volume_ml(off)
        if a is not None and b is not None:
            return "match" if a == b else "mismatch"
        return "match" if req.casefold() == off.casefold() else "review"
    if key == "concentration":
        return uom.compare_concentration(req, off)
    if key in ("voltage", "pack_size"):
        a, b = _num(req), _num(off)
        return "match" if a and a == b else ("mismatch" if a and b else "review")
    if key == "sterility":
        neg = lambda s: bool(re.search(r"non[\s-]?sterile|not sterile", s, re.I))
        pos = lambda s: bool(re.search(r"\bsterile\b", s, re.I)) and not neg(s)
        if (pos(req) and neg(off)) or (neg(req) and pos(off)):
            return "mismatch"
        return "match" if (pos(req) == pos(off) and neg(req) == neg(off)) else "unverified"
    return "match" if req.casefold() == off.casefold() else "mismatch"


def _attr_pairs(it):
    a = it.get("attrs") or {}
    req, off = dict(a.get("requested") or {}), dict(a.get("offered") or {})
    if it.get("rfq_material") and "material" not in req:
        req["material"] = it["rfq_material"]
    if it.get("offer_material") and "material" not in off:
        off["material"] = it["offer_material"]
    return req, off


def _rfq_supplied(job):
    src = job.get("rfq_source")
    if src is not None:
        return bool(src.get("supplied"))
    return any(it.get("rfq_title") or it.get("rfq_qty") for it in job.get("items", []))   # V1.1 jobs imported from an RFQ


def evaluate(job, policy=None, today=None):
    policy = policy or load_policy()
    today = today or date.today()
    meta, out = job.get("meta", {}), []
    for k, label in (("customer", "Customer"), ("number", "Quotation number"), ("date", "Quotation date"),
                     ("trn", "MILAB TRN"), ("delivery", "Delivery terms"), ("payment", "Payment terms"),
                     ("validity", "Validity")):
        if not str(meta.get(k, "")).strip():
            out.append(_f("MISSING_META", RED, f"{label} is missing."))
    try:
        calc = compute(job)
    except ValueError as exc:
        return out + [_f("CALC_ERROR", RED, str(exc))]
    if calc["vat_rate"] is None:
        out.append(_f("VAT_MISSING", RED, "VAT rate is not set."))

    have = {ln["id"].casefold() for ln in calc["lines"]}
    excl = {str(e.get("id", "")).casefold() for e in job.get("rfq_lines_excluded", [])
            if e.get("approved_by") and e.get("reason")}
    for no in job.get("rfq_lines_expected", []):
        if str(no).casefold() not in have and str(no).casefold() not in excl:
            out.append(_f("RFQ_LINE_MISSING", RED, f"RFQ line {no} is neither quoted nor approved as excluded.", no=str(no)))

    if not _rfq_supplied(job):
        out.append(_f("RFQ_SOURCE_NOT_SUPPLIED", AMBER,
                      "Original customer RFQ not attached: line-by-line conformance to the request is unverified."))

    unverifiable = []
    for ln in calc["lines"]:
        it, rid, no, st = ln["item"], ln["row_id"], ln["id"], ln["status"]
        tag = f"Line {no}" + (" (alternative)" if ln["role"] == "alternative" else "")
        if st == "pending_price":
            out.append(_f("PENDING_PRICE", RED, f"{tag}: no price and no status explaining why (set a price, or mark no quote / discontinued / declined / excluded).", rid, no))
        if st in ("no_quote", "discontinued", "declined", "excluded"):
            if not it.get("status_confirmed_by"):
                out.append(_f("EXCLUSION_UNCONFIRMED", RED if st == "excluded" else AMBER,
                              f"{tag}: status '{st}' has not been confirmed by the operator.", rid, no))
            continue
        if str(it.get("price", "")).strip() != "":
            try:
                float(str(it["price"]).replace(",", ""))
            except ValueError:
                out.append(_f("NONNUMERIC_PRICE", RED, f"{tag}: price is not numeric.", rid, no))
        # --- technical deviations
        req, off = _attr_pairs(it)
        for key in CRITICAL_ATTRS:
            if key in req:
                r = compare_attr(key, req[key], off.get(key))
                if r == "mismatch":
                    out.append(_f("CRITICAL_DEVIATION", RED,
                                  f"{tag}: {key} deviation - requested '{req[key]}', offered '{off.get(key)}'.", rid, no, key))
                elif r in ("unverified", "review"):
                    out.append(_f("ATTR_UNVERIFIED", AMBER,
                                  f"{tag}: {key} cannot be verified (requested '{req[key]}', offered '{off.get(key) or 'not stated'}').", rid, no, key))
        # --- substitution / equivalence claims
        eq = it.get("equivalence") or {}
        claim = eq.get("claim", "none")
        if claim in ("proposed_equivalent", "alternative_make", "alternative_code"):
            if not (eq.get("approved_by") and eq.get("evidence")):
                out.append(_f("UNAPPROVED_SUBSTITUTION", RED,
                              f"{tag}: substitution ({claim}) lacks documented evidence and technical approval.", rid, no))
        text = " ".join(str(it.get(k, "")) for k in ("title", "make", "spec", "note"))
        if _EQ_WORDS.search(text) and not (claim == "verified_equivalent" and eq.get("evidence") and eq.get("approved_by")):
            out.append(_f("EQUIVALENCE_WORDING", AMBER,
                          f"{tag}: customer-facing text asserts equivalence without verified evidence on file.", rid, no))
        # --- quantity / UOM / pack
        if it.get("rfq_qty") and it.get("rfq_uom"):
            size = uom.pack_size(" ".join([it.get("make", ""), it.get("spec", ""), it.get("rfq_spec", ""), it.get("rfq_title", "")]))
            conv = uom.pack_conversion(it["rfq_qty"], it["rfq_uom"], it["qty"], it["uom"], size)
            if conv["status"] != "SAME":
                ack = it.get("pack_ack") or {}
                if not (ack.get("by") and ack.get("reason")):
                    out.append(_f("QTY_UOM_MISMATCH", RED, f"{tag}: {conv['calculation']} - not acknowledged.", rid, no, conv["status"]))
        elif _rfq_supplied(job):
            out.append(_f("RFQ_QTY_MISSING", AMBER, f"{tag}: requested quantity/UOM not recorded.", rid, no))
        # --- open technical review text
        if str(it.get("review", "")).strip() and it.get("review_status") != "resolved":
            out.append(_f("OPEN_TECH_REVIEW", AMBER, f"{tag}: internal technical review note is still open.", rid, no, it["review"]))
        # --- margin
        if st == "priced":
            a = assess_line(it, ln["price"], policy.min_gp)
            if a["status"] == "BELOW_MIN":
                out.append(_f("BELOW_MIN_MARGIN", RED, f"{tag}: {a['message']}; unit price {fmt(ln['price'])}.", rid, no, str(ln["price"])))
            elif a["status"] == "UNVERIFIABLE":
                unverifiable.append(no)
        # --- V2.3 automatic identification: anything not verified against local stock/sales needs a human look
        idn = it.get("identification")
        if idn and idn.get("status") != "VERIFIED":
            out.append(_f("PRODUCT_NOT_VERIFIED", AMBER, f"{tag}: product identity not verified against stock or sales history ({idn.get('status')}): "
                          + (idn.get("label") or "")[:140], rid, no, idn.get("status", "")))
        if idn and idn.get("description_source"):
            out.append(_f("DESCRIPTION_FROM_CODE", AMBER, f"{tag}: the RFQ gives no description; the line title is only the manufacturer and catalogue number.", rid, no))
        # --- price provenance / stock age
        ps = it.get("price_source") or {}
        if ps.get("type") == "history_quote":
            out.append(_f("HIST_QUOTE_ONLY", AMBER, f"{tag}: price is based on a past quotation, not a completed invoice.", rid, no))
        sref = it.get("stock_ref") or {}
        if sref.get("as_of"):
            try:
                age = (today - datetime.strptime(sref["as_of"][:10], "%Y-%m-%d").date()).days
                if age > int(policy["stock_stale_days"]):
                    out.append(_f("STOCK_STALE", AMBER, f"{tag}: stock snapshot is {age} days old.", rid, no))
            except ValueError:
                out.append(_f("STOCK_STALE", AMBER, f"{tag}: stock snapshot date unreadable.", rid, no))
    if unverifiable:
        out.append(_f("MARGIN_UNVERIFIABLE", AMBER,
                      "Margin unverifiable; price approval required for line(s) " + ", ".join(unverifiable)
                      + " (no verified landed cost).", detail=",".join(unverifiable)))
    return out


def traffic(findings, waivers=(), acks=()):
    """RED if any unwaived RED; AMBER if any unacknowledged AMBER; else GREEN."""
    wk = {w["key"] for w in waivers if waiver_valid(w, findings)}
    ak = {a["key"] for a in acks}
    if any(f["severity"] == RED and f["key"] not in wk for f in findings):
        return "RED"
    if any(f["severity"] == AMBER and f["key"] not in ak for f in findings):
        return "AMBER"
    return "GREEN"


def waiver_valid(w, findings):
    f = next((x for x in findings if x["key"] == w.get("key")), None)
    return bool(f and f["waivable"] and w.get("role") in f["roles"] and str(w.get("reason", "")).strip()
                and str(w.get("by", "")).strip())
