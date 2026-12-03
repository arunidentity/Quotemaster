"""Deterministic commercial calculation. Main and alternative offers are NEVER combined."""
from decimal import Decimal
from .money import parse_decimal, q2
from .schema import eff_status


def _vat_rate(meta):
    raw = str(meta.get("vat", "")).strip()
    if not raw:
        return None
    r = parse_decimal(raw, "VAT rate", 4)
    if r > 100:
        raise ValueError("VAT rate must be between 0 and 100 percent.")
    return r


def compute(job):
    meta, items = job["meta"], job["items"]
    if not items:
        raise ValueError("Add at least one quotation line.")
    vat = _vat_rate(meta)
    seen, lines = set(), []
    for it in items:
        no = str(it.get("id", "")).strip()
        role = it.get("offer_role", "main")
        key = (no.casefold(), role, it.get("group", "") if role == "alternative" else "")
        if not no or key in seen:
            raise ValueError(f"RFQ numbers must be present and unique per offer. Check {no or 'the blank line'}.")
        seen.add(key)
        st = eff_status(it)
        if st in ("no_quote", "discontinued", "declined", "excluded") and str(it.get("qty", "")).strip() == "":
            qty = None        # a line we are not quoting may legitimately have no quantity on file
        else:
            qty = parse_decimal(it.get("qty", ""), f"Item {no} quantity", 4, positive=True)
        price = amount = list_price = disc = None
        if st == "priced":
            price = list_price = parse_decimal(it.get("price", ""), f"Item {no} price", 2)
            raw_disc = str(it.get("discount", "") or "").strip().rstrip("%").strip()
            if raw_disc:                                    # V2.4: optional line discount in percent; the quotation shows the NET unit price
                disc = parse_decimal(raw_disc, f"Item {no} discount", 2)
                if disc > 100:
                    raise ValueError(f"Item {no} discount must be between 0 and 100 percent.")
                if disc:
                    price = q2(list_price * (Decimal(100) - disc) / Decimal(100))
                else:
                    disc = None
            amount = q2(qty * price)
        elif st == "foc":
            price, amount = Decimal("0.00"), Decimal("0.00")
        lines.append({"row_id": it["row_id"], "id": no, "role": role, "group": it.get("group", ""),
                      "status": st, "qty": qty, "price": price, "amount": amount, "list_price": list_price, "discount": disc, "item": it})

    def block(rows):
        priced = [x for x in rows if x["status"] in ("priced", "foc")]
        pending = [x["id"] for x in rows if x["status"] == "pending_price"]
        sub = sum((x["amount"] for x in priced), Decimal("0.00")) if priced and not pending else None
        tax = q2(sub * vat / 100) if sub is not None and vat is not None else None
        return {"subtotal": sub, "vat": tax, "total": sub + tax if tax is not None else None,
                "priced_count": len(priced), "pending": pending, "complete": not pending and bool(priced)}

    main = block([x for x in lines if x["role"] == "main"])
    alts = {}
    for x in lines:
        if x["role"] == "alternative":
            alts.setdefault(x["group"] or "ALT", []).append(x)
    return {"lines": lines, "vat_rate": vat, "main": main,
            "alternatives": {g: block(r) for g, r in alts.items()},
            "excluded": [x["id"] for x in lines if x["status"] in ("no_quote", "discontinued", "declined", "excluded")]}
