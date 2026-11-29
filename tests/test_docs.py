"""Document engine: LibreOffice render parity with the reference quotations, footer rule, privacy, long-table flow."""
import copy, re, shutil, tempfile, unittest, zipfile
from pathlib import Path
from tests.common import *  # noqa
from qm import docengine
from qm.schema import migrate_job

REFPDF = {"nrc_hermle": "NRC_HERMLE_Z446_MIQS62788_FINAL(1).docx", "khalifa_university": "MIQS62832-CONSUMABLES_GLASSWARE_KHALIFA_UNIVERSITY_FINAL(1).docx",
          "gmsc_sterile": "MIQS62834-GMSC_STERILE_CONSUMABLES_FINAL(1).docx", "liwa_university": "MILAB_Liwa_University_Quotation_FINAL(1).docx"}
HAVE_LO = shutil.which("soffice") is not None and shutil.which("pdfinfo") is not None


class Render(unittest.TestCase):
    @unittest.skipUnless(HAVE_LO, "LibreOffice/pdfinfo not available: visual test NOT EXECUTED")
    def test_page_counts_match_references(self):
        tmp = Path(tempfile.mkdtemp())
        for name, ref in REFPDF.items():
            out = tmp / f"{name}.docx"; docengine.build(migrate_job(fixture(name)), out, label="")
            gen = pages(soffice_pdf(out, tmp))
            if not (REFDIR / ref).exists():
                self.skipTest('reference quotations are private and not in this repository')
            shutil.copy(REFDIR / ref, tmp / f"ref_{name}.docx"); refp = pages(soffice_pdf(tmp / f"ref_{name}.docx", tmp))
            self.assertEqual(gen, refp, name)

    @unittest.skipUnless(HAVE_LO, "LibreOffice not available: NOT EXECUTED")
    def test_long_quote_paginates_with_repeated_header_and_footer_on_every_page(self):
        job = migrate_job(fixture("khalifa_university")); base = job["items"][2]
        job["items"] = []
        for i in range(1, 61):                                   # 60 lines, far beyond any reference
            it = copy.deepcopy(base); it.update({"id": str(i), "row_id": f"r{i}", "price": "10.00", "qty": "3", "group": "g1", "spec": "Line one\nLine two\nLine three"}); job["items"].append(it)
        job["rfq_lines_expected"] = []
        tmp = Path(tempfile.mkdtemp()); out = tmp / "long.docx"; docengine.build(job, out, label="")
        pdf = soffice_pdf(out, tmp); n = pages(pdf); self.assertGreaterEqual(n, 6)
        import subprocess
        for p in range(1, n + 1):
            t = subprocess.run(["pdftotext", "-f", str(p), "-l", str(p), "-layout", str(pdf), "-"], capture_output=True, text=True).stdout
            self.assertIn("P.O. 93328 Dubai", t, f"footer missing on page {p}")
            self.assertIn(f"PAGE {p} OF {n}", re.sub(r"\s+", " ", t).upper().replace("PAGE  ", "PAGE "), f"page numbering p{p}")
            if p > 1 and p < n: self.assertIn("UNIT PRICE", t, f"table header not repeated on page {p}")
        s = summary(out); self.assertEqual(num(s["Subtotal (AED)"]), 60 * 30)       # 60 x (3 x 10.00)

    def test_oversized_single_row_is_allowed_to_split_not_clipped(self):
        job = migrate_job(fixture("gmsc_sterile")); job["items"][0]["spec"] = "\n".join(f"Specification line {i}" for i in range(80))
        out = Path(tempfile.mkdtemp()) / "o.docx"; docengine.build(job, out, label="")
        self.assertNotIn("<w:cantSplit/>", zipfile.ZipFile(out).read("word/document.xml").decode().split("Specification line 0")[0].rsplit("<w:tr>", 1)[-1])


class Hygiene(unittest.TestCase):
    def build(self, name="gmsc_sterile", **kw):
        job = migrate_job(fixture(name)); job["meta"].update(kw.pop("meta", {}))
        for k, v in kw.items(): job[k] = v
        out = Path(tempfile.mkdtemp()) / "d.docx"; docengine.build(job, out, label=kw.get("label", "")); return job, out

    def test_footer_never_contains_quote_number(self):
        for name in REFPDF:
            job, out = self.build(name)
            z = zipfile.ZipFile(out)
            for part in ("word/footer1.xml", "word/footer2.xml"):
                txt = "".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", z.read(part).decode()))
                self.assertNotIn(job["meta"]["number"], txt); self.assertNotIn("MIQS", txt)
        job, out = self.build(meta={"footer": "GMSC / MIQS62834/26/AV"})                      # even if the operator types it into the footer field
        self.assertNotIn("MIQS62834", "".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", zipfile.ZipFile(out).read("word/footer1.xml").decode())))

    def test_no_other_customer_data_leaks_from_the_base_template(self):
        for name in REFPDF:
            job, out = self.build(name); x = all_xml_text(out)
            for leak in ("Unilabs", "RECIPE", "Trace Elements", "Draft quotation"):
                self.assertNotIn(leak, x, f"{name}: {leak}")
        _, nrc = self.build("nrc_hermle"); self.assertNotIn("KHALIFA", all_xml_text(nrc).upper())

    def test_internal_data_never_in_customer_document(self):
        job = migrate_job(fixture("gmsc_sterile"))
        job["items"][0].update({"cost": {"landed_cost": "0.77", "verified": True}, "review": "INTERNAL-REVIEW-SECRET", "price_log": [{"reason": "INTERNAL-PRICE-REASON"}]})
        job["review"] = "INTERNAL-QUOTE-NOTE"; out = Path(tempfile.mkdtemp()) / "i.docx"; docengine.build(job, out, label="")
        x = all_xml_text(out)
        for s in ("INTERNAL-REVIEW-SECRET", "INTERNAL-PRICE-REASON", "INTERNAL-QUOTE-NOTE", "0.77", "landed", "margin"): self.assertNotIn(s, x)

    def test_draft_label_in_title_and_properties(self):
        job, out = self.build(label="DRAFT"); _, paras = docx_tables(out)
        self.assertTrue(any(p.startswith("QUOTATION") and "DRAFT" in p for p in paras)); self.assertIn("DRAFT", zipfile.ZipFile(out).read("docProps/core.xml").decode())
        _, out2 = self.build(label=""); self.assertFalse(any("DRAFT" in p for p in docx_tables(out2)[1]))

    def test_xml_special_characters_are_escaped_and_valid(self):
        job = migrate_job(fixture("gmsc_sterile")); job["items"][0]["title"] = 'TUBE <5 mL> & "CAP" µL ×'; job["meta"]["customer"] = "A & B <LLC>"
        out = Path(tempfile.mkdtemp()) / "x.docx"; docengine.build(job, out, label="")
        self.assertIn('TUBE <5 mL> & "CAP" µL ×', " ".join(schedule(out)[2][3])); import docx as _d; _d.Document(str(out))     # python-docx opens it

    def test_generated_docx_opens_in_python_docx_for_all_fixtures(self):
        import docx as _d
        for name in REFPDF:
            out = Path(tempfile.mkdtemp()) / "f.docx"; docengine.build(migrate_job(fixture(name)), out, label=""); _d.Document(str(out))


if __name__ == "__main__":
    unittest.main()
