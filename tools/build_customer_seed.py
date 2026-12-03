"""Build the MILAB customer-master seed from the Tally address-book workbook ("Customer List Milab.xlsx").

CONFIDENTIAL OUTPUT: the seed holds real customer names, addresses, TRNs and contacts. It is written to the path you give and must only
live in a PRIVATE repository / the installer. Nothing is invented: a value that is not in the workbook stays empty; values that cannot
be a real value (a Tally internal number in the TRN column, '0' phone numbers, 'Not Applicable' states) are dropped and counted.

Usage: python tools/build_customer_seed.py "Customer List Milab.xlsx" seed/customers_seed.json
"""
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from qm import customers as C  # noqa: E402

EMIRATE = {"dubai": "Dubai", "abu dhabi": "Abu Dhabi", "sharjah": "Sharjah", "ajman": "Ajman", "fujairah": "Fujairah",
           "ras al-khaimah": "Ras Al Khaimah", "ras al khaimah": "Ras Al Khaimah", "umm al-quwain": "Umm Al Quwain", "umm al quwain": "Umm Al Quwain"}
COUNTRY = {"uae": "UAE", "sultanate of oman": "Oman", "oman": "Oman"}
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")


def clean(v):
    s = "" if v is None else str(v)
    s = re.sub(r"_x[0-9A-Fa-f]{4}_", " ", s)            # Excel escapes of control characters
    s = re.sub(r"[\x00-\x1f\x7f]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def phone(v):
    s = clean(v)
    if s.endswith(".0"):
        s = s[:-2]
    return "" if not s or re.fullmatch(r"0+", s) else s


def address(v):
    parts = [p.strip() for p in clean(v).split(",")]
    return ", ".join(p for p in parts if p)


def build(path):
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb.worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    wb.close()
    head = [clean(h).lower() for h in rows[0]]
    ix = {h: i for i, h in enumerate(head)}
    need = ("name", "group name", "trn", "contact person", "mobile", "phone", "email id", "state", "country", "website", "address")
    miss = [n for n in need if n not in ix]
    if miss:
        raise SystemExit(f"Unexpected heading row; missing columns: {miss}")
    stats = dict(rows=0, no_name=0, duplicate_rows=0, trn_valid=0, trn_dropped=0, state_dropped=0, with_contact=0, with_email=0, with_phone=0, with_address=0)
    out, seen = [], {}
    for r in rows[1:]:
        g = lambda h: r[ix[h]] if ix[h] < len(r) else None  # noqa: E731
        name = clean(g("name"))
        if not name:
            stats["no_name"] += 1
            continue
        stats["rows"] += 1
        k = C.name_key(name)
        if k in seen:
            stats["duplicate_rows"] += 1
            stats.setdefault("duplicate_names", []).append(name)
            continue
        trn_raw = clean(g("trn"))
        trn = trn_raw if re.fullmatch(r"\d{15}|OM\d{10}", trn_raw) else ""
        if trn_raw:
            stats["trn_valid" if trn else "trn_dropped"] += 1
        st_raw = clean(g("state"))
        emirate = EMIRATE.get(st_raw.lower(), "")
        if st_raw and not emirate:
            stats["state_dropped"] += 1
        country = COUNTRY.get(clean(g("country")).lower(), clean(g("country")))
        emails = [e for e in re.split(r"[;,\s]+", clean(g("email id"))) if EMAIL.match(e)]
        tel = phone(g("mobile")) or phone(g("phone"))
        rec = {"name": name, "ledger_group": clean(g("group name")), "address": address(g("address")), "emirate": emirate, "country": country,
               "phone": tel, "email": "; ".join(emails), "trn": trn, "website": clean(g("website"))}
        contact = clean(g("contact person"))
        if contact:
            rec["contact"] = {"name": contact, "phone": tel, "email": emails[0] if emails else ""}
            stats["with_contact"] += 1
        stats["with_email"] += bool(emails)
        stats["with_phone"] += bool(tel)
        stats["with_address"] += bool(rec["address"])
        seen[k] = len(out)
        out.append(rec)
    out.sort(key=lambda x: x["name"].casefold())
    body = json.dumps(out, ensure_ascii=False, sort_keys=True)
    return {"format": 1, "source": Path(path).name, "source_sheet": "first worksheet (Tally address book)",
            "count": len(out), "sha256": hashlib.sha256(body.encode("utf-8")).hexdigest(), "stats": stats, "customers": out}


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    seed = build(sys.argv[1])
    Path(sys.argv[2]).parent.mkdir(parents=True, exist_ok=True)
    Path(sys.argv[2]).write_text(json.dumps(seed, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"count": seed["count"], **seed["stats"]}, indent=1))
