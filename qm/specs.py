"""Technical-specification extraction and comparison (V2.2).

Pure, deterministic text analysis. It never invents an attribute: an attribute is present only if the text states it.
Comparison returns CONFLICT (both sides state it and they differ), VERIFIED (both state it and they agree) or
UNVERIFIED (the requirement states it, the candidate is silent). A conflict on a critical attribute can never be
overridden by a matching catalogue code, an alias or a historical sale."""
import re
from decimal import Decimal
from functools import lru_cache

from . import uom

# ---------------------------------------------------------------- tokens / keys
_UNIT_FIX = [(re.compile(r"(?<=\d)\s*(?:µl|μl|ul)\b", re.I), " ul"), (re.compile(r"(?<=\d)\s*ml\b", re.I), " ml"),
             (re.compile(r"(?<=\d)\s*(?:litres?|liters?)\b", re.I), " l"), (re.compile(r"(?<=\d)\s*l\b", re.I), " l")]
_SYN = {"polypropylene": "pp", "polyethylene": "pe", "polystyrene": "ps", "gls": "glass", "borosilicate": "borosilicate",
        "tips": "tip", "tubes": "tube", "gloves": "glove", "bottles": "bottle", "plates": "plate", "dishes": "dish",
        "flasks": "flask", "beakers": "beaker", "vials": "vial", "pipettes": "pipette", "cylinders": "cylinder",
        "boxes": "box", "packs": "pack", "racks": "rack", "pieces": "piece", "pcs": "piece", "litre": "l", "liter": "l"}
STOP = {"the", "and", "of", "for", "with", "a", "an", "to", "in", "on", "per", "each", "ea", "pc", "piece", "pack", "box",
        "unit", "units", "no", "nos", "type", "item", "supply", "high", "grade", "quality", "set", "case", "carton"}


def tokens(text):
    return list(_tokens(text or ""))


@lru_cache(maxsize=100_000)          # matching compares the same stock / invoice descriptions for every RFQ line (2.4.1)
def _tokens(text):
    s = " " + text + " "
    for rx, rep in _UNIT_FIX:
        s = rx.sub(rep, s)
    s = re.sub(r"[^A-Za-z0-9.µμ]+", " ", s.lower()).replace("µ", "u").replace("μ", "u")
    out = []
    for t in s.split():
        t = t.strip(".")
        if not t:
            continue
        t = _SYN.get(t, t)
        if len(t) > 3 and t.endswith("s") and not t.endswith("ss") and not t.isdigit() and t not in ("glass", "gps"):
            t = t[:-1]
        out.append(t)
    return tuple(out)


def content_tokens(text):
    return [t for t in tokens(text) if t not in STOP and len(t) > 1 or t.isdigit()]


def normalize_key(text):
    """Order-insensitive canonical key for a free-text product description (used for the crosswalk)."""
    return " ".join(sorted(set(content_tokens(text))))


# ---------------------------------------------------------------- attributes
_CAPPED = re.compile(r"\b(?:ldpe|hdpe|pp|ps|pe|ptfe|glass|polypropylene|polyethylene|nylon|rubber|silicone|pvc|steel)\s+"
                     r"(?:screw\s+|flip\s+|snap\s+)?(?:cap|caps|lid|lids|closure|closures|stopper|stoppers|top|tops|cover|plunger)\b", re.I)
_MATERIALS = [("LDPE", r"\bldpe\b|low[\s-]*density\s+polyethylene"), ("HDPE", r"\bhdpe\b|high[\s-]*density\s+polyethylene"),
              ("PP", r"\bpp\b|polypropylene|polypro\b"), ("PS", r"\bps\b|polystyrene"), ("PET", r"\bpet\b|\bpetg\b|polyethylene\s+terephthalate"),
              ("PTFE", r"\bptfe\b|teflon"), ("PVC", r"\bpvc\b"), ("PC", r"polycarbonate"), ("BOROSILICATE", r"borosilicate|boro\s*3\.3|duran|pyrex"),
              ("GLASS", r"\bglass\b|\bgls\b"), ("NITRILE", r"nitrile"), ("LATEX", r"latex"), ("VINYL", r"\bvinyl\b"),
              ("STEEL", r"stainless|\bss\s?316"), ("PE", r"\bpe\b|polyethylene|polythene")]
_FAMILY = {"LDPE": "PE", "HDPE": "PE"}

# canonical type -> (regex, parent)
_TYPES = [("wash_bottle", r"wash\s*bottle|squeeze\s*bottle|bottle[\s,]*wash", "bottle"), ("reagent_bottle", r"reagent\s*bottle|media\s*bottle|laboratory\s*bottle|bottle[\s,]*reagent|bottle[\s,]*media", "bottle"),
          ("sampling_bottle", r"sampl\w*\s*bottle|bottle[,\s]+lab[,\s]+smplg|\bsmplg\b", "bottle"), ("bottle", r"\bbottle", None),
          ("pipette_tip", r"pipette\s*tip|\btips?\b", "tip"), ("tip", r"\btips?\b", None),
          ("centrifuge_tube", r"centrifuge\s*tube|falcon|conical\s*tube", "tube"), ("microtube", r"micro\s*centrifuge|microtube|eppendorf\s*tube|1\.5\s*ml\s*tube", "tube"),
          ("test_tube", r"test\s*tube|culture\s*tube", "tube"), ("tube", r"\btube", None),
          ("glove", r"\bglove", None), ("beaker", r"\bbeaker", None), ("volumetric_flask", r"volumetric\s*flask", "flask"),
          ("erlenmeyer_flask", r"erlenmeyer|conical\s*flask", "flask"), ("flask", r"\bflask", None), ("cylinder", r"measuring\s*cylinder|graduated\s*cylinder|\bcylinder\b", None),
          ("serological_pipette", r"serological", "pipette"), ("pipette", r"\bpipette(?!\s*tip)", None), ("petri_dish", r"petri|culture\s*dish", None),
          ("microplate", r"microplate|96[\s-]*well|well\s*plate", None), ("vial", r"\bvial", None), ("syringe_filter", r"syringe\s*filter|membrane\s*filter", "filter"),
          ("filter_paper", r"filter\s*paper", "filter"), ("syringe", r"\bsyringe(?!\s*filter)", None), ("cuvette", r"cuvette", None), ("rack", r"\brack\b(?!ed)", None),
          ("funnel", r"funnel", None), ("swab", r"\bswab", None), ("wipe", r"\bwipe", None), ("cap", r"\bcaps?\b(?!\s*\d)", None)]
_PARENT = {n: p for n, _, p in _TYPES if p}
_BRANDS = ["azlon", "pyrex", "duran", "dwk", "vwr", "corning", "nalgene", "eppendorf", "celltreat", "benchmark", "gilson", "fisherbrand",
           "sarstedt", "kartell", "brand", "hirschmann", "thermo", "gibco", "greiner", "axygen", "rainin", "mettler", "sigma", "merck", "hach", "labsolute"]
_GRADES = [("HPLC", r"\bhplc\b"), ("LCMS", r"\blc[\s/-]*ms\b"), ("GC", r"\bgc\b|gas\s*chromatography"), ("ACS", r"\bacs\b"),
           ("AR", r"\bAR\b|\bA\.R\.|analytical\s*reagent"), ("MOLBIO", r"molecular\s*biology"), ("CELLCULTURE", r"cell\s*culture"),
           ("TECHNICAL", r"\btechnical\s*grade|\bLR\b|laboratory\s*reagent")]


def _materials(text):
    clean = _CAPPED.sub(" ", text or "")
    found = []
    for name, rx in _MATERIALS:
        if re.search(rx, clean, re.I):
            found.append(name)
    # drop generic labels subsumed by a specific one found in the same text
    if "PE" in found and any(m in found for m in ("LDPE", "HDPE")):
        found.remove("PE")
    if "GLASS" in found and "BOROSILICATE" in found:
        found.remove("GLASS")
    return found


def _types(text):
    t = text or ""
    names = [n for n, rx, _ in _TYPES if re.search(rx, t, re.I)]
    if "pipette_tip" in names and "tip" in names:
        names.remove("tip")
    if len(names) > 1:                      # accessories named inside another product's text ("GL45 cap", "96 tips/rack")
        names = [n for n in names if n not in ("cap", "rack")] or names
    # a specific bottle type hides the generic one; keep ancestors for compatibility checks separately
    return names


def type_closure(names):
    out = set(names)
    for n in list(names):
        while n in _PARENT:
            n = _PARENT[n]
            out.add(n)
    return out


def _capacities(text):
    vals, rng = [], None
    m = re.search(r"([0-9][0-9,]*\.?[0-9]*)\s*[-–—]\s*([0-9][0-9,]*\.?[0-9]*)\s*(µl|μl|ul|ml|l)\b", text or "", re.I)
    if m:
        rng = uom.volume_range_ml(m.group(0))
    for n, u in re.findall(r"(?<![\w.])([0-9][0-9,]*\.?[0-9]*)\s*(µl|μl|ul|ml|litres?|liters?|l)\b", text or "", re.I):
        key = {"litre": "l", "litres": "l", "liter": "l", "liters": "l"}.get(u.casefold(), u.casefold())
        try:
            vals.append(Decimal(n.replace(",", "")) * uom._TO_ML[key])
        except Exception:
            pass
    return sorted(set(vals)), rng


def extract(text):
    """-> attribute dict. Only stated attributes are present."""
    t = text or ""
    a = {}
    mats = _materials(t)
    if mats:
        a["materials"] = mats
    types = _types(t)
    if types:
        a["types"] = types
    caps, rng = _capacities(t)
    if caps:
        a["capacity_ml"] = caps
    if rng:
        a["capacity_range_ml"] = rng
    if re.search(r"non[\s-]*sterile|not\s+sterile|unsterile", t, re.I):
        a["sterile"] = False
    elif re.search(r"\bsterile\b|sterili[sz]ed|\bgamma\b|irradiated|\beo\s*sterile", t, re.I):
        a["sterile"] = True
    if re.search(r"\btips?\b", t, re.I):
        if re.search(r"non[\s-]*filter|unfilter|without\s+filter|no\s+filter", t, re.I):
            a["filter"] = False
        elif re.search(r"filter|barrier|aerosol", t, re.I):
            a["filter"] = True
    if re.search(r"wide[\s-]*(?:neck|mouth)|\bwm\b", t, re.I):
        a["neck"] = "wide"
    elif re.search(r"narrow[\s-]*(?:neck|mouth)|\bnm\b", t, re.I):
        a["neck"] = "narrow"
    m = re.search(r"\bGL\s?-?(\d{2})\b", t, re.I)
    if m:
        a["thread"] = "GL" + m.group(1)
    m = re.search(r"\bsize[:\s]*(xxs|xs|s|m|l|xl|xxl)\b", t, re.I) or re.search(r"\b(xs|xl|xxl)\b", t, re.I)
    if "glove" in (a.get("types") or []) and not m:
        loose = re.findall(r"(?<![\w/])(xxs|xs|s|m|l|xl|xxl)(?![\w/])", t, re.I)
        if len(set(x.upper() for x in loose)) == 1:
            a["size"] = loose[0].upper()
    if m and "glove" in (a.get("types") or []):
        a["size"] = m.group(1).upper()
    elif m and re.search(r"\bsize\b", t, re.I) and m.group(0).lower().startswith("size"):
        a["size"] = m.group(1).upper()
    if re.search(r"powder[\s-]*free|non[\s-]*powder|powderless", t, re.I):
        a["powder"] = False
    elif re.search(r"\bpowdered\b", t, re.I):
        a["powder"] = True
    grades = [g for g, rx in _GRADES if re.search(rx, t, re.I if g not in ("AR",) else 0) or (g == "AR" and re.search(r"analytical\s*reagent", t, re.I))]
    if grades:
        a["grades"] = grades
    p = uom.pack_size(t)
    if p:
        a["pack"] = p
    b = [x for x in _BRANDS if re.search(r"\b" + x + r"\b", t, re.I)]
    if b:
        a["brands"] = b
    return a


# ---------------------------------------------------------------- comparison
CRITICAL = ("type", "material", "capacity", "sterile", "filter", "neck", "thread", "size", "powder", "grade")


def _cmp_material(r, c):
    R, C = set(r), set(c)
    if R & C:
        return "VERIFIED"
    # family / subtype logic: requested generic, offered specific (or reverse) is compatible but unconfirmed
    for x in R:
        for y in C:
            if _FAMILY.get(y) == x or _FAMILY.get(x) == y:
                return "UNVERIFIED"
            if (x, y) == ("GLASS", "BOROSILICATE"):
                return "VERIFIED"
            if (x, y) == ("BOROSILICATE", "GLASS"):
                return "UNVERIFIED"
    return "CONFLICT"


def _cmp_capacity(r, c):
    rv, cv = set(r.get("capacity_ml") or []), set(c.get("capacity_ml") or [])
    if not rv:
        return None
    if not cv and not c.get("capacity_range_ml"):
        return "UNVERIFIED"
    if rv & cv and len(cv) == 1:
        return "VERIFIED"
    if rv & cv:
        return "UNVERIFIED"      # several volumes stated, one matches: a human must confirm which applies
    if c.get("capacity_range_ml") and not cv:
        lo, hi = c["capacity_range_ml"]
        return "UNVERIFIED" if all(lo <= x <= hi for x in rv) else "CONFLICT"
    return "CONFLICT"


def _cmp_type(r, c):
    R, C = r.get("types") or [], c.get("types") or []
    if not R:
        return None
    if not C:
        return "UNVERIFIED"
    Rc, Cc = type_closure(R), type_closure(C)
    r_leaf = {n for n in R if not any(_PARENT.get(m) == n for m in R)}
    c_leaf = {n for n in C if not any(_PARENT.get(m) == n for m in C)}
    if r_leaf & Cc:
        return "VERIFIED" if (r_leaf & c_leaf or not (c_leaf - Rc)) else "VERIFIED"
    if Rc & Cc:                       # same family, different (or only generic) member
        specific_r = {n for n in r_leaf if n in _PARENT}
        specific_c = {n for n in c_leaf if n in _PARENT}
        if specific_r and specific_c and not (specific_r & specific_c):
            return "CONFLICT"
        return "UNVERIFIED"
    return "CONFLICT"


def compare(req, cand):
    """req/cand are extract() dicts -> {'conflicts': [...], 'verified': [...], 'unverified': [...], 'flags': [...]}"""
    conflicts, verified, unverified, flags = [], [], [], []

    def put(attr, res, rv, cv):
        if res == "CONFLICT":
            conflicts.append({"attr": attr, "requested": rv, "offered": cv})
        elif res == "VERIFIED":
            verified.append(attr)
        elif res == "UNVERIFIED":
            unverified.append({"attr": attr, "requested": rv, "offered": cv or "not stated"})

    t = _cmp_type(req, cand)
    if t:
        put("type", t, "/".join(req.get("types", [])), "/".join(cand.get("types", [])))
    if req.get("materials"):
        put("material", _cmp_material(req["materials"], cand["materials"]) if cand.get("materials") else "UNVERIFIED",
            "/".join(req["materials"]), "/".join(cand.get("materials", [])))
    cap = _cmp_capacity(req, cand)
    if cap:
        put("capacity", cap, ", ".join(f"{x:f}".rstrip("0").rstrip(".") + " mL" for x in req["capacity_ml"]),
            ", ".join(f"{x:f}".rstrip("0").rstrip(".") + " mL" for x in cand.get("capacity_ml", [])))
    for attr in ("sterile", "filter", "neck", "thread", "size", "powder"):
        if attr in req:
            if attr not in cand:
                put(attr, "UNVERIFIED", req[attr], None)
            else:
                put(attr, "VERIFIED" if req[attr] == cand[attr] else "CONFLICT", req[attr], cand[attr])
    if req.get("grades"):
        if not cand.get("grades"):
            put("grade", "UNVERIFIED", "/".join(req["grades"]), None)
        else:
            put("grade", "VERIFIED" if set(req["grades"]) & set(cand["grades"]) else "CONFLICT", "/".join(req["grades"]), "/".join(cand["grades"]))
    if req.get("brands") and cand.get("brands") and not (set(req["brands"]) & set(cand["brands"])):
        flags.append("MANUFACTURER DIFFERS from the one named in the RFQ (%s vs %s)" % ("/".join(req["brands"]), "/".join(cand["brands"])))
    if req.get("pack") and cand.get("pack") and req["pack"] != cand["pack"]:
        flags.append("PACK SIZE DIFFERS: RFQ %s, stock %s" % (req["pack"], cand["pack"]))
    elif req.get("pack") and not cand.get("pack"):
        flags.append("stock pack size not stated: confirm pack before quoting")
    return {"conflicts": conflicts, "verified": verified, "unverified": unverified, "flags": flags}


def overlap_score(req_text, cand_text):
    """Share of the requirement's content tokens present in the candidate text (0..1)."""
    r = set(content_tokens(req_text))
    if not r:
        return 0.0
    return len(r & set(content_tokens(cand_text))) / len(r)
