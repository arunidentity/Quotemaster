"""Laboratory manufacturer / brand dictionary used to RECOGNISE a manufacturer named in an RFQ.

Recognition only: a name is reported when the RFQ text contains it (whole words, case-insensitive). Nothing is inferred
from a catalogue number. Manufacturers present in the local stock database are added at run time (extra_names)."""
import re

# canonical name -> aliases (the canonical name itself is always an alias)
BRANDS = {
    "Thermo Scientific": ["Thermo Scientific", "Thermo Sci", "Thermo Scientific Nunc", "Thermo Scientific Nalgene"],
    "Thermo Fisher Scientific": ["Thermo Fisher Scientific", "Thermo Fisher", "ThermoFisher", "Thermofisher", "TFS"],
    "Thermo": ["Thermo"],
    "Fisher Scientific": ["Fisher Scientific", "Fisherbrand", "Fisher"],
    "Invitrogen": ["Invitrogen"], "Applied Biosystems": ["Applied Biosystems", "ABI"], "Gibco": ["Gibco"],
    "Nunc": ["Nunc"], "Nalgene": ["Nalgene"], "Sorvall": ["Sorvall"], "Heraeus": ["Heraeus"], "Pierce": ["Pierce"],
    "Gilson": ["Gilson"], "Eppendorf": ["Eppendorf"], "Sartorius": ["Sartorius", "Biohit"], "Rainin": ["Rainin"],
    "Mettler Toledo": ["Mettler Toledo", "Mettler-Toledo", "Mettler"], "Ohaus": ["Ohaus"], "Socorex": ["Socorex"],
    "Hamilton": ["Hamilton"], "Brand": ["BRAND GmbH", "Brand"], "Vitlab": ["Vitlab"], "Kartell": ["Kartell"],
    "Corning": ["Corning", "Costar", "Falcon", "Pyrex"], "Axygen": ["Axygen"], "Greiner Bio-One": ["Greiner Bio-One", "Greiner Bio One", "Greiner"],
    "Sarstedt": ["Sarstedt"], "Starlab": ["Starlab"], "Biologix": ["Biologix"], "SPL Life Sciences": ["SPL Life Sciences", "SPL"],
    "Simport": ["Simport"], "Labnet": ["Labnet"], "Benchmark Scientific": ["Benchmark Scientific", "Benchmark"],
    "Merck": ["Merck", "Merck Millipore", "MilliporeSigma"], "Sigma-Aldrich": ["Sigma-Aldrich", "Sigma Aldrich", "Sigma", "Aldrich"],
    "Millipore": ["Millipore"], "Supelco": ["Supelco"], "Fluka": ["Fluka"], "Honeywell": ["Honeywell"],
    "Whatman": ["Whatman"], "Cytiva": ["Cytiva", "GE Healthcare"], "Pall": ["Pall"], "Macherey-Nagel": ["Macherey-Nagel", "Macherey Nagel", "MN"],
    "Bio-Rad": ["Bio-Rad", "BioRad", "Bio Rad"], "Qiagen": ["Qiagen"], "Promega": ["Promega"], "New England Biolabs": ["New England Biolabs", "NEB"],
    "Roche": ["Roche"], "Takara": ["Takara"], "Agilent": ["Agilent", "Agilent Technologies"], "Waters": ["Waters"],
    "Shimadzu": ["Shimadzu"], "PerkinElmer": ["PerkinElmer", "Perkin Elmer", "Revvity"], "Phenomenex": ["Phenomenex"], "Restek": ["Restek"],
    "Hettich": ["Hettich"], "Hermle": ["Hermle"], "Beckman Coulter": ["Beckman Coulter", "Beckman"], "Heidolph": ["Heidolph"],
    "IKA": ["IKA"], "Memmert": ["Memmert"], "Binder": ["Binder"], "Julabo": ["Julabo"], "Grant Instruments": ["Grant Instruments", "Grant"],
    "Hanna Instruments": ["Hanna Instruments", "Hanna"], "Labconco": ["Labconco"], "Esco": ["Esco"], "NuAire": ["NuAire"],
    "Duran": ["Duran", "DWK", "DWK Life Sciences", "Schott Duran"], "Schott": ["Schott"], "Kimble": ["Kimble", "Kimax"], "Borosil": ["Borosil"],
    "Isolab": ["Isolab"], "Witeg": ["Witeg"], "Bel-Art": ["Bel-Art", "Bel Art", "SP Bel-Art"], "Azlon": ["Azlon"], "Tarsons": ["Tarsons"],
    "VWR": ["VWR", "Avantor"], "J.T.Baker": ["J.T.Baker", "JT Baker", "J.T. Baker"], "Alfa Aesar": ["Alfa Aesar"], "Acros Organics": ["Acros Organics", "Acros"],
    "TCI": ["TCI"], "HiMedia": ["HiMedia", "Hi-Media"], "Oxoid": ["Oxoid"], "BD": ["BD", "Becton Dickinson", "BD Biosciences"],
    "3M": ["3M"], "Ansell": ["Ansell"], "Kimtech": ["Kimtech", "Kimberly-Clark"], "Parafilm": ["Parafilm"], "Hach": ["Hach"],
    "Thermo Orion": ["Orion"], "Metrohm": ["Metrohm"], "Anton Paar": ["Anton Paar"], "Retsch": ["Retsch"], "Buchi": ["Buchi", "Büchi"],
    "Velp": ["Velp"], "Stuart": ["Stuart"], "Cole-Parmer": ["Cole-Parmer", "Cole Parmer"], "Olympus": ["Olympus", "Evident"],
    "Nikon": ["Nikon"], "Zeiss": ["Zeiss", "Carl Zeiss"], "Leica": ["Leica"], "Biosan": ["Biosan"], "Scilogex": ["Scilogex", "DLAB"],
    "Hirschmann": ["Hirschmann"], "Capp": ["Capp"], "Dlab": ["Dlab"], "Nichiryo": ["Nichiryo"], "Biotek": ["BioTek", "Biotek"],
    "Tecan": ["Tecan"], "Molecular Devices": ["Molecular Devices"], "Bioer": ["Bioer"], "Cleaver Scientific": ["Cleaver Scientific", "Cleaver"],
}
_AMBIGUOUS = {"Brand", "Grant", "Fisher", "Sigma", "Waters", "Binder", "Stuart", "Hamilton", "Capp", "MN", "TFS", "SPL", "TCI", "BD",
              "IKA", "ABI", "NEB", "Thermo", "Benchmark", "Hanna", "Esco", "Pall", "Orion", "Evident", "Mettler"}
# Families: names that refer to the same manufacturer for matching against stock records.
FAMILIES = [{"Thermo Scientific", "Thermo Fisher Scientific", "Thermo", "Fisher Scientific", "Invitrogen", "Applied Biosystems", "Gibco",
             "Nunc", "Nalgene", "Sorvall", "Heraeus", "Pierce", "Thermo Orion"},
            {"Merck", "Sigma-Aldrich", "Millipore", "Supelco", "Fluka"}, {"Corning"}, {"Duran", "Schott", "Kimble"},
            {"Cytiva", "Whatman"}, {"VWR", "J.T.Baker"}, {"Sartorius"}]


def _alias_table(extra_names=()):
    table = []
    for canon, aliases in BRANDS.items():
        for a in aliases:
            table.append((a, canon))
    for n in extra_names or ():
        n = (n or "").strip()
        if len(n) >= 3 and not any(n.casefold() == a.casefold() for a, _ in table):
            table.append((n, n))
    table.sort(key=lambda x: -len(x[0]))
    return table


_DEFAULT = _alias_table()


def find(text, extra_names=(), strict=False):
    """-> list of (canonical, start, end, alias) for manufacturer names in text, longest alias first, non-overlapping.
    strict=True ignores short/ambiguous aliases (e.g. 'Brand', 'Grant') unless written in their usual capitalisation."""
    table = _alias_table(extra_names) if extra_names else _DEFAULT
    out, taken = [], []
    for alias, canon in table:
        for m in re.finditer(r"(?<![A-Za-z0-9])" + re.escape(alias) + r"(?![A-Za-z0-9])", text or "", re.I):
            if any(m.start() < e and s < m.end() for s, e in taken):
                continue
            word = m.group(0)
            if alias in _AMBIGUOUS:
                if strict:
                    continue
                if alias.isupper() and word != alias:          # 'BD', 'IKA' only in capitals
                    continue
                if not alias.isupper() and not (word[:1].isupper()):
                    continue
            out.append((canon, m.start(), m.end(), word))
            taken.append((m.start(), m.end()))
    out.sort(key=lambda x: x[1])
    return out


def canonical(name, extra_names=()):
    """Canonical form of a manufacturer name if it is known, else the name as written (stripped)."""
    name = (name or "").strip()
    for alias, canon in (_alias_table(extra_names) if extra_names else _DEFAULT):
        if alias.casefold() == name.casefold():
            return canon
    hits = find(name, extra_names)
    if len(hits) == 1 and hits[0][2] - hits[0][1] >= len(name) * 0.6:
        return hits[0][0]
    return name


def same_maker(a, b):
    """True if both names refer to the same manufacturer (or family). Unknown if either is blank -> None."""
    a, b = canonical(a), canonical(b)
    if not a or not b:
        return None
    if a.casefold() == b.casefold() or a.casefold() in b.casefold() or b.casefold() in a.casefold():
        return True
    return any(a in f and b in f for f in FAMILIES)
