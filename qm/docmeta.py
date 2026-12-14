"""Display helpers shared by the Word, PDF and Excel quotation writers (V2.5.0).

The stored quotation number stays `MIQS<no>`; documents show `MIQS<no>/<yy>/<initials>` like the approved references.
Nothing here touches the database, the numbering ledger or the quotation history."""
import re
from datetime import datetime

NUMBER_RE = re.compile(r"^MIQS\d+$", re.I)
FALLBACK_INITIALS = "AV"           # legacy single-user mode (no accounts yet): the standing MILAB sales engineer
TOTALS_MODES = ("summary", "vat_note")
HEADER_CHOICES = ("RFQ NO.", "ITEM")
VAT_NOTE = "VAT of {rate}% WILL BE APPLICABLE TO ABOVE PRICES"


def initials_of(name):
    """'Arun Vijayan' -> 'AV'; 'arun.vijayan' -> 'AV'; one word -> its first two letters."""
    parts = [p for p in re.split(r"[\s._\-]+", (name or "").strip()) if p and p[0].isalpha()]
    if not parts:
        return ""
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()


def stamp_initials(job, user, overwrite=False):
    """Record the preparer's initials in the quotation (called when it is submitted or released)."""
    if not user:
        return
    meta = job.setdefault("meta", {})
    if overwrite or not (meta.get("prepared_initials") or "").strip():
        ini = initials_of(user.get("display_name") or user.get("username"))
        if ini:
            meta["prepared_initials"] = ini


def _year(meta):
    m = re.search(r"(20\d\d)", str(meta.get("date") or ""))
    return (m.group(1) if m else str(datetime.now().year))[-2:]


def display_number(meta):
    num = (meta.get("number") or "").strip()
    if not num:
        return "[REFERENCE PENDING]"
    if not NUMBER_RE.match(num):
        return num                                   # an already formatted or foreign number is shown exactly as stored
    ini = (meta.get("prepared_initials") or "").strip().upper() or FALLBACK_INITIALS
    return "%s/%s/%s" % (num.upper(), _year(meta), ini)


def footer_short(meta):
    """Footer text after 'MILAB SCIENTIFIC /': short customer name plus the project short name; never a quotation number."""
    short = (meta.get("footer") or "").strip()
    num = (meta.get("number") or "").strip()
    if num and num.lower() in short.lower():
        short = re.sub(re.escape(num), "", short, flags=re.I).strip(" /-")
    title = (meta.get("title") or "").strip()
    if title and title.lower() not in short.lower():
        short = (short + " " + title).strip()
    return short


def totals_mode(meta):
    m = (meta.get("totals_mode") or "summary").strip().lower().replace(" ", "_")
    return m if m in TOTALS_MODES else "summary"


def header_label(meta):
    h = (meta.get("rfq_header") or "RFQ NO.").strip().upper()
    return "ITEM" if h.startswith("ITEM") else "RFQ NO."


def vat_note(calc):
    r = calc.get("vat_rate")
    rate = (f"{r.normalize():f}" if r is not None else "5")
    return VAT_NOTE.format(rate=rate)
