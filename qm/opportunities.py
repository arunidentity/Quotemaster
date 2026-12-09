"""Offline Opportunity Radar built only from QuoteMaster's imported local data.

Past sales are evidence, never forecast revenue. Catalogue joins require an exact code or a unique
approved crosswalk. Closing stock is physical quantity, not available-to-promise. Supplier prices
remain cost evidence and are never copied into a customer quotation.
"""
import hashlib
import json
import re
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation

from . import activate, customers, specs, uom

REVIEW_STATUSES = ("new", "investigate", "approved_to_contact", "contacted", "completed", "not_relevant")
INACTIVE_DAYS_DEFAULT = 180
STALE_DAYS = 90


def _date(value):
    try:
        return date.fromisoformat(str(value or "")[:10])
    except (ValueError, TypeError):
        return None


def _decimal(value):
    try:
        return Decimal(str(value)) if value not in (None, "") else None
    except (InvalidOperation, ValueError, TypeError):
        return None


def _text(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _key(*parts):
    raw = "|".join(str(p or "").casefold().strip() for p in parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _latest_batch(db, kind=None, source_type=None):
    where = ["status='committed'"]
    args = []
    if kind:
        where.append("kind=?")
        args.append(kind)
    if source_type:
        where.append("source_type=?")
        args.append(source_type)
    return db.execute("SELECT id,kind,source_type,filename,snapshot_asof,imported_at FROM import_batches WHERE " +
                      " AND ".join(where) + " ORDER BY COALESCE(snapshot_asof,'' ) DESC,id DESC LIMIT 1", args).fetchone()


def _customer(db, invoice_name):
    """Resolve only exact customer-master names or approved aliases; never fuzzy-merge accounts."""
    if not invoice_name:
        return None
    try:
        return activate.resolve(db, invoice_name)
    except Exception:
        return None


def _approved_code_map(db):
    rows = db.execute("SELECT norm_key,catalogue_code FROM product_identity WHERE status='approved'").fetchall()
    grouped = {}
    for row in rows:
        grouped.setdefault(str(row["norm_key"] or ""), set()).add(str(row["catalogue_code"] or ""))
    # An ambiguous crosswalk is intentionally not used to join history to stock.
    return {k: next(iter(v)) for k, v in grouped.items() if k and len(v) == 1 and next(iter(v))}


def _sales(db, today):
    rows = db.execute("""SELECT t.*,b.filename,b.snapshot_asof,b.imported_at,b.id AS source_batch
                        FROM invoice_history t JOIN import_batches b ON b.id=t.batch_id
                        WHERE b.status='committed' AND b.source_type='invoice_items'
                        ORDER BY COALESCE(t.invoice_date,''),t.id""").fetchall()
    approved = _approved_code_map(db)
    seen = set()
    grouped = {}
    customer_totals = {}
    customer_cache = {}
    for row in rows:
        if row["is_void"] or row["is_credit_note"]:
            continue
        # Avoid double counting overlapping exports when the importer has supplied a stable line identity.
        dedupe = row["dedupe_key"]
        if dedupe and dedupe in seen:
            continue
        if dedupe:
            seen.add(dedupe)
        inv_date = _date(row["invoice_date"])
        if not inv_date:
            continue
        currency = (row["currency"] or "").strip().upper()
        amount = _decimal(row["sales_value"])
        if amount is None:
            qty, rate = _decimal(row["qty"]), _decimal(row["unit_price"])
            amount = qty * rate if qty is not None and rate is not None else None
        # Only AED values are compared or ranked. Other currencies remain usable as sales-date evidence.
        value = amount if currency == "AED" and amount is not None and amount > 0 else Decimal(0)
        name = _text(row["customer"])
        if not name:
            continue
        if name not in customer_cache:
            customer_cache[name] = _customer(db, name)
        master = customer_cache[name]
        cust_key = "id:%s" % master["id"] if master else "name:%s" % customers.name_key(name)
        product = _text(row["product"])
        pkey = _text(row["product_key"]) or specs.normalize_key(product)
        explicit_code = _text(row["code"])
        mapped_code = explicit_code or approved.get(pkey)
        product_key = "code:%s" % mapped_code.casefold() if mapped_code else "desc:%s" % pkey
        if not product or not pkey:
            continue
        k = (cust_key, product_key)
        g = grouped.setdefault(k, {"customer_key": cust_key, "customer_id": master["id"] if master else None,
                                  "customer": master["name"] if master else name, "product_key": product_key,
                                  "description": product, "code": mapped_code or "", "brand": "",
                                  "uom": _text(row["uom"]), "first_date": inv_date, "last_date": inv_date,
                                  "value_aed": Decimal(0), "invoice_lines": 0, "sources": set(), "owner": _text(row["sales_name"]),
                                  "last_invoice_price": None, "last_invoice_currency": "", "last_invoice_uom": "", "last_invoice_date": ""})
        g["first_date"] = min(g["first_date"], inv_date)
        g["last_date"] = max(g["last_date"], inv_date)
        g["value_aed"] += value
        g["invoice_lines"] += 1
        if inv_date >= g["last_date"] and _decimal(row["unit_price"]) is not None:
            g["last_invoice_price"] = _decimal(row["unit_price"])
            g["last_invoice_currency"] = currency
            g["last_invoice_uom"] = _text(row["uom"])
            g["last_invoice_date"] = inv_date.isoformat()
        if row["filename"]:
            g["sources"].add(row["filename"])
        g["code"] = g["code"] or mapped_code or ""
        if row["uom"]:
            g["uom"] = _text(row["uom"])
        if row["sales_name"]:
            g["owner"] = _text(row["sales_name"])
        c = customer_totals.setdefault(cust_key, {"customer_key": cust_key, "customer_id": g["customer_id"],
                                                  "customer": g["customer"], "last_date": inv_date,
                                                  "value_aed": Decimal(0), "lines": 0, "products": []})
        c["last_date"] = max(c["last_date"], inv_date)
        c["value_aed"] += value
        c["lines"] += 1
    for c in customer_totals.values():
        c["products"] = []
    for g in grouped.values():
        customer_totals[g["customer_key"]]["products"].append(g)
    return grouped, customer_totals


def _stock(db, today):
    b = _latest_batch(db, kind="stock")
    if not b:
        return None, []
    snapshot = _date(b["snapshot_asof"])
    rows = db.execute("SELECT * FROM stock_items WHERE batch_id=? ORDER BY id", (b["id"],)).fetchall()
    out = []
    for r in rows:
        qty = _decimal(r["qty_on_hand"])
        code = _text(r["sku"] or r["alt_code"])
        if qty is None or qty <= 0 or not code:
            continue
        out.append({"code": code, "description": _text(r["description"]), "uom": _text(r["uom"]),
                    "closing_qty": qty, "reserved_qty": _decimal(r["qty_reserved"]),
                    "atp": _decimal(r["atp"]), "opening_qty": _decimal(r["opening_qty"]),
                    "qty_in": _decimal(r["qty_in"]), "qty_out": _decimal(r["qty_out"]),
                    "last_sale_date": _text(r["last_sale_date"]), "last_sale_rate": _decimal(r["last_sale_rate"]),
                    "last_sale_customer": _text(r["last_sale_customer"]), "snapshot": snapshot,
                    "snapshot_asof": b["snapshot_asof"], "filename": b["filename"],
                    "stale": snapshot is None or (today - snapshot).days > STALE_DAYS})
    return b, out


def _price_signals(db, code, today):
    if not code:
        return []
    out = []
    for r in db.execute("""SELECT p.*,b.filename FROM supplier_prices p JOIN import_batches b ON b.id=p.batch_id
                           WHERE b.status='committed' AND LOWER(p.sku)=? ORDER BY COALESCE(p.quote_date,'') DESC,p.id DESC""", (code.casefold(),)):
        out.append({"type": "Supplier quote", "supplier": _text(r["supplier"]), "price": _decimal(r["unit_price"]),
                    "currency": _text(r["currency"]), "uom": _text(r["uom"]), "pack": _text(r["pack_size"]),
                    "date": _text(r["quote_date"]), "valid_until": _text(r["valid_until"]),
                    "valid": bool(r["valid_until"] and str(r["valid_until"]) >= today.isoformat()),
                    "validity_known": bool(r["valid_until"]),
                    "source": _text(r["source_ref"] or r["filename"])})
    for r in db.execute("""SELECT p.*,b.filename FROM price_list_items p JOIN import_batches b ON b.id=p.batch_id
                           WHERE b.status='committed' AND LOWER(p.sku)=? ORDER BY COALESCE(p.effective_date,'') DESC,p.id DESC""", (code.casefold(),)):
        effective = _date(r["effective_date"])
        out.append({"type": "Manufacturer list (not landed cost)", "supplier": _text(r["manufacturer"]),
                    "price": _decimal(r["net_price"] or r["list_price"]), "currency": _text(r["currency"]),
                    "uom": _text(r["uom"]), "pack": _text(r["pack_size"]), "date": _text(r["effective_date"]),
                    "valid_until": "", "valid": effective is not None and 0 <= (today - effective).days <= 365,
                    "validity_known": effective is not None,
                    "source": _text(r["source_ref"] or r["filename"])})
    return out


def _pending_orders(db, today):
    b = _latest_batch(db, source_type="pending_po")
    if not b:
        return None, []
    rows = db.execute("SELECT * FROM pending_po_lines WHERE batch_id=? ORDER BY id", (b["id"],)).fetchall()
    out = []
    for r in rows:
        qty = _decimal(r["pending_qty"])
        if qty is None or qty <= 0:
            continue
        due = _date(r["due_date"])
        out.append({"kind": "pending_po", "customer": _text(r["party"]), "code": _text(r["code"]),
                    "description": _text(r["item"]), "uom": _text(r["uom"]), "pending_qty": qty,
                    "pending_amount": _decimal(r["pending_amount"]), "po": _text(r["po_no"]),
                    "due_date": _text(r["due_date"]), "owner": "", "source": _text(r["source_ref"] or b["filename"]),
                    "snapshot_asof": b["snapshot_asof"], "stale": not _date(b["snapshot_asof"]) or (today - _date(b["snapshot_asof"])).days > STALE_DAYS,
                    "signal": "Verify fulfilment in current Tally before customer follow-up"})
    return b, out


def build(db, today=None, inactive_days=INACTIVE_DAYS_DEFAULT, limit=5000):
    """Build the read-only recommendation set from committed local imports. `limit` bounds each category."""
    today = today or date.today()
    products, customers_by_key = _sales(db, today)
    stock_batch, stock = _stock(db, today)
    po_batch, pending = _pending_orders(db, today)
    po_by_code = {}
    for po_row in pending:
        if po_row.get("code"):
            po_by_code.setdefault(po_row["code"].casefold(), []).append(po_row)
    price_cache = {}
    def prices(code):
        if code not in price_cache:
            price_cache[code] = _price_signals(db, code, today)
        return price_cache[code]
    source_batches = {"sales": _latest_batch(db, source_type="invoice_items"),
                      "stock": stock_batch, "pending_po": po_batch,
                      "supplier_price": _latest_batch(db, source_type="supplier_quote"),
                      "manufacturer_price_list": _latest_batch(db, source_type="price_list")}
    out = []
    def emit(row):
        review = db.execute("SELECT status,note,owner,updated_at FROM opportunity_reviews WHERE opportunity_key=?", (row["key"],)).fetchone()
        row["review"] = dict(review) if review else {"status": "new", "note": "", "owner": "", "updated_at": ""}
        out.append(row)

    # Customer-level recovery uses past AED invoicing and recency; it is not a forecast.
    for c in customers_by_key.values():
        age = (today - c["last_date"]).days
        if age < inactive_days or c["value_aed"] <= 0:
            continue
        best = max(c["products"], key=lambda g: (g["value_aed"], g["last_date"])) if c["products"] else None
        emit({"key": _key("customer_recovery", c["customer_key"]), "kind": "customer_recovery", "label": "Recover customer",
              "customer": c["customer"], "customer_id": c["customer_id"], "description": best["description"] if best else "Account review",
              "code": best["code"] if best else "", "uom": best["uom"] if best else "", "last_date": c["last_date"].isoformat(),
              "age_days": age, "historical_aed": c["value_aed"], "signal": "%d days since last invoice; past AED value, not a sales forecast" % age,
              "owner": best["owner"] if best else "", "sources": sorted({s for g in c["products"] for s in g["sources"]}),
              "stock": None, "price_signals": prices(best["code"]) if best else [],
              "historical_price": {"rate": best["last_invoice_price"], "currency": best["last_invoice_currency"],
                                   "uom": best["last_invoice_uom"], "date": best["last_invoice_date"]} if best and best["last_invoice_price"] is not None else None,
              "last_sale_rate": None, "po_context": [], "confidence": "Invoice history; customer link exact/approved alias" if c["customer_id"] else "Invoice history; customer master match not confirmed",
              "quote_product": best})

    # Customer/product recapture candidates are separated from customer-level account recovery.
    for g in products.values():
        age = (today - g["last_date"]).days
        if age < inactive_days or g["value_aed"] <= 0:
            continue
        emit({"key": _key("dropped_product", g["customer_key"], g["product_key"]), "kind": "dropped_product", "label": "Recover product",
              "customer": g["customer"], "customer_id": g["customer_id"], "description": g["description"], "code": g["code"], "uom": g["uom"],
              "last_date": g["last_date"].isoformat(), "age_days": age, "historical_aed": g["value_aed"],
              "signal": "%d days since this customer last bought this item" % age, "owner": g["owner"], "sources": sorted(g["sources"]),
              "stock": None, "price_signals": prices(g["code"]),
              "historical_price": {"rate": g["last_invoice_price"], "currency": g["last_invoice_currency"],
                                   "uom": g["last_invoice_uom"], "date": g["last_invoice_date"]} if g["last_invoice_price"] is not None else None,
              "last_sale_rate": None, "po_context": [],
              "confidence": "Exact catalogue code" if g["code"] else "Historical description only; product code unconfirmed", "quote_product": g})

    # Stock-based selling: history is joined only by exact catalogue code or one approved crosswalk.
    stock_by_code = {}
    for s in stock:
        stock_by_code.setdefault(s["code"].casefold(), []).append(s)
    for g in products.values():
        if not g["code"]:
            continue
        matches = stock_by_code.get(g["code"].casefold(), [])
        if len(matches) != 1:
            continue
        st = matches[0]
        inv_uom, stock_uom = g["uom"], st["uom"]
        unit_match = bool(inv_uom and stock_uom and uom.unit_kind(inv_uom) == uom.unit_kind(stock_uom))
        unit_note = "" if unit_match else "; verify invoice vs stock pack/unit"
        emit({"key": _key("stock_selling", g["customer_key"], g["code"]), "kind": "stock_selling", "label": "Sell held stock",
              "customer": g["customer"], "customer_id": g["customer_id"], "description": st["description"] or g["description"], "code": g["code"],
              "uom": st["uom"] or g["uom"], "last_date": g["last_date"].isoformat(), "age_days": (today - g["last_date"]).days,
              "historical_aed": g["value_aed"], "signal": "Customer bought this exact item before; confirm current demand" + unit_note,
              "owner": g["owner"], "sources": sorted(g["sources"] | ({st["filename"]} if st["filename"] else set())),
              "stock": {k: (str(v) if isinstance(v, Decimal) else (v.isoformat() if isinstance(v, date) else v)) for k,v in st.items()},
              "price_signals": prices(g["code"]),
              "historical_price": {"rate": g["last_invoice_price"], "currency": g["last_invoice_currency"],
                                   "uom": g["last_invoice_uom"], "date": g["last_invoice_date"]} if g["last_invoice_price"] is not None else None,
              "unit_match": unit_match, "po_context": po_by_code.get(g["code"].casefold(), []), "confidence": "Exact catalogue code match; physical closing quantity only" + unit_note,
              "quote_product": {**g, "description": st["description"] or g["description"], "uom": g["uom"] or st["uom"]}})

    # Customer open PO lines are follow-up tasks, never stock promises or sales evidence.
    for row in pending:
        row["key"] = _key("pending_po", row["customer"], row["po"], row["code"], row["description"])
        row["label"] = "Open PO follow-up"
        row["customer_id"] = None
        row["historical_aed"] = None
        row["last_date"] = ""
        row["age_days"] = None
        row["sources"] = [row["source"]] if row["source"] else []
        row["stock"] = None
        row["price_signals"] = prices(row["code"])
        row["last_sale_rate"] = None
        row["confidence"] = "Imported PO line; fulfilment status must be checked in current Tally"
        row["quote_product"] = None
        emit(row)

    order = {"pending_po": 0, "customer_recovery": 1, "dropped_product": 2, "stock_selling": 3}
    out.sort(key=lambda r: (order.get(r["kind"], 9), -(r["historical_aed"] or Decimal(0)), -(r["age_days"] or 0), r["customer"].casefold()))
    if limit and limit > 0:
        counters = {}
        bounded = []
        for r in out:
            n = counters.get(r["kind"], 0)
            if n < limit:
                bounded.append(r)
                counters[r["kind"]] = n + 1
        out = bounded
    summary = {k: sum(1 for r in out if r["kind"] == k) for k in order}
    return {"opportunities": out, "counts": summary, "sources": {
        k: ({"filename": v["filename"], "snapshot_asof": v["snapshot_asof"], "imported_at": v["imported_at"], "source_type": v["source_type"]} if v else None)
        for k,v in source_batches.items()}, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "inactive_days": inactive_days}


def save_review(db, opportunity_key, status, note="", owner="", source_ref=""):
    """Save a local review decision and append an audit event. No outreach is performed."""
    if status not in REVIEW_STATUSES:
        raise ValueError("Choose a valid review status.")
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    note = str(note or "").strip()[:4000]
    owner = str(owner or "").strip()[:200]
    with db:
        db.execute("""INSERT INTO opportunity_reviews(opportunity_key,status,note,owner,source_ref,updated_at)
                    VALUES(?,?,?,?,?,?) ON CONFLICT(opportunity_key) DO UPDATE SET status=excluded.status,note=excluded.note,
                    owner=excluded.owner,source_ref=excluded.source_ref,updated_at=excluded.updated_at""",
                   (opportunity_key, status, note, owner, source_ref or None, now))
        db.execute("INSERT INTO opportunity_review_events(opportunity_key,status,note,owner,changed_at) VALUES(?,?,?,?,?)",
                   (opportunity_key, status, note, owner, now))
        db.execute("INSERT INTO audit_log(at,actor,action,detail_json) VALUES(?,?,?,?)",
                   (now, owner or "local operator", "opportunity_review", json.dumps({"key": opportunity_key, "status": status, "source_ref": source_ref}, ensure_ascii=False)))
    return {"opportunity_key": opportunity_key, "status": status, "note": note, "owner": owner, "updated_at": now}


def quote_draft(opportunity, today=None, terms=None):
    """Create a blank-priced QuoteMaster draft payload from one recoverable product opportunity."""
    product = opportunity.get("quote_product")
    if not product:
        raise ValueError("This follow-up item cannot create a quotation draft.")
    description = _text(product.get("description"))
    if not description:
        raise ValueError("No verified product description is available for this opportunity.")
    from .newjob import blank_quote, append_rows
    job = blank_quote(terms=terms, today=today)
    customer = _text(opportunity.get("customer"))
    job["meta"]["customer"] = customer
    job["meta"]["footer"] = customer.upper()[:40]
    job["provenance"]["created_from"] = "opportunity_radar"
    job["provenance"]["opportunity_key"] = opportunity.get("key", "")
    row = {"id": "1", "title": description, "rfq_title": description,
           "rfq_catalog": _text(product.get("code")), "rfq_make": _text(product.get("brand")),
           "rfq_uom": _text(product.get("uom")), "uom": _text(product.get("uom")) or "EA", "qty": ""}
    append_rows(job, [row], source="opportunity_radar")
    # This draft is a research starting point. Price, quantity, terms and customer/contact confirmation remain operator-entered.
    return job
