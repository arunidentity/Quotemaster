"""Combining the three RFQ input methods in ONE quotation (V2.4.0): pasted e-mail, uploaded file, typed text / manual lines.

* `read_commercial` picks up delivery / payment / validity / RFQ reference / the writer's name and organisation from an e-mail. These are
  only SUGGESTIONS shown to the operator - nothing is applied silently and nothing is invented.
* `add_rows` appends rows from any source (each remembers where it came from) and renumbers the RFQ line numbers.
* `find_duplicates` / `resolve_duplicates` detect the same product asked twice (same manufacturer + catalogue number, or the same
  description with no catalogue number); the operator decides to MERGE (quantities added when the unit matches) or KEEP both."""
import re

_DELIV = re.compile(r"(?im)^\W*(?:required\s+)?(?:delivery|deliver(?:y)?\s+(?:time|period|terms)|lead\s*time)\s*[:\-–]?\s*(.+?)\s*$")
_PAY = re.compile(r"(?im)^\W*(?:payment(?:\s+terms?)?|terms\s+of\s+payment)\s*[:\-–]?\s*(.+?)\s*$")
_VALID = re.compile(r"(?im)^\W*(?:validity|quote\s+validity|offer\s+validity)\s*[:\-–]?\s*(.+?)\s*$")
_REF = re.compile(r"(?im)\b(?:rfq|rfp|enquiry|inquiry|pr|prf|reference|ref)\s*(?:no\.?|number|#|:)?\s*[:\-#]?\s*([A-Z0-9][A-Z0-9/\-_.]{3,30})\b")
_SIGN = re.compile(r"(?im)^\s*(?:best\s+regards|kind\s+regards|regards|thanks(?:\s+and\s+regards)?|thank\s+you|sincerely|warm\s+regards|br)\s*[,.!]?\s*$")
_BAD_NAME = re.compile(r"(?i)\b(tel|mob|mobile|phone|email|e-mail|fax|www|http|po\s*box|p\.o|dubai|abu dhabi|sharjah|uae|llc)\b|[@\d]")


def read_commercial(text):
    """-> {'delivery','payment','validity','rfq_ref','concerned','organisation'} - empty string when the text does not say."""
    t = text or ""
    out = {"delivery": "", "payment": "", "validity": "", "rfq_ref": "", "concerned": "", "organisation": ""}
    for key, rx in (("delivery", _DELIV), ("payment", _PAY), ("validity", _VALID)):
        m = rx.search(t)
        if m and len(m.group(1)) <= 80:
            out[key] = m.group(1).strip(" .;")
    m = _REF.search(t)
    if m and re.search(r"\d", m.group(1)):
        out["rfq_ref"] = m.group(1).strip(".")
    lines = [ln.strip() for ln in t.replace("\r", "").split("\n")]
    for i, ln in enumerate(lines):
        if _SIGN.match(ln):
            tail = [x for x in lines[i + 1:i + 6] if x]
            if tail and not _BAD_NAME.search(tail[0]) and 2 <= len(tail[0]) <= 40:
                out["concerned"] = tail[0].strip(" ,.")
                for org in tail[1:4]:
                    if len(org) <= 60 and not re.search(r"[@\d]|(?i:tel|mob|www|http)", org):
                        out["organisation"] = org.strip(" ,.")
                        break
            break
    if not out["organisation"]:
        m = re.search(r"@([A-Za-z0-9\-]+)\.[A-Za-z.]+", t)
        if m and m.group(1).lower() not in {"gmail", "yahoo", "hotmail", "outlook", "icloud", "live", "aol", "mail"}:
            out["organisation_hint_from_email_domain"] = m.group(1)
    return out


def _fold(s):
    return re.sub(r"[^a-z0-9]+", "", str(s or "").casefold())


def add_rows(existing, new_rows, source):
    """Append `new_rows` (copied) to `existing`, tag their source and renumber the RFQ lines 1..n. Returns the new list."""
    rows = [dict(r) for r in existing]
    for r in new_rows:
        r = dict(r)
        r["source"] = source
        rows.append(r)
    return renumber(rows)


def renumber(rows):
    for n, r in enumerate(rows, 1):
        r["id"] = str(n)
    return rows


def _key(r):
    cat = _fold(r.get("rfq_catalog") or r.get("catalog"))
    if cat:
        return ("code", _fold(r.get("rfq_make") or r.get("make")), cat)
    t = _fold(r.get("title"))
    return ("text", "", t) if t else None


def find_duplicates(rows):
    """Groups of row indexes that look like the same product: [{'indexes': [0, 3], 'why': '...'}]. A catalogue number match ignores the
    manufacturer only when one of the two rows has no manufacturer written."""
    groups, seen = [], {}
    for i, r in enumerate(rows):
        k = _key(r)
        if k is None:
            continue
        hit = None
        for kk, gi in seen.items():
            if kk[0] == k[0] and kk[2] == k[2] and (kk[1] == k[1] or not kk[1] or not k[1]):
                hit = gi
                break
        if hit is None:
            seen[k] = len(groups)
            groups.append({"indexes": [i], "why": ("same catalogue number " + (r.get("rfq_catalog") or r.get("catalog", ""))) if k[0] == "code" else "same description"})
        else:
            groups[hit]["indexes"].append(i)
    return [g for g in groups if len(g["indexes"]) > 1]


def resolve_duplicates(rows, decisions):
    """decisions: {group_first_index: 'merge' | 'keep'}. Merge adds the quantities when the units match (else it keeps both and says why).
    -> (new_rows, notes)."""
    rows = [dict(r) for r in rows]
    drop, notes = set(), []
    for g in find_duplicates(rows):
        first = g["indexes"][0]
        if decisions.get(first) != "merge":
            continue
        base = rows[first]
        for j in g["indexes"][1:]:
            other = rows[j]
            bu, ou = (base.get("uom") or "").casefold(), (other.get("uom") or "").casefold()
            if bu != ou:
                notes.append(f"Lines {base['id']} and {other['id']} use different units ({base.get('uom')} / {other.get('uom')}); both kept.")
                continue
            try:
                from decimal import Decimal
                base["qty"] = format(Decimal(str(base["qty"])) + Decimal(str(other["qty"])), "f")
                base["rfq_qty"] = base["qty"]
                drop.add(j)
                notes.append(f"Merged line {other['id']} into line {base['id']} (quantity now {base['qty']}).")
            except Exception:
                notes.append(f"Lines {base['id']} and {other['id']} have a quantity that cannot be added; both kept.")
    return renumber([r for i, r in enumerate(rows) if i not in drop]), notes


def quantity_warnings(rows):
    """Plain-English warnings: missing or unusual quantities (never changed automatically)."""
    out = []
    for r in rows:
        q = str(r.get("qty") or "").strip()
        if not q:
            out.append(f"Line {r.get('id')}: quantity is missing.")
        else:
            try:
                if float(q.replace(",", "")) <= 0:
                    out.append(f"Line {r.get('id')}: quantity must be more than zero.")
                elif float(q.replace(",", "")) > 100000:
                    out.append(f"Line {r.get('id')}: quantity {q} is very large - please check.")
            except ValueError:
                out.append(f"Line {r.get('id')}: quantity '{q}' is not a number.")
        if not (r.get("title") or r.get("rfq_catalog") or r.get("catalog")):
            out.append(f"Line {r.get('id')}: no description or catalogue number.")
    return out
