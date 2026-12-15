"""Intelligent RFQ line extraction (V2.3). Deterministic, local, no network.

Input is a list of BLOCKS produced by the document readers (rfq_import.py):
    ("table", [[cell, ...], ...])   - a real table (Word, Excel, CSV) or a column layout recovered from a PDF
    ("text",  [line, ...])          - running text (email body, paragraphs, PDF text)
Several independent strategies are run and the best-scoring result is kept:
    1. table strategy  - header recognition by synonyms; header-less tables by column CONTENT (qty-like, unit-like,
                         manufacturer-like, code-like, long text); continuation rows merged into the previous line
    2. block strategy  - numbered / bulleted items in running text, including multi-line items and labelled fields
                         ("Make:", "Cat No:", "Qty:")
    3. line strategy   - un-numbered lines that each carry a catalogue number or manufacturer plus a quantity

Every extracted field carries a confidence (0..1) and the exact source text. Nothing is invented: a field that is not
written in the RFQ stays blank and is reported as missing."""
import csv
import re
from decimal import Decimal, InvalidOperation

from . import brands

# ----------------------------------------------------------------------------------------------- vocabulary
COUNT_UNITS = {
    "nos": "Nos", "no": "Nos", "nos.": "Nos", "no.": "Nos", "numbers": "Nos", "number": "Nos", "nr": "Nos", "nrs": "Nos",
    "ea": "EA", "each": "EA", "pc": "Pcs", "pcs": "Pcs", "piece": "Pcs", "pieces": "Pcs", "pce": "Pcs", "pces": "Pcs",
    "unit": "Unit", "units": "Unit", "u": "Unit",
    "pack": "Pack", "packs": "Pack", "pk": "Pack", "pkt": "Pack", "pkts": "Pack", "packet": "Pack", "packets": "Pack", "pkg": "Pack",
    "box": "Box", "boxes": "Box", "bx": "Box", "case": "Case", "cases": "Case", "cs": "Case", "ctn": "Carton", "carton": "Carton", "cartons": "Carton",
    "set": "Set", "sets": "Set", "kit": "Kit", "kits": "Kit", "bottle": "Bottle", "bottles": "Bottle", "btl": "Bottle", "btls": "Bottle",
    "vial": "Vial", "vials": "Vial", "roll": "Roll", "rolls": "Roll", "ream": "Ream", "reams": "Ream", "pair": "Pair", "pairs": "Pair", "pr": "Pair",
    "lot": "Lot", "tube": "Tube", "tubes": "Tube", "bag": "Bag", "bags": "Bag", "drum": "Drum", "drums": "Drum", "can": "Can", "jar": "Jar", "jars": "Jar",
    "sheet": "Sheet", "sheets": "Sheet", "tray": "Tray", "trays": "Tray", "rack": "Rack", "racks": "Rack", "sleeve": "Sleeve", "sleeves": "Sleeve",
    "cartridge": "Cartridge", "cartridges": "Cartridge", "pac": "Pack", "pak": "Pack", "job": "Job", "jobs": "Job", "visit": "Visit",
    "visits": "Visit", "service": "Service", "test": "Test", "tests": "Test", "assay": "Assay", "assays": "Assay", "plate": "Plate", "plates": "Plate", "bundle": "Bundle", "dozen": "Dozen", "dz": "Dozen",
}
MEASURE_UNITS = {"l": "L", "ltr": "L", "litre": "L", "liter": "L", "litres": "L", "liters": "L", "ml": "mL", "kg": "kg", "g": "g", "gm": "g",
                 "gms": "g", "gram": "g", "grams": "g", "mg": "mg", "m": "m", "mtr": "m", "meter": "m", "metre": "m", "meters": "m", "ft": "ft",
                 "gal": "gal", "gallon": "gal", "lb": "lb", "lbs": "lb"}
_MICRO = ["µl", "μl", "ul", "µg", "μg", "ug", "µm", "μm", "um", "nm", "mm", "cm", "mmol", "mol", "°c", "rpm", "kda", "bp", "mg/ml", "g/l", "x", "ch",
          "well", "wells", "mm2", "in", "inch", "v", "w", "hz", "psi", "bar", "ppm", "%"]
_UNIT_RX = "|".join(sorted((re.escape(u) for u in COUNT_UNITS), key=len, reverse=True))
_MUNIT_RX = "|".join(sorted((re.escape(u) for u in MEASURE_UNITS), key=len, reverse=True))
_ANYUNIT_RX = "|".join(sorted((re.escape(u) for u in list(MEASURE_UNITS) + _MICRO), key=len, reverse=True))
NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"

HEADER_SYNONYMS = {
    "line": ["s no", "sno", "s n", "sl no", "slno", "sl", "sr no", "srno", "sr", "serial", "serial no", "no", "#", "item no", "item #", "line",
             "line no", "line item", "rfq line", "pos", "position", "s/n", "sn", "itm", "ln"],
    "make": ["make", "brand", "manufacturer", "mfr", "mfg", "maker", "manufacturer name", "brand name", "oem", "vendor", "preferred make",
             "make brand", "brand make", "manuf", "company"],
    "catalog": ["cat", "cat no", "cat #", "catalog", "catalogue", "catalog no", "catalogue no", "catalog number", "catalogue number", "part no",
                "part number", "part #", "p n", "pn", "code", "item code", "product code", "ref", "ref no", "reference", "article", "art no",
                "article no", "order no", "order code", "sku", "material no", "material number", "material code", "item no.", "product no", "product number", "model", "model no", "mfr part no", "mpn", "cat ref", "catno", "partno"],
    "description": ["description", "item description", "product description", "product", "product name", "item name", "material",
                    "material description", "particulars", "details", "name", "item", "items", "description of goods", "goods", "equipment", "instrument", "equipment description", "article description",
                    "product details", "item details", "service", "consumable", "chemical", "reagent",
                    "description technical details", "requirement", "short text", "item text", "long text", "material text", "item details", "title"],
    "qty": ["qty", "quantity", "qnty", "qty req", "req qty", "required qty", "requested qty", "quantity required", "qty required",
            "order qty", "nos", "no of units", "qty nos", "quantities", "q ty", "qty."],
    "unit": ["unit", "uom", "u m", "units", "unit of measure", "unit of measurement", "measure", "pack unit", "um", "pack", "packing unit", "unit type", "oun", "order unit", "bun", "base unit", "uom code"],
    "spec": ["specification", "specifications", "specs", "spec", "remarks", "remark", "notes", "note", "comments", "technical details",
             "technical specification", "additional info", "size", "pack size", "packing", "capacity"],
    "ignore": ["price", "unit price", "rate", "amount", "total", "total price", "value", "cost", "vat", "discount", "delivery", "lead time",
               "aed", "usd", "currency", "net", "gross"],
}
_LABELS = {  # labelled fields inside running text
    "make": r"(?:make|brand|manufacturer|mfr|mfg|maker|oem)",
    "catalog": r"(?:cat(?:alog(?:ue)?)?\.?\s*(?:no|nr|number|#|ref)?\.?|part\s*(?:no|number|#)\.?|p\s*/\s*n|pn|item\s*code|product\s*code|"
               r"order\s*(?:no|code)\.?|ref(?:erence)?\.?\s*(?:no\.?)?|art(?:icle)?\.?\s*(?:no\.?)?|sku|model\s*(?:no\.?)?|code|mpn)",
    "qty": r"(?:qty|quantity|qnty|q'ty|req(?:uired)?\.?\s*qty|nos\s+required|(?:required|needed|requirement)(?=\s*:))",
    "unit": r"(?:uom|unit(?:\s+of\s+measure)?|u/m)",
    "description": r"(?:description|desc|item|product|item\s+name|product\s+name|particulars)",
    "spec": r"(?:spec(?:ification)?s?|remarks?|notes?|size|pack(?:ing)?\s*size|capacity)",
}
_NOISE = re.compile(r"^\s*(?:dear|hi|hello|good (?:morning|afternoon|day)|regards|best regards|kind regards|thanks|thank you|sincerely|"
                    r"please|kindly|we (?:request|would|are)|request(?:ing)? (?:you|for)|tel|phone|mob(?:ile)?|fax|e-?mail|email|www\.|http|"
                    r"subject|re:|fw:|fwd:|from:|to:|cc:|sent:|date|rfq\s*(?:no|ref|#|number)|enquiry\s*(?:no|ref)|quotation\s*(?:no|ref)|"
                    r"ref(?:erence)?\s*(?:no)?\s*[:#]|p\.?o\.?\s*box|address|trn|vat\s*(?:no|reg)|delivery\s*(?:to|address|terms|date)|"
                    r"payment|validity|terms|note:|total|sub\s*total|grand\s*total|page \d)", re.I)
_MEASURE_TOKEN = re.compile(r"^\d+(?:[.,]\d+)?(?:-\d+(?:[.,]\d+)?)?(?:ml|l|ul|µl|μl|mm|cm|m|nm|µm|μm|um|g|kg|mg|µg|ug|x|%|rpm|v|w|kw|hz|khz|"
                            r"°c|c|mpa|bar|psi|ppm|ppb|mm2|cm2|mol|mmol|n|m|in|inch|ft|ga|g/l|mg/ml|kda|bp|gb|mb|cfm|lpm|h|hr|hrs|min|s|sec|ohm|a|ma|mah|nos|pcs|ea)$", re.I)
_DATE = re.compile(r"^(?:\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}|\d{4}[-/.]\d{1,2}[-/.]\d{1,2})$")
_CODE_TOKEN = re.compile(r"(?<![\w-])([A-Za-z0-9][A-Za-z0-9\-./_]{2,}[A-Za-z0-9])(?![\w])")
_SEP = r"\s*(?:[-–—|:;,/]+|\t)\s*"
_START = re.compile(r"^\s*(?:(?:item|line|sl\.?|s\.?\s*no\.?|sr\.?)\s*(?:no\.?)?\s*)?(\d{1,3})\s*(?:[.)\]:]|-(?!\d)|\s(?=[A-Za-z(\[]))\s*(.*)$", re.I)
_LABEL_START = re.compile(r"^\s*(?:item|description|product|item\s+name|product\s+name|material)\s*[:=]\s*\S", re.I)
_BULLET = re.compile(r"^\s*(?:[-*•●▪◦·>]|\(?[a-z]\))\s+(.*)$", re.I)


def norm(s):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9#/]+", " ", (s or "").casefold())).strip()


def to_qty(s):
    s = (s or "").strip().replace(",", "")
    try:
        d = Decimal(s)
    except InvalidOperation:
        return None
    if d <= 0 or d > Decimal("10000000") or d.as_tuple().exponent < -4:
        return None
    return format(d.normalize(), "f") if d == d.to_integral_value() else format(d, "f")


def canon_unit(u):
    k = (u or "").strip().strip(".").casefold()
    if not k:
        return ""
    if k in COUNT_UNITS or k + "." in COUNT_UNITS:
        return COUNT_UNITS.get(k, COUNT_UNITS.get(k + ".", u))
    if k in MEASURE_UNITS:
        return MEASURE_UNITS[k]
    return u.strip().strip(".")


def is_unit(s, measure=True):
    k = (s or "").strip().strip(".").casefold()
    return bool(k) and (k in COUNT_UNITS or (measure and k in MEASURE_UNITS))


# ----------------------------------------------------------------------------------------------- field finders
def _code_ok(tok, labelled=False):
    t = tok.strip(".-/_,;:()")
    if len(t) < 3 or _DATE.match(t) or _MEASURE_TOKEN.match(t):
        return None
    if re.fullmatch(r"\d+(?:\.\d+)?", t):
        if "." in t and not labelled and not re.fullmatch(r"\d\.\d{4,5}\.\d{4}", t):
            return None
        if len(t) > 14:
            return None
    if re.fullmatch(r"(?i)\d+\s*/\s*(?:pk|pkt|pack|box|bx|cs|case|ctn|set|bag|roll|rack|tray)s?", t):
        return None                               # '100/pk' is a pack size
    if not any(ch.isdigit() for ch in t):
        return t if labelled and len(t) >= 3 and re.search(r"[A-Z]", t) and not re.search(r"[a-z]{4,}", t) else None
    if re.fullmatch(r"(?:19|20)\d{2}", t) and not labelled:
        return None
    if not labelled and (re.search(r"[a-z]{3,}", t) or re.fullmatch(r"[A-Za-z]{4,}\d", t)):           # words with a digit
        return None
    return t


_SEGMENT = re.compile(r"\s*(?:\s[-–—]\s|[–—|;\t()\[\]]|,\s|\s{2,}|^|$)\s*")


def _segments(text):
    """(start, end) of the pieces of a line between separators."""
    cuts = [0]
    for m in re.finditer(r"\s[-–—]\s|[–—|;\t()\[\]]|,\s|\s{2,}", text):
        cuts += [m.start(), m.end()]
    cuts.append(len(text))
    out = []
    for i in range(0, len(cuts) - 1, 2):
        s, e = cuts[i], cuts[i + 1]
        while s < e and text[s].isspace():
            s += 1
        while e > s and text[e - 1].isspace():
            e -= 1
        if e > s:
            out.append((s, e))
    return out


def find_codes(text, brand_spans=()):
    """-> list of candidate dicts {code,start,end,conf,labelled,score}; best first."""
    out, taken = [], []

    def add(code, s, e, conf, labelled):
        if any(s < te and ts < e for ts, te in taken):
            return
        taken.append((s, e))
        out.append({"code": code, "start": s, "end": e, "conf": conf, "labelled": labelled})

    spaced = r"\d{1,4}(?:[ .]\d{2,4}){1,3}(?![\w])"
    for m in re.finditer(r"(?i)(?<![A-Za-z])" + _LABELS["catalog"] + r"\s*[:#.\-=]?\s*(" + spaced + r"|[A-Za-z0-9][A-Za-z0-9\-./_]*[A-Za-z0-9]|\d)", text):
        c = _code_ok(m.group(1), labelled=True)
        if re.fullmatch(r"(?i)(?:model|code|ref|reference|article|art|sku|mpn)\s+\S+", m.group(0).strip()):
            c = None                              # bare word without ':' or 'No' is ordinary text ('model 701 N')
        if c and not is_unit(c):
            add(c, m.start(), m.end(), 0.97, True)
    # Keep multi-token model identifiers together after a known brand.
    # Require a model-like prefix and a boundary that excludes capacities and quantities.
    for _, end in brand_spans:
        model = re.match(r"\s+([A-Z]{1,4}-[A-Z]{2,8}\s+[A-Z]{1,4}\s+\d{1,4}[A-Z]?)"
                         r"(?=\s*(?:$|[,;]|(?i:or equivalent|qty)\b))", text[end:])
        if model:
            add(model[1], end + model.start(1), end + model.end(1), 0.88, False)
    segs = _segments(text)
    for s, e in segs:          # a whole separated piece made of digit groups: '21 106 44', '0030 120.094'
        piece = text[s:e]
        for bs, be in brand_spans:
            if bs == s and be < e:
                piece, s = text[be:e].strip(), e - len(text[be:e].strip())
        if re.fullmatch(r"\d{1,4}(?:[ .]\d{2,4}){1,3}", piece) and len(re.sub(r"\D", "", piece)) >= 5 and " " in piece:
            add(piece, s, e, 0.88, False)
    for m in _CODE_TOKEN.finditer(text):
        c = _code_ok(m.group(1))
        if not c:
            continue
        after = text[m.end():m.end() + 14]
        if re.fullmatch(r"[\d.,\-]+", c) and re.match(r"\s*(?:" + _UNIT_RX + "|" + _ANYUNIT_RX + r")(?![A-Za-z])", after, re.I):
            continue
        if re.fullmatch(r"[\d.,]+", c) and (re.match(r"\s*[x×]\s*\d", after) or re.search(r"\d\s*[x×]\s*$", text[max(0, m.start() - 4):m.start()])):
            continue                              # dimensions '4.6 x 150'
        conf = 0.9 if (re.search(r"[A-Za-z]", c) and re.search(r"\d", c)) else 0.8
        add(c, m.start() + (len(m.group(1)) - len(m.group(1).lstrip(".-/_,;:()"))), m.end(), conf, False)
    for c in out:
        sc = c["conf"]
        own = any(s <= c["start"] and c["end"] <= e and not re.search(r"[A-Za-z]{3,}", _strip_spans(text, s, e, brand_spans, c)) for s, e in segs)
        near_brand = any(0 <= c["start"] - be <= 3 for bs, be in brand_spans)
        digits = len(re.sub(r"\D", "", c["code"]))
        c["own"], c["near_brand"] = own, near_brand
        sc += 3 if c["labelled"] else 0
        sc += 1.5 if own else 0
        sc += 1.0 if near_brand else 0
        sc += 0.3 if digits >= 5 else 0
        sc -= 0.8 if re.search(r"[a-z]", c["code"]) else 0
        sc -= 0.5 if len(c["code"]) < 4 else 0
        rg = re.fullmatch(r"(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)", c["code"])
        if rg and not c["labelled"]:
            a, b = float(rg.group(1)), float(rg.group(2))
            if b >= 2 * a and (a == 0 or a % 5 == 0 or a < 5) and b % 5 == 0 and not rg.group(1).startswith("0"):
                sc -= 1.5                         # a volume / size range such as 30-300 (µL on the next line)
        c["score"] = sc
        strong = digits >= 5 or (digits >= 3 and len(c["code"]) >= 6 and re.search(r"[A-Za-z]", c["code"]))
        c["eligible"] = c["labelled"] or own or near_brand or strong
        if not c["labelled"] and digits < 5 and not (own or near_brand):
            c["eligible"] = False
    out.sort(key=lambda c: -c["score"])
    return out


def _strip_spans(text, s, e, spans, c):
    piece = list(text[s:e])
    for bs, be in spans:
        for i in range(max(bs, s), min(be, e)):
            piece[i - s] = " "
    for i in range(c["start"], c["end"]):
        if s <= i < e:
            piece[i - s] = " "
    return "".join(piece).strip()


def find_qty(text, allow_measure=False):
    """-> (qty, unit, start, end, confidence) or None. Prefers a labelled quantity, then number + counting unit,
    then 'x 10' / trailing bare number after a separator."""
    m = None
    for m in re.finditer(r"(?i)\b" + _LABELS["qty"] + r"\s*(?:\(\s*(" + _UNIT_RX + "|" + _MUNIT_RX + r")\s*\))?\s*[:=\-]?\s*(" + NUM + r")\s*(" + _UNIT_RX + "|" + _MUNIT_RX + r")?\.?(?![\w])", text):
        q = to_qty(m.group(2))
        if q:
            return q, canon_unit(m.group(3) or m.group(1) or ""), m.start(), m.end(), 0.97
    m = re.match(r"(?i)^\s*(?:[-*•]\s*)?(" + NUM + r")\s*[x×]\s+(?=[A-Za-z(])", text)
    if m and to_qty(m.group(1)):
        return to_qty(m.group(1)), "", m.start(1), m.end(), 0.85
    cands = []
    for m in re.finditer(r"(?i)(?<![\w.,/-])(" + NUM + r")\s*(" + _UNIT_RX + r")(?:\.|\b)(?![\w/-])(?!\s+of\s+\d)", text):
        if re.search(r"(?i)\b(?:pack|box|case|set|kit)\s+of\s*$", text[max(0, m.start() - 12):m.start()]):
            continue                              # '(pack of 500)' is a pack size
        q = to_qty(m.group(1))
        if q:
            cands.append((q, canon_unit(m.group(2)), m.start(), m.end(), 0.92))
    if cands:
        return cands[-1]
    for m in re.finditer(r"(?i)(?<![\w.,/-])(" + _UNIT_RX + r")\.?\s*[:\-]?\s*(" + NUM + r")\s*$", text):
        q = to_qty(m.group(2))
        if q:
            return q, canon_unit(m.group(1)), m.start(), m.end(), 0.85
    if allow_measure:
        for m in re.finditer(r"(?i)(?<![\w.,/-])(" + NUM + r")\s*(" + _MUNIT_RX + r")\b\.?\s*$", text):
            q = to_qty(m.group(1))
            if q:
                return q, canon_unit(m.group(2)), m.start(), m.end(), 0.7
    m = re.search(r"(?i)(?:^|\s)[x×]\s*(" + NUM + r")\s*$", text)
    if m and to_qty(m.group(1)):
        return to_qty(m.group(1)), "", m.start(), m.end(), 0.75
    m = re.search(r"(?:" + _SEP + r"|\s{2,})(" + NUM + r")\s*\.?\s*$", text)
    if m and to_qty(m.group(1)) and len(m.group(1).replace(",", "")) <= 6:
        return to_qty(m.group(1)), "", m.start(), m.end(), 0.65
    return None


def _labelled(text, key):
    sep = r"[:=\-]" if key == "qty" else r"[:=]"
    others = "|".join(v for k, v in _LABELS.items() if k != key)
    stop = r"[;|]" if key in ("description", "spec") else r"[,;|]"
    m = re.search(r"(?i)(?:^|[\s,;|(])" + _LABELS[key] + r"\s*" + sep + r"\s*([^\n;|]+?)(?=\s*(?:" + stop + r"|\s[-–—]\s|$|(?<![\w])(?:" + others + r")\s*[:=]))", text)
    if not m:
        return None
    v = m.group(1).strip(" .-")
    return (v, m.start() + (1 if m.group(0)[:1] in " ,;|(" else 0), m.end()) if v else None


def _clean_desc(s):
    s = re.sub(r"\s+", " ", s or "")
    s = re.sub(r"(?:\s*[-–—|:;,/]\s*){2,}", " - ", s)
    s = re.sub(r"\(\s*\)|\[\s*\]", "", s)
    s = re.sub(r"\s+([,;)])", r"\1", s)
    return s.strip(" \t-–—|:;,./\\").strip()


# ----------------------------------------------------------------------------------------------- item model
def new_item(source):
    return {"line": "", "make": "", "catalog": "", "description": "", "qty": "", "unit": "", "spec": "", "source": source.strip(),
            "conf": {}, "notes": []}


def parse_fields(text, extra_brands=(), line_no="", qty_hint=None):
    """Extract all fields from one item's text (one or several lines)."""
    it = new_item(text)
    it["line"] = line_no
    work = " ".join(l.strip() for l in text.splitlines() if l.strip())
    spans = []
    lab_desc = _labelled(work, "description")
    for key in ("make", "unit", "spec"):
        r = _labelled(work, key)
        if not r:
            continue
        if key == "make":
            it["make"] = brands.canonical(r[0], extra_brands)
            it["conf"]["make"] = 0.95
        elif key == "unit" and is_unit(r[0]):
            it["unit"] = canon_unit(r[0])
            it["conf"]["unit"] = 0.95
        elif key == "spec":
            it["spec"] = r[0]
            it["conf"]["spec"] = 0.9
        else:
            continue
        spans.append((r[1], r[2]))
    if qty_hint is None:
        q = find_qty(work)
        if q:
            it["qty"], u, s, e, c = q
            if u and not it["unit"]:
                it["unit"] = u
                it["conf"]["unit"] = c
            it["conf"]["qty"] = c
            spans.append((s, e))
    bhits = [h for h in brands.find(work, extra_brands) if not any(h[1] < e and s < h[2] for s, e in spans)]
    codes = [c for c in find_codes(work, [(h[1], h[2]) for h in bhits]) if c["eligible"] and not any(c["start"] < e and s < c["end"] for s, e in spans)]
    if codes:
        best = codes[0]
        it["catalog"], it["conf"]["catalog"] = best["code"], min(0.97, best["conf"] + (0.05 if best["own"] or best["near_brand"] else 0))
        spans.append((best["start"], best["end"]))
        others = [c["code"] for c in codes[1:] if c["labelled"]]
        if others:
            it["notes"].append("other codes in the line: " + ", ".join(others))
    if not it["make"] and bhits:
        if it["catalog"]:
            cs = codes[0]["start"]
            near = [h for h in bhits if 0 <= cs - h[2] <= 25] or [h for h in bhits if 0 <= h[1] - codes[0]["end"] <= 3]
        else:
            near = []
        own = [h for h in bhits if any(s == h[1] and e == h[2] for s, e in _segments(work))]
        h = (near or own or bhits)[-1 if near else 0]
        it["make"], it["conf"]["make"] = h[0], 0.92
        spans.append((h[1], h[2]))
        m = re.search(r"(?i)(?:make|brand|manufacturer|mfr)\s*[:\-]?\s*$", work[max(0, h[1] - 16):h[1]])
        if m:
            spans.append((h[1] - len(m.group(0)), h[1]))
    if lab_desc and not any(lab_desc[1] <= s and e <= lab_desc[2] for s, e in spans if (s, e) != (lab_desc[1], lab_desc[2])):
        it["description"], it["conf"]["description"] = _clean_desc(lab_desc[0]), 0.9
    else:
        rest = list(work)
        for s, e in spans:
            for i in range(max(0, s), min(len(rest), e)):
                rest[i] = " "
        rest = "".join(rest)
        rest = re.sub(r"(?i)(?<![\w])(?:" + "|".join(_LABELS.values()) + r")\s*[:=#]\s*(?=[-–—|,;()]|$|\s{2,}|\s[-–—]\s)", " ", rest)
        rest = re.sub(r"(?i)(?<![\w])(?:make|brand|manufacturer|cat(?:alog(?:ue)?)?\.?\s*no\.?|qty|quantity|part\s*no|code)\s*[:=#.]?\s*$", " ", rest)
        desc = _clean_desc(rest)
        if desc and len(desc) >= 3 and re.search(r"[A-Za-z]", desc) and not re.fullmatch(r"(?i)(?:of|x|and|the|for|nos?|pcs)", desc):
            it["description"], it["conf"]["description"] = desc, 0.85
    if it["spec"] and it["description"].endswith(it["spec"]):
        it["description"] = _clean_desc(it["description"][: -len(it["spec"])])
    return it


def _score(items):
    s = 0.0
    for it in items:
        s += (2 if it["qty"] else -1) + (2 if it["catalog"] or it["description"] else -2) + (0.5 if it["make"] else 0) + (0.3 if it["unit"] else 0)
        s += 0.2 if it["line"] else 0
        if _is_noise(it["description"]) or re.search(r"(?i)\b(?:customer|date|quotation|regards|delivery|payment)\s*:", it["description"]):
            s -= 4
    return s


# ----------------------------------------------------------------------------------------------- strategy: tables
def _classify_header(cell):
    n = norm(cell.replace("#", " #")).replace("/", " ").strip(" .")
    n = re.sub(r"\s+", " ", n).strip() or ("#" if cell.strip() == "#" else "")
    if not n or len(n) > 40:
        return None
    best = None
    for key, syns in HEADER_SYNONYMS.items():
        for s in syns:
            if n == s:
                return key
            if len(s) >= 3 and best is None and (n.startswith(s + " ") or n.endswith(" " + s) or (" " + s + " ") in (" " + n + " ")):
                best = key
    if best is None and re.search(r"\bqty\b|\bquantity\b", n):
        best = "qty"
    return best


def _header_map(row):
    kinds = [_classify_header(c) for c in row]
    # 'Item' next to a real description column is the line-number column
    if "description" in kinds:
        for i, (k, c) in enumerate(zip(kinds, row)):
            if k == "description" and norm(c) in ("item", "items", "item no") and sum(1 for x in kinds if x == "description") > 1:
                kinds[i] = "line"
    cols = {}
    for i, k in enumerate(kinds):
        if not k or k == "ignore":
            continue
        if k in cols:
            if k == "description" and "spec" not in cols:
                cols["spec"] = i
            continue
        cols[k] = i
    for i, c in enumerate(row):
        if re.search(r"(?i)qty\s*[/&]\s*(unit|uom)|(unit|uom)\s*[/&]\s*qty", c) and cols.get("qty") == i:
            cols["qtyunit"] = i
        if re.search(r"(?i)(make|brand|manufacturer|mfr)\s*[/&+,]\s*(cat|part|code|ref|model)|(cat|part|code|ref|model)[^/]*[/&+,]\s*(make|brand|manufacturer|mfr)", c):
            cols.pop("make", None) if cols.get("make") == i else None
            cols.pop("catalog", None) if cols.get("catalog") == i else None
            cols["makecat"] = i
    useful = [k for k in cols if k in ("description", "catalog", "make", "makecat")]
    if useful and ("qty" in cols or "qtyunit" in cols) and len(cols) >= 2:
        return cols
    if len(useful) >= 2 and len(cols) >= 3:
        return cols
    return None


def _col_profile(rows, j, extra_brands):
    vals = [r[j].strip() for r in rows if j < len(r) and r[j].strip()]
    if not vals:
        return {}
    n = len(vals)
    p = {
        "seq": 0.0, "qty": sum(1 for v in vals if to_qty(v) and len(v.replace(",", "")) <= 7) / n,
        "qtyunit": sum(1 for v in vals if re.fullmatch(r"(?i)(" + NUM + r")\s*(" + _UNIT_RX + r")\.?", v)) / n,
        "unit": sum(1 for v in vals if is_unit(v)) / n,
        "make": sum(1 for v in vals if brands.find(v, extra_brands) and len(v) <= 40) / n,
        "code": sum(1 for v in vals if len(v.split()) <= 3 and len(v) <= 20 and re.search(r"\d", v) and not re.search(r"[a-z]{3,}", v)) / n,
        "text": sum(1 for v in vals if len(re.findall(r"[A-Za-z]{3,}", v)) >= 2) / n,
        "len": sum(len(v) for v in vals) / n,
    }
    ints = [int(v.strip(".")) for v in vals if re.fullmatch(r"\d{1,3}\.?", v)]
    if len(ints) == n and n >= 2 and ints == list(range(ints[0], ints[0] + n)):
        p["seq"] = 1.0
    return p


def _infer_columns(rows, extra_brands):
    rows = [r for r in rows if r and sum(1 for c in r if c.strip()) >= 3]
    if len(rows) < 1:
        return None
    width = max(len(r) for r in rows)
    profs = {j: _col_profile(rows, j, extra_brands) for j in range(width)}
    cols, used = {}, set()

    def pick(key, metric, thr, prefer_left=False):
        cands = [(p.get(metric, 0), -j if prefer_left else j, j) for j, p in profs.items() if p and j not in used and p.get(metric, 0) >= thr]
        if cands:
            j = max(cands)[2]
            cols[key] = j
            used.add(j)

    pick("line", "seq", 1.0, prefer_left=True)
    pick("qtyunit", "qtyunit", 0.6)
    if "qtyunit" not in cols:
        pick("qty", "qty", 0.75)
    pick("unit", "unit", 0.6)
    pick("make", "make", 0.5, prefer_left=True)
    rest = [(p.get("len", 0), j) for j, p in profs.items() if p and j not in used and p.get("text", 0) >= 0.4]
    if rest:
        rest.sort(reverse=True)
        cols["description"] = rest[0][1]
        used.add(rest[0][1])
    pick("catalog", "code", 0.6, prefer_left=True)
    if len(rest) > 1 and rest[1][1] not in used:
        cols["spec"] = rest[1][1]
    if ("qty" in cols or "qtyunit" in cols) and ("description" in cols or "catalog" in cols):
        return cols
    return None


def _is_total_row(row):
    t = " ".join(row).strip()
    return bool(re.match(r"(?i)^\s*(?:sub\s*-?\s*total|grand\s*total|total|net\s*total|vat|amount in words|terms)", t))


def _line_no(v):
    v = (v or "").strip()
    return v.strip(".)") if re.fullmatch(r"[A-Za-z]?\d{1,4}[A-Za-z]?[.)]?|[A-Za-z][.)]?", v) else ""


def table_items(rows, extra_brands=()):
    """rows may contain [] separators (blank lines in a layout): a continuation never crosses one."""
    rows = [[(c or "").replace("\xa0", " ").strip() for c in r] for r in rows]
    body = [r for r in rows if any(r)]
    if not body:
        return []
    cols, start = None, 0
    for i, r in enumerate(rows[:40]):
        if not any(r):
            continue
        h = _header_map(r)
        nxt = next((k for k in range(i + 1, min(i + 3, len(rows))) if any(rows[k])), None)
        if not h and nxt is not None:
            r2 = rows[nxt]
            w = max(len(r), len(r2))
            merged = [((r[k] if k < len(r) else "") + " " + (r2[k] if k < len(r2) else "")).strip() for k in range(w)]
            h2 = _header_map(merged)
            if h2 and not _header_map(r2) and not any(to_qty(c) for c in r2):
                h, i = h2, nxt
        if h:
            nxt = next((k for k in range(i + 1, min(i + 3, len(rows))) if any(rows[k])), None)
            if nxt is not None:
                r2 = rows[nxt]
                filled = [c for c in r2 if c]
                if len(filled) >= 2 and all(_classify_header(c) for c in filled) and not any(to_qty(c) for c in filled):
                    w = max(len(rows[i]), len(r2))
                    comb = [(r2[k] if k < len(r2) and r2[k] else (rows[i][k] if k < len(rows[i]) else "")) for k in range(w)]
                    h2 = _header_map(comb)
                    if h2:
                        h, i = h2, nxt
            cols, start = h, i + 1
            break
    inferred = False
    if cols is None:
        cols = _infer_columns(body, extra_brands)
        inferred = True
        if cols is None:
            return []
    if "description" in cols and "line" not in cols:
        vals = [r[cols["description"]].strip() for r in rows[start:] if cols["description"] < len(r) and r[cols["description"]].strip()]
        if vals and all(re.fullmatch(r"\d{1,3}\.?", v) for v in vals):
            cols["line"] = cols.pop("description")           # an 'Item' column holding 1, 2, 3 ... is the line number
    items, prev = [], None
    for r in rows[start:]:
        if not any(r):
            prev = None
            continue
        cell = lambda k: (r[cols[k]] if k in cols and cols[k] < len(r) else "").strip()
        if _is_total_row(r) or _header_map(r):
            prev = None
            continue
        line, desc, qty_s, unit_s = _line_no(cell("line")), cell("description"), cell("qty"), cell("unit")
        make, cat, spec = cell("make"), cell("catalog"), cell("spec")
        if cell("makecat"):
            mc = parse_fields(cell("makecat"), extra_brands, qty_hint=False)
            make, cat = make or mc["make"], cat or mc["catalog"]
        if cell("line") and not line and not desc:
            desc = cell("line")
        qtyunit = cell("qtyunit")
        if qtyunit:
            m = re.fullmatch(r"(?i)\s*(" + NUM + r")\s*(" + _UNIT_RX + "|" + _MUNIT_RX + r")?\.?\s*", qtyunit)
            if m:
                qty_s, unit_s = m.group(1), m.group(2) or unit_s
        if qty_s and not to_qty(qty_s):
            m = re.fullmatch(r"(?i)\s*(" + NUM + r")\s*(" + _UNIT_RX + "|" + _MUNIT_RX + r")\.?\s*", qty_s)
            if m:
                qty_s, unit_s = m.group(1), unit_s or m.group(2)
        q = to_qty(qty_s)
        others = [c for j, c in enumerate(r) if c and j not in cols.values()]
        text = " ".join(x for x in (desc, spec, make, cat, *others) if x)
        # continuation row: text only -> belongs to the previous line
        if prev is not None and not q and not line and (desc or spec or others or make or cat) and not _is_noise(text):
            if spec and not desc and "spec" in cols:
                prev["spec"] = (prev["spec"] + " " + spec).strip()
            elif cat and not desc and not prev["catalog"]:
                prev["catalog"] = cat
            else:
                prev["description"] = (prev["description"] + " " + " ".join(x for x in (desc, *others) if x)).strip()
            prev["source"] += " / " + " | ".join(c for c in r if c)
            continue
        if not q and not (desc or cat):
            continue
        if not q and not line:
            continue                                  # text after the table (footer) or a heading inside it
        if _is_noise(text) and not q:
            continue
        it = new_item(" | ".join(c for c in r if c))
        it["line"] = line
        cf = 0.8 if inferred else 0.96
        desc_text = desc.replace("\n", " ")
        if desc_text and not (make and cat):
            sub = parse_fields(desc_text, extra_brands, qty_hint=False)   # brand / code written inside the description
            if not make and sub["make"] and "make" not in cols:
                make = sub["make"]
                it["conf"]["make"] = 0.85
            if not cat and sub["catalog"] and "catalog" not in cols and sub["conf"].get("catalog", 0) >= 0.85:
                cat = sub["catalog"]
                it["conf"]["catalog"] = sub["conf"]["catalog"] - 0.05
                if sub["description"]:
                    desc_text = sub["description"]          # the code (and its label) is not part of the description
            elif sub["make"] and sub["description"] and desc_text.casefold().startswith(sub["make"].casefold()) and "make" not in cols:
                desc_text = sub["description"]
        if make:
            it["make"] = brands.canonical(make, extra_brands)
            it["conf"].setdefault("make", cf)
        if cat:
            it["catalog"] = re.sub(r"(?i)^(?:cat(?:alog(?:ue)?)?\.?\s*(?:no\.?)?|p/?n|ref\.?)\s*[:#]?\s*", "", cat.split("\n")[0]).strip()
            it["conf"].setdefault("catalog", cf)
        if desc_text:
            it["description"], it["conf"]["description"] = _clean_desc(desc_text), cf
        if q:
            it["qty"], it["conf"]["qty"] = q, cf
        elif qty_s:
            it["notes"].append(f"quantity '{qty_s}' is not a number")
        if unit_s:
            it["unit"], it["conf"]["unit"] = canon_unit(unit_s), cf
        if spec:
            it["spec"] = spec.replace("\n", " ")
        if not it["qty"] and desc_text:
            sub = find_qty(desc_text)
            if sub:
                it["qty"], it["unit"] = sub[0], it["unit"] or sub[1]
                it["conf"]["qty"] = sub[4] - 0.1
        items.append(it)
        prev = it
    return items


# ----------------------------------------------------------------------------------------------- strategy: running text
_CLOSING = re.compile(r"(?i)\b(?:regards|best wishes|thank(?:s| you)|sincerely|yours faithfully|delivery\s+(?:required|within|period|time|by|at)|"
                      r"lead\s+time|quotation\s+(?:should|must|valid)|please\s+(?:send|submit|quote|confirm|note)|kindly\s+(?:send|submit|quote|confirm))\b")


def _is_noise(line):
    return bool(_NOISE.match(line)) or bool(re.match(r"^\s*[\w.+-]+@[\w-]+\.[\w.]+\s*$", line)) or bool(_CLOSING.search(line or ""))


def block_items(lines, extra_brands=()):
    """Numbered or bulleted items; following un-numbered lines are part of the same item until a blank line
    followed by non-item text, or the next item."""
    groups, cur, numbers, blank = [], None, [], 0
    for raw in lines:
        line = raw.rstrip()
        if not line.strip():
            blank += 1
            continue
        m = _START.match(line)
        b = _BULLET.match(line)
        if m and not re.match(r"^\s*\d{1,3}\s*(?:" + _UNIT_RX + "|" + _MUNIT_RX + r")\b", line, re.I) and not _DATE.match(line.split()[0]):
            n = int(m.group(1))
            body = m.group(2)
            plausible = (not numbers and n <= 3) or (numbers and 0 < n - numbers[-1] <= 3) or bool(re.match(r"^\s*\d{1,3}\s*[.)\]]", line))
            if plausible and body.strip():
                cur = {"no": m.group(1), "lines": [body]}
                groups.append(cur)
                numbers.append(n)
                blank = 0
                continue
        if (b and b.group(1).strip()) or _LABEL_START.match(line):
            cur = {"no": "", "lines": [b.group(1) if b else line.strip()]}
            groups.append(cur)
            blank = 0
            continue
        if cur is not None and blank < 2 and not _is_noise(line) and len(cur["lines"]) < 8:
            if blank and find_qty(" ".join(cur["lines"])):
                cur = None
                continue
            cur["lines"].append(line.strip())
            blank = 0
            continue
        cur, blank = None, 0
    items = []
    for g in groups:
        it = parse_fields("\n".join(g["lines"]), extra_brands, g["no"])
        if it["qty"] or it["catalog"] or (it["description"] and it["make"]):
            items.append(it)
    return items


def line_items(lines, extra_brands=()):
    """Un-numbered lines that carry a quantity AND (a catalogue number or a manufacturer)."""
    items = []
    for line in lines:
        if not line.strip() or _is_noise(line):
            continue
        it = parse_fields(line, extra_brands)
        if it["qty"] and (it["catalog"] or it["make"]):
            items.append(it)
    return items


def _chunks(line):
    return [(m.start(), m.end(), m.group(0)) for m in re.finditer(r"\S+(?: \S+)*", line)]


_REQUEST = re.compile(r"(?i)\b(?:quote|quotation|request|require|required|need|needs|supply|offer|price|send|provide)\b")


def prose_items(lines, extra_brands=()):
    """Items written in sentences: 'please quote 3 units of X, Cat. No. Y, and 2 boxes of Z'."""
    paras, cur = [], []
    for l in lines + [""]:
        if l.strip() and not _START.match(l) and not _BULLET.match(l) and (not _is_noise(l) or re.search(r"\d\s*(?:" + _UNIT_RX + r")\b", l, re.I)):
            cur.append(l.strip())
        else:
            if cur:
                paras.append(" ".join(cur))
            cur = []
    items = []
    rx = re.compile(r"(?i)(?<![\w.,/-])(" + NUM + r")\s*(" + _UNIT_RX + r")\.?(?![\w/-])(?:\s+of\b)?")
    for p in paras:
        if not _REQUEST.search(p):
            continue
        hits = [m for m in rx.finditer(p) if not re.search(r"(?i)\b(?:pack|box|case|set|kit)\s+of\s*$", p[max(0, m.start() - 12):m.start()])]
        if not hits:
            continue
        for k, m in enumerate(hits):
            end = hits[k + 1].start() if k + 1 < len(hits) else len(p)
            seg = p[m.start():end]
            seg = re.sub(r"(?i)[\s,;]*(?:\band\b|&|\bplus\b)?[\s,;]*$", "", seg).strip(" .")
            seg = re.split(r"(?i)\.\s+(?:thanks|thank you|regards|best|please)\b", seg)[0]
            it = parse_fields(seg, extra_brands)
            it["description"] = re.sub(r"(?i)^(?:of|x)\s+", "", it["description"]).strip()
            if it["qty"] and (it["catalog"] or len(re.findall(r"[A-Za-z]{3,}", it["description"])) >= 2 or it["make"]):
                items.append(it)
    return items


def layout_rows(lines):
    """Recover table rows from fixed-layout text (PDF 'layout' extraction). If a header line is found, each piece of
    text is assigned to the header column it overlaps most (so empty cells keep their place); otherwise pieces are
    split on runs of 2+ spaces. Blank lines become [] separators."""
    head, wordwise = None, False
    for i, l in enumerate(lines[:80]):
        ch = _chunks(l)
        if len(ch) >= 3 and _header_map([c[2] for c in ch]):
            head = (i, ch)
            break
        words = [(m.start(), m.end(), m.group(0)) for m in re.finditer(r"\S+", l)]
        if 3 <= len(words) <= 10 and all(_classify_header(w[2]) for w in words) and _header_map([w[2] for w in words]):
            head, wordwise = (i, words), True
            break
    if head is None:
        return [[c[2] for c in _chunks(l)] if l.strip() else [] for l in lines]
    i0, hc = head
    starts = [c[0] for c in hc]
    bounds = [(starts[k] if k else 0, starts[k + 1] if k + 1 < len(starts) else 10 ** 6) for k in range(len(starts))]
    rows = [[c[2] for c in _chunks(l)] if l.strip() else [] for l in lines[:i0]] + [[c[2] for c in hc]]
    for l in lines[i0 + 1:]:
        if not l.strip():
            rows.append([])
            continue
        row = [""] * len(hc)
        pieces = [(m.start(), m.end(), m.group(0)) for m in re.finditer(r"\S+", l)] if wordwise else _chunks(l)
        if not wordwise and len(pieces) == len(hc):
            rows.append([p[2] for p in pieces])          # one piece per column: keep the order (proportional fonts)
            continue
        for s, e, t in pieces:
            ov = [max(0, min(e, b) - max(s, a)) for a, b in bounds]
            k = max(range(len(ov)), key=lambda x: (ov[x], -abs(starts[x] - s)))
            if ov[k] == 0:
                k = min(range(len(starts)), key=lambda x: abs(starts[x] - s))
            row[k] = (row[k] + " " + t).strip()
        rows.append(row)
    return rows


# ----------------------------------------------------------------------------------------------- orchestration
def _finish(items):
    seen, out = set(), []
    auto = 0
    for it in items:
        for k in ("make", "catalog", "description", "unit", "spec"):
            it[k] = re.sub(r"\s+", " ", it[k] or "").strip()
        if not it["line"] or it["line"] in seen:
            auto += 1
            n = len(out) + 1
            while str(n) in seen:
                n += 1
            if it["line"]:
                it["notes"].append(f"duplicate line number {it['line']} renumbered")
            it["line"] = str(n)
            it["conf"]["line"] = 0.6
        else:
            it["conf"].setdefault("line", 0.97)
        seen.add(it["line"])
        miss = [k for k in ("qty", "unit") if not it[k]]
        if not it["catalog"] and not it["description"]:
            miss.append("catalogue number or description")
        if miss:
            it["notes"].append("not stated in the RFQ: " + ", ".join(miss))
        confs = [v for k, v in it["conf"].items() if k in ("qty", "catalog", "description", "make") and it.get(k)]
        it["confidence"] = round(min(confs), 2) if confs else 0.0
        it["review"] = it["confidence"] < 0.85 or bool(miss)
        out.append(it)
    return out


def extract(blocks, extra_brands=()):
    """blocks -> {'items': [...], 'strategy': str, 'candidates': {strategy: count}}"""
    tables = [b[1] for b in blocks if b[0] == "table"]
    text = [l for b in blocks if b[0] == "text" for l in b[1]]
    layouts = [b[1] for b in blocks if b[0] == "layout"]
    layout = layouts[0] if layouts else []
    results = {}
    t_items, seen = [], set()
    for t in tables:
        for i in table_items(t, extra_brands):
            key = (i["catalog"].casefold(), i["description"].casefold(), i["qty"])
            if key not in seen:                  # the same table delivered twice (HTML + text part of an e-mail)
                seen.add(key)
                t_items.append(i)
    results["table"] = t_items
    for k, lay in enumerate(layouts):
        results["layout-table" + (str(k) if k else "")] = table_items(layout_rows(lay), extra_brands)
    all_text = text + layout if not text else text
    results["numbered"] = block_items(all_text, extra_brands)
    results["lines"] = line_items(all_text, extra_brands)
    results["prose"] = prose_items(all_text, extra_brands)
    if layout and text:
        results["numbered-layout"] = block_items(layout, extra_brands)
    # tables found in Word/Excel plus numbered text OUTSIDE tables
    if t_items and results["numbered"]:
        tcats = {(i["catalog"] or i["description"]).casefold() for i in t_items}
        tlines = {i["line"] for i in t_items if i["line"]}
        extra = [i for i in results["numbered"] if (i["catalog"] or i["description"]).casefold() not in tcats
                 and i["line"] not in tlines and not any(i["catalog"] and i["catalog"] in t["source"] for t in t_items)]
        if extra and len(extra) == len(results["numbered"]):
            results["table+numbered"] = t_items + extra
    best = max(results.items(), key=lambda kv: (round(_score(kv[1]), 3), "table" in kv[0]))
    return {"items": _finish([dict(i) for i in best[1]]), "strategy": best[0],
            "candidates": {k: len(v) for k, v in results.items()}}


def text_blocks(raw):
    """Blocks for plain text: the lines, a delimited table (TSV / pipe / ; / ,) if the text is one, and the layout."""
    lines = (raw or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks = [("text", lines)]
    nonblank = [l for l in lines if l.strip()]
    for d in ("\t", "|", ";", ","):
        rows = [(next(csv.reader([l], delimiter=d)) if d != "|" else l.split(d)) for l in lines if l.count(d) >= 2]
        if d in (",", ";") and sum(1 for l in lines if l.count(d) >= 2 and (_START.match(l) or _BULLET.match(l))) >= 0.5 * max(1, len(rows)):
            continue                              # a list of numbered / bulleted lines that happen to contain commas
        widths = [len(r) for r in rows]
        common = max(set(widths), key=widths.count) if widths else 0
        if d in (",", ";") and widths.count(common) < 0.8 * len(rows):
            continue
        if len(rows) >= 2 and len(rows) >= 0.3 * len(nonblank):
            if d == "|":
                rows = [r[1:-1] if len(r) > 2 and not r[0].strip() and not r[-1].strip() else r for r in rows]
                rows = [r for r in rows if not all(re.fullmatch(r"[:\s-]*", c) for c in r)]
            blocks.append(("table", rows))
            break
    if any(re.search(r"\S\s{3,}\S", l) for l in lines):
        blocks.append(("layout", lines))
    return blocks


def extract_text(raw, extra_brands=()):
    """Convenience: pasted text / email body."""
    return extract(text_blocks(raw), extra_brands)
