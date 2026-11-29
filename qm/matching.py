"""Stock-first candidate ranking. Deterministic. Every candidate carries its provenance and the exact
reason for its rank. Nothing is invented: if no stock snapshot exists the result says so."""
import re
from decimal import Decimal

from . import uom

NO_STOCK_MSG = "No verified stock data - stock-first recommendations are unavailable (import a dated stock snapshot)."
_CODE = re.compile(r"[A-Za-z0-9][A-Za-z0-9./\-]{2,}")


def _fold(s):
    return (s or "").strip().casefold()


def _loose(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").casefold())


def extract_codes(item):
    """Candidate probe strings from the item (offered catalogue + RFQ text). Probes only: a code counts
    as a candidate ONLY if it exactly matches a record in the database."""
    seen, out = set(), []
    for explicit in (item.get("rfq_catalog"), item.get("catalog")):        # a catalogue number typed on its own line is probed verbatim (it may contain spaces)
        e = re.sub(r"\s+", " ", str(explicit or "")).strip()
        if e and any(ch.isdigit() for ch in e) and _fold(e) not in seen:
            seen.add(_fold(e))
            out.append(e)
    for src in (item.get("catalog", ""), item.get("rfq_catalog", ""), item.get("rfq_title", ""), item.get("rfq_spec", ""), item.get("title", "")):
        for tok in _CODE.findall(src or ""):
            tok = tok.strip(".-/")
            variants = [tok]
            parts = tok.split("-")
            # a word glued to a code by a hyphen ('STRIPS-AB-0266') also yields the code itself ('AB-0266'): a probe only,
            # it counts only if it matches a catalogue number exactly
            if len(parts) > 2 and parts[0].isalpha() and len(parts[0]) > 3:
                variants.append("-".join(parts[1:]))
            for v in variants:
                if any(ch.isdigit() for ch in v) and _fold(v) not in seen:
                    seen.add(_fold(v))
                    out.append(v)
    return out


def latest_stock_batch(db):
    return db.execute("SELECT * FROM import_batches WHERE kind='stock' AND status='committed' "
                      "ORDER BY snapshot_asof DESC, id DESC LIMIT 1").fetchone()


def _approved_alias(db, code):
    return db.execute("SELECT * FROM equivalences WHERE status='approved' AND LOWER(rfq_code)=?", (_fold(code),)).fetchall()


def _active_rule_aliases(db, code):
    out = []
    try:
        for r in db.execute("SELECT id,payload_json FROM rules WHERE status='active' AND rule_type='code_alias'"):
            import json
            p = json.loads(r["payload_json"])
            if _fold(p.get("from")) == _fold(code):
                out.append((r["id"], p["to"]))
    except Exception:
        pass
    return out


def _stock_rows(db, batch_id, code, loose=False):
    if loose:
        return [r for r in db.execute("SELECT * FROM stock_items WHERE batch_id=?", (batch_id,))
                if _loose(r["sku"]) == _loose(code) and _fold(r["sku"]) != _fold(code)]
    return db.execute("SELECT * FROM stock_items WHERE batch_id=? AND LOWER(sku)=?", (batch_id, _fold(code))).fetchall()


def _evaluate_stock(row, item, need):
    """Sufficiency, pack and provenance for one stock row."""
    atp = Decimal(row["atp"]) if row["atp"] not in (None, "") else None
    reasons, pack_ok = [], True
    req_pack = uom.pack_size(" ".join([item.get("rfq_spec", ""), item.get("rfq_title", "")]))
    if row["pack_size"] is None:
        reasons.append("stock pack size unknown: confirm before quoting")
        pack_ok = None
    elif req_pack and req_pack != int(row["pack_size"]):
        reasons.append(f"PACK MISMATCH: RFQ states {req_pack} per pack, stock holds {row['pack_size']} per pack")
        pack_ok = False
    if atp is None:
        suff = None
        reasons.append("available-to-promise unknown (reserved stock not supplied)")
    elif need is None:
        suff = None
        reasons.append("requested quantity unknown")
    else:
        rk, sk = uom.unit_kind(item.get("rfq_uom") or item.get("uom")), uom.unit_kind(row["uom"])
        if row["uom"] and rk != sk:
            suff = None
            reasons.append(f"unit differs (requested {item.get('rfq_uom') or item.get('uom')}, stock {row['uom']}): no silent conversion")
        else:
            suff = atp >= need
            reasons.append(f"ATP {atp} vs required {need}: {'sufficient' if suff else 'INSUFFICIENT'}")
    return {"atp": atp, "on_hand": row["qty_on_hand"], "reserved": row["qty_reserved"], "sufficient": suff,
            "pack_ok": pack_ok, "reasons": reasons}


def rank(db, item):
    """Ranked candidates for one RFQ item. Tiers: 1 exact code, in stock, sufficient, pack compatible;
    2 approved equivalent code in stock and sufficient; 3 exact/approved but not (sufficiently) in stock,
    or needing confirmation; 4 nothing found: external sourcing / research."""
    batch = latest_stock_batch(db)
    if batch is None:
        return {"stock_data": False, "snapshot": None, "message": NO_STOCK_MSG, "candidates": [], "probes": extract_codes(item)}
    try:
        need = Decimal(str(item.get("rfq_qty") or item.get("qty") or "")) if (item.get("rfq_qty") or item.get("qty")) else None
    except Exception:
        need = None
    cands, probes = [], extract_codes(item)
    for code in probes:
        paths = [(code, "exact manufacturer/catalogue code match", None, False)]
        for a in _approved_alias(db, code):
            paths.append((a["catalog_code"], f"approved equivalence #{a['id']} ({a['source'] or 'no source'}; approved by {a['approved_by']})", a["id"], True))
        for rid, to in _active_rule_aliases(db, code):
            paths.append((to, f"active learned rule #{rid}", rid, True))
        for sku, why, ref, is_alias in paths:
            for row in _stock_rows(db, batch["id"], sku):
                ev = _evaluate_stock(row, item, need)
                tier = 1 if not is_alias else 2
                if ev["sufficient"] is not True or ev["pack_ok"] is False:
                    tier = 3
                cands.append({"tier": tier, "code": row["sku"], "manufacturer": row["manufacturer"],
                              "description": row["description"], "warehouse": row["warehouse"], "batch_no": row["batch_no"],
                              "expiry": row["expiry"], "why": why, "evidence_ref": ref, **ev,
                              "snapshot_asof": batch["snapshot_asof"], "source": row["source_ref"],
                              "cost": {"landed_cost": row["landed_cost"], "last_cost": row["last_cost"],
                                       "currency": row["cost_currency"], "date": row["cost_date"]}})
            if not is_alias:
                for row in _stock_rows(db, batch["id"], sku, loose=True):
                    cands.append({"tier": 3, "code": row["sku"], "manufacturer": row["manufacturer"], "description": row["description"],
                                  "warehouse": row["warehouse"], "batch_no": row["batch_no"], "expiry": row["expiry"],
                                  "why": f"FORMAT VARIANT of {sku}: punctuation differs; a human must confirm it is the same item",
                                  "evidence_ref": None, "atp": row["atp"], "sufficient": None, "pack_ok": None,
                                  "reasons": ["not an exact code match"], "snapshot_asof": batch["snapshot_asof"],
                                  "source": row["source_ref"], "cost": {}})
    cands.sort(key=lambda c: (c["tier"], -(Decimal(str(c["atp"])) if c.get("atp") not in (None, "") else Decimal(-1))))
    msg = ("%d candidate(s) from stock snapshot as of %s." % (len(cands), batch["snapshot_asof"])
           if cands else "No stocked candidate found in the snapshot as of %s: external sourcing / research needed (tier 4)." % batch["snapshot_asof"])
    return {"stock_data": True, "snapshot": batch["snapshot_asof"], "batch_id": batch["id"], "message": msg,
            "candidates": cands, "probes": probes}


def cost_from_candidate(c):
    """Convert a stock candidate's cost block to a job item `cost` record. Verified only when a landed cost
    is supplied in AED; a bare last-cost never counts as landed cost."""
    k = c.get("cost") or {}
    if k.get("landed_cost") not in (None, "") and (k.get("currency") or "").upper() == "AED":
        return {"landed_cost": k["landed_cost"], "currency": "AED", "verified": True,
                "source": c.get("source"), "as_of": k.get("date") or c.get("snapshot_asof")}
    return {"landed_cost": k.get("landed_cost") or "", "currency": k.get("currency") or "", "verified": False,
            "source": c.get("source"), "note": "landed cost not supplied in AED; last_cost=%s" % (k.get("last_cost"),)}
