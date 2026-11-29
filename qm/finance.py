"""Internal finance & fulfilment intelligence (V2.2). INTERNAL ONLY: nothing here is ever written to a customer document.

Every figure is recomputed from imported source ROWS (never from cached dashboard cells) with Decimal arithmetic.
The module reports reconciliation differences; it never decides which source is finance-authoritative."""
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal as D

from . import specs

ZERO = D(0)


def _d(x):
    return D(x) if x not in (None, "") else None


def _latest(db, source_type):
    """Batch ids that represent the CURRENT data for a source type: all committed batches for transaction types,
    only the newest snapshot for snapshot types."""
    from .datacenter import PROFILES
    p = PROFILES[source_type]
    rows = db.execute("SELECT id,snapshot_asof FROM import_batches WHERE source_type=? AND status='committed' ORDER BY COALESCE(snapshot_asof,'') DESC, id DESC", (source_type,)).fetchall()
    if not rows:
        return []
    return [rows[0]["id"]] if p.snapshot else [r["id"] for r in rows]


def _in(ids):
    return "(" + ",".join(str(int(i)) for i in ids) + ")" if ids else "(NULL)"


def snapshot_info(db, source_type):
    r = db.execute("SELECT id,snapshot_asof,filename,sheet_name,currency,imported_at FROM import_batches WHERE source_type=? AND status='committed' "
                   "ORDER BY COALESCE(snapshot_asof,'') DESC, id DESC LIMIT 1", (source_type,)).fetchone()
    return dict(r) if r else None


# ---------------------------------------------------------------- invoices
def invoice_year_totals(db):
    ids = _latest(db, "invoice_items")
    if not ids:
        return None
    out, lines, vouchers, blank_uom, blank_rate = defaultdict(lambda: ZERO), 0, set(), 0, 0
    for r in db.execute(f"SELECT invoice_no,invoice_date,sales_value,qty,unit_price,uom FROM invoice_history WHERE batch_id IN {_in(ids)}"):
        v = _d(r["sales_value"])
        if v is None and _d(r["qty"]) is not None and _d(r["unit_price"]) is not None:
            v = _d(r["qty"]) * _d(r["unit_price"])
        out[(r["invoice_date"] or "0000")[:4]] += v or ZERO
        lines += 1
        vouchers.add(r["invoice_no"])
        blank_uom += 0 if r["uom"] else 1
        blank_rate += 1 if r["unit_price"] in (None, "") else 0
    return {"by_year": dict(sorted(out.items())), "total": sum(out.values(), ZERO), "lines": lines, "vouchers": len(vouchers),
            "blank_uom": blank_uom, "blank_rate": blank_rate}


def rollup_vs_invoices(db):
    inv = invoice_year_totals(db)
    res = {}
    for dim, stype in (("customer", "customer_rollup"), ("supplier", "supplier_rollup")):
        ids = _latest(db, stype)
        if not ids:
            continue
        by = defaultdict(lambda: ZERO)
        for r in db.execute(f"SELECT year,amount FROM year_rollups WHERE batch_id IN {_in(ids)} AND dimension=?", (dim,)):
            by[str(r["year"])] += _d(r["amount"]) or ZERO
        row = {"by_year": dict(sorted(by.items())), "total": sum(by.values(), ZERO), "vs_invoice": {}}
        if inv:
            for y in sorted(set(by) | set(inv["by_year"])):
                a, b = by.get(y, ZERO), inv["by_year"].get(y, ZERO)
                row["vs_invoice"][y] = {"rollup": a, "invoice_lines": b, "difference": a - b, "match": abs(a - b) < D("0.005")}
            row["all_years_match"] = all(v["match"] for v in row["vs_invoice"].values())
        row["note"] = ("Revenue ATTRIBUTED to suppliers/brands. It is not a purchase ledger: never use it as cost or to compute margin." if dim == "supplier"
                       else "Customer revenue roll-up; reconciliation and repeat-order analysis only.")
        res[dim] = row
    return res


def mi_vs_invoices(db):
    mi_ids = _latest(db, "sales_mi")
    inv_ids = _latest(db, "invoice_items")
    if not mi_ids or not inv_ids:
        return None
    mi_rows = db.execute(f"SELECT sale_date,voucher_no,customer,net_sales,recorded_cost,gross_profit FROM sales_mi_lines WHERE batch_id IN {_in(mi_ids)}").fetchall()
    dates = [r["sale_date"] for r in mi_rows if r["sale_date"]]
    lo, hi = (min(dates), max(dates)) if dates else (None, None)
    net = sum((_d(r["net_sales"]) or ZERO for r in mi_rows), ZERO)
    cost = sum((_d(r["recorded_cost"]) or ZERO for r in mi_rows), ZERO)
    gp = sum((_d(r["gross_profit"]) or ZERO for r in mi_rows), ZERO)
    gp_basis = "as recorded in the file"
    if not any(r["gross_profit"] not in (None, "") for r in mi_rows):          # the file has no profit column: net sales less recorded cost, labelled as computed
        gp, gp_basis = net - cost, "computed as net sales less recorded cost (the file has no profit column)"
    inv = defaultdict(lambda: ZERO)
    n_inv = 0
    for r in db.execute(f"SELECT invoice_no,invoice_date,sales_value,qty,unit_price FROM invoice_history WHERE batch_id IN {_in(inv_ids)} AND invoice_date BETWEEN ? AND ?", ((lo[:4] + "-01-01") if lo else lo, hi)):
        v = _d(r["sales_value"])
        if v is None and _d(r["qty"]) is not None and _d(r["unit_price"]) is not None:
            v = _d(r["qty"]) * _d(r["unit_price"])
        inv[r["invoice_no"]] += v or ZERO
        n_inv += 1
    inv_total = sum(inv.values(), ZERO)
    out = {"period": (lo, hi), "invoice_window": ((lo[:4] + "-01-01") if lo else None, hi), "mi_net": net, "mi_cost": cost, "mi_gp": gp, "mi_gp_basis": gp_basis, "mi_gp_pct": (gp / net) if net else None, "mi_negative_lines": sum(1 for r in mi_rows if (_d(r["net_sales"]) or ZERO) < 0),
           "mi_rows": len(mi_rows), "invoice_total": inv_total, "invoice_lines": n_inv, "difference": inv_total - net, "authoritative": "UNDETERMINED - finance must confirm scope (VAT, returns, discounts, cut-off, adjustments)"}
    if all(r["voucher_no"] for r in mi_rows):
        mi = defaultdict(lambda: ZERO)
        for r in mi_rows:
            mi[r["voucher_no"]] += _d(r["net_sales"]) or ZERO
        only_inv = {v: a for v, a in inv.items() if v not in mi}
        only_mi = {v: a for v, a in mi.items() if v not in inv}
        both = {v: (inv[v], mi[v]) for v in inv if v in mi}
        diffs = {v: a - b for v, (a, b) in both.items() if a != b}
        out["voucher_level"] = {"only_in_invoices": {"count": len(only_inv), "amount": sum(only_inv.values(), ZERO), "top": sorted(only_inv.items(), key=lambda kv: -abs(kv[1]))[:10]},
                                "only_in_mi": {"count": len(only_mi), "amount": sum(only_mi.values(), ZERO), "top": sorted(only_mi.items(), key=lambda kv: -abs(kv[1]))[:10]},
                                "matched_with_different_value": {"count": len(diffs), "amount": sum(diffs.values(), ZERO), "top": sorted(diffs.items(), key=lambda kv: -abs(kv[1]))[:10]},
                                "matched_identical": len(both) - len(diffs)}
        explained = out["voucher_level"]["only_in_invoices"]["amount"] - out["voucher_level"]["only_in_mi"]["amount"] + out["voucher_level"]["matched_with_different_value"]["amount"]
        out["unexplained"] = out["difference"] - explained
    else:
        out["voucher_level"] = None
        out["note"] = "Sales MI rows carry no voucher numbers: reconciliation is limited to totals."
    return out


# ---------------------------------------------------------------- stock
def stock_reconciliation(db):
    mv = snapshot_info(db, "inventory_movement") if False else db.execute(
        "SELECT id,snapshot_asof,filename FROM import_batches WHERE kind='stock' AND source_type='inventory_movement' AND status='committed' ORDER BY COALESCE(snapshot_asof,'') DESC,id DESC LIMIT 1").fetchone()
    ct = snapshot_info(db, "stock_summary")
    out = {"movement": None, "control": None}
    names_mv = {}
    if mv:
        rows = db.execute("SELECT sku,description,qty_on_hand,closing_value,qty_flag FROM stock_items WHERE batch_id=?", (mv["id"],)).fetchall()
        val = sum((_d(r["closing_value"]) or ZERO for r in rows), ZERO)
        pos = [r for r in rows if (_d(r["qty_on_hand"]) or ZERO) > 0]
        codes = defaultdict(int)
        for r in rows:
            if r["sku"]:
                codes[r["sku"].casefold()] += 1
        out["movement"] = {"snapshot": mv["snapshot_asof"], "file": mv["filename"], "items": len(rows), "closing_value": val, "positive_qty_items": len(pos),
                           "negative_qty_items": sum(1 for r in rows if (_d(r["qty_on_hand"]) or ZERO) < 0), "positive_value_items": sum(1 for r in rows if (_d(r["closing_value"]) or ZERO) > 0),
                           "positive_qty_without_code": sum(1 for r in pos if not r["sku"]), "repeated_catalogue_codes": sum(1 for c, n in codes.items() if n > 1)}
        names_mv = {specs.normalize_key(r["description"]): r for r in pos}
    if ct:
        rows = db.execute("SELECT item_name,qty,value FROM stock_control_items WHERE batch_id=?", (ct["id"],)).fetchall()
        val = sum((_d(r["value"]) or ZERO for r in rows), ZERO)
        keys = {specs.normalize_key(r["item_name"]) for r in rows}
        out["control"] = {"snapshot": ct["snapshot_asof"], "file": ct["filename"], "items": len(rows), "value": val,
                          "movement_items_found_by_name": sum(1 for k in names_mv if k in keys)}
    if out["movement"] and out["control"]:
        out["difference"] = out["control"]["value"] - out["movement"]["closing_value"]
        out["status"] = "UNRECONCILED - different granularity/date/scope. Do not merge or sum the two; finance must explain the difference."
    return out


# ---------------------------------------------------------------- pending POs
def pending_po_report(db):
    ids = _latest(db, "pending_po")
    if not ids:
        return None
    rows = db.execute(f"SELECT * FROM pending_po_lines WHERE batch_id IN {_in(ids)}").fetchall()
    tot = sum((_d(r["pending_amount"]) or ZERO for r in rows), ZERO)
    zero = [r for r in rows if _d(r["pending_qty"]) == 0]
    neg = [r for r in rows if (_d(r["pending_qty"]) or ZERO) < 0]
    nonpos_amt = sum((_d(r["pending_amount"]) or ZERO for r in rows if (_d(r["pending_qty"]) if r["pending_qty"] not in (None, "") else D(1)) <= 0 and (_d(r["pending_amount"]) or ZERO) > 0), ZERO)
    info = snapshot_info(db, "pending_po")
    return {"snapshot": info["snapshot_asof"] if info else None, "lines": len(rows), "reported_pending_amount": tot, "zero_pending_qty_lines": len(zero),
            "negative_pending_qty_lines": len(neg), "amount_on_nonpositive_qty_lines": nonpos_amt,
            "to_investigate": [dict(r) for r in rows if r["flag"]][:25],
            "note": "Open orders are follow-up information. They are not sales, receipts or reservations and are never subtracted from stock automatically."}


def open_orders_for(db, code=None, description=None):
    """Pending PO lines that concern a stock item (exact code, else identical normalised description). Awareness only."""
    ids = _latest(db, "pending_po")
    if not ids:
        return None
    key = specs.normalize_key(description) if description else None
    out = []
    for r in db.execute(f"SELECT * FROM pending_po_lines WHERE batch_id IN {_in(ids)}"):
        if (code and r["code"] and r["code"].casefold() == code.casefold()) or (key and specs.normalize_key(r["item"]) == key):
            out.append({"po_no": r["po_no"], "party": r["party"], "pending_qty": r["pending_qty"], "uom": r["uom"], "due_date": r["due_date"], "flag": r["flag"], "source": r["source_ref"]})
    return out


# ---------------------------------------------------------------- receivables
def ar_report(db):
    ids = _latest(db, "ar_due")
    if not ids:
        return None
    rows = db.execute(f"SELECT customer,net_balance,due,not_due FROM ar_balances WHERE batch_id IN {_in(ids)}").fetchall()
    net = sum((_d(r["net_balance"]) or ZERO for r in rows), ZERO)
    due = sum((_d(r["due"]) or ZERO for r in rows), ZERO)
    nd = sum((_d(r["not_due"]) or ZERO for r in rows), ZERO)
    gross = sum((_d(r["due"]) for r in rows if (_d(r["due"]) or ZERO) > 0), ZERO)
    top = sorted(((r["customer"], _d(r["due"]) or ZERO) for r in rows if (_d(r["due"]) or ZERO) > 0), key=lambda kv: -kv[1])[:10]
    info = snapshot_info(db, "ar_due")
    return {"snapshot": info["snapshot_asof"] if info else None, "customers": len(rows), "net_balance": net, "net_due": due, "not_due": nd,
            "net_equals_due_plus_not_due": abs(net - (due + nd)) < D("0.005"), "credit_balances": sum(1 for r in rows if (_d(r["due"]) or ZERO) < 0),
            "gross_positive_due": gross, "top10_due_recomputed": sum((v for _, v in top), ZERO), "top10": top,
            "check": "The top-10 due balances can never exceed the sum of all positive due balances; a dashboard figure above that is a formula/definition error (credits only reduce the NET due)." ,
            "note": "Point-in-time balances. Overdue days, payment default and commission eligibility cannot be derived from these rows."}


def customer_profile(db, name, today=None):
    """Internal customer context: revenue by year, recency, receivable snapshot. Exact (case-insensitive) name match only."""
    key = (name or "").strip().casefold()
    if not key:
        return {"match": False}
    prof = {"name": name, "match": False}
    ids = _latest(db, "customer_rollup")
    if ids:
        rows = db.execute(f"SELECT year,amount FROM year_rollups WHERE batch_id IN {_in(ids)} AND dimension='customer' AND LOWER(name)=?", (key,)).fetchall()
        if rows:
            prof["match"] = True
            prof["revenue_by_year"] = {r["year"]: _d(r["amount"]) for r in sorted(rows, key=lambda r: r["year"])}
    iids = _latest(db, "invoice_items")
    if iids:
        r = db.execute(f"SELECT COUNT(*) n, MAX(invoice_date) last, COUNT(DISTINCT invoice_no) v FROM invoice_history WHERE batch_id IN {_in(iids)} AND LOWER(customer)=?", (key,)).fetchone()
        if r["n"]:
            prof["match"] = True
            prof["invoice_lines"], prof["vouchers"], prof["last_invoice"] = r["n"], r["v"], r["last"]
    aids = _latest(db, "ar_due")
    if aids:
        a = db.execute(f"SELECT * FROM ar_balances WHERE batch_id IN {_in(aids)} AND LOWER(customer)=?", (key,)).fetchone()
        if a:
            prof["match"] = True
            info = snapshot_info(db, "ar_due")
            prof["receivable"] = {"snapshot": info["snapshot_asof"], "net_balance": _d(a["net_balance"]), "due": _d(a["due"]), "not_due": _d(a["not_due"]),
                                  "advice": "Snapshot only - no overdue days or default is inferred."}
    return prof


# ---------------------------------------------------------------- analytics derived from invoice history
def dormant_customers(db, months=12, limit=50):
    ids = _latest(db, "invoice_items")
    if not ids:
        return []
    last_all = db.execute(f"SELECT MAX(invoice_date) d FROM invoice_history WHERE batch_id IN {_in(ids)}").fetchone()["d"]
    if not last_all:
        return []
    ref = date.fromisoformat(last_all)
    cutoff = date(ref.year - (months // 12) - (1 if ref.month <= months % 12 else 0), ((ref.month - months - 1) % 12) + 1, 1).isoformat()
    out = []
    for r in db.execute(f"SELECT customer, MAX(invoice_date) last, COUNT(DISTINCT invoice_no) v, SUM(CAST(sales_value AS REAL)) val FROM invoice_history "
                        f"WHERE batch_id IN {_in(ids)} AND customer IS NOT NULL GROUP BY customer HAVING last < ? ORDER BY val DESC LIMIT ?", (cutoff, limit)):
        out.append({"customer": r["customer"], "last_invoice": r["last"], "vouchers": r["v"], "lifetime_value": r["val"]})
    return out


def dropped_items(db, limit=50):
    """Products bought in earlier years by a customer but not in the latest 12 months of the data (derived view)."""
    ids = _latest(db, "invoice_items")
    if not ids:
        return []
    last_all = db.execute(f"SELECT MAX(invoice_date) d FROM invoice_history WHERE batch_id IN {_in(ids)}").fetchone()["d"]
    if not last_all:
        return []
    ref = date.fromisoformat(last_all)
    cutoff = date(ref.year - 1, ref.month, min(ref.day, 28)).isoformat()
    recent = {(r["customer"], r["product_key"]) for r in db.execute(f"SELECT DISTINCT customer, product_key FROM invoice_history WHERE batch_id IN {_in(ids)} AND invoice_date>=?", (cutoff,))}
    out = []
    for r in db.execute(f"SELECT customer, product_key, MAX(product) product, MAX(invoice_date) last, SUM(CAST(sales_value AS REAL)) val FROM invoice_history "
                        f"WHERE batch_id IN {_in(ids)} AND invoice_date<? GROUP BY customer, product_key ORDER BY val DESC", (cutoff,)):
        if (r["customer"], r["product_key"]) not in recent:
            out.append({"customer": r["customer"], "product": r["product"], "last_purchase": r["last"], "value": r["val"]})
            if len(out) >= limit:
                break
    return out


# ---------------------------------------------------------------- full report
def reconcile_all(db):
    return {"generated": datetime.now().isoformat(timespec="seconds"), "invoices": invoice_year_totals(db), "rollups": rollup_vs_invoices(db),
            "sales_mi_vs_invoices": mi_vs_invoices(db), "stock": stock_reconciliation(db), "pending_po": pending_po_report(db), "receivables": ar_report(db)}


def _m(x):
    return "n/a" if x is None else f"{x:,.2f}"


def render_markdown(rep, title="QuoteMaster 2.2 - reconciliation report (INTERNAL)"):
    L = [f"# {title}", "", f"Generated {rep['generated']}. Recomputed from imported source rows; Total/Grand-Total rows are excluded from all sums. "
         "This report states differences; it does not decide which source is finance-authoritative.", ""]
    inv = rep.get("invoices")
    L += ["## 1. Invoice history (item-wise sales)"]
    if inv:
        L += [f"- {inv['lines']:,} lines, {inv['vouchers']:,} distinct vouchers; lines without UOM: {inv['blank_uom']:,}; without a rate: {inv['blank_rate']:,}"]
        L += ["| Year | Invoice-line total (AED as filed) |", "|---|---:|"] + [f"| {y} | {_m(v)} |" for y, v in inv["by_year"].items()] + [f"| **All** | **{_m(inv['total'])}** |", ""]
    else:
        L += ["No invoice history imported.", ""]
    L += ["## 2. Roll-ups versus invoice lines"]
    for dim, r in (rep.get("rollups") or {}).items():
        L += [f"**{dim.title()} roll-up** - {r['note']}", "| Year | Roll-up | Invoice lines | Difference |", "|---|---:|---:|---:|"]
        L += [f"| {y} | {_m(v['rollup'])} | {_m(v['invoice_lines'])} | {_m(v['difference'])} {'OK' if v['match'] else 'MISMATCH'} |" for y, v in r["vs_invoice"].items()] + [""]
    mi = rep.get("sales_mi_vs_invoices")
    L += ["## 3. Sales MI versus invoice lines (same period)"]
    if mi:
        L += [f"- Period {mi['period'][0]} to {mi['period'][1]}; MI rows {mi['mi_rows']:,} (negative-net lines {mi['mi_negative_lines']})",
              f"- MI net sales {_m(mi['mi_net'])}; recorded cost {_m(mi['mi_cost'])}; gross profit {_m(mi['mi_gp'])} ({(mi['mi_gp_pct'] or 0):.2%}, {mi.get('mi_gp_basis', 'as recorded')})",
              f"- Invoice lines from {mi['invoice_window'][0]} to {mi['invoice_window'][1]} (whole year to the MI end date) {_m(mi['invoice_total'])}; **difference {_m(mi['difference'])}**",
              f"- Authoritative source: {mi['authoritative']}"]
        vl = mi.get("voucher_level")
        if vl:
            L += ["", "| Voucher-level component | Count | Amount |", "|---|---:|---:|",
                  f"| Only in invoice lines | {vl['only_in_invoices']['count']} | {_m(vl['only_in_invoices']['amount'])} |",
                  f"| Only in Sales MI | {vl['only_in_mi']['count']} | {_m(vl['only_in_mi']['amount'])} |",
                  f"| Matched, different value (invoice - MI) | {vl['matched_with_different_value']['count']} | {_m(vl['matched_with_different_value']['amount'])} |",
                  f"| Matched, identical | {vl['matched_identical']} | 0.00 |", f"| **Unexplained remainder** | | **{_m(mi['unexplained'])}** |"]
        else:
            L += [mi.get("note", "")]
    else:
        L += ["Sales MI and/or invoice history not imported."]
    L += ["", "## 4. Stock: inventory movement vs control snapshot"]
    st = rep.get("stock") or {}
    if st.get("movement"):
        m = st["movement"]
        L += [f"- Movement ({m['snapshot']}): {m['items']:,} items; book closing value {_m(m['closing_value'])}; positive-qty items {m['positive_qty_items']:,}; negative-qty {m['negative_qty_items']}; "
              f"positive-qty without code {m['positive_qty_without_code']}; repeated catalogue codes {m['repeated_catalogue_codes']}"]
    if st.get("control"):
        c = st["control"]
        L += [f"- Control snapshot ({c['snapshot']}): {c['items']:,} items; value {_m(c['value'])}"]
    if st.get("difference") is not None:
        L += [f"- **Valuation difference (control - movement): {_m(st['difference'])}** - {st['status']}"]
    po = rep.get("pending_po")
    L += ["", "## 5. Pending purchase orders"]
    if po:
        L += [f"- Snapshot {po['snapshot']}: {po['lines']:,} lines; reported pending {_m(po['reported_pending_amount'])}; zero-qty lines {po['zero_pending_qty_lines']}; negative-qty lines {po['negative_pending_qty_lines']}; "
              f"amount carried by non-positive-qty lines {_m(po['amount_on_nonpositive_qty_lines'])} (investigate; not discarded)", f"- {po['note']}"]
    else:
        L += ["Not imported."]
    ar = rep.get("receivables")
    L += ["", "## 6. Receivables snapshot"]
    if ar:
        L += [f"- Snapshot {ar['snapshot']}: {ar['customers']} customers; net {_m(ar['net_balance'])}; due {_m(ar['net_due'])}; not due {_m(ar['not_due'])}; due + not due = net: {ar['net_equals_due_plus_not_due']}; credit balances {ar['credit_balances']}",
              f"- Gross positive due {_m(ar['gross_positive_due'])}; top-10 due recomputed from rows: {_m(ar['top10_due_recomputed'])}. {ar['check']}", f"- {ar['note']}"]
    else:
        L += ["Not imported."]
    return "\n".join(L) + "\n"
