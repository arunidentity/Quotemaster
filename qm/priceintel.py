"""Historical price intelligence (V2.2). INTERNAL: the evidence shown here never goes into a customer document.

Economic concepts are kept apart and labelled, never blended:
  INVOICED  - an actual invoice line (rate x quantity actually billed)         [invoice_history]
  QUOTED    - a quotation line (not a sale)                                    [quote_history]
  LAST-SOLD - the 'last sold rate' column of the inventory report (not an invoice line; unit/pack unknown)
  SUPPLIER  - a supplier price list/quote (cost evidence; landed cost only when a landed column was imported)
  BOOK      - inventory book carrying value per unit (information only; NOT a landed cost)
Invoice lines carry no catalogue number, so they reach a stock item only through (a) an exact catalogue code
(older imports), (b) an APPROVED crosswalk entry, or (c) a SUGGESTED description match that is clearly marked
unapproved and is never used for a price proposal."""
from datetime import date, datetime
from decimal import Decimal as D
from statistics import median

from . import specs, uom
from .money import parse_decimal
from .policy import load_policy
from .pricing import price_floor, gross_profit_pct

SUGGEST_MIN_OVERLAP = 0.6


def _age(d, today):
    try:
        return (today - datetime.strptime(d[:10], "%Y-%m-%d").date()).days if d else None
    except ValueError:
        return None


def _num(x):
    try:
        return D(x) if x not in (None, "") else None
    except Exception:
        return None


PRICE_LIST_MAX_AGE_DAYS = 365


def customer_keys(db, customer):
    """name keys under which one customer may appear on invoices: its master name plus its approved aliases (never fuzzy)."""
    from . import activate, customers
    keys = {customers.name_key(customer)} if customer else set()
    hit = activate.resolve(db, customer) if customer else None
    if hit:
        keys.add(customers.name_key(hit["name"]))
        keys |= {customers.name_key(a) for a in activate.aliases(db, hit["id"])}
    keys.discard("")
    return keys


def _evidence_row(r, basis, req_uom, today, customer, max_age):
    u = (r["uom"] or "").strip()
    if not u:
        unit = "UNKNOWN (blank UOM in the invoice)"
    elif req_uom and uom.unit_kind(u) == uom.unit_kind(req_uom):
        unit = "SAME"
    else:
        unit = f"DIFFERENT (invoice {u} vs requested {req_uom or '?'})"
    age = _age(r["invoice_date"], today)
    return {"kind": "INVOICED", "basis": basis, "date": r["invoice_date"], "voucher": r["invoice_no"], "customer": r["customer"], "qty": r["qty"], "uom": u or None,
            "unit_price": _num(r["unit_price"]), "currency": r["currency"], "product_text": r["product"], "unit_match": unit,
            "is_return": bool(r["is_credit_note"]), "age_days": age, "stale": age is not None and age > max_age,
            "same_customer": bool(customer and r["customer"] and (r["customer"].casefold() == customer.casefold() or _ckeys_hit(customer, r["customer"]))), "source": r["source_ref"],
            "flags": (r["data_flags"] or "")}


_CK = {"customer": None, "keys": set()}


def _ckeys_hit(customer, invoice_customer):
    from . import customers
    return _CK["customer"] == customer and customers.name_key(invoice_customer) in _CK["keys"]


def collect(db, item, cand, customer=None, today=None, policy=None):
    """Evidence + proposal inputs for one (RFQ line, stock candidate) pair."""
    today = today or date.today()
    _CK["customer"], _CK["keys"] = customer, customer_keys(db, customer)
    policy = policy or load_policy()
    max_age = int(policy["history_max_age_days"])
    code = cand.get("code") or ""
    req_uom = item.get("rfq_uom") or item.get("uom") or ""
    ev = {"code": code, "invoiced": [], "suggested": [], "quoted": [], "last_sold_record": cand.get("last_sale"), "supplier": [], "book_unit_value": cand.get("book_unit_value"),
          "notes": [], "excluded": {"returns": 0, "no_rate": 0}}
    seen = set()
    # (a) exact catalogue code (V2.1-style imports carry one)
    if code:
        for r in db.execute("SELECT t.* FROM invoice_history t JOIN import_batches b ON b.id=t.batch_id WHERE b.status='committed' AND LOWER(t.code)=? ORDER BY t.invoice_date DESC", (code.casefold(),)):
            seen.add(r["id"])
            ev["invoiced"].append(_evidence_row(r, "exact catalogue code", req_uom, today, customer, max_age))
    # (b) approved crosswalk
    if code:
        for r in db.execute("""SELECT t.* FROM invoice_history t JOIN import_batches b ON b.id=t.batch_id
                               JOIN product_identity p ON p.norm_key=t.product_key AND p.status='approved' AND LOWER(p.catalogue_code)=?
                               WHERE b.status='committed' AND t.code IS NULL ORDER BY t.invoice_date DESC""", (code.casefold(),)):
            if r["id"] not in seen:
                seen.add(r["id"])
                ev["invoiced"].append(_evidence_row(r, "approved crosswalk", req_uom, today, customer, max_age))
    # (c) suggested: description + technical match, never approved
    ev["suggested"] = suggest_links(db, cand, req_uom, today, customer, max_age, seen)
    # quotes
    if code:
        for r in db.execute("SELECT t.* FROM quote_history t JOIN import_batches b ON b.id=t.batch_id WHERE b.status='committed' AND (LOWER(t.offered_code)=? OR LOWER(t.requested_code)=?) ORDER BY t.quote_date DESC", (code.casefold(),) * 2):
            ev["quoted"].append({"kind": "QUOTED (not a sale)", "date": r["quote_date"], "quote_no": r["quote_no"], "customer": r["customer"], "qty": r["qty"], "uom": r["uom"],
                                 "unit_price": _num(r["unit_price"]), "currency": r["currency"], "status": r["status"], "age_days": _age(r["quote_date"], today), "source": r["source_ref"]})
        for r in db.execute("SELECT t.* FROM supplier_prices t JOIN import_batches b ON b.id=t.batch_id WHERE b.status='committed' AND LOWER(t.sku)=? ORDER BY t.quote_date DESC", (code.casefold(),)):
            valid = r["valid_until"] is None or r["valid_until"] >= today.isoformat()
            ev["supplier"].append({"kind": "SUPPLIER PRICE", "supplier": r["supplier"], "quote_ref": r["quote_ref"], "date": r["quote_date"], "valid_until": r["valid_until"], "still_valid": valid,
                                   "unit_price": _num(r["unit_price"]), "currency": r["currency"], "basis": r["price_basis"], "pack": r["pack_size"], "uom": r["uom"],
                                   "landed_cost": _num(r["landed_cost"]), "source": r["source_ref"]})
    if code:
        for r in db.execute("SELECT t.* FROM price_list_items t JOIN import_batches b ON b.id=t.batch_id WHERE b.status='committed' AND LOWER(t.sku)=? "
                            "ORDER BY COALESCE(t.effective_date,'') DESC, t.id DESC", (code.casefold(),)):
            age = _age(r["effective_date"], today)
            ev.setdefault("price_list", []).append({"kind": "MANUFACTURER PRICE LIST (not a landed cost)", "manufacturer": r["manufacturer"], "version": r["list_version"],
                                                    "effective_date": r["effective_date"], "currency": r["currency"], "list_price": _num(r["list_price"]), "discount_pct": _num(r["discount"]),
                                                    "net_price": _num(r["net_price"]), "pack": r["pack_size"], "uom": r["uom"], "age_days": age,
                                                    "stale": age is None or age > PRICE_LIST_MAX_AGE_DAYS, "source": r["source_ref"]})
    ev.setdefault("price_list", [])
    for e in ev["invoiced"]:
        if e["is_return"]:
            ev["excluded"]["returns"] += 1
        if e["unit_price"] is None:
            ev["excluded"]["no_rate"] += 1
    comp = [e for e in ev["invoiced"] if not e["is_return"] and e["unit_price"] is not None and e["unit_match"] == "SAME" and (e["currency"] or "").upper() == "AED" and not e["stale"]]
    ev["comparable"] = comp
    prices = [e["unit_price"] for e in comp]
    ev["stats"] = {"n": len(comp), "last": comp[0]["unit_price"] if comp else None, "last_date": comp[0]["date"] if comp else None,
                   "min": min(prices) if prices else None, "max": max(prices) if prices else None, "median": D(str(median(prices))).quantize(D("0.01")) if prices else None,
                   "last_same_customer": next((e["unit_price"] for e in comp if e["same_customer"]), None)}
    if not ev["invoiced"] and not ev["suggested"] and not ev["quoted"]:
        ev["notes"].append("No verified sales history or quotation history for this product.")
    if not ev["quoted"]:
        ev["notes"].append("No quote history (no quotation register has been imported or archived for this code).")
    if ev["invoiced"] and not comp:
        ev["notes"].append("Invoiced history exists but none is comparable (unit blank/different, not AED, older than %d days, or no rate)." % max_age)
    return ev


def suggest_links(db, cand, req_uom, today, customer, max_age, seen):
    """Description-based SUGGESTIONS (unapproved). A suggestion needs: no technical conflict with the candidate AND every
    critical attribute the candidate states is also stated (and equal) in the invoice text."""
    desc = cand.get("description") or ""
    if not desc:
        return []
    cs = cand.get("specs") or specs.extract(desc)
    keys = db.execute("SELECT product_key, MIN(product) product, COUNT(*) n FROM invoice_history t JOIN import_batches b ON b.id=t.batch_id "
                      "WHERE b.status='committed' AND t.code IS NULL AND t.product_key IS NOT NULL GROUP BY product_key").fetchall()
    approved = {r["norm_key"] for r in db.execute("SELECT norm_key FROM product_identity WHERE status='approved' AND LOWER(catalogue_code)=?", ((cand.get("code") or "").casefold(),))}
    rejected = {r["norm_key"] for r in db.execute("SELECT norm_key FROM product_identity WHERE status='rejected' AND LOWER(catalogue_code)=?", ((cand.get("code") or "").casefold(),))}
    good = []
    for k in keys:
        if k["product_key"] in approved or k["product_key"] in rejected:
            continue
        ov = specs.overlap_score(desc, k["product"])
        if ov < SUGGEST_MIN_OVERLAP:
            continue
        ps = specs.extract(k["product"])
        cmpr = specs.compare(cs, ps)            # candidate's own attributes act as the requirement: each must be verified in the invoice text
        crit = [u["attr"] for u in cmpr["unverified"] if u["attr"] in ("type", "material", "capacity", "sterile", "filter", "size", "powder")]
        if cmpr["conflicts"] or crit:
            continue
        mks = {b.casefold() for b in (cs.get("brands") or [])} | ({cand["manufacturer"].strip().casefold()} if cand.get("manufacturer") else set())
        if mks and ps.get("brands") and not mks & {b.casefold() for b in ps["brands"]}:
            continue                              # invoice text names a different brand: not the same product
        good.append((ov, k, cmpr))
    good.sort(key=lambda x: -x[0])
    out = []
    for ov, k, cmpr in good[:3]:
        rows = db.execute("SELECT t.* FROM invoice_history t JOIN import_batches b ON b.id=t.batch_id WHERE b.status='committed' AND t.product_key=? AND t.code IS NULL ORDER BY t.invoice_date DESC LIMIT 5", (k["product_key"],)).fetchall()
        out.append({"norm_key": k["product_key"], "invoice_text": k["product"], "overlap": round(ov, 2), "lines": k["n"], "status": "SUGGESTED MATCH - unapproved; confirm it is the same product, unit and pack before using any price",
                    "verified_attrs": cmpr["verified"], "flags": cmpr["flags"],
                    "samples": [_evidence_row(r, "SUGGESTED description match", req_uom, today, customer, max_age) for r in rows]})
    return out


def propose_price(ev, cost=None, policy=None, today=None):
    """Editable PROPOSAL only (never applied automatically). Base = most recent comparable invoiced rate; floor from a
    VERIFIED landed cost; otherwise the margin is reported as unverifiable."""
    policy = policy or load_policy()
    out = {"suggested_unit_price": None, "basis": [], "floor": None, "margin": "MARGIN UNVERIFIABLE", "approval_required": True}
    comp = ev.get("comparable") or []
    if comp:
        base = comp[0]
        out["suggested_unit_price"] = base["unit_price"]
        out["basis"].append("Most recent comparable invoiced rate %s AED on %s (voucher %s, %s, qty %s %s)%s" % (
            f"{base['unit_price']:,.2f}", base["date"], base["voucher"], base["basis"], base["qty"], base["uom"] or "?", "; same customer" if base["same_customer"] else ""))
        if ev["stats"]["n"] > 1:
            out["basis"].append("%d comparable invoices: min %s / median %s / max %s AED" % (ev["stats"]["n"], f"{ev['stats']['min']:,.2f}", f"{ev['stats']['median']:,.2f}", f"{ev['stats']['max']:,.2f}"))
    else:
        out["basis"].append("No comparable invoiced price (same unit, AED, within %d days, approved or exact identity): enter the price manually." % policy["history_max_age_days"])
    c = _cost(cost)
    if c is not None:
        out["floor"] = price_floor(c, policy.min_gp)
        p = out["suggested_unit_price"]
        if p is not None:
            gp = gross_profit_pct(p, c)
            out["margin"] = "GP %s (cost %s verified)" % (f"{gp:.1%}", f"{c:,.2f}")
            if p < out["floor"]:
                out["basis"].append("Below the %s minimum GP floor %s AED: the proposal is raised to the floor; a commercial approver must waive to go lower." % (f"{policy.min_gp:.0%}", f"{out['floor']:,.2f}"))
                out["suggested_unit_price"] = out["floor"]
        else:
            out["margin"] = "floor %s AED (cost %s verified)" % (f"{out['floor']:,.2f}", f"{c:,.2f}")
    else:
        out["basis"].append("Margin unverifiable; price approval required (no verified landed cost).")
    return out


def _cost(cost):
    if cost and cost.get("verified"):
        try:
            return parse_decimal(cost.get("landed_cost"), "cost", 4)
        except ValueError:
            return None
    return None


def verified_cost_from(ev, today=None):
    """Cost record from a still-valid supplier price that carries a landed unit cost in AED; else None. The inventory book
    value is never used."""
    for s in ev.get("supplier", []):
        if s["landed_cost"] is not None and s["still_valid"] and (s["currency"] or "").upper() in ("AED", "") and s["landed_cost"] > 0:
            return {"landed_cost": str(s["landed_cost"]), "currency": "AED", "verified": True, "source": s["source"], "as_of": s["date"], "basis": "supplier quote landed cost"}
    return None


def commercial_fields(ev, proposal=None, req_uom=""):
    """The separate, labelled commercial concepts for ONE line (never blended) and the warnings that go with them."""
    inv = [e for e in ev.get("invoiced", []) if not e["is_return"] and e["unit_price"] is not None]
    last_inv = inv[0] if inv else None
    quoted = ev.get("quoted", [])
    ls = ev.get("last_sold_record")
    pl = ev.get("price_list", [])
    cost = verified_cost_from(ev)
    flags = []
    if pl:
        top = pl[0]
        if top["stale"]:
            flags.append("price list %s is stale (older than %d days or undated)" % (top["version"] or top["effective_date"] or "?", PRICE_LIST_MAX_AGE_DAYS))
        if (top["currency"] or "").upper() not in ("AED",):
            flags.append("price list currency is %s, not AED: no conversion is assumed" % (top["currency"] or "unknown"))
        if req_uom and top.get("pack") and str(top["pack"]).strip() and str(top["pack"]).strip().casefold() != str(req_uom).strip().casefold():
            flags.append("price-list pack '%s' vs requested unit '%s': confirm pack size before using the price" % (top["pack"], req_uom))
    if ev.get("comparable") is not None and inv and not ev["comparable"]:
        flags.append("invoiced history exists but none is comparable (unit, currency or age)")
    if any(e["unit_match"] != "SAME" for e in inv[:3]):
        flags.append("most recent invoiced unit differs or is blank: do not compare per-unit rates blindly")
    if cost is None:
        flags.append("no verified landed cost: gross profit cannot be verified")
    return {
        "historical_quoted": quoted[0]["unit_price"] if quoted else None,
        "last_invoiced": last_inv["unit_price"] if last_inv else None, "last_invoiced_date": last_inv["date"] if last_inv else None,
        "last_selling_inventory_report": ls["rate"] if ls else None, "inventory_book_value_per_unit": ev.get("book_unit_value"),
        "supplier_list_price": pl[0]["list_price"] if pl else None, "discounted_purchase_price": pl[0]["net_price"] if pl else None,
        "price_list_currency": pl[0]["currency"] if pl else None,
        "verified_landed_cost": cost["landed_cost"] if cost else None,
        "proposed_selling": proposal["suggested_unit_price"] if proposal else None,
        "gp_pct_verified": None if cost is None or not proposal or proposal["suggested_unit_price"] is None else
        float(gross_profit_pct(proposal["suggested_unit_price"], parse_decimal(cost["landed_cost"], "cost", 4)) * 100),
        "min_gp_target_pct": 15, "flags": flags}


def format_evidence(ev, proposal=None):
    L = [f"Product {ev['code'] or '(no catalogue code)'}:"]
    for e in ev["invoiced"][:6]:
        L.append("  INVOICED %s | %s | qty %s %s @ %s %s | unit %s | %s | %s%s" % (e["date"], e["customer"], e["qty"], e["uom"] or "?", e["unit_price"], e["currency"], e["unit_match"],
                                                                      e["voucher"], e["source"], " | RETURN" if e["is_return"] else ""))
    for g in ev["suggested"]:
        L.append("  SUGGESTED MATCH (unapproved, %s): '%s' - %s" % (g["overlap"], g["invoice_text"], g["status"]))
        for e in g["samples"][:2]:
            L.append("      %s | %s | qty %s %s @ %s | unit %s | %s" % (e["date"], e["customer"], e["qty"], e["uom"] or "?", e["unit_price"], e["unit_match"], e["voucher"]))
    for e in ev["quoted"][:4]:
        L.append("  QUOTED (not a sale) %s | %s | %s @ %s %s | %s" % (e["date"], e["customer"], e["qty"], e["unit_price"], e["currency"], e["quote_no"]))
    if ev["last_sold_record"]:
        l = ev["last_sold_record"]
        L.append("  LAST-SOLD per inventory report: %s @ %s to %s (%s)" % (l["date"], l["rate"], l["customer"], l["note"]))
    for s in ev["supplier"][:3]:
        L.append("  SUPPLIER %s: %s %s (%s, valid until %s)%s" % (s["supplier"], s["unit_price"], s["currency"], s["basis"], s["valid_until"], f" landed {s['landed_cost']}" if s["landed_cost"] else ""))
    for pl in ev.get("price_list", [])[:2]:
        L.append("  PRICE LIST %s %s: list %s, discount %s%%, net %s %s%s (NOT a landed cost)" % (pl["manufacturer"] or "?", pl["version"] or pl["effective_date"] or "", pl["list_price"], pl["discount_pct"],
                                                                                         pl["net_price"], pl["currency"], " | STALE" if pl["stale"] else ""))
    if ev["book_unit_value"]:
        L.append("  Inventory BOOK value per unit %s (information only - NOT a landed cost)" % ev["book_unit_value"])
    for n in ev["notes"]:
        L.append("  note: " + n)
    if proposal:
        L.append("  PROPOSAL (editable, needs your approval): %s | %s | %s" % (
            f"{proposal['suggested_unit_price']:,.2f} AED" if proposal["suggested_unit_price"] is not None else "none", proposal["margin"], " ".join(proposal["basis"])))
    return "\n".join(L)
