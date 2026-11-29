import json, re, unittest, shutil, subprocess, sys, tempfile, zipfile
from decimal import Decimal
from pathlib import Path
from lxml import etree

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
REFDIR = ROOT / "reference_quotes"


PRIVATE_MSG = "private reference data is not part of this repository (customer files stay on the owner's computer)"


def fixture(name):
    if not (ROOT / "fixtures" / f"{name}.json").exists():
        raise unittest.SkipTest(PRIVATE_MSG)
    return json.loads((ROOT / "fixtures" / f"{name}.json").read_text(encoding="utf-8"))


def read_v11(name="Technosys test.json"):
    if not (ROOT / name).exists():
        raise unittest.SkipTest(PRIVATE_MSG)
    return json.loads((ROOT / name).read_text(encoding="utf-8-sig"))


def ptxt(e):
    return "".join(t.text or "" for t in e.iter(W + "t"))


def docx_tables(path):
    """Read the generated DOCX back: list of tables -> rows -> cells -> list of paragraph texts (independent of the engine)."""
    d = etree.fromstring(zipfile.ZipFile(path).read("word/document.xml"))
    body = d.find(W + "body")
    return [[[[ptxt(p) for p in c.findall(W + "p")] for c in r.findall(W + "tc")] for r in t.findall(W + "tr")] for t in body.findall(W + "tbl")], \
           [ptxt(p) for p in body.findall(W + "p")]


def schedule(path):
    tabs, _ = docx_tables(path)
    return [t for t in tabs if t and len(t[0]) == 7][0]


def summary(path):
    tabs, _ = docx_tables(path)
    for t in tabs:
        if t and t[0] and "Subtotal" in "".join(t[0][0][0]):
            return {" ".join(r[0]).strip(): " ".join(r[1]).strip() for r in t}
    raise AssertionError("no summary table")


def num(s):
    return Decimal(s.replace(",", ""))


def soffice_pdf(docx, outdir):
    exe = shutil.which("soffice")
    if not exe:
        return None
    subprocess.run([exe, "--headless", "--convert-to", "pdf", "--outdir", str(outdir), str(docx)], capture_output=True, timeout=240)
    pdf = Path(outdir) / (Path(docx).stem + ".pdf")
    return pdf if pdf.exists() else None


def pages(pdf):
    out = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout
    return int(re.search(r"Pages:\s+(\d+)", out).group(1))


def all_xml_text(path):
    z = zipfile.ZipFile(path)
    return "\n".join(z.read(n).decode("utf-8", "ignore") for n in z.namelist() if n.endswith((".xml", ".rels")))
