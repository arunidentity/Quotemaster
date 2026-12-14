"""QuoteMaster 2.6.0 - commercial intelligence: Product Intelligence, Customer 360, RFQ matching, quotation history and the pricing engine.

Everything here is READ-ONLY evidence with a source reference and a date. Nothing is applied to a quotation by this module:
the GUI shows the proposal and the operator confirms. Cost, margin and supplier data are INTERNAL and never go into customer documents.
Snapshots are always shown with their report date and age - never as 'live' stock.
"""
import json
import re
import statistics
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from . import customers as C


# ------------------------------------------------------------------ helpers
def nk(s):
    """Search key for codes: ignores case, spaces, hyphens, slashes, dots (storage keeps them exactly as written)."""
    return re.sub(r"[\s\-_/\.]+", "", str(s or "").upper())


def ensure(db):
    db.create_function("nk", 1, nk, deterministic=True)


def _d(x):
    try:
        return Decimal(str(x).replace(",", ""))
    except (InvalidOperation, ValueError, TypeError):
        return None


def fm(fils):
    return None if fils is None else f"{Decimal(fils) / 100:,.2f}"


def _today(today):
    if isinstance(today, str):
        return date.fromisoformat(today)
    return today or date.today()


def age_days(iso, today=None):
    try:
        return (_today(today) - date.fromisoformat(str(iso)[:10])).days
    except Exception:
        return None


def _tokens(text):
    stop = {"AND", "THE", "FOR", "WITH", "OF", "PK", "EA", "PACK", "BOX", "ML", "MM", "NO", "OR", "IN", "TO"}
    return [t for t in re.findall(r"[A-Z0-9]{3,}", str(text or "").upper()) if t not in stop][:6]


def _fts_query(text):
    toks = _tokens(text)
    return " OR ".join(f'"{t}"' for t in toks) if toks else ""


def snapshot(db, source_type):
    r = db.execute("SELECT id, snapshot_asof, filename FROM import_batches WHERE source_type=? AND status='committed' ORDER BY snapshot_asof DESC, id DESC LIMIT 1", (source_type,)).fetchone()
    return dict(r) if r else None


def _snap_label(s, today):
    if not s:
        return "no snapshot loaded"
    a = age_days(s["snapshot_asof"], today)
    return f"snapshot report dated {s['snapshot_asof']}" + (f" ({a} days old - NOT live stock)" if a is not None else "")


# ------------------------------------------------------------------ Product Intelligence
def product_intel(db, query, customer=None, today=None, limit=25):
    ensure(db)
    q = (query or "").strip()
    out = {"query": q, "today": str(_today(today)), "exact": [], "partial": [], "stock": {}, "quoted": [], "invoiced": [], "customer_price": [], "gp": {},
           "pending_customer_orders": [], "delivery_periods": [], "alternatives": [], "previous_customers": [], "descriptions": [], "sources": [], "warnings": []}
    if not q:
        return out
    k = nk(q)
    prods = db.execute("SELECT * FROM hist_products WHERE nk(catalogue)=? ORDER BY last_seen DESC", (k,)).fetchall()
    out["exact"] = [dict(p) for p in prods]
    if not prods and len(k) >= 3:
        out["partial"] = [dict(p) for p in db.execute("SELECT * FROM hist_products WHERE nk(catalogue) LIKE ? ORDER BY times_quoted DESC, last_seen DESC LIMIT ?", (k + "%", limit))] or \
                         [dict(p) for p in db.execute("SELECT * FROM hist_products WHERE nk(catalogue) LIKE ? ORDER BY times_quoted DESC LIMIT ?", ("%" + k + "%", limit))]
    pids = [p["id"] for p in prods]
    # --- stock (latest snapshot; report date shown)
    sb = snapshot(db, "inventory_movement")
    rows = []
    if sb:
        rows = db.execute("SELECT * FROM stock_items WHERE batch_id=? AND (nk(sku)=? OR nk(alt_code)=?) LIMIT ?", (sb["id"], k, k, limit)).fetchall()
        if not rows and not prods:
            fq = _fts_like(q)
            if fq:
                rows = db.execute(f"SELECT * FROM stock_items WHERE batch_id=? AND {fq[0]} LIMIT ?", (sb["id"], *fq[1], limit)).fetchall()
    out["stock"] = {"report": _snap_label(sb, today), "batch": sb["id"] if sb else None,
                    "items": [{"internal_item_code": r["sku"], "alt_code": r["alt_code"], "description": r["description"], "physical_qty": r["qty_on_hand"], "reserved_qty": r["qty_reserved"],
                               "available_qty": r["atp"], "last_purchase_date": r["last_purchase_date"], "last_sale_date": r["last_sale_date"], "last_sale_rate": r["last_sale_rate"],
                               "last_sale_customer": r["last_sale_customer"], "last_cost": r["last_cost"], "src": f"stock_items#{r['id']} batch {r['batch_id']}"} for r in rows]}
    for it in out["stock"]["items"]:
        if it["reserved_qty"] in (None, "") and it["available_qty"] in (None, ""):
            it["note"] = "reserved / available-to-promise is not in the movement report: physical quantity only"
    # --- quoted history
    if pids:
        for r in db.execute("SELECT p.price_fils, p.currency, p.as_of, p.customer_name, p.verified, p.qty, p.src_ref, d.name docname, q.quote_no, q.status, q.delivery, q.payment, l.title, l.pack, l.id lid, q.id qid "
                            "FROM hist_prices p JOIN hist_lines l ON l.id=p.line_id JOIN hist_quotes q ON q.id=l.quote_id JOIN hist_documents d ON d.id=q.doc_id "
                            f"WHERE p.kind='quoted_selling' AND p.product_id IN ({','.join(map(str, pids))}) ORDER BY p.as_of DESC, p.id DESC LIMIT 200"):
            out["quoted"].append({"price": fm(r["price_fils"]), "currency": r["currency"], "date": r["as_of"], "customer": r["customer_name"], "quote": r["quote_no"] or "(unnumbered)",
                                  "status": r["status"], "qty": r["qty"], "delivery": r["delivery"], "title": r["title"], "pack": r["pack"], "line_id": r["lid"], "quote_id": r["qid"],
                                  "src": f"{r['docname']} {r['src_ref']}"})
            out["descriptions"].append(r["title"])
            if r["delivery"]:
                out["delivery_periods"].append({"delivery": r["delivery"], "quote": r["quote_no"], "date": r["as_of"]})
        out["descriptions"] = list(dict.fromkeys(x for x in out["descriptions"] if x))
        out["previous_customers"] = sorted({r["customer"] for r in out["quoted"] if r["customer"]})
        # alternatives that sat under the same RFQ line (ALT rows)
        for r in db.execute("SELECT a.title, a.brand, a.catalogue, a.unit_price_fils, q.quote_no, q.quote_date FROM hist_lines l JOIN hist_lines a ON a.quote_id=l.quote_id AND a.is_alt=1 AND a.rfq_no=l.rfq_no "
                            "JOIN hist_quotes q ON q.id=l.quote_id WHERE l.product_id IN (%s) AND l.is_alt=0 LIMIT 10" % ",".join(map(str, pids))):
            out["alternatives"].append({"title": r["title"], "brand": r["brand"], "catalogue": r["catalogue"], "price": fm(r["unit_price_fils"]), "quote": r["quote_no"], "date": r["quote_date"],
                                        "basis": "offered as ALT in a past quotation (not a verified equivalence)"})
    # --- invoiced (actual sales); description-only because invoice lines carry no manufacturer catalogue number
    inv = []
    sku_codes = {r["internal_item_code"] for r in out["stock"]["items"]} | {r["alt_code"] for r in out["stock"]["items"] if r["alt_code"]}
    codes = {k} | {nk(c) for c in sku_codes if c}
    where, args = ["b.status='committed'"], []
    cond = [f"nk(t.code) IN ({','.join('?' * len(codes))})"] + (["t.product LIKE ?"] if len(q) >= 4 and not prods else [])
    args += list(codes) + ([f"%{q}%"] if len(q) >= 4 and not prods else [])
    for r in db.execute("SELECT t.* FROM invoice_history t JOIN import_batches b ON b.id=t.batch_id WHERE b.status='committed' AND (" + " OR ".join(cond) + ") ORDER BY t.invoice_date DESC LIMIT 300", args):
        inv.append(r)
    out["invoiced"] = [{"date": r["invoice_date"], "invoice": r["invoice_no"], "customer": r["customer"], "qty": r["qty"], "unit": r["uom"], "unit_price": r["unit_price"], "currency": r["currency"],
                        "product": r["product"], "src": r["source_ref"]} for r in inv[:60]]
    if customer:
        keys = _cust_keys(db, customer)
        out["customer_price"] = [x for x in out["invoiced"] if C.name_key(x["customer"] or "") in keys] + \
                                [{"kind": "quoted", **x} for x in out["quoted"] if C.name_key(x["customer"] or "") in keys]
    # --- historical GP from MI (recorded Tally cost; 2026 only; description-level)
    desc = (out["descriptions"] or [it["description"] for it in out["stock"]["items"]] or [q])[0]
    toks = _tokens(desc)
    if toks:
        out["gp"], out["gp_note"] = mi_gross_profit(db, toks, today)
    # --- pending customer orders (Tally 'pending PO' = customer orders awaiting delivery)
    pb = snapshot(db, "pending_po")
    if pb and (codes or toks):
        like = " OR ".join(["UPPER(item) LIKE ?" for _ in toks[:2]]) if toks else "0"
        for r in db.execute(f"SELECT * FROM pending_po_lines WHERE batch_id=? AND (nk(code) IN ({','.join('?' * len(codes))}) OR ({like})) LIMIT 20", (pb["id"], *codes, *[f"%{t}%" for t in toks[:2]])):
            out["pending_customer_orders"].append({"party": r["party"], "item": r["item"], "pending_qty": r["pending_qty"], "rate": r["rate"], "po_no": r["po_no"], "report": _snap_label(pb, today)})
    out["sources"] = ["hist_products", "hist_prices", "stock_items", "invoice_history", "sales_mi_lines", "pending_po_lines"]
    if not out["exact"] and not out["stock"]["items"] and not out["invoiced"]:
        out["warnings"].append("No exact match in quotations, stock or invoices. Partial matches (if any) are shown only as leads.")
    if prods and len({p["pack_key"] for p in prods}) > 1:
        out["warnings"].append("This catalogue number appears with different pack sizes: prices are NOT merged across packs.")
    out["warnings"].append("No supplier price list or verified landed cost is loaded for this item: margin cannot be verified." if not _has_cost(db) else "")
    out["warnings"] = [w for w in out["warnings"] if w]
    return out


def _fts_like(q):
    toks = _tokens(q)
    if not toks:
        return None
    return " AND ".join(["UPPER(description) LIKE ?"] * min(len(toks), 3)), [f"%{t}%" for t in toks[:3]]


def _num(v):
    """-> (Decimal | None, state) with state 'ok' | 'missing' (NULL / blank) | 'invalid' (not a finite number). Missing profit is NEVER zero."""
    if v is None or (isinstance(v, str) and not v.strip()):
        return None, "missing"
    try:
        d = Decimal(str(v).replace(",", "").strip())
    except InvalidOperation:
        return None, "invalid"
    return (d, "ok") if d.is_finite() else (None, "invalid")


def mi_gross_profit(db, toks, today=None, tolerance=Decimal("0.01")):
    """Historical gross profit from Tally MI lines (internal only). Returns (gp dict | None, note). Reported only when EVERY matching line of a
    committed import has a valid net sale, recorded cost and gross profit that agree (net - cost = profit), and valid dates and one currency.
    Anything missing, blank, invalid or partial gives no figure and a plain reason - never a margin computed from the lines that happen to be complete."""
    t = _today(today)
    like = " AND ".join(["UPPER(l.item) LIKE ?"] * min(len(toks), 3))
    rows = db.execute("SELECT l.net_sales, l.recorded_cost, l.gross_profit, l.sale_date, b.currency, b.snapshot_asof FROM sales_mi_lines l JOIN import_batches b ON b.id=l.batch_id "
                      f"WHERE b.status='committed' AND {like} LIMIT 20000", [f"%{x}%" for x in toks[:3]]).fetchall()
    if not rows:
        return None, "no Tally MI line matches this description"
    bad = {"missing": 0, "invalid": 0, "inconsistent": 0, "bad_date": 0, "non_positive_sales": 0}
    sales = cost = gp = Decimal(0)
    dates, cur, asof = [], set(), set()
    for r in rows:
        vals = [_num(r[k]) for k in ("net_sales", "recorded_cost", "gross_profit")]
        states = {x[1] for x in vals}
        if "invalid" in states:
            bad["invalid"] += 1
            continue
        if "missing" in states:
            bad["missing"] += 1
            continue
        n, c, g = (x[0] for x in vals)
        if n <= 0:
            bad["non_positive_sales"] += 1
            continue
        if abs((n - c) - g) > max(Decimal("0.05"), n * tolerance):
            bad["inconsistent"] += 1
            continue
        sd = r["sale_date"]
        if sd:
            try:
                d = date.fromisoformat(str(sd)[:10])
                if d > t or d.year < 2000:
                    raise ValueError
                dates.append(d.isoformat())
            except ValueError:
                bad["bad_date"] += 1
                continue
        sales, cost, gp = sales + n, cost + c, gp + g
        cur.add((r["currency"] or "").upper())
        if r["snapshot_asof"]:
            asof.add(r["snapshot_asof"])
    problems = {k: v for k, v in bad.items() if v}
    if problems:
        return None, "gross profit not shown: %d of %d matching MI lines are unusable (%s). It is never estimated from the complete lines." % (
            sum(problems.values()), len(rows), ", ".join("%d %s" % (v, k.replace("_", " ")) for k, v in problems.items()))
    cur.discard("")
    if len(cur) > 1:
        return None, "gross profit not shown: the matching MI lines were imported in more than one currency (%s)." % ", ".join(sorted(cur))
    unit = next(iter(cur)) if cur else None
    return {"lines": len(rows), "net_sales": str(sales), "recorded_cost": str(cost), "gross_profit": str(gp), "gp_pct": f"{(gp / sales * 100):.1f}", "from": min(dates) if dates else None,
            "to": max(dates) if dates else None, "currency": unit or "not recorded", "snapshot_asof": sorted(asof)[-1] if asof else None,
            "basis": "Tally MI recorded cost matched by description words; NOT a verified landed cost; pack size not verified (MI lines carry none)",
            "match_words": toks[:3]}, ""


def _has_cost(db):
    return bool(db.execute("SELECT 1 FROM stock_items WHERE last_cost IS NOT NULL OR landed_cost IS NOT NULL LIMIT 1").fetchone()) or \
        bool(db.execute("SELECT 1 FROM supplier_prices LIMIT 1").fetchone())


def _cust_keys(db, name):
    try:
        from . import priceintel
        return priceintel.customer_keys(db, name)
    except Exception:
        return {C.name_key(name)}


# ------------------------------------------------------------------ Customer 360
def customer_360(db, name, today=None):
    ensure(db)
    t = _today(today)
    keys = _cust_keys(db, name)
    out = {"customer": name, "keys": sorted(keys), "master": None, "contacts": [], "quotations": [], "years": {}, "total_revenue": "0.00", "products": [], "manufacturers": [],
           "last_order": None, "reorder_cycles": [], "stopped_buying": [], "outstanding": None, "pending_orders": [], "follow_ups": [], "stock_opportunities": [], "warnings": []}
    row = db.execute("SELECT * FROM customers WHERE name_key IN (%s) AND status='active' LIMIT 1" % ",".join("?" * len(keys)), tuple(keys)).fetchone()
    if row:
        out["master"] = {k: row[k] for k in ("id", "code", "name", "address", "city", "emirate", "country", "phone", "email", "trn", "payment_terms")}
        out["contacts"] = [dict(c) for c in C.contacts(db, row["id"])]
    # invoices
    names = {r[0] for r in db.execute("SELECT DISTINCT customer FROM invoice_history WHERE customer IS NOT NULL") if C.name_key(r[0]) in keys}
    inv = []
    if names:
        inv = db.execute(f"SELECT * FROM invoice_history WHERE customer IN ({','.join('?' * len(names))}) ORDER BY invoice_date", tuple(names)).fetchall()
    years, prod = {}, {}
    for r in inv:
        v = _d(r["sales_value"]) or Decimal(0)
        y = (r["invoice_date"] or "")[:4]
        years[y] = years.get(y, Decimal(0)) + v
        p = prod.setdefault(r["product_key"] or r["product"], {"product": r["product"], "n": 0, "qty": Decimal(0), "value": Decimal(0), "dates": [], "last_price": None, "last_date": None})
        p["n"] += 1
        p["qty"] += _d(r["qty"]) or Decimal(0)
        p["value"] += v
        p["dates"].append(r["invoice_date"])
        p["last_price"], p["last_date"] = r["unit_price"], r["invoice_date"]
    out["years"] = {y: f"{v:,.2f}" for y, v in sorted(years.items())}
    out["total_revenue"] = f"{sum(years.values(), Decimal(0)):,.2f}"
    out["last_order"] = inv[-1]["invoice_date"] if inv else None
    plist = sorted(prod.values(), key=lambda p: p["value"], reverse=True)
    out["products"] = [{"product": p["product"], "times": p["n"], "qty": str(p["qty"]), "value": f"{p['value']:,.2f}", "last_price": p["last_price"], "last_date": p["last_date"]} for p in plist[:40]]
    for p in plist:
        ds = sorted({date.fromisoformat(d) for d in p["dates"] if d})
        if len(ds) >= 3:
            gaps = [(b - a).days for a, b in zip(ds, ds[1:])]
            med = statistics.median(gaps)
            nxt = ds[-1].toordinal() + int(med)
            out["reorder_cycles"].append({"product": p["product"], "orders": len(ds), "median_days": med, "last": str(ds[-1]), "expected_next": str(date.fromordinal(nxt)), "overdue": nxt < t.toordinal(),
                                          "basis": f"median gap of {len(gaps)} intervals"})
        if ds and (t - ds[-1]).days > 365 and p["n"] >= 2:
            out["stopped_buying"].append({"product": p["product"], "last": str(ds[-1]), "orders": p["n"]})
    out["reorder_cycles"] = sorted(out["reorder_cycles"], key=lambda r: r["overdue"], reverse=True)[:20]
    out["stopped_buying"] = out["stopped_buying"][:20]
    # quotations from history (canonical only)
    out["quotations"] = [dict(r) for r in db.execute("SELECT id, quote_no, status, quote_date, rfq_ref, contact_name, department, total_fils, delivery, payment, validity, subject FROM hist_quotes WHERE customer_key IN (%s) AND is_canonical=1 ORDER BY quote_date DESC" % ",".join("?" * len(keys)), tuple(keys))]
    for q in out["quotations"]:
        q["total"] = fm(q.pop("total_fils"))
    out["manufacturers"] = [dict(r) for r in db.execute("SELECT l.brand, COUNT(*) n FROM hist_lines l JOIN hist_quotes q ON q.id=l.quote_id WHERE q.customer_key IN (%s) AND q.is_canonical=1 AND l.brand IS NOT NULL GROUP BY l.brand ORDER BY n DESC LIMIT 15" % ",".join("?" * len(keys)), tuple(keys))]
    # AR + pending
    ab = snapshot(db, "ar_due")
    if ab:
        for r in db.execute("SELECT * FROM ar_balances WHERE batch_id=?", (ab["id"],)):
            if C.name_key(r["customer"] or "") in keys:
                out["outstanding"] = {"net_balance": r["net_balance"], "due": r["due"], "not_due": r["not_due"], "report": _snap_label(ab, today), "src": f"ar_balances#{r['id']}"}
    pb = snapshot(db, "pending_po")
    if pb:
        for r in db.execute("SELECT * FROM pending_po_lines WHERE batch_id=?", (pb["id"],)):
            if C.name_key(r["party"] or "") in keys:
                out["pending_orders"].append({"po_no": r["po_no"], "item": r["item"], "pending_qty": r["pending_qty"], "amount": r["pending_amount"], "due": r["due_date"], "report": _snap_label(pb, today)})
    # follow-ups: quotations in the last 90 days with no later invoice found
    for q in out["quotations"]:
        a = age_days(q["quote_date"], today)
        if a is not None and 0 <= a <= 90 and (not out["last_order"] or out["last_order"] < q["quote_date"]):
            out["follow_ups"].append({"quote": q["quote_no"] or "(unnumbered)", "date": q["quote_date"], "days_ago": a, "basis": "no invoice for this customer dated after the quotation in the loaded sales report (may be unreported)"})
    # stock-based opportunities: previously bought products present in the latest stock snapshot
    sb = snapshot(db, "inventory_movement")
    if sb and plist:
        stock = {}
        for r in db.execute("SELECT description, sku, qty_on_hand FROM stock_items WHERE batch_id=? AND CAST(qty_on_hand AS REAL)>0", (sb["id"],)):
            stock.setdefault(re.sub(r"[^A-Z0-9]", "", (r["description"] or "").upper()), r)
        for p in plist[:200]:
            s = stock.get(re.sub(r"[^A-Z0-9]", "", (p["product"] or "").upper()))
            if s:
                out["stock_opportunities"].append({"product": p["product"], "item_code": s["sku"], "physical_qty": s["qty_on_hand"], "report": _snap_label(sb, today)})
        out["stock_opportunities"] = out["stock_opportunities"][:15]
    if not names:
        out["warnings"].append("No invoices found under this customer name or its approved aliases.")
    return out


# ------------------------------------------------------------------ RFQ matching
def match_rfq(db, lines, customer=None, today=None):
    """lines: [{'no','catalogue','description','make','qty','uom'}] -> per-line evidence. Exact catalogue first; nothing is applied."""
    ensure(db)
    res = []
    for ln in lines:
        cat = (ln.get("catalogue") or "").strip()
        r = {"line": ln.get("no"), "input": ln, "exact": [], "similar_enquiries": [], "price": {}, "needs_confirmation": True}
        if cat:
            prods = db.execute("SELECT * FROM hist_products WHERE nk(catalogue)=? ORDER BY times_quoted DESC", (nk(cat),)).fetchall()
            r["exact"] = [dict(p) for p in prods]
            pi = product_intel(db, cat, customer, today)
            q = [x for x in pi["quoted"] if x["price"]]
            same_pack = q
            if prods:
                pk = prods[0]["pack_key"]
                same_pack = [x for x in q if not pk or X_norm(x["pack"]) == pk]
            vals = [Decimal(x["price"].replace(",", "")) for x in same_pack if x["currency"] == (same_pack[0]["currency"] if same_pack else "AED")]
            if vals:
                r["price"] = {"last": same_pack[0]["price"], "last_date": same_pack[0]["date"], "last_customer": same_pack[0]["customer"], "min": str(min(vals)), "max": str(max(vals)), "n": len(vals),
                              "currency": same_pack[0]["currency"], "basis": "quoted (not invoiced); same catalogue and pack; currency not converted"}
            r["last_invoiced"] = pi["invoiced"][:3]
            r["stock"] = pi["stock"]
            r["previous_customers"] = pi["previous_customers"]
            r["previous_descriptions"] = pi["descriptions"][:5]
            r["delivery_periods"] = pi["delivery_periods"][:5]
            r["alternatives"] = pi["alternatives"]
            r["pack_warning"] = any("pack" in w for w in pi["warnings"])
        desc = ln.get("description") or ""
        fq = _fts_query(desc)
        if fq:
            for h in db.execute("SELECT l.id, l.title, l.catalogue, q.quote_no, q.customer_name, q.quote_date FROM hist_fts f JOIN hist_lines l ON l.id=f.rowid JOIN hist_quotes q ON q.id=l.quote_id "
                                "WHERE hist_fts MATCH ? ORDER BY rank LIMIT 5", (fq,)):
                r["similar_enquiries"].append({"title": h["title"], "catalogue": h["catalogue"], "quote": h["quote_no"], "customer": h["customer_name"], "date": h["quote_date"], "basis": "keyword similarity only"})
        res.append(r)
    return res


def X_norm(s):
    return re.sub(r"[^A-Z0-9]+", " ", (s or "").upper()).strip()


# ------------------------------------------------------------------ quotation history
def history_search(db, text="", number="", customer="", contact="", catalogue="", manufacturer="", rfq="", date_from=None, date_to=None, price_min=None, price_max=None,
                   status=None, include_superseded=False, limit=500):
    ensure(db)
    w, a = [], []
    if not include_superseded:
        w.append("q.is_canonical=1")
    if number:
        w.append("UPPER(q.quote_no) LIKE ?"); a.append("%" + number.upper().replace("MIQS", "") .strip() + "%" if number.upper().startswith("MIQS") is False else "%" + number.upper() + "%")
    if customer:
        w.append("UPPER(q.customer_name) LIKE ?"); a.append("%" + customer.upper() + "%")
    if contact:
        w.append("(UPPER(q.contact_name) LIKE ? OR UPPER(q.department) LIKE ?)"); a += ["%" + contact.upper() + "%"] * 2
    if rfq:
        w.append("UPPER(q.rfq_ref) LIKE ?"); a.append("%" + rfq.upper() + "%")
    if status:
        w.append("q.status=?"); a.append(status)
    if date_from:
        w.append("q.quote_date>=?"); a.append(date_from)
    if date_to:
        w.append("q.quote_date<=?"); a.append(date_to)
    if price_min is not None:
        w.append("q.total_fils>=?"); a.append(int(Decimal(str(price_min)) * 100))
    if price_max is not None:
        w.append("q.total_fils<=?"); a.append(int(Decimal(str(price_max)) * 100))
    if catalogue:
        w.append("EXISTS(SELECT 1 FROM hist_lines l WHERE l.quote_id=q.id AND nk(l.catalogue) LIKE ?)"); a.append("%" + nk(catalogue) + "%")
    if manufacturer:
        w.append("EXISTS(SELECT 1 FROM hist_lines l WHERE l.quote_id=q.id AND UPPER(l.brand) LIKE ?)"); a.append("%" + manufacturer.upper() + "%")
    if text:
        fq = _fts_query(text)
        if fq:
            w.append("q.id IN (SELECT l.quote_id FROM hist_fts f JOIN hist_lines l ON l.id=f.rowid WHERE hist_fts MATCH ?)"); a.append(fq)
    sql = ("SELECT q.*, d.name docname, d.path docpath, d.sha256 FROM hist_quotes q JOIN hist_documents d ON d.id=q.doc_id" + (" WHERE " + " AND ".join(w) if w else "") +
           " ORDER BY q.quote_date DESC, q.id DESC LIMIT ?")
    return [dict(r) for r in db.execute(sql, (*a, limit))]


def quote_detail(db, qid):
    q = db.execute("SELECT q.*, d.name docname, d.path docpath FROM hist_quotes q JOIN hist_documents d ON d.id=q.doc_id WHERE q.id=?", (qid,)).fetchone()
    if not q:
        return None
    lines = [dict(r) for r in db.execute("SELECT * FROM hist_lines WHERE quote_id=? ORDER BY line_no", (qid,))]
    return {"quote": dict(q), "lines": lines, "versions": [dict(r) for r in db.execute("SELECT id,status,revision,line_count,priced_lines,total_fils,doc_id FROM hist_quotes WHERE quote_key=? ORDER BY id", (q["quote_key"],))]}


def compare_quotes(db, qid_a, qid_b):
    a, b = quote_detail(db, qid_a), quote_detail(db, qid_b)
    ka = {nk(l["catalogue"]) or (l["title"] or "").upper(): l for l in a["lines"] if not l["is_alt"]}
    kb = {nk(l["catalogue"]) or (l["title"] or "").upper(): l for l in b["lines"] if not l["is_alt"]}
    rows = []
    for k in sorted(set(ka) | set(kb)):
        x, y = ka.get(k), kb.get(k)
        pa = fm(x["unit_price_fils"]) if x else None
        pb = fm(y["unit_price_fils"]) if y else None
        pct = None
        if x and y and x["unit_price_fils"] and y["unit_price_fils"]:
            pct = round((y["unit_price_fils"] - x["unit_price_fils"]) / x["unit_price_fils"] * 100, 1)
        rows.append({"item": k, "title": (x or y)["title"], "in_a": bool(x), "in_b": bool(y), "price_a": pa, "price_b": pb, "change_pct": pct})
    terms = {t: (a["quote"][t], b["quote"][t]) for t in ("delivery", "payment", "validity", "customer_name", "currency") if a["quote"][t] != b["quote"][t]}
    return {"a": a["quote"]["quote_no"], "b": b["quote"]["quote_no"], "lines": rows, "term_differences": terms}


def job_from_hist(db, qid, mode="duplicate", line_ids=None, today=None):
    """Build an editable QuoteMaster job from a historical quotation. mode: duplicate | revision | items_only. Never issues a MIQS number."""
    from . import newjob
    d = quote_detail(db, qid)
    q, lines = d["quote"], d["lines"]
    job = newjob.blank_quote(today=_today(today))
    m = job["meta"]
    if mode != "items_only":
        m.update({"customer": q["customer_name"] or "", "attention": q["contact_name"] or q["department"] or "", "delivery": q["delivery"] or m["delivery"], "payment": q["payment"] or m["payment"],
                  "validity": q["validity"] or m["validity"], "supplier": q["supplier_text"] or ""})
        if mode == "revision":
            m["rfq_ref"] = q["rfq_ref"] or ""
    items = []
    for n, l in enumerate(lines, 1):
        if line_ids and l["id"] not in set(line_ids):
            continue
        price = "" if l["unit_price_fils"] is None else f"{Decimal(l['unit_price_fils']) / 100:.2f}"
        items.append({"id": l["rfq_no"] or str(n), "title": l["title"] or "", "uom": l["uom"] or "", "qty": l["qty_text"] or "", "price": price, "catalog": l["catalogue"] or "", "make": l["brand"] or "",
                      "spec": l["spec"] or "", "note": "", "row_id": f"r{n}", "offer_role": "alternative" if l["is_alt"] else "main",
                      "status": "no_quote" if l["no_quote"] else ("priced" if price else "pending_price"), "coo": l["coo"] or "", "pack": l["pack"] or "",
                      "hist_source": f"{q['quote_no'] or 'unnumbered'} line {l['line_no']} ({q['quote_date']})"})
    job["items"] = items
    job["provenance"].update({"created_from": f"history_{mode}", "history_quote_id": qid, "history_quote_no": q["quote_no"], "prices_need_operator_confirmation": True})
    return job


# ------------------------------------------------------------------ pricing engine (internal)
def price_calc(cost=None, currency="AED", fx_rate=None, freight=0, customs_pct=0, other=0, target_margin_pct=None, target_markup_pct=None, historical_price=None,
               list_price=None, cost_date=None, cost_verified=False, supplier_quote_valid_until=None, today=None, pack_ok=True, mapping_verified=True, min_margin_pct=15):
    """Landed cost and a proposed selling price. GP = (sell - landed) / sell. Returns proposal + warnings; applies nothing."""
    t = _today(today)
    w = []
    out = {"landed_cost": None, "proposal": None, "gp_pct": None, "warnings": w, "internal_only": True}
    c = _d(cost)
    if c is not None:
        if currency.upper() != "AED":
            if not fx_rate:
                w.append("Cost is in %s: enter the exchange rate to AED (none is assumed)." % currency.upper())
                c = None
            else:
                c = c * _d(fx_rate)
    if c is not None:
        landed = c + (_d(freight) or 0) + c * (_d(customs_pct) or 0) / 100 + (_d(other) or 0)
        out["landed_cost"] = str(landed.quantize(Decimal("0.01"), ROUND_HALF_UP))
        if target_margin_pct is not None and Decimal(str(target_margin_pct)) < 100:
            sell = landed / (1 - Decimal(str(target_margin_pct)) / 100)
        elif target_markup_pct is not None:
            sell = landed * (1 + Decimal(str(target_markup_pct)) / 100)
        else:
            sell = None
        if sell is not None:
            out["proposal"] = str(sell.quantize(Decimal("0.01"), ROUND_HALF_UP))
            out["gp_pct"] = f"{((sell - landed) / sell * 100):.1f}"
        if not cost_verified:
            w.append("Cost is not marked as a verified landed cost: gross profit is indicative only.")
        if cost_date and age_days(cost_date, t) is not None and age_days(cost_date, t) > 365:
            w.append(f"Cost is {age_days(cost_date, t)} days old (older than 12 months).")
    if supplier_quote_valid_until and str(supplier_quote_valid_until)[:10] < str(t):
        w.append(f"Supplier quotation expired on {supplier_quote_valid_until}.")
    hp, sp = _d(historical_price), _d(out["proposal"])
    if hp and sp and hp > 0 and abs(sp - hp) / hp > Decimal("0.25"):
        w.append(f"Proposed price differs from the historical selling price {hp} by {abs(sp - hp) / hp * 100:.0f}%.")
    if c is not None and hp and hp < Decimal(out["landed_cost"]):
        w.append("Historical selling price is BELOW the landed cost.")
    if out["gp_pct"] is not None and Decimal(out["gp_pct"]) < min_margin_pct:
        w.append(f"Gross profit {out['gp_pct']}% is below the {min_margin_pct}% floor.")
    if not pack_ok:
        w.append("Pack size of the cost source differs from the quoted pack.")
    if not mapping_verified:
        w.append("Product mapping (internal code to manufacturer catalogue number) is not verified.")
    return out
