"""Builds golden fixtures (fixtures/*.json) from the extracted text of the four user-supplied reference
quotations (tools/reference_dump.json, produced by tools/extract_reference.py). Re-run only if the
reference quotations change. Fixtures encode QUOTED data from those documents; they are not catalogue truth."""
import json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
dump = json.loads((ROOT / "tools" / "reference_dump.json").read_text(encoding="utf-8"))
MAKE = re.compile(r"^(Brand:|Make:|MAKE:|Proposed make:|Manufacturer specified:|Candidate:)", re.I)
flat = lambda c: "\n".join(x for x in c if x)


def parse_rows(sched):
    groups, items, cur = [], [], None
    for r in sched[1:]:
        if len(r) == 1:
            label = flat(r[0])
            cur = f"g{len(groups)+1}"
            groups.append({"key": cur, "label": label, "role": "alternative" if "ALTERNATIVE" in label.upper() else "main"})
            continue
        no, uom, qty, desc, cat, price, amount = r
        paras = [p for p in desc]
        it = {"id": flat(no), "uom": flat(uom), "qty": flat(qty).replace(",", ""), "title": paras[0], "make": "", "spec": "",
              "note": "", "catalog": "", "price": flat(price).replace(",", ""), "status": "priced", "offer_role": "main"}
        rest = paras[1:]
        if rest and MAKE.match(rest[0]):
            it["make"] = rest.pop(0)
        comps, spec, after, comp = [], [], [], None
        for line in rest:
            m = re.match(r"^(\d+) × (.+?)(?: \(([^)]+)\))?$", line)
            if m:
                comp = {"qty": m.group(1), "title": m.group(2), "catalog": m.group(3) or "", "spec": ""}
                comps.append(comp)
            elif comp is not None and line.startswith("MAKE:"):
                after.append("**" + line)
                comp = None
            elif comp is not None:
                comp["spec"] = (comp["spec"] + "\n" + line).strip()
            elif line.strip():
                spec.append(line)
        it["spec"], it["spec_after"] = "\n".join(spec), "\n".join(after)
        if comps:
            it["components"] = comps
        cats = [c for c in cat if c]
        it["catalogs"] = cats if len(cats) > 1 else []
        it["catalog"] = cats[0] if len(cats) == 1 else ""
        if cur:
            it["group"] = cur
        if it["id"] == "ALT" or (cur and groups[-1]["role"] == "alternative"):
            it["offer_role"], it["display_no"] = "alternative", "ALT"
            it["id"] = "1"
        m = re.search(r"Equivalent to (.+?)\.?$", it["spec"], re.M)
        if m:   # keep the REQUESTED product separately from the proposed one; the claim is unverified until approved
            it["requested_ref"] = m.group(1).strip()
            it["equivalence"] = {"claim": "proposed_equivalent", "evidence": "", "approved_by": ""}
        up = it["title"].upper()
        if not it["price"]:
            it["status"] = "discontinued" if "DISCONTINUED" in up else "no_quote" if "NO QUOTE" in up else "pending_price"
            if it["status"] != "pending_price":
                it["status_confirmed_by"] = "FIXTURE: status taken from the user-supplied final quotation"
        items.append(it)
    return groups, items


def meta_from(o, key_order):
    t = o["tables"]
    box = t[0][0]
    left, right = box
    m = {"customer": left[1], "address": left[2] if len(left) > 2 and not left[2].startswith("Attn") else "", "trn": "100242769600003", "vat": "5"}
    att = [x for x in left if x.startswith("Attn")]
    m["attention"] = att[0] if att else ""
    if m["address"] == "" and len(left) > 3 and not left[3].startswith("Attn"):
        m["address"] = left[3]
    for line in right:
        if line.startswith("Quotation No.:"): m["number"] = line.split(":", 1)[1].strip()
        elif line.startswith("MIQS"): m["number"] = line.strip()
        elif line.startswith("Date:"): m["date"] = line.split(":", 1)[1].strip()
        elif line.startswith("RFQ:"): m["rfq_ref"] = line.split(":", 1)[1].strip()
    p = o["paras"]
    title = p[0] if p[0].startswith("QUOTATION") else p[1]
    m["title"] = title.split("|", 1)[1].strip() if "|" in title else ""
    subj = [x for x in p if x.startswith("SUBJECT")]
    m["subject"] = subj[0].replace("SUBJECT", "", 1).strip() if subj else ""
    m["intro"] = next((x for x in p if x.startswith("Thank you")), "")
    for tb in t:
        for r in tb:
            if len(r) == 2 and flat(r[0]).upper() in ("SUPPLIER / MANUFACTURER", "DELIVERY", "WARRANTY", "PAYMENT", "VALIDITY"):
                m[{"SUPPLIER / MANUFACTURER": "supplier"}.get(flat(r[0]).upper(), flat(r[0]).lower())] = flat(r[1])
    foot = o["footers"]["word/footer2.xml"]
    m["footer"] = re.sub(r"PAGE 1 OF \d.*$", "", foot).replace("MILAB SCIENTIFIC", "", 1).strip(" /")
    m["footer"] = re.sub(r"\s*/\s*", " / ", m["footer"]).strip()
    return m


def build(fname, out, layout_meta, expected=None):
    o = dump[fname]
    sched = [tb for tb in o["tables"] if tb and len(tb[0]) == 7][0]
    groups, items = parse_rows(sched)
    meta = meta_from(o, None)
    meta.update(layout_meta)
    job = {"schema_version": 2, "layout": "family_b", "meta": meta, "groups": groups, "items": items,
           "review": "", "reference_test": False, "rfq_source": {"supplied": False, "ref": ""},
           "rfq_lines_expected": expected or [], "rfq_lines_excluded": [],
           "_fixture": {"source": fname, "note": "Content transcribed from a user-supplied FINAL quotation; not verified against the original RFQ or catalogue."}}
    (ROOT / "fixtures" / out).write_text(json.dumps(job, ensure_ascii=False, indent=1), encoding="utf-8")
    return job


names = {k[:4]: k for k in dump}
build(names["NRC_"], "nrc_hermle.json", {})
build(names["MIQS"] if False else [k for k in dump if "KHALIFA" in k][0], "khalifa_university.json", {}, [str(i) for i in range(1, 23)])
build([k for k in dump if "GMSC" in k][0], "gmsc_sterile.json", {}, ["3", "4", "5"])
build([k for k in dump if "Liwa" in k][0], "liwa_university.json", {"rfq_header": "ITEM", "details_order": "number_first", "footer": "LIWA UNIVERSITY PIPETTES & CENTRIFUGE"})
print("fixtures written")
