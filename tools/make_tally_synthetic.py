"""Deterministic SYNTHETIC Tally-style workbooks for development and tests. No real MILAB data is used or embedded.

The structure mimics what the 2.2 audit describes (title banners, headers on rows 3-4, a sheet whose name ends in
spaces, embedded Total / Grand Total rows, blank UOM / rates, negative stock, rows without catalogue codes, derived
churn reports). The MONEY TOTALS are calibrated to the audit's documented figures so the reconciliation code can be
tested end-to-end on arithmetic the audit published. Passing that test proves the CODE reproduces the arithmetic; it
does not prove the real workbooks reconcile.

Usage:  python tools/make_tally_synthetic.py OUTDIR [--scale 0.05]     (scale 1.0 = the audit's full row counts)"""
import argparse
import random
import sys
from datetime import date, timedelta
from decimal import Decimal as D
from pathlib import Path

C = D("0.01")
YEAR_TOTALS = {2023: D("26852500.34"), 2024: D("32694413.08"), 2025: D("33197492.55"), 2026: D("29277102.80")}
INV_2026_THRU_30OCT = D("24658836.75")
MI_SALES, MI_COST = D("22600820.14"), D("15048747.79")
INV_MOVEMENT_VALUE, STOCK_LIST_VALUE = D("5373677.43"), D("7230130.59")
PO_TOTAL, PO_NONPOS_AMT = D("8952850.38"), D("2443640.91")
AR_NET, AR_DUE, AR_NOTDUE = D("9132273.95"), D("4490127.13"), D("4642146.82")
SNAP_CUTOFF_MI = date(2026, 10, 30)
LAST_INVOICE = date(2026, 11, 25)
BRANDS = ["AZLON", "DWK DURAN", "GILSON", "CORNING", "NALGENE", "BENCHMARK", "CELLTREAT", "VWR", "SARSTEDT", "KARTELL", "THERMO", "EPPENDORF"]


def q(x):
    return D(x).quantize(C)


def build(scale=0.05, seed=2026):
    rnd = random.Random(seed)
    ds = {}
    n_cust = max(25, int(727 * scale))
    customers = [f"SYNTHETIC LAB {i:03d} LLC" for i in range(1, n_cust + 1)]
    ds["customers"] = customers

    # ---------------- inventory movement (catalogue + descriptions)
    items = []

    def add(code, desc, uom, closing, rate_value=None, last_sale=None, alt=""):
        items.append({"pid": f"P{len(items) + 1:06d}", "code": code, "alt": alt, "desc": desc, "uom": uom, "closing": D(closing), "value": rate_value, "last": last_sale})

    # deterministic acceptance-scenario stock (five-line RFQ)
    add("DUR-1812-8", "REAGENT BOTTLE 500ML GL45 BOROSILICATE CLEAR DWK DURAN", "PCS", 40)
    add("TIP-1000F-96", "PIPETTE TIPS 1000UL FILTER STERILE RACKED 96 TIPS/RACK GILSON", "PACK", 25)
    add("CT-50PP-S", "CENTRIFUGE TUBE 50ML PP STERILE CONICAL BASE CELLTREAT", "PCS", 500)
    add("0045-12", "GLOVES NITRILE POWDER FREE SIZE M 100/BOX BENCHMARK", "BOX", 60)
    add("BWP0500P", "WASH BOTTLE 500ML PP NARROW NECK AZLON", "PCS", 100)             # the PP wash bottle (NOT LDPE)
    add("BWL0250N", "WASH BOTTLE 250ML LDPE NARROW NECK AZLON", "PCS", 80)            # right material, wrong capacity
    add("GL-500-NS", "CENTRIFUGE TUBE 50ML PP NON STERILE CONICAL BASE", "PCS", 300)  # sterility conflict
    add("NEG-0001", "REAGENT BOTTLE 1000ML GL45 BOROSILICATE CLEAR", "PCS", -3)       # negative stock
    add("", "BOTTLE, SAMPLING, WIDE NECK HDPE 1000ML (NO CODE IN LEDGER)", "PCS", 12)  # no catalogue code
    add("DUP-001", "BEAKER 250ML GLASS LOW FORM", "PCS", 5)
    add("DUP-001", "BEAKER 600ML GLASS LOW FORM", "PCS", 7)                           # repeated Cat No 2, different product
    kinds = [("WASH BOTTLE {c}ML {m} NARROW NECK {b}", [100, 250, 500, 1000], ["LDPE", "PP"], "PCS", "BW{m}{c:04d}"),
             ("REAGENT BOTTLE {c}ML GL45 BOROSILICATE {b}", [100, 250, 500, 1000, 2000], [""], "PCS", "RB{c:04d}"),
             ("PIPETTE TIPS {c}UL {f} STERILE RACKED 96 TIPS/RACK {b}", [10, 200, 300, 1000], ["FILTER", ""], "PACK", "TP{c:04d}{f}"),
             ("CENTRIFUGE TUBE {c}ML PP {s} CONICAL {b}", [15, 50], ["STERILE", "NON STERILE"], "PCS", "CT{c}{s}"),
             ("GLOVES NITRILE POWDER FREE SIZE {z} 100/BOX {b}", [0], ["S", "M", "L", "XL"], "BOX", "GL{z}"),
             ("BEAKER {c}ML GLASS LOW FORM {b}", [50, 100, 250, 500, 1000], [""], "PCS", "BK{c:04d}"),
             ("PETRI DISH 90MM PS STERILE {b} PACK OF {c}", [10, 20, 500], [""], "PACK", "PD{c}")]
    target_items = max(60, int(18424 * scale))
    seen_codes = {i["code"] for i in items}
    while len(items) < target_items:
        tpl, caps, vars_, uom, codef = rnd.choice(kinds)
        c, v, b = rnd.choice(caps), rnd.choice(vars_), rnd.choice(BRANDS)
        desc = tpl.format(c=c, m=v, f=v, s=v, z=v, b=b)
        code = codef.format(c=c, m=("L" if v == "LDPE" else "P"), f=("F" if v == "FILTER" else "N"), s=("S" if v == "STERILE" else "N"), z=v)
        code = f"{code}-{rnd.randint(1, 99999):05d}"
        if code in seen_codes:
            continue
        seen_codes.add(code)
        add(code, desc, uom, rnd.choice([0, 0, 0, 3, 8, 20, 55, 140, 400]))
    ds["inventory"] = items

    # closing values calibrated to the audit's closing book value
    pos = [i for i in items if i["closing"] > 0]
    weights = [D(rnd.randint(100, 900)) for _ in pos]
    wsum = sum(weights)
    vals = [q(INV_MOVEMENT_VALUE * D("0.97") * w / wsum) for w in weights]
    vals[-1] += INV_MOVEMENT_VALUE - sum(vals)
    for it, v in zip(pos, vals):
        it["value"] = v
    for it in items:
        if it["value"] is None:
            it["value"] = D("0.00")
    ds["inventory_value_total"] = sum((i["value"] for i in items), D(0))
    # stock-list control snapshot (distinct valuation, no catalogue codes)
    ctrl = [{"name": i["desc"].title(), "uom": i["uom"], "qty": i["closing"] + rnd.choice([0, 0, 1, 2]), "value": None} for i in items if i["closing"] > 0]
    ctrl += [{"name": f"SYNTHETIC CONTROL-ONLY ITEM {n:04d}", "uom": "PCS", "qty": D(rnd.randint(1, 20)), "value": None} for n in range(max(20, int(2773 * scale) - len(ctrl)))]
    w2 = [D(rnd.randint(50, 800)) for _ in ctrl]
    s2 = sum(w2)
    v2 = [q(STOCK_LIST_VALUE * D("0.97") * w / s2) for w in w2]
    v2[-1] += STOCK_LIST_VALUE - sum(v2)
    for c, v in zip(ctrl, v2):
        c["value"] = v
        c["rate"] = q(v / c["qty"]) if c["qty"] else D(0)
    ds["control"] = ctrl

    # ---------------- invoice lines
    total_lines = max(300, int(25593 * scale))
    year_share = {y: float(t) for y, t in YEAR_TOTALS.items()}
    tsum = sum(year_share.values())
    lines = []
    products = [i["desc"] for i in items if i["code"]] + [f"SYNTHETIC PRODUCT {n:04d}" for n in range(60)]
    scen_prod = {  # scenario history with known prices (descriptions deliberately differ from the stock wording)
        "LDPE WASH BOTTLE 500 ML NARROW NECK AZLON": ("PCS", [("2025-03-12", "SYNTHETIC LAB 001 LLC", D("9.50"), 24), ("2026-02-02", "SYNTHETIC LAB 004 LLC", D("10.20"), 30)]),
        "BOROSILICATE REAGENT BOTTLE 500ML GL45 DWK DURAN": ("PCS", [("2026-01-15", "SYNTHETIC LAB 001 LLC", D("38.00"), 20), ("2025-06-09", "SYNTHETIC LAB 002 LLC", D("36.50"), 12)]),
        "CENTRIFUGE TUBES 50ML PP STERILE CELLTREAT": ("PCS", [("2026-05-20", "SYNTHETIC LAB 003 LLC", D("1.35"), 400)]),
        "NITRILE GLOVES POWDER FREE M BENCHMARK": ("BOX", [("2026-04-02", "SYNTHETIC LAB 001 LLC", D("21.00"), 40), ("2024-08-14", "SYNTHETIC LAB 005 LLC", D("19.00"), 100)]),
        "FILTER TIPS 1000UL STERILE GILSON RACK 96": ("", [("2026-03-03", "SYNTHETIC LAB 002 LLC", D("32.00"), 10)]),
    }
    vno = 0
    inv_year_lines = {}
    for y in sorted(YEAR_TOTALS):
        n = max(40, int(total_lines * year_share[y] / tsum))
        end = LAST_INVOICE if y == 2026 else date(y, 12, 31)
        span = (end - date(y, 1, 1)).days
        group_lines = []
        left = n
        while left > 0:
            k = min(left, rnd.choice([1, 1, 2, 2, 3, 4, 6]))
            d0 = date(y, 1, 1) + timedelta(days=rnd.randint(0, span))
            vno += 1
            cust = rnd.choice(customers)
            vt = "Credit Note" if rnd.random() < 0.012 else "Sales"
            for _ in range(k):
                prod = rnd.choice(products)
                up = rnd.random()
                uom = "" if rnd.random() < 0.418 else rnd.choice(["PCS", "BOX", "PACK", "EA", "NOS"])
                group_lines.append({"date": d0, "customer": cust, "lpo": f"LPO{rnd.randint(1000, 99999)}" if rnd.random() < 0.6 else "", "vt": vt,
                                    "vno": f"SYN-{y}-{vno:06d}", "item": prod, "uom": uom, "qty": D(rnd.choice([1, 2, 5, 10, 20, 50, 100])),
                                    "w": D(rnd.randint(50, 1000)), "year": y, "brand": rnd.choice(BRANDS)})
            left -= k
        inv_year_lines[y] = group_lines
    # scenario lines live in 2025/2026 vouchers with exact prices
    for prod, (u, hist) in scen_prod.items():
        for dt, cust, rate, qty in hist:
            vno += 1
            d0 = date.fromisoformat(dt)
            inv_year_lines[d0.year].append({"date": d0, "customer": cust, "lpo": "", "vt": "Sales", "vno": f"SYN-{d0.year}-{vno:06d}", "item": prod, "uom": u,
                                             "qty": D(qty), "w": None, "rate": rate, "year": d0.year, "brand": "AZLON"})
    # calibrate each segment to the audit totals
    def calibrate(group, target):
        fixed = [g for g in group if g.get("w") is None]
        free = [g for g in group if g.get("w") is not None]
        fixed_sum = sum((g["qty"] * g["rate"] for g in fixed), D(0))
        wsum_ = sum(g["w"] for g in free)
        budget = target - fixed_sum
        for g in free:
            g["value"] = q(budget * D("0.96") * g["w"] / wsum_)
            if g["vt"] == "Credit Note":
                g["value"] = -g["value"] / 8
            g["rate"] = q(abs(g["value"]) / g["qty"]) if g["qty"] else D(0)
            g["value"] = (g["rate"] * g["qty"]) * (-1 if g["value"] < 0 else 1)
        for g in fixed:
            g["value"] = q(g["qty"] * g["rate"])
        last = free[-1]
        rest = sum((g["value"] for g in group if g is not last), D(0))
        val = q(target - rest)
        assert val > 0, "calibration needs a positive closing line"
        last["qty"], last["uom"], last["rate"], last["value"], last["vt"] = D(1), "PCS", val, val, "Sales"
        assert sum((g["value"] for g in group), D(0)) == target
    for y in (2023, 2024, 2025):
        calibrate(inv_year_lines[y], YEAR_TOTALS[y])
    g26 = inv_year_lines[2026]
    early = [g for g in g26 if g["date"] <= SNAP_CUTOFF_MI]
    late = [g for g in g26 if g["date"] > SNAP_CUTOFF_MI]
    if len(late) < 10:   # make sure there are November lines
        for g in rnd.sample(early, 12):
            g["date"] = date(2026, 11, rnd.randint(1, 25))
        early = [g for g in g26 if g["date"] <= SNAP_CUTOFF_MI]
        late = [g for g in g26 if g["date"] > SNAP_CUTOFF_MI]
    # vouchers must not straddle the cut-off: move whole vouchers
    late_v = {g["vno"] for g in late}
    for g in g26:
        if g["vno"] in late_v and g["date"] <= SNAP_CUTOFF_MI:
            g["date"] = date(2026, 11, 20)
        if g["vno"] not in late_v and g["date"] > SNAP_CUTOFF_MI:
            g["date"] = date(2026, 10, 15)
    early = [g for g in g26 if g["date"] <= SNAP_CUTOFF_MI]
    late = [g for g in g26 if g["date"] > SNAP_CUTOFF_MI]
    # the exact scenario lines are all dated before 30 Oct; keep them in `early`
    calibrate(early, INV_2026_THRU_30OCT)
    calibrate(late, YEAR_TOTALS[2026] - INV_2026_THRU_30OCT)
    lines = [g for y in sorted(inv_year_lines) for g in inv_year_lines[y]]
    lines.sort(key=lambda g: (g["date"], g["vno"]))
    # blank rates on ~3% (value stays), a repeated identical line pair
    pop = [x for x in lines if x["item"].startswith("SYNTHETIC")] or lines
    for g in rnd.sample(pop, min(len(pop), max(2, int(0.03 * len(lines))))):
        g["rate_blank"] = True
    ds["invoices"] = lines

    # ---------------- sales MI (voucher-level), calibrated
    early_v = {}
    for g in lines:
        if date(2026, 1, 2) <= g["date"] <= SNAP_CUTOFF_MI:
            early_v.setdefault(g["vno"], {"date": g["date"], "customer": g["customer"], "value": D(0), "brand": g["brand"], "item": g["item"]})["value"] += g["value"]
    vouchers = list(early_v.items())
    rnd.shuffle(vouchers)
    only_inv, matched, d_sum = [], [], D(0)
    for vno_, v in vouchers:
        if d_sum < D("1300000") and v["value"] > 0 and len(only_inv) < max(3, len(vouchers) // 40):
            only_inv.append((vno_, v))
            d_sum += v["value"]
        else:
            matched.append((vno_, v))
    mi = []
    for vno_, v in matched:
        mi.append({"date": v["date"], "vno": vno_, "customer": v["customer"], "item": v["item"], "net": v["value"]})
    mi_only = {"date": date(2026, 6, 30), "vno": "SYN-JV-0001", "customer": customers[0], "item": "MANUAL ADJUSTMENT", "net": D("150000.00")}
    mi.append(mi_only)
    for r in rnd.sample(mi[:-1], min(30, len(mi) - 1)):
        r["net"] = q(r["net"] * D("0.985"))
    adj = MI_SALES - sum((r["net"] for r in mi), D(0))
    big = max((r for r in mi[:-1]), key=lambda r: r["net"])
    big["net"] += adj
    assert sum((r["net"] for r in mi), D(0)) == MI_SALES
    costs = [q(r["net"] * D(rnd.choice(["0.60", "0.68", "0.74", "0.55", "0.70"]))) for r in mi]
    costs[-1] += MI_COST - sum(costs)
    for r, c in zip(mi, costs):
        r["cost"] = c
        r["gp"] = r["net"] - c
    ds["mi"] = mi
    ds["mi_only_invoice_vouchers"] = [v for v, _ in only_inv]

    # ---------------- roll-ups: derived from invoice lines
    cust_year, sup_year = {}, {}
    for g in lines:
        cust_year[(g["customer"], g["year"])] = cust_year.get((g["customer"], g["year"]), D(0)) + g["value"]
        sup_year[(g["brand"], g["year"])] = sup_year.get((g["brand"], g["year"]), D(0)) + g["value"]
    ds["cust_year"], ds["sup_year"] = cust_year, sup_year

    # ---------------- pending POs
    n_po = max(60, int(1128 * scale))
    n_zero = max(6, int(273 * scale))
    pos_lines = []
    nonpos_amt_lines = []
    for i in range(n_po):
        pos_lines.append({"date": date(2026, rnd.randint(1, 10), rnd.randint(1, 28)), "po": f"SYN-PO-{i + 1:05d}", "party": rnd.choice(customers), "item": rnd.choice(products),
                          "uom": rnd.choice(["PCS", "BOX", "PACK"]), "ordered": D(rnd.choice([5, 10, 20, 50])), "pending": D(rnd.choice([5, 10, 20, 50])), "rate": D("0.00"), "amount": D(0)})
    zeros = pos_lines[:n_zero]
    for z in zeros:
        z["pending"] = D(0)
    pos_lines[n_zero]["pending"] = D(-2)
    nonpos = zeros + [pos_lines[n_zero]]
    k = max(3, len(nonpos) // 2)
    nz_w = [D(rnd.randint(10, 100)) for _ in range(k)]
    nz_vals = [q(PO_NONPOS_AMT * w / sum(nz_w)) for w in nz_w]
    nz_vals[-1] += PO_NONPOS_AMT - sum(nz_vals)
    for z, v in zip(nonpos[:k], nz_vals):
        z["amount"] = v
    live = pos_lines[n_zero + 1:]
    lw = [D(rnd.randint(10, 100)) for _ in live]
    lv = [q((PO_TOTAL - PO_NONPOS_AMT) * w / sum(lw)) for w in lw]
    lv[-1] += (PO_TOTAL - PO_NONPOS_AMT) - sum(lv)
    for l, v in zip(live, lv):
        l["amount"] = v
        l["rate"] = q(v / l["pending"])
    ds["po"] = pos_lines

    # ---------------- AR
    n_ar = max(15, int(167 * scale))
    ar_c = customers[:n_ar]
    w3 = [D(rnd.randint(5, 100)) for _ in ar_c]
    due = [q(AR_DUE * D("1.1") * w / sum(w3)) for w in w3]
    due[0] = -abs(q(due[0] / 20))          # credits exist
    due[-1] += AR_DUE - sum(due)
    nd = [q(AR_NOTDUE * D("0.9") * w / sum(w3)) for w in w3]
    nd[-1] += AR_NOTDUE - sum(nd)
    ds["ar"] = [{"customer": c, "due": a, "notdue": b, "net": a + b} for c, a, b in zip(ar_c, due, nd)]
    assert sum((r["net"] for r in ds["ar"]), D(0)) == AR_NET

    # ---------------- ledger customers and lead sites
    n_led = max(40, int(1426 * scale))
    led = []
    for i in range(n_led):
        nm = customers[i] if i < len(customers) else f"SYNTHETIC LEDGER {i:04d} FZE"
        trn = f"{rnd.randint(10 ** 14, 10 ** 15 - 1)}" if i % 17 else "12345"
        led.append({"name": nm, "address": f"PO Box {rnd.randint(100, 99999)}, Dubai", "phone": f"+9715{rnd.randint(10000000, 99999999)}", "email": f"purchasing{i}@example.invalid", "trn": trn})
    ds["ledger"] = led
    n_site = max(30, int(1066 * scale))
    ds["sites"] = [{"site": f"SYNTHETIC SITE {i:04d}", "group": f"SYNTHETIC GROUP {i // 3:03d}", "emirate": rnd.choice(["Dubai", "Abu Dhabi", "Sharjah"]),
                    "city": rnd.choice(["Dubai", "Abu Dhabi", "Al Ain", "Sharjah"]), "tech": rnd.choice(["IVF", "Molecular", "Microbiology", "QC"]), "ledger": ""} for i in range(n_site)]
    return ds


# ---------------------------------------------------------------- workbook writers
def write_all(out, ds):
    import openpyxl
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)

    def book(name, sheets):
        wb = openpyxl.Workbook()
        wb.remove(wb.active)
        for sheet, rows in sheets:
            ws = wb.create_sheet(sheet)
            for r in rows:
                ws.append(r)
        wb.save(out / name)
        return out / name

    f = lambda d: float(d)
    inv = ds["inventory"]
    inv_rows = [["SYNTHETIC TRADING LLC", None, None], ["Item Wise Inventory Movement (SYNTHETIC)", None], [],
                ["Product ID", "Cat No 2", "Cat No 1", "Description", "UOM", "Opening Quantity", "Inward Quantity", "Outward Quantity", "Closing Quantity",
                 "Closing Value", "Last Purchase Date", "Last Sale Date", "Last Sale Rate", "Last Sale Customer"]]
    for i in inv:
        if i["closing"] >= 0:
            out_q = D(1)
            opening = min(D(2), i["closing"] + out_q)
            in_q = i["closing"] - opening + out_q
        else:
            opening, in_q, out_q = D(0), D(0), -i["closing"]
        inv_rows.append([i["pid"], i["code"] or None, i["alt"] or None, i["desc"], i["uom"], f(opening), f(in_q), f(out_q), f(i["closing"]), f(i["value"]),
                         date(2026, 5, 1), date(2026, 9, 9) if i["closing"] > 0 else None, 12.5 if i["closing"] > 0 else None, "SYNTHETIC LAB 001 LLC" if i["closing"] > 0 else None])
    inv_rows.append(["Total", None, None, None, None, None, None, None, f(sum((i["closing"] for i in inv), D(0))), f(ds["inventory_value_total"])])
    book("SYN_Item_Wise_Inventory_Movement.xlsx", [("Summary", [["Cover sheet - the data is on the 'Export  ' sheet"]]), ("Export  ", inv_rows)])

    rows = [["SYNTHETIC TRADING LLC"], ["Item Wise Sales (SYNTHETIC)"], ["1-Jan-2023 to 25-Nov-2026"],
            ["Date", "Customer", "LPO No.", "Voucher Type", "Voucher No.", "Item", "Quantity", "UOM", "Rate", "Sales Value", "Level 1", "Year", "Month", "Sales Name", "Division"]]
    tot = D(0)
    for g in ds["invoices"]:
        rate = None if g.get("rate_blank") else f(g["rate"])
        rows.append([g["date"], g["customer"], g["lpo"] or None, g["vt"], g["vno"], g["item"], f(g["qty"]), g["uom"] or None, rate, f(g["value"]), "Consumables",
                     g["year"], g["date"].strftime("%b"), "SYNTHETIC REP", "LAB"])
        tot += g["value"]
    rows.append([None, None, None, None, None, "Total", None, None, None, f(tot)])
    book("SYN_Item_Wise_Sales_Data.xlsx", [("Invoice Items", rows)])

    ctrl_rows = [["SYNTHETIC TRADING LLC"], ["Stock Group Summary (SYNTHETIC) as on 31-Oct-2026"], [], ["Particulars", "Quantity", "Rate", "Value"]]
    for c in ds["control"]:
        ctrl_rows.append([c["name"], f(c["qty"]), f(c["rate"]), f(c["value"])])
    ctrl_rows.append(["Grand Total", None, None, f(sum((c["value"] for c in ds["control"]), D(0)))])
    book("SYN_Stock_List_Oct2026.xlsx", [("Stock Group Summary", ctrl_rows)])

    mi_rows = [["SYNTHETIC TRADING LLC"], ["Sales 2026 YTD (SYNTHETIC)"], [], ["Date", "Voucher No.", "Customer", "Item", "Net Sales", "Cost", "Gross Profit"]]
    for r in ds["mi"]:
        mi_rows.append([r["date"], r["vno"], r["customer"], r["item"], f(r["net"]), f(r["cost"]), f(r["gp"])])
    mi_rows.append(["Total", None, None, None, f(sum((r["net"] for r in ds["mi"]), D(0))), f(sum((r["cost"] for r in ds["mi"]), D(0))), f(sum((r["gp"] for r in ds["mi"]), D(0)))])
    book("SYN_Sales_2026_YTD_MI.xlsx", [("Sales YTD 2026", mi_rows)])

    def rollup(name, sheet, key_index, data, label):
        names = sorted({k[0] for k in data})
        rr = [["SYNTHETIC TRADING LLC"], [f"{label} (SYNTHETIC)"], ["Particulars", 2023, 2024, 2025, 2026, "Total"]]
        col_tot = {y: D(0) for y in YEAR_TOTALS}
        for n in names:
            vals = [data.get((n, y), D(0)) for y in sorted(YEAR_TOTALS)]
            for y, v in zip(sorted(YEAR_TOTALS), vals):
                col_tot[y] += v
            rr.append([n] + [f(v) for v in vals] + [f(sum(vals, D(0)))])
        rr.append(["Total"] + [f(col_tot[y]) for y in sorted(YEAR_TOTALS)] + [f(sum(col_tot.values(), D(0)))])
        book(name, [(sheet, rr)])
    rollup("SYN_By_Customer_Invoiced_Value_by_Year.xlsx", "By Customer", 0, ds["cust_year"], "Invoiced value by customer")
    rollup("SYN_By_Supplier_Invoiced_Value_by_Year.xlsx", "By Supplier", 0, ds["sup_year"], "Invoiced value by supplier (revenue attributed to supplier)")

    po_rows = [["SYNTHETIC TRADING LLC"], ["Pending Purchase Orders (SYNTHETIC)"], [], ["Date", "Order No.", "Party Name", "Item", "UOM", "Ordered", "Pending", "Rate", "Amount"]]
    for p in ds["po"]:
        po_rows.append([p["date"], p["po"], p["party"], p["item"], p["uom"], f(p["ordered"]), f(p["pending"]), f(p["rate"]), f(p["amount"])])
    po_rows.append(["Total", None, None, None, None, None, None, None, f(sum((p["amount"] for p in ds["po"]), D(0)))])
    book("SYN_Pending_POs.xlsx", [("Export", po_rows)])

    ar_rows = [["SYNTHETIC TRADING LLC"], ["Due Customer Payment Summary (SYNTHETIC)"], [], ["Customer", "Net Balance", "Due", "Not Due"]]
    for r in ds["ar"]:
        ar_rows.append([r["customer"], f(r["net"]), f(r["due"]), f(r["notdue"])])
    ar_rows.append(["Total", f(sum((r["net"] for r in ds["ar"]), D(0))), f(sum((r["due"] for r in ds["ar"]), D(0))), f(sum((r["notdue"] for r in ds["ar"]), D(0)))])
    book("SYN_Due_Customer_Payment_Summary.xlsx", [("Export", ar_rows), ("AR Summary", [["Derived dashboard (not imported)"], ["Top-10 due", 7620000.0]])])

    led_rows = [["Name", "Address", "Phone", "Email", "TRN"]] + [[l["name"], l["address"], l["phone"], l["email"], l["trn"]] for l in ds["ledger"]]
    book("SYN_Customer_List.xlsx", [("TMSD Address Book", led_rows)])
    site_rows = [["Site Name", "Group", "Emirate", "City", "Technology", "Tally Ledger Name"]] + [[s["site"], s["group"], s["emirate"], s["city"], s["tech"], None] for s in ds["sites"]]
    book("SYN_Customer_Database_Site_Master.xlsx", [("Site Master", site_rows)])
    book("SYN_Churned_Customers_Summary.xlsx", [("Summary", [["Customer", "Last Year", "Value"], [ds["customers"][0], 2024, 1000.0]])])
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--scale", type=float, default=0.05)
    a = ap.parse_args()
    ds = build(a.scale)
    print("written to", write_all(a.out, ds))
