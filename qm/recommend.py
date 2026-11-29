"""Spec-first stock recommendation (V2.2).

Order of authority: technical specification first, then physical stock, then rank. A catalogue-code match, an alias, an
approved equivalence or a historical sale can never override an explicit specification conflict: such a candidate is
shown only as a NON-COMPLIANT ALTERNATIVE and applying it raises the red release gate (technical approval needed).

Physical closing quantity (inventory report) is shown as such; available-to-promise is only known if a stock file supplied
reserved quantities. Nothing is invented: no catalogue numbers, no stock, no prices."""
import json
import re
from datetime import date, datetime
from decimal import Decimal

from . import matching, specs, uom
from .money import parse_decimal

MAX_TOKEN_CANDIDATES = 60
MIN_OVERLAP = 0.34
_INDEX = {}


def _fold(s):
    return (s or "").strip().casefold()


def _latest_batch(db):
    r = db.execute("SELECT * FROM import_batches WHERE kind='stock' AND status='committed' ORDER BY COALESCE(snapshot_asof,'') DESC, id DESC LIMIT 1").fetchone()
    return r


class _Index:
    def __init__(self, db, batch):
        self.batch = batch
        self.rows = [dict(r, _movement_report=(batch["source_type"] == "inventory_movement")) for r in db.execute("SELECT * FROM stock_items WHERE batch_id=?", (batch["id"],))]
        self.inv = {}
        self.by_code = {}
        for i, r in enumerate(self.rows):
            for tok in set(specs.content_tokens(r["description"])):
                self.inv.setdefault(tok, []).append(i)
            for c in (r.get("sku"), r.get("alt_code")):
                if c:
                    self.by_code.setdefault(_fold(c), []).append(i)
        self.spec_cache = {}

    def specs_of(self, i):
        if i not in self.spec_cache:
            r = self.rows[i]
            self.spec_cache[i] = specs.extract(" ".join(x for x in (r["description"], r.get("manufacturer") or "") if x))
        return self.spec_cache[i]


def _index(db, batch):
    n, mx = db.execute("SELECT COUNT(*), COALESCE(MAX(id),0) FROM stock_items WHERE batch_id=?", (batch["id"],)).fetchone()
    key = (id(db), batch["id"], n, mx, batch["sha256"], batch["status"])
    ix = _INDEX.get(key)
    if ix is None:
        if len(_INDEX) > 6:
            _INDEX.clear()
        ix = _INDEX[key] = _Index(db, batch)
    return ix


def clear_cache():
    _INDEX.clear()


def requirement_text(item):
    return " ".join(x for x in (item.get("rfq_title") or item.get("title") or "", item.get("rfq_spec") or "", item.get("rfq_material") or "") if x).strip()


def requirement_specs(item):
    text = requirement_text(item)
    req = specs.extract(text)
    return req, text


def _need(item):
    raw = item.get("rfq_qty") or item.get("qty")
    try:
        return parse_decimal(raw, "qty") if raw not in (None, "") else None
    except ValueError:
        return None


def _qty_status(row, item, need):
    """-> (state, text). state: COVERS | SHORT | UNIT | UNKNOWN | OUT."""
    qoh = row.get("qty_on_hand")
    try:
        on_hand = Decimal(qoh) if qoh not in (None, "") else None
    except Exception:
        on_hand = None
    atp = Decimal(row["atp"]) if row.get("atp") not in (None, "") else None
    if on_hand is None:
        if row.get("_movement_report"):
            # inventory-movement report: an item with no opening, inward, outward, closing quantity or value has nothing recorded
            if all(row.get(k) in (None, "", "0") for k in ("opening_qty", "qty_in", "qty_out", "closing_value")):
                return "OUT", "NO STOCK RECORDED (the stock report shows no quantity or value of any kind for this item)"
        return "UNKNOWN", "stock quantity not supplied"
    if on_hand <= 0:
        return "OUT", f"NOT IN STOCK (closing quantity {on_hand})"
    r_unit, s_unit = uom.unit_kind(item.get("rfq_uom") or item.get("uom")), uom.unit_kind(row.get("uom"))
    if row.get("uom") and (item.get("rfq_uom") or item.get("uom")) and r_unit != s_unit:
        return "UNIT", f"unit differs (requested {item.get('rfq_uom') or item.get('uom')}, stock held in {row['uom']}): confirm pack conversion, no silent conversion"
    avail, label = (atp, "available-to-promise") if atp is not None else (on_hand, "physical closing quantity")
    if need is None:
        return "UNKNOWN", f"{label} {avail}; requested quantity unknown"
    caveat = "" if atp is not None else " (reservations unknown, availability must be confirmed)"
    if avail >= need:
        return "COVERS", f"{label} {avail} covers requested {need}{caveat}"
    return "SHORT", f"{label} {avail} is SHORT of requested {need}{caveat}"


def _rules(db):
    blocks, aliases = [], []
    try:
        for r in db.execute("SELECT id,rule_type,payload_json FROM rules WHERE status='active'"):
            p = json.loads(r["payload_json"])
            if r["rule_type"] == "candidate_block":
                blocks.append((r["id"], p))
            elif r["rule_type"] == "code_alias":
                aliases.append((r["id"], p))
    except Exception:
        pass
    return blocks, aliases


def recommend(db, item, today=None, max_noncompliant=3):
    """Ranked stock candidates for one RFQ line (see module docstring)."""
    today = today or date.today()
    batch = _latest_batch(db)
    req, text = requirement_specs(item)
    probes = matching.extract_codes(item)
    out = {"stock_data": batch is not None, "requirement": req, "requirement_text": text, "candidates": [], "noncompliant": [], "blocked": [], "probes": probes,
           "snapshot": None, "message": ""}
    if batch is None:
        out["message"] = matching.NO_STOCK_MSG
        return out
    ix = _index(db, batch)
    age = None
    if batch["snapshot_asof"]:
        try:
            age = (today - datetime.strptime(batch["snapshot_asof"][:10], "%Y-%m-%d").date()).days
        except ValueError:
            pass
    out["snapshot"] = {"asof": batch["snapshot_asof"], "age_days": age, "file": batch["filename"], "batch_id": batch["id"], "source_type": batch["source_type"] or "stock",
                       "currency": batch["currency"], "physical_only": batch["source_type"] == "inventory_movement"}
    blocks, aliases = _rules(db)
    req_key = specs.normalize_key(text)
    need = _need(item)
    chosen = {}                                   # row index -> basis list

    def take(i, basis):
        chosen.setdefault(i, []).append(basis)

    for code in probes:
        for i in ix.by_code.get(_fold(code), []):
            take(i, f"exact catalogue code {code}")
        for a in matching._approved_alias(db, code):
            for i in ix.by_code.get(_fold(a["catalog_code"]), []):
                take(i, f"approved equivalence #{a['id']} for {code}")
        for rid, p in aliases:
            if _fold(p.get("from")) == _fold(code):
                for i in ix.by_code.get(_fold(p.get("to")), []):
                    take(i, f"active learned rule #{rid} for {code}")
    rtoks = [t for t in specs.content_tokens(text)]
    score = {}
    if rtoks:
        for t in set(rtoks):
            for i in ix.inv.get(t, []):
                score[i] = score.get(i, 0) + 1
        top = sorted(score.items(), key=lambda kv: -kv[1])[:MAX_TOKEN_CANDIDATES * 3]
        n = len(set(rtoks))
        for i, c in top:
            if c / n >= MIN_OVERLAP:
                take(i, f"description match {c / n:.0%} of requirement terms")
    cands = []
    for i, basis in chosen.items():
        row = ix.rows[i]
        cs = ix.specs_of(i)
        cmpr = specs.compare(req, cs)
        state, qtext = _qty_status(row, item, need)
        ov = specs.overlap_score(text, row["description"])
        exact = any(b.startswith(("exact", "approved", "active")) for b in basis)
        if state == "OUT" and not exact:
            continue
        flags = list(cmpr["flags"])
        if row.get("qty_flag"):
            flags.append("inventory flag: " + row["qty_flag"])
        if not row.get("sku"):
            flags.append("no catalogue code in the inventory record: do not quote a code without confirming it")
        if cmpr["conflicts"]:
            tier, label = 3, "NON-COMPLIANT ALTERNATIVE - requires technical approval"
        elif cmpr["unverified"]:
            tier, label = 2, "NEEDS CONFIRMATION - " + ", ".join(u["attr"] for u in cmpr["unverified"]) + " not verifiable from the stock record"
        elif state == "COVERS":
            tier, label = 1, "TECHNICALLY VERIFIED - stock covers the requested quantity"
        else:
            tier, label = 2, "TECHNICALLY VERIFIED but quantity/unit needs attention"
        if state in ("OUT",) and tier < 3:
            tier, label = 2, "CODE FOUND BUT NOT IN STOCK (zero or negative closing quantity)"
        cand = {"tier": tier, "label": label, "code": row.get("sku") or "", "description": row["description"], "manufacturer": row.get("manufacturer"),
                "uom": row.get("uom"), "physical_qty": row.get("qty_on_hand"), "atp": row.get("atp"), "qty_state": state, "qty_text": qtext,
                "basis": basis, "exact": exact, "overlap": round(ov, 2), "technical": cmpr, "flags": flags, "stock_row_id": row["id"],
                "alt_code": row.get("alt_code"), "snapshot_asof": batch["snapshot_asof"], "source": row.get("source_ref"), "specs": cs,
                "book_unit_value": _unit_value(row),
                "last_sale": ({"date": row.get("last_sale_date"), "rate": row.get("last_sale_rate"), "customer": row.get("last_sale_customer"),
                               "note": "inventory report 'last sold' fields: not an invoice line, unit/pack unknown"} if row.get("last_sale_rate") else None),
                "cost": {"landed_cost": row.get("landed_cost"), "last_cost": row.get("last_cost"), "currency": row.get("cost_currency"), "date": row.get("cost_date")}}
        blocked = next(((rid, p) for rid, p in blocks if _fold(p.get("code")) == _fold(row.get("sku")) and p.get("req_key") == req_key), None)
        if blocked:
            cand["blocked_by_rule"] = blocked[0]
            out["blocked"].append(cand)
            continue
        cands.append(cand)
    order = lambda c: (0 if c["exact"] and c["tier"] < 3 else 1, c["tier"], 0 if c["exact"] else 1, -c["overlap"], -(Decimal(c["physical_qty"]) if c.get("physical_qty") not in (None, "") else Decimal(0)))
    cands.sort(key=order)
    good = [c for c in cands if c["tier"] < 3][:8]
    bad = [c for c in cands if c["tier"] == 3][:max_noncompliant]
    out["candidates"], out["noncompliant"] = good, bad
    if good and all(c["qty_state"] == "OUT" for c in good):
        out["message"] = "The requested code exists in the stock report but has NO positive closing quantity (as of %s): treat as not in stock." % batch["snapshot_asof"]
    elif good:
        out["message"] = "%d technically acceptable candidate(s) from the %s snapshot as of %s%s." % (
            len(good), "physical inventory" if out["snapshot"]["physical_only"] else "stock", batch["snapshot_asof"],
            f" ({age} days old)" if age is not None else "")
    elif bad:
        out["message"] = "No technically compliant stock found. %d NON-COMPLIANT alternative(s) shown for reference only." % len(bad)
    else:
        out["message"] = "No stocked candidate in the snapshot as of %s: external sourcing / research needed." % batch["snapshot_asof"]
    return out


def _unit_value(row):
    """Book carrying value per unit (closing value / closing qty): INFORMATION ONLY, never a landed cost."""
    try:
        q, v = Decimal(row.get("qty_on_hand")), Decimal(row.get("closing_value"))
        return str((v / q).quantize(Decimal("0.01"))) if q > 0 else None
    except Exception:
        return None


# ---------------------------------------------------------------- applying a candidate to a job line (operator action)
def apply_candidate(job, row_id, cand, actor, req=None):
    """Copy the chosen candidate's code and technical attributes into the line. NEVER touches the price.
    The requested/offered attribute pairs feed the existing release gates, so a non-compliant choice shows as a red
    CRITICAL_DEVIATION / UNAPPROVED_SUBSTITUTION until a technical approver documents it."""
    from .workflow import audit
    it = next(i for i in job["items"] if i["row_id"] == row_id)
    before = {k: it.get(k) for k in ("catalog", "title", "make", "attrs", "equivalence", "stock_ref", "cost")}
    req = req or requirement_specs(it)[0]
    cs = cand.get("specs") or {}
    it["catalog"] = cand.get("code") or ""
    it["title"] = cand["description"].title() if cand.get("description") else it.get("title", "")
    if cand.get("manufacturer"):
        it["make"] = cand["manufacturer"]
    reqd, offd = {}, {}
    if req.get("materials"):
        reqd["material"] = req["materials"][0]
        if cs.get("materials"):
            offd["material"] = cs["materials"][0]
    if req.get("capacity_ml"):
        reqd["capacity"] = _ml(req["capacity_ml"][0])
        if cs.get("capacity_ml"):
            offd["capacity"] = _ml(cs["capacity_ml"][0])
    if "sterile" in req:
        reqd["sterility"] = "sterile" if req["sterile"] else "non-sterile"
        if "sterile" in cs:
            offd["sterility"] = "sterile" if cs["sterile"] else "non-sterile"
    it["attrs"] = {"requested": reqd, "offered": offd}
    rfq_codes = matching.extract_codes({"rfq_title": it.get("rfq_title", ""), "rfq_spec": it.get("rfq_spec", "")})
    named = {c.casefold() for c in rfq_codes}
    if cand["tier"] == 3 or (named and (cand.get("code") or "").casefold() not in named):
        it["equivalence"] = {"claim": "alternative_code" if named else "proposed_equivalent", "evidence": "", "approved_by": ""}
    it["stock_ref"] = {"as_of": cand.get("snapshot_asof"), "source": cand.get("source"), "physical_qty": cand.get("physical_qty"),
                       "atp": cand.get("atp"), "note": "physical closing quantity; reservations unknown" if cand.get("atp") in (None, "") else "available-to-promise"}
    it["cost"] = it.get("cost") or {}
    audit(job, actor, "apply_stock_candidate_v22", {"row": row_id, "before": before, "code": cand.get("code"), "tier": cand["tier"],
                                                      "conflicts": [c["attr"] for c in cand["technical"]["conflicts"]]})
    return it


def _ml(d):
    s = format(d, "f")
    s = s.rstrip("0").rstrip(".") if "." in s else s
    return s + " mL"
