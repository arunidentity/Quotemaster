"""Margin and price-floor rules. Gross profit = (revenue - landed cost) / revenue (margin, not markup).
Cost is NEVER inferred from selling prices."""
from decimal import Decimal
from .money import parse_decimal, ceil2, q2


def gross_profit_pct(price, cost):
    if price <= 0:
        raise ValueError("Selling price must be positive to compute gross profit.")
    return (price - cost) / price


def price_floor(cost, min_gp):
    """Smallest unit price (rounded UP to the cent) that meets the minimum gross profit."""
    return ceil2(cost / (Decimal(1) - Decimal(min_gp)))


def verified_cost(item):
    """Return (Decimal AED landed cost, None) when verified, else (None, reason)."""
    c = item.get("cost") or {}
    raw = str(c.get("landed_cost", "")).strip()
    if raw == "":
        return None, "No landed cost recorded"
    if not c.get("verified"):
        return None, "Cost recorded but not marked verified (landed-cost basis not approved)"
    if str(c.get("currency", "AED")).upper() != "AED":
        return None, f"Cost is in {c.get('currency')}: no approved FX rate"
    try:
        val = parse_decimal(raw, "Landed cost", 4)
    except ValueError as e:
        return None, str(e)
    if val == 0 and not c.get("zero_cost_confirmed"):
        return None, "Zero cost is treated as missing unless explicitly confirmed"
    return val, None


def assess_line(item, price, min_gp):
    """Status OK | BELOW_MIN | UNVERIFIABLE for one priced line."""
    cost, why = verified_cost(item)
    if cost is None:
        return {"status": "UNVERIFIABLE", "message": f"Margin unverifiable; price approval required ({why}).",
                "gp": None, "floor": None}
    floor = price_floor(cost, min_gp)
    gp = gross_profit_pct(price, cost) if price > 0 else None
    ok = price >= floor
    return {"status": "OK" if ok else "BELOW_MIN", "gp": gp, "floor": floor, "cost": cost,
            "message": f"GP {gp:.1%} vs minimum {Decimal(min_gp):.0%}; price floor {floor:,.2f} AED"
                       if gp is not None else "Zero price"}


def quote_margin(job_calc, min_gp):
    """Quote-level economics over lines with verified cost only; unverified lines are counted, not guessed."""
    rev = cost_total = Decimal(0)
    verified = unverified = 0
    for ln in job_calc["lines"]:
        if ln["role"] != "main" or ln["status"] not in ("priced", "foc"):
            continue
        c, _ = verified_cost(ln["item"])
        if c is None:
            unverified += 1
            continue
        verified += 1
        rev += ln["amount"]
        cost_total += q2(c * ln["qty"])
    gp = (rev - cost_total) / rev if rev > 0 else None
    return {"verified_lines": verified, "unverified_lines": unverified, "revenue_verified": rev,
            "cost_verified": cost_total, "gp": gp,
            "complete": unverified == 0 and verified > 0,
            "note": "GP covers verified-cost lines only" if unverified else ""}


def suggest_price(item, history, policy, today=None):
    """Editable PROPOSAL (never auto-applied). Uses landed cost floor and the freshest invoiced price.
    Quoted-only history is shown as reference but cannot be treated as a sale."""
    cost, why = verified_cost(item)
    ref = None
    for rec in history.get("invoiced", []):
        if rec.get("currency", "AED") == "AED" and not rec.get("is_return") and rec.get("unit_price") is not None:
            if rec.get("age_days") is not None and rec["age_days"] <= policy["history_max_age_days"]:
                ref = rec
                break
    out = {"suggested_unit_price": None, "approval_required": True, "basis": [], "floor": None}
    if cost is not None:
        out["floor"] = price_floor(cost, policy.min_gp)
        out["basis"].append(f"Floor {out['floor']:,.2f} AED = landed cost {cost:,.2f} / (1 - {policy.min_gp})")
    else:
        out["basis"].append(f"Margin unverifiable; price approval required ({why}).")
    if ref:
        out["basis"].append(f"Most recent in-age invoice {ref['invoice_no']} on {ref['date']}: "
                            f"{ref['unit_price']:,.2f} AED (source row {ref['source']})")
    elif history.get("quoted"):
        out["basis"].append("Only quoted prices exist (not completed sales): reference only.")
    if cost is not None:
        base = Decimal(str(ref["unit_price"])) if ref else out["floor"]
        out["suggested_unit_price"] = max(out["floor"], base)
        if ref and base < out["floor"]:
            out["basis"].append("Invoice price is below the GP floor: suggestion raised to floor; exception needs manager approval to go lower.")
    # A committed customer price always needs operator approval; this module only proposes.
    out["approval_required"] = True
    return out
