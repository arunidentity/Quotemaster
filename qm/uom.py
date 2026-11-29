"""Unit, pack and volume logic. Nothing here converts silently: callers receive an explicit
calculation record and must acknowledge it (or the quote cannot be approved)."""
import re
from decimal import Decimal

PIECES = {"ea", "each", "pc", "pcs", "piece", "pieces", "unit", "units", "nos", "no"}
_KIND = {**{k: "piece" for k in PIECES},
         **{k: "pack" for k in ("pk", "pack", "packs", "pkt", "packet")},
         **{k: "box" for k in ("bx", "box", "boxes")},
         **{k: "set" for k in ("set", "sets")}, **{k: "kit" for k in ("kit", "kits")},
         **{k: "case" for k in ("cs", "case", "cases", "ctn", "carton")},
         **{k: "bottle" for k in ("btl", "bottle", "bottles")}}


def unit_kind(s):
    s = (s or "").strip().casefold().rstrip(".")
    return _KIND.get(s, s)


_PACK_WORDS = r"(?:pack|pk|box|bx|case|cs|bag|carton|ctn|bottle|btl|rack|kit|set)s?"
_P1 = re.compile(rf"\b{_PACK_WORDS}\s*(?:of|/|:)\s*([0-9][0-9,]*)", re.I)          # pack of 100, pk/1000
_P2 = re.compile(rf"\b([0-9][0-9,]*)\s*(?:[a-z]+)?\s*(?:per|/)\s*{_PACK_WORDS}\b", re.I)  # 100 per box
_P3 = re.compile(r"\b([0-9][0-9,]*)\s*[a-z]+\s*[x×]\s*([0-9][0-9,]*)\b", re.I)        # 10 racks x 96 tips


def parse_pack_sizes(text):
    """All pack sizes stated in `text` as a sorted set of ints (empty if none)."""
    found = set()
    if not text:
        return found
    for m in _P1.finditer(text):
        found.add(int(m.group(1).replace(",", "")))
    for m in _P2.finditer(text):
        found.add(int(m.group(1).replace(",", "")))
    for m in _P3.finditer(text):
        # "10 racks x 96 tips": the multiplied total is the pack; the leading factor is not a pack size.
        found.discard(int(m.group(1).replace(",", "")))
        found.add(int(m.group(1).replace(",", "")) * int(m.group(2).replace(",", "")))
    return found


def pack_size(text):
    """Single unambiguous pack size or None. Ambiguity (two different sizes) returns None."""
    s = parse_pack_sizes(text)
    return next(iter(s)) if len(s) == 1 else None


def pack_conversion(req_qty, req_uom, off_qty, off_uom, size=None):
    """Explicit requested-vs-offered conversion record. status:
    SAME (same unit kind and qty), CONVERSION (pack arithmetic shown, must be acknowledged),
    NEEDS_REVIEW (cannot be derived: missing/ambiguous pack size or different non-piece kinds),
    QTY_DIFFERENT (same unit kind, different qty)."""
    rk, ok = unit_kind(req_uom), unit_kind(off_uom)
    req_qty, off_qty = Decimal(req_qty), Decimal(off_qty)
    if rk == ok:
        if req_qty == off_qty:
            return {"status": "SAME", "calculation": f"{req_qty} {req_uom} requested = {off_qty} {off_uom} offered"}
        return {"status": "QTY_DIFFERENT",
                "calculation": f"{req_qty} {req_uom} requested; {off_qty} {off_uom} offered"}
    if rk == "piece" and ok in ("pack", "box", "case", "set", "kit", "bottle") and size:
        supplied = off_qty * size
        return {"status": "CONVERSION", "pack_size": size, "supplied_units": supplied,
                "covers_request": supplied >= req_qty, "exact": supplied == req_qty,
                "calculation": f"{off_qty} {off_uom} x {size} per {ok} = {supplied} pieces; requested {req_qty} {req_uom}"}
    if ok == "piece" and rk in ("pack", "box", "case", "set", "kit", "bottle") and size:
        needed = req_qty * size
        return {"status": "CONVERSION", "pack_size": size, "supplied_units": off_qty,
                "covers_request": off_qty >= needed, "exact": off_qty == needed,
                "calculation": f"{req_qty} {req_uom} x {size} per {rk} = {needed} pieces; offered {off_qty} {off_uom}"}
    return {"status": "NEEDS_REVIEW",
            "calculation": f"{req_qty} {req_uom} requested vs {off_qty} {off_uom} offered: pack size "
                           + ("is ambiguous" if size is None else "cannot be applied") + "; human confirmation required"}


_VOL = re.compile(r"([0-9][0-9,]*\.?[0-9]*)\s*(µl|μl|ul|ml|l|litre|liter|litres|liters)\b", re.I)
_TO_ML = {"µl": Decimal("0.001"), "μl": Decimal("0.001"), "ul": Decimal("0.001"), "ml": Decimal(1),
          "l": Decimal(1000), "litre": Decimal(1000), "liter": Decimal(1000),
          "litres": Decimal(1000), "liters": Decimal(1000)}


def volume_ml(text):
    """Volume in mL for a single stated volume ('1,000 mL', '1 L', '500 µL'); None if absent/ambiguous."""
    ms = _VOL.findall(text or "")
    if len(ms) != 1:
        return None
    n, u = ms[0]
    return Decimal(n.replace(",", "")) * _TO_ML[u.casefold()]


def volume_range_ml(text):
    """(lo, hi) mL for '20–200 µL' / '1,000-5,000 µL' (unit stated once at the end); None otherwise."""
    m = re.search(r"([0-9][0-9,]*\.?[0-9]*)\s*[-–—]\s*([0-9][0-9,]*\.?[0-9]*)\s*(µl|μl|ul|ml|l)\b", text or "", re.I)
    if not m:
        return None
    f = _TO_ML[m.group(3).casefold()]
    return Decimal(m.group(1).replace(",", "")) * f, Decimal(m.group(2).replace(",", "")) * f


_CONC = re.compile(r"([0-9][0-9,]*\.?[0-9]*)\s*(mg/l|g/l|ppm|ppb|%|mol/l|m|mm|n)\b", re.I)


def concentration(text):
    """(value, unit) for a single stated concentration, else None. ppm and mg/L are NOT treated as
    interchangeable here (that depends on the matrix); comparison returns 'review'."""
    ms = _CONC.findall(text or "")
    if len(ms) != 1:
        return None
    return Decimal(ms[0][0].replace(",", "")), ms[0][1].casefold()


def compare_concentration(a, b):
    ca, cb = concentration(a), concentration(b)
    if not ca or not cb:
        return "unverified"
    if ca == cb:
        return "match"
    if ca[0] == cb[0] and {ca[1], cb[1]} == {"ppm", "mg/l"}:
        return "review"   # 1 ppm = 1 mg/L only for dilute aqueous solutions
    return "mismatch"
