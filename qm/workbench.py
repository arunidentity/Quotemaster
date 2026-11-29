"""Operator-facing pipeline helpers: stock-first suggestions, history and price PROPOSALS for each line.
Nothing here changes a job unless the operator calls apply_candidate(); prices are never written."""
from datetime import date

from . import history, matching, pricing
from .policy import load_policy
from .workflow import audit


def suggest_for_job(job, db, policy=None, today=None):
    policy = policy or load_policy()
    out = {}
    for it in job["items"]:
        rk = matching.rank(db, it)
        top = rk["candidates"][0] if rk["candidates"] else None
        code = (top or {}).get("code") or it.get("catalog") or (rk["probes"][0] if rk["probes"] else "")
        hist = history.lookup(db, code, customer=job["meta"].get("customer"), today=today or date.today(), max_age_days=policy["history_max_age_days"]) if code else \
            {"invoiced": [], "quoted": [], "notes": ["No code to search history with."]}
        cost = matching.cost_from_candidate(top) if top else it.get("cost", {})
        out[it["row_id"]] = {"stock": rk, "history": hist, "price_proposal": pricing.suggest_price({"cost": cost}, hist, policy)}
    return out


def apply_candidate(job, row_id, candidate, actor):
    """Explicit operator action: copy the chosen stock candidate's code, cost record and stock reference into the line.
    Never touches price, title, technical fields or the RFQ's own data."""
    it = next(i for i in job["items"] if i["row_id"] == row_id)
    before = {k: it.get(k) for k in ("catalog", "cost", "stock_ref")}
    it["catalog"] = candidate["code"]
    it["cost"] = matching.cost_from_candidate(candidate)
    it["stock_ref"] = {"as_of": candidate["snapshot_asof"], "source": candidate["source"], "atp": str(candidate["atp"]) if candidate.get("atp") is not None else None}
    audit(job, actor, "apply_stock_candidate", {"row": row_id, "before": before, "code": candidate["code"], "tier": candidate["tier"]})
    return it


def format_suggestions(sug):
    lines = []
    for rid, s in sug.items():
        st = s["stock"]
        lines.append(f"[{rid}] {st['message']}")
        for c in st["candidates"][:3]:
            lines.append(f"   tier {c['tier']}: {c['code']} ({c.get('manufacturer') or 'maker unknown'}) ATP {c.get('atp') if c.get('atp') is not None else 'UNKNOWN'} "
                         f"as of {c['snapshot_asof']} - {c['why']}; " + "; ".join(c["reasons"]) + f" [{c['source']}]")
        h = s["history"]
        for n in h["notes"]:
            lines.append("   history: " + n)
        for r in h["invoiced"][:3]:
            lines.append(f"   SOLD {r['date']} {r['customer']} {r['qty']} {r['uom']} @ {r['unit_price']} {r['currency']} [{r['invoice_no']}; {r['source']}]")
        for r in h["quoted"][:3]:
            lines.append(f"   QUOTED (not a sale) {r['date']} {r['customer']} @ {r['unit_price']} {r['currency']} [{r['quote_no']}; invoice-corroborated: {r['corroborated_by_invoice']}]")
        p = s["price_proposal"]
        lines.append("   price PROPOSAL (editable, needs approval): " + (f"{p['suggested_unit_price']:,.2f} AED" if p["suggested_unit_price"] else "none") + " | " + " ".join(p["basis"]))
    return "\n".join(lines)
