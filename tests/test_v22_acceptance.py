"""The user's acceptance scenario, end to end on synthetic data: a new five-item RFQ after an earlier customer's quotation."""
import json, shutil, subprocess, tempfile, unittest, zipfile
from datetime import date
from pathlib import Path

from tests.common import *  # noqa
from tests.test_v22_core import mem, load, RFQ, item
from qm import newjob, recommend, priceintel as pi, crosswalk as cw
from qm.export import export_job
from qm.schema import migrate_job


class Acceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        prev = migrate_job(fixture("synthetic_previous"))                # earlier (synthetic) customer's full quotation
        cls.prev = prev
        rows = [{"id": str(i), "title": t, "rfq_title": t, "uom": u, "rfq_uom": u, "qty": q, "rfq_qty": q} for i, (t, u, q) in enumerate(RFQ, 1)]
        cls.job = newjob.fresh_job_from_rfq(rows, "NEW LAB LLC", "Dr. Example", "Dubai, UAE", "RFQ/2026/55", None, "", date(2026, 11, 29), operator_confirmed_terms=True)
        cls.c = mem(); load(cls.c)
        for it in cls.job["items"]:
            r = recommend.recommend(cls.c, it)
            tier1 = [x for x in r["candidates"] if x["tier"] == 1]
            if tier1:
                recommend.apply_candidate(cls.job, it["row_id"], tier1[0], "tester", None)
            it["price"], it["status"] = "10.00", "priced"
        cls.out = cls.tmp / "fresh.docx"
        cls.res = export_job(cls.job, cls.out, report_dir=cls.tmp / "rep")

    def xml(self):
        return zipfile.ZipFile(self.out).read("word/document.xml").decode("utf8")

    def test_five_items_with_rfq_quantities(self):
        t, p = docx_tables(self.out)
        flat = json.dumps(t, ensure_ascii=False)
        for q in ("200", "50", "30"):
            self.assertIn(q, flat)
        self.assertIn("NEW LAB LLC", " ".join(p) + flat)

    def test_no_previous_customer_details_in_docx(self):
        x = self.xml().lower()
        self.assertEqual(newjob.find_leaks(self.job, self.prev), [])
        for m in newjob.identity_markers(self.prev):
            self.assertNotIn(m.lower(), x, m)

    def test_customer_copy_has_no_internal_data(self):
        x = self.xml().lower()
        for bad in ("landed", "gross profit", "margin", "atp", "closing quantity", "book value", "overdue", "synthetic lab", "internal", "last sold", "unverifiable"):
            self.assertNotIn(bad, x, bad)

    def test_default_terms_and_no_quote_number_invented(self):
        x = self.xml()
        self.assertIn("30 DAYS", x); self.assertIn("90 DAYS", x)
        self.assertEqual(self.job["meta"]["number"], "")        # QuoteMaster never invents a quotation number

    def test_one_page_pdf_when_soffice_present(self):
        so = shutil.which("soffice") or shutil.which("libreoffice")
        if not so:
            self.skipTest("LibreOffice not available")
        subprocess.run([so, "--headless", "--convert-to", "pdf", "--outdir", str(self.tmp), str(self.out)], check=True, capture_output=True, timeout=180)
        pdf = (self.tmp / "fresh.pdf").read_bytes()
        import re
        pages = len(re.findall(rb"/Type\s*/Page[^s]", pdf))
        self.assertEqual(pages, 1)

    def test_docx_is_editable_word(self):
        z = zipfile.ZipFile(self.out)
        self.assertIn("word/document.xml", z.namelist())
        self.assertIsNone(z.testzip())
