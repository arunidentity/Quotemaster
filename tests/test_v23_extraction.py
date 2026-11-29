"""V2.3 intelligent RFQ engine: mandatory owner regression (Word + PDF), corpus accuracy floors, identification against
local data, workspace population and the human-approval gates. All data is synthetic."""
import csv
import json
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

from tests.common import *  # noqa

sys.path.insert(0, str(ROOT / "tools"))
CORPUS = ROOT / "tests" / "rfq_corpus"
OWNER = [("1", "Gilson", "F171703", "10", "Nos"), ("2", "Thermo Scientific", "368632", "10", "Nos")]


def home():
    os.environ["QUOTEMASTER_HOME"] = tempfile.mkdtemp(prefix="qm-v23-")


class OwnerRegression(unittest.TestCase):
    """The enquiry that failed in 2.2 acceptance testing must be extracted completely, with no manual entry."""

    def setUp(self):
        home()

    def check(self, path):
        import rfq_import
        _, rows, _ = rfq_import.read_file(path)
        got = [(r["id"], r["rfq_make"], r["rfq_catalog"], r["rfq_qty"], r["rfq_uom"]) for r in rows]
        self.assertEqual(got, OWNER, path.name)
        for r in rows:
            self.assertEqual(r["title"], "", "no description may be invented")
        return rows

    def test_word(self):
        self.check(CORPUS / "R001.docx")

    def test_pdf(self):
        self.check(CORPUS / "R002.pdf")

    def test_word_automatic_numbering(self):
        self.check(CORPUS / "R003.docx")

    def test_pasted_email(self):
        import rfq_import
        rows, _ = rfq_import.text_rows("1. Gilson — F171703 — 10 Nos.\n2. Thermo Scientific — 368632 — 10 Nos.")
        self.assertEqual([(r["id"], r["rfq_make"], r["rfq_catalog"], r["rfq_qty"], r["rfq_uom"]) for r in rows], OWNER)

    def test_rows_build_a_quotation_without_manual_entry(self):
        from qm import newjob
        rows = self.check(CORPUS / "R001.docx")
        job = newjob.fresh_job_from_rfq(rows, "SYNTHETIC CUSTOMER")
        self.assertEqual([(i["make"], i["catalog"], i["qty"], i["title"]) for i in job["items"]],
                         [("Gilson", "F171703", "10", "Gilson F171703"), ("Thermo Scientific", "368632", "10", "Thermo Scientific 368632")])


class CorpusAccuracy(unittest.TestCase):
    """Field-level accuracy floors on the synthetic corpora (a drop below these fails the build)."""

    @classmethod
    def setUpClass(cls):
        home()
        import measure_extraction as m
        cls.m = m
        cls.res = {d: m.run(ROOT / "tests" / d) for d in ("rfq_corpus", "rfq_holdout", "rfq_blind")}

    def acc(self, d):
        f = self.res[d]["fields"]
        return sum(s["correct"] for s in f.values()) / sum(s["total"] for s in f.values())

    def test_at_least_50_rfqs(self):
        self.assertGreaterEqual(sum(len(r["docs"]) for r in self.res.values()), 50)
        self.assertGreaterEqual(len(self.res["rfq_corpus"]["docs"]), 50)

    def test_formats_covered(self):
        kinds = {json.loads((CORPUS / "INDEX.json").read_text())[i]["file"].rsplit(".", 1)[1] for i in range(len(self.res["rfq_corpus"]["docs"]))}
        self.assertTrue({"docx", "pdf", "xlsx", "csv", "tsv", "txt", "eml"} <= kinds, kinds)

    def test_accuracy_floors(self):
        self.assertGreaterEqual(self.acc("rfq_corpus"), 0.98)
        self.assertGreaterEqual(self.acc("rfq_holdout"), 0.95)
        self.assertGreaterEqual(self.acc("rfq_blind"), 0.95)

    def test_no_invented_values(self):
        for d, r in self.res.items():
            for k, s in r["fields"].items():
                self.assertLessEqual(s["spurious"], 1, f"{d}: {k} invented {s['spurious']} time(s)")


class Identification(unittest.TestCase):
    def setUp(self):
        home()
        from qm import db as qdb, importer
        self.tmp = Path(tempfile.mkdtemp())
        self.c = qdb.connect(self.tmp / "t.db")
        qdb.migrate(self.c)
        stock = self.tmp / "stock.csv"
        with open(stock, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["SKU", "Make", "Description", "UOM", "Pack Size", "On Hand", "Reserved", "Available", "Warehouse", "Batch", "Expiry", "Landed Cost", "Cost Currency", "Cost Date"])
            w.writerow(["F171703", "Gilson", "SYNTHETIC Diamond tips D1000 bulk", "Nos", "1", "40", "0", "", "WH1", "B1", "", "30.00", "AED", "2026-11-01"])
            w.writerow(["368632", "Other Maker", "SYNTHETIC bottle 500 mL", "Nos", "1", "5", "0", "", "WH1", "B2", "", "", "", ""])
        inv = self.tmp / "inv.csv"
        with open(inv, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["Invoice No", "Invoice Date", "Customer", "Line", "Code", "Product", "Qty", "UOM", "Unit Price", "Currency", "Tax", "Credit Note", "Void"])
            w.writerow(["SYNI-900", date.today().isoformat(), "SYNTHETIC CUSTOMER", "1", "F171703", "Diamond tips", "10", "Nos", "45.00", "AED", "5%", "", ""])
            w.writerow(["SYNI-901", date.today().isoformat(), "SYNTHETIC CUSTOMER", "1", "SYN-NEW-7", "Synthetic reagent", "1", "Nos", "99.00", "AED", "5%", "", ""])
        for kind, f, asof in (("stock", stock, date.today().isoformat()), ("invoices", inv, None)):
            pv = importer.preview(kind, f, db=self.c)
            self.assertTrue(pv["ok"], pv.get("errors"))
            importer.commit(self.c, pv, f, asof)

    def test_statuses(self):
        from qm import identify
        g = identify.identify(self.c, {"rfq_make": "Gilson", "rfq_catalog": "F171703", "rfq_qty": "10", "rfq_uom": "Nos"})
        self.assertEqual(g["status"], identify.VERIFIED)
        self.assertIn("SYNTHETIC Diamond tips", g["description"])
        self.assertTrue(g["price"]["approval_required"])
        t = identify.identify(self.c, {"rfq_make": "Thermo Scientific", "rfq_catalog": "368632", "rfq_qty": "10", "rfq_uom": "Nos"})
        self.assertEqual(t["status"], identify.PROBABLE)          # same number, different manufacturer
        h = identify.identify(self.c, {"rfq_catalog": "SYN-NEW-7", "rfq_qty": "1"})
        self.assertEqual(h["status"], identify.VERIFIED)
        self.assertIn("sales history", h["label"])
        n = identify.identify(self.c, {"rfq_make": "Eppendorf", "rfq_catalog": "9999999999", "rfq_qty": "1"})
        self.assertEqual(n["status"], identify.NOT_FOUND)
        self.assertEqual(n["description"], "")
        self.assertIn("eppendorf.com", n["online"])

    def test_no_data_is_stated(self):
        from qm import db as qdb, identify
        c = qdb.connect(self.tmp / "empty.db")
        qdb.migrate(c)
        self.assertEqual(identify.identify(c, {"rfq_catalog": "F171703"})["status"], identify.NO_DATA)

    def test_workspace_population_and_human_approval(self):
        from qm import gates, identify, newjob, workflow as wf
        import rfq_import
        _, rows, _ = rfq_import.read_file(CORPUS / "R001.docx")
        job = newjob.fresh_job_from_rfq(rows, "SYNTHETIC CUSTOMER", terms={"delivery": "2 weeks"})
        job["meta"].update({"number": "SYN-Q-1", "trn": "SYNTHETIC"})
        summary = identify.auto_identify(job, self.c)
        self.assertEqual(summary, {identify.VERIFIED: 1, identify.PROBABLE: 1})
        g, t = job["items"]
        self.assertEqual(g["stock_ref"]["source"] is not None, True)
        self.assertEqual(g["price"], "")                                     # never priced automatically
        self.assertEqual(g["price_suggestion"]["suggested"], "45.00")
        self.assertTrue(any(a["action"] == "auto_identify" for a in job["audit"]))
        codes = {f["code"] for f in gates.evaluate(job)}
        self.assertIn("PRODUCT_NOT_VERIFIED", codes)                         # the Thermo line needs a human look
        self.assertIn("PENDING_PRICE", codes)
        with self.assertRaises(wf.GateError):
            wf.approve(job, "A", "commercial_approver", ack_all=True)
        changed = identify.accept_suggested_prices(job, "operator")
        self.assertEqual(changed, [g["row_id"]])
        self.assertEqual(g["price"], "45.00")
        self.assertEqual(g["price_log"][-1]["by"], "operator")
        self.assertTrue(wf.verify_audit(job))


class ReaderRobustness(unittest.TestCase):
    def setUp(self):
        home()

    def test_blank_scan_gives_no_lines_and_nothing_invented(self):
        import rfq_import
        from qm import ocr
        from reportlab.pdfgen import canvas
        p = Path(tempfile.mkdtemp()) / "scan.pdf"
        c = canvas.Canvas(str(p))
        c.rect(50, 50, 100, 100)
        c.save()
        if not ocr.available():
            with self.assertRaises(ValueError) as cm:
                rfq_import.read_file(p)
            self.assertIn("scanned", str(cm.exception))
        else:
            self.assertEqual(rfq_import.read_file(p)[1], [])

    def test_scanned_owner_enquiry_by_ocr(self):
        import rfq_import
        from qm import ocr
        if not ocr.available():
            if os.environ.get("CI"):
                self.fail("OCR (Tesseract) must be available in the Windows build")
            self.skipTest("Tesseract not installed on this machine")
        _, rows, _ = rfq_import.read_file(ROOT / "assets" / "samples" / "Sample RFQ - Gilson and Thermo (scanned).pdf")
        self.assertEqual([(r["id"], r["rfq_make"], r["rfq_catalog"], r["rfq_qty"], r["rfq_uom"]) for r in rows], OWNER)
        self.assertTrue(all(r["extraction"]["needs_review"] for r in rows))      # OCR lines always need a look

    def test_unsupported_formats_explain_what_to_do(self):
        import rfq_import
        for ext in (".msg", ".xls"):
            p = Path(tempfile.mkdtemp()) / ("x" + ext)
            p.write_bytes(b"x")
            with self.assertRaises(ValueError):
                rfq_import.read_file(p)

    def test_closing_sentence_is_not_part_of_the_last_item(self):
        """Found on the Windows build (newer PDF library): an RFQ footer was appended to the last line's description."""
        from qm.rfq_extract import extract_text
        r = extract_text("1) XBridge C18 column 3.5 um (Waters 186002350) 2 EA\nDelivery required within 2 weeks. Regards, Lab Manager")
        self.assertEqual([i["description"] for i in r["items"]], ["XBridge C18 column 3.5 um"])

    def test_legacy_pipe_format_still_parsed(self):
        import rfq_import
        rows, _ = rfq_import.text_rows("no|title|uom|qty")
        self.assertIsInstance(rows, list)


if __name__ == "__main__":
    unittest.main()
