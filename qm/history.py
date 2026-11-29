"""Quoted prices and completed sales are retrieved and shown SEPARATELY. A quote is not a sale."""
import hashlib
from datetime import date, datetime
from decimal import Decimal

from .matching import _fold


def _age(d, today):
    try:
        return (today - datetime.strptime(d[:10], "%Y-%m-%d").date()).days if d else None
    except ValueError:
        return None


def _mask(name, reveal):
    if not name or reveal:
        return name
    return "Customer-" + hashlib.sha1(name.casefold().encode()).hexdigest()[:4].upper()


def lookup(db, code, customer=None, reveal_customers=False, today=None, max_age_days=365):
    today = today or date.today()
    inv = []
    for r in db.execute("""SELECT t.* FROM invoice_history t JOIN import_batches b ON b.id=t.batch_id
                           WHERE b.status='committed' AND LOWER(t.code)=? ORDER BY t.invoice_date DESC""", (_fold(code),)):
        if r["is_void"]:
            continue
        age = _age(r["invoice_date"], today)
        inv.append({"kind": "INVOICED SALE", "invoice_no": r["invoice_no"], "date": r["invoice_date"], "customer": _mask(r["customer"], reveal_customers),
                    "qty": r["qty"], "uom": r["uom"], "unit_price": float(r["unit_price"]) if r["unit_price"] is not None else None,
                    "currency": r["currency"], "tax_treatment": r["tax_treatment"], "is_return": bool(r["is_credit_note"]),
                    "age_days": age, "stale": age is not None and age > max_age_days, "source": r["source_ref"],
                    "same_customer": bool(customer and _fold(customer) == _fold(r["customer"])), "_cust": r["customer"]})
    quo = []
    for r in db.execute("""SELECT t.* FROM quote_history t JOIN import_batches b ON b.id=t.batch_id
                           WHERE b.status='committed' AND (LOWER(t.offered_code)=? OR LOWER(t.requested_code)=?)
                           ORDER BY t.quote_date DESC""", (_fold(code), _fold(code))):
        age = _age(r["quote_date"], today)
        corrob = any(i["_cust"] and r["customer"] and _fold(i["_cust"]) == _fold(r["customer"])
                     and i["date"] and r["quote_date"] and i["date"] >= r["quote_date"] for i in inv)
        quo.append({"kind": "QUOTED (not a sale)", "quote_no": r["quote_no"], "date": r["quote_date"], "customer": _mask(r["customer"], reveal_customers),
                    "qty": r["qty"], "uom": r["uom"], "unit_price": float(r["unit_price"]) if r["unit_price"] is not None else None,
                    "currency": r["currency"], "discount": r["discount"], "status": r["status"], "approval": r["approval"],
                    "age_days": age, "stale": age is not None and age > max_age_days, "corroborated_by_invoice": corrob,
                    "source": r["source_ref"], "same_customer": bool(customer and _fold(customer) == _fold(r["customer"]))})
    for i in inv:
        i.pop("_cust", None)
    note = []
    if not inv and not quo:
        note.append("No verified sales history or quotation history for this code.")
    elif not inv:
        note.append("No completed-sale record: quoted prices are reference only.")
    return {"code": code, "invoiced": inv, "quoted": quo, "notes": note}
