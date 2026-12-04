"""Product identification for extracted RFQ lines (V2.3). Local data only; nothing is invented.

Order of evidence (highest first):
  1. VERIFIED - stock      exact catalogue number in the latest stock snapshot, manufacturer consistent
  2. VERIFIED - sales      exact catalogue number on a completed (invoiced) sale
  3. PROBABLE              exact number but manufacturer differs, punctuation variant of the number, or only quoted before
  4. SUGGESTION            description-based stock candidates (never applied automatically)
  5. NOT FOUND             nothing local: the line keeps exactly what the RFQ states; an online check can be opened
Price evidence is ranked stock cost floor + invoiced history (priceintel / pricing from V2.2). Prices are PROPOSALS: they are
stored as price_suggestion and only become the line price when the operator accepts them (logged)."""
import re
from datetime import date
from urllib.parse import quote_plus

from . import brands, history, matching, priceintel, recommend
from .policy import load_policy

VERIFIED, PROBABLE, SUGGESTION, NOT_FOUND, NO_DATA = "VERIFIED", "PROBABLE", "SUGGESTION", "NOT FOUND", "NO LOCAL DATA"

# Manufacturer web sites for the OPTIONAL online check (opened in the user's browser; nothing is downloaded or copied).
SITES = {"Gilson": "gilson.com", "Thermo Scientific": "thermofisher.com", "Thermo Fisher Scientific": "thermofisher.com", "Thermo": "thermofisher.com",
         "Fisher Scientific": "fishersci.com", "Invitrogen": "thermofisher.com", "Nalgene": "thermofisher.com", "Nunc": "thermofisher.com",
         "Eppendorf": "eppendorf.com", "Corning": "corning.com", "Sartorius": "sartorius.com", "Mettler Toledo": "mt.com",
         "Merck": "sigmaaldrich.com", "Sigma-Aldrich": "sigmaaldrich.com", "Millipore": "sigmaaldrich.com", "Bio-Rad": "bio-rad.com",
         "Qiagen": "qiagen.com", "Agilent": "agilent.com", "Waters": "waters.com", "Whatman": "cytivalifesciences.com", "Cytiva": "cytivalifesciences.com",
         "Greiner Bio-One": "gbo.com", "Sarstedt": "sarstedt.com", "Brand": "brand.de", "Duran": "dwk.com", "VWR": "avantorsciences.com",
         "Hettich": "hettichlab.com", "Hermle": "hermle-labortechnik.de", "IKA": "ika.com", "Memmert": "memmert.com", "Ohaus": "ohaus.com",
         "Pall": "pall.com", "Starlab": "starlabgroup.com", "Axygen": "corning.com", "Hamilton": "hamiltoncompany.com", "Heidolph": "heidolph.com"}


def online_link(make, catalog, description=""):
    """A web-search URL restricted to the manufacturer's site when it is known. The user opens it; QuoteMaster never
    reads web pages and never copies anything from them."""
    q = " ".join(x for x in (catalog, "" if catalog else description) if x).strip()
    if not q:
        return ""
    site = SITES.get(brands.canonical(make))
    return "https://duckduckgo.com/?q=" + quote_plus((f"site:{site} " if site else (make + " ")) + q)


def _has_data(db):
    try:
        n = db.execute("SELECT (SELECT COUNT(*) FROM stock_items)+(SELECT COUNT(*) FROM invoice_history)+(SELECT COUNT(*) FROM quote_history)").fetchone()[0]
        return n > 0
    except Exception:
        return False


def probe_item(row):
    """Job item / review row -> the item shape used by recommend/priceintel."""
    return {"catalog": row.get("rfq_catalog") or row.get("catalog") or "", "rfq_title": row.get("rfq_title") or row.get("title") or "",
            "title": row.get("title") or "", "rfq_spec": row.get("rfq_spec") or "", "rfq_material": row.get("rfq_material") or "",
            "rfq_qty": row.get("rfq_qty") or row.get("qty") or "", "rfq_uom": row.get("rfq_uom") or "", "uom": row.get("uom") or "",
            "qty": row.get("qty") or ""}


def identify(db, row, customer=None, today=None, policy=None):
    today = today or date.today()
    make, cat = (row.get("rfq_make") or "").strip(), (row.get("rfq_catalog") or row.get("catalog") or "").strip()
    desc = (row.get("rfq_title") or row.get("title") or "").strip()
    out = {"status": NOT_FOUND, "label": "", "description": "", "manufacturer": "", "source": "", "evidence": [], "candidate": None,
           "suggestions": [], "price": None, "online": online_link(make, cat, desc), "requested": {"make": make, "catalog": cat, "description": desc}}
    if db is None or not _has_data(db):
        out.update(status=NO_DATA, label="No stock or sales history imported yet: product not checked against local data.")
        return out
    item = probe_item(row)
    rec = recommend.recommend(db, item, today=today)
    exact = [c for c in rec["candidates"] if c["exact"] and any(b.startswith("exact") for b in c["basis"])]
    conflict = [c for c in rec["noncompliant"] if c["exact"] and any(b.startswith("exact") for b in c["basis"])]
    alias = [c for c in rec["candidates"] if c["exact"] and not any(b.startswith("exact") for b in c["basis"])]
    chosen = None
    if exact:
        c = exact[0]
        same = brands.same_maker(make, c.get("manufacturer"))
        if same is False:
            out.update(status=PROBABLE, label=f"Catalogue number {cat} is in stock but under manufacturer '{c.get('manufacturer')}', not '{make}': confirm it is the same product.")
        else:
            out.update(status=VERIFIED, label="Verified in stock: exact catalogue number" + ("" if same else " (manufacturer not stated on one side)") + f" - {c['qty_text']}")
        out.update(description=c["description"], manufacturer=c.get("manufacturer") or "", source=f"stock snapshot {rec['snapshot']['asof'] if rec.get('snapshot') else ''}".strip())
        chosen = c
    elif conflict:
        out.update(status=PROBABLE, label="Exact catalogue number has conflicting specifications; the stock item was not applied.",
                   suggestions=[{"code": c["code"], "description": c["description"], "why": c["label"]} for c in conflict])
    elif alias:
        c = alias[0]
        out.update(status=PROBABLE, label="Approved equivalent / learned alias in stock: " + "; ".join(c["basis"]), description=c["description"],
                   manufacturer=c.get("manufacturer") or "", source="stock (via approved equivalence)")
        chosen = c
    hist = history.lookup(db, cat, customer=customer, today=today) if cat else {"invoiced": [], "quoted": [], "notes": []}
    if out["status"] == NOT_FOUND and cat:
        inv = [h for h in hist["invoiced"] if not h["is_return"]]
        if inv:
            prod = _invoice_product(db, cat)
            out.update(status=VERIFIED, label=f"Verified from sales history: invoiced {len(inv)} time(s), last {inv[0]['date']}",
                       description=prod, source=f"invoice {inv[0]['invoice_no']}")
        elif hist["quoted"]:
            out.update(status=PROBABLE, label=f"Quoted before ({len(hist['quoted'])} time(s), last {hist['quoted'][0]['date']}) but never invoiced: not a verified sale",
                       source=f"quotation {hist['quoted'][0]['quote_no']}")
        else:
            variants = _loose_variants(db, cat)
            if variants:
                out.update(status=PROBABLE, label="Similar catalogue number in stock (punctuation differs): " + ", ".join(v["sku"] for v in variants[:3]) + " - confirm it is the same item",
                           suggestions=[{"code": v["sku"], "description": v["description"], "manufacturer": v["manufacturer"]} for v in variants[:3]])
    if out["status"] == NOT_FOUND:
        sug = [c for c in rec["candidates"] if not c["exact"]][:3]
        if sug:
            out.update(status=SUGGESTION, label="Not verified. Description-based stock suggestions only (check before use).",
                       suggestions=[{"code": c["code"], "description": c["description"], "manufacturer": c.get("manufacturer"), "why": "; ".join(c["basis"]),
                                     "tier": c["tier"]} for c in sug])
        else:
            out["label"] = "Not found in local stock, sales or quotation history. The line keeps exactly what the RFQ states."
    out["candidate"] = chosen
    out["evidence"] = hist.get("notes", [])
    # price evidence (proposal only)
    try:
        if chosen:
            ev = priceintel.collect(db, item, chosen, customer=customer, today=today, policy=policy)
            prop = priceintel.propose_price(ev, priceintel.verified_cost_from(ev), policy=policy)
        elif cat:
            from .pricing import suggest_price
            prop = suggest_price({}, hist, policy or load_policy(), today=today)
        else:
            prop = None
        if prop:
            out["price"] = {"suggested": str(prop["suggested_unit_price"]) if prop.get("suggested_unit_price") is not None else "",
                            "basis": prop.get("basis", []), "margin": prop.get("margin", ""), "approval_required": True}
    except Exception as exc:                 # price evidence must never block identification
        out["price"] = {"suggested": "", "basis": [f"price evidence unavailable: {exc}"], "approval_required": True}
    return out


def _invoice_product(db, code):
    r = db.execute("SELECT t.product FROM invoice_history t JOIN import_batches b ON b.id=t.batch_id WHERE b.status='committed' AND LOWER(t.code)=? "
                   "AND t.product IS NOT NULL ORDER BY t.invoice_date DESC LIMIT 1", (code.casefold(),)).fetchone()
    return r[0] if r else ""


def _loose_variants(db, code):
    b = matching.latest_stock_batch(db)
    if b is None:
        return []
    k = re.sub(r"[^a-z0-9]", "", code.casefold())
    if len(k) < 4:
        return []
    return [r for r in db.execute("SELECT sku, description, manufacturer FROM stock_items WHERE batch_id=?", (b["id"],))
            if r["sku"] and re.sub(r"[^a-z0-9]", "", r["sku"].casefold()) == k and r["sku"].casefold() != code.casefold()]


def auto_identify(job, db, actor="QuoteMaster (automatic, pending your review)", customer=None, today=None):
    """Identify every line of a NEW job. VERIFIED stock matches are applied like the operator's 'Use this stock item'
    (code, make, stock reference, cost record; NEVER the price). Everything else is only recorded for review.
    Returns a summary {status: count}."""
    from .workflow import audit
    customer = customer or job.get("meta", {}).get("customer")
    summary = {}
    for it in job.get("items", []):
        res = identify(db, it, customer=customer, today=today)
        summary[res["status"]] = summary.get(res["status"], 0) + 1
        cand = res.pop("candidate", None)
        if res["status"] == VERIFIED and cand is not None:
            keep_title = it.get("rfq_title") or ""
            recommend.apply_candidate(job, it["row_id"], cand, actor, recommend.requirement_specs(it)[0])
            # the customer's own wording stays the line title; otherwise the stock description exactly as recorded
            it["title"] = keep_title or res["description"] or it.get("title", "")
        elif res["status"] == VERIFIED and res["description"] and not it.get("title"):
            it["title"] = res["description"]
        if not it.get("title"):
            it["title"] = " ".join(x for x in (it.get("make"), it.get("catalog")) if x).strip()
            res["description_source"] = "catalogue number only (the RFQ gives no description)"
        it["identification"] = res
        if res.get("price") and res["price"].get("suggested"):
            it["price_suggestion"] = res["price"]
        audit(job, actor, "auto_identify", {"row": it["row_id"], "status": res["status"], "source": res.get("source", "")})
    return summary


def accept_suggested_prices(job, actor, row_ids=None, reason="accepted suggested price in workspace"):
    """Operator action: copy each line's price_suggestion into its price (logged per line). Lines without a suggestion
    or with a price already entered are left alone. Returns the row_ids changed."""
    from .workflow import record_price_edit
    done = []
    for it in job.get("items", []):
        if row_ids is not None and it["row_id"] not in row_ids:
            continue
        s = (it.get("price_suggestion") or {}).get("suggested")
        if s and not str(it.get("price", "")).strip():
            record_price_edit(job, it["row_id"], s, actor, reason)
            it["status"] = "priced"
            done.append(it["row_id"])
    return done
