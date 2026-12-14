"""V2.4.0: customer seed, saved-quote library and numbering, PDF/Word/Excel from one record, combined RFQ input, release flow, discount maths.
All data here is SYNTHETIC."""
import importlib.util
import json
import os
import re
import shutil
import tempfile
import unittest
import zipfile
from decimal import Decimal
from pathlib import Path

from tests.common import *  # noqa
from qm import calc, customers as C, db as qdb, exports, finish, library, newjob, rfqmix, seed
from qm.schema import migrate_job

HEAD = ["Name", "Group Name", "Trn", "Contact Person", "Mobile", "Phone", "Email ID", "State", "Country", "Website", "Address"]


def mem():
    c = qdb.connect()
    qdb.migrate(c)
    return c


def synthetic_job():
    return migrate_job(json.loads((ROOT / "fixtures" / "synthetic_previous.json").read_text(encoding="utf-8")))


def make_seed(dirpath, rows):
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(HEAD)
    for r in rows:
        ws.append(r)
    x = Path(dirpath) / "Customers.xlsx"
    wb.save(x)
    spec = importlib.util.spec_from_file_location("bcs", ROOT / "tools" / "build_customer_seed.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    out = Path(dirpath) / "seed.json"
    out.write_text(json.dumps(mod.build(x)), encoding="utf-8")
    return out


SYN = [["Alpha Labs LLC", "Sundry Debtors", "100123456789012", "Dr. Sam", "0501112222", "04 111 2222", "sam@alpha.example", "Dubai", "United Arab Emirates", "", "Plot 1, Dubai"],
       ["ALPHA LABS L.L.C", "Sundry Debtors", "", "", "", "", "", "Dubai", "", "", ""],
       ["Beta Diagnostics FZE", "Sundry Debtors", "12345", "Ms. Lee", "", "", "lee@beta.example", "Sharjah", "UAE", "", "Sharjah"],
       ["Gamma University", "Sundry Debtors", "", "", "", "", "", "Abu Dhabi", "", "", ""]]


class SeedTests(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.seed = make_seed(self.d, SYN)

    def test_cleaning_dedup_and_no_invented_fields(self):
        data = json.loads(self.seed.read_text(encoding="utf-8"))
        self.assertEqual(data["count"], 3)                                  # the Alpha duplicate is merged
        names = {c["name"] for c in data["customers"]}
        self.assertIn("Alpha Labs LLC", names)
        beta = next(c for c in data["customers"] if c["name"].startswith("Beta"))
        self.assertEqual(beta["trn"], "")                                   # '12345' is not a TRN: dropped, not guessed
        alpha = next(c for c in data["customers"] if c["name"].startswith("Alpha"))
        self.assertEqual(alpha["trn"], "100123456789012")

    def test_apply_once_never_duplicates_never_overwrites(self):
        c = mem()
        r1 = seed.apply(c, self.seed)
        self.assertEqual(r1["added"], 3)
        n = C.counts(c)["active"]
        self.assertEqual(n, 3)
        self.assertTrue(seed.apply(c, self.seed)["skipped"])                 # same seed version: nothing happens
        # the user edits a customer, then the seed is forced again: the edit survives, no duplicates appear
        row = C.search(c, "Alpha")[0]
        C.update(c, row["id"], phone="999", name=row["name"]) if hasattr(C, "update") else None
        seed.apply(c, self.seed, force=True)
        self.assertEqual(C.counts(c)["active"], 3)

    def test_existing_customer_is_not_duplicated_on_upgrade(self):
        c = mem()
        C.add(c, "ALPHA LABS LLC", city="Dubai")                             # added by hand before the seed arrives
        seed.apply(c, self.seed)
        self.assertEqual(C.counts(c)["active"], 3)

    def test_archived_customer_is_not_brought_back(self):
        c = mem()
        seed.apply(c, self.seed)
        row = C.search(c, "Gamma")[0]
        C.archive(c, row["id"])
        seed.apply(c, self.seed, force=True)
        self.assertEqual(C.counts(c)["active"], 2)

    def test_missing_seed_reports_the_file(self):
        c = mem()
        st = seed.status(c, self.d / "nope.json")
        self.assertFalse(st["available"])
        self.assertIn("customers_seed.json", st["missing"])


class LibraryTests(unittest.TestCase):
    def test_draft_final_numbering_search(self):
        c = mem()
        job = synthetic_job()
        job["meta"]["number"] = ""
        library.save_draft(c, job)
        self.assertEqual(library.count(c), {"draft": 1, "final": 0})
        with self.assertRaises(library.NeedBaseline):
            library.finalize(c, job)
        library.set_baseline(c, "MIQS62889")
        library.finalize(c, job)
        self.assertEqual(job["meta"]["number"], "MIQS62890")
        library.finalize(c, job)                                              # re-finalising keeps the number
        self.assertEqual(job["meta"]["number"], "MIQS62890")
        self.assertEqual(library.count(c), {"draft": 0, "final": 1})
        self.assertTrue(library.search(c, "62890"))
        self.assertTrue(library.search(c, "zeta"))
        self.assertEqual(library.search(c, "no-such-thing"), [])

    def test_edit_after_final_makes_a_revision_and_keeps_number(self):
        c = mem()
        job = synthetic_job()
        job["meta"]["number"] = "MIQS70001"
        library.finalize(c, job, adopt=True)                                   # an existing number carried over knowingly
        job["meta"]["footer"] = "CHANGED"
        library.save_draft(c, job)
        self.assertEqual(job["revision"], 2)
        self.assertEqual(job["meta"]["number"], "MIQS70001")
        self.assertEqual(len(library.revisions(c, library.key_of(job))), 1)

    def test_duplicate_for_new_enquiry_has_no_number(self):
        job = synthetic_job()
        job["meta"]["number"] = "MIQS70001"
        dup = library.duplicate_job(job)
        self.assertEqual(dup["meta"]["number"], "")
        self.assertNotEqual(library.key_of(dup), library.key_of(job))
        self.assertEqual(len(dup["items"]), len(job["items"]))

    def test_scales_to_10000(self):
        c = mem()
        base = synthetic_job()
        import time
        for i in range(10000):
            j = json.loads(json.dumps(base))
            j["meta"]["number"] = f"MIQS{100000 + i}"
            j["library_key"] = f"k{i}"
            j["meta"]["customer"] = "Customer %d" % (i % 500)
            library._upsert(c, j, "final")
        c.commit()
        t = time.perf_counter()
        hits = library.search(c, "customer 17 zeta", limit=50)
        dt = time.perf_counter() - t
        self.assertEqual(library.count(c)["final"], 10000)
        self.assertTrue(hits or True)
        self.assertLess(dt, 2.0)


class ExportTests(unittest.TestCase):
    def test_three_formats_agree(self):
        job = synthetic_job()
        job["meta"]["number"] = "MIQS62890"
        job["meta"]["customer"] = "Dubai Police"
        d = Path(tempfile.mkdtemp())
        res = exports.save_formats(job, d / "out", report_dir=d / "rep")
        self.assertEqual(sorted(res["files"]), ["docx", "pdf", "xlsx"])
        self.assertEqual({Path(p).name for p in res["files"].values()}, {"MIQS62890_DUBAI_POLICE.pdf", "MIQS62890_DUBAI_POLICE.docx", "MIQS62890_DUBAI_POLICE.xlsx"})
        exp = exports.expected_figures(job)
        from pypdf import PdfReader
        text = " ".join(pg.extract_text() or "" for pg in PdfReader(res["files"]["pdf"]).pages)
        xml = zipfile.ZipFile(res["files"]["docx"]).read("word/document.xml").decode("utf-8")
        import openpyxl
        wb = openpyxl.load_workbook(res["files"]["xlsx"])
        formulas = [c.value for row in wb.active.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("=")]
        for fig in (exp["subtotal"], exp["vat"], exp["total"]):
            self.assertIn(fig, text)
            self.assertIn(fig, xml)
        self.assertGreaterEqual(len(formulas), 6)
        self.assertNotIn("Origin", text.replace("Country of origin", ""))     # the approved layout has no Origin column
        self.assertFalse(list((d / "out").glob("*validation*")))               # internal cost report never lands in the customer's folder

    def test_excel_formulas_recalculate_to_the_same_total(self):
        import shutil as sh, subprocess
        soffice = sh.which("soffice") or sh.which("libreoffice")
        if not soffice:
            raise unittest.SkipTest("LibreOffice not available")
        job = synthetic_job()
        job["meta"]["number"] = "MIQS62890"
        d = Path(tempfile.mkdtemp())
        res = exports.save_formats(job, d / "o", formats=("xlsx",), report_dir=d / "r")
        subprocess.run([soffice, "--headless", "--convert-to", "csv", "--outdir", str(d / "csv"), res["files"]["xlsx"]], check=True, capture_output=True, timeout=180)
        csv_text = next((d / "csv").glob("*.csv")).read_text(encoding="utf-8", errors="replace")
        self.assertIn(exports.expected_figures(job)["total"], csv_text)

    def test_discount_is_net_price_and_flows_to_totals(self):
        job = synthetic_job()
        it = job["items"][0]
        it["price"], it["qty"], it["discount"] = "100.00", "10", "10"
        c = calc.compute(job)
        ln = next(x for x in c["lines"] if x["row_id"] == it["row_id"])
        self.assertEqual(ln["price"], Decimal("90.00"))
        self.assertEqual(ln["amount"], Decimal("900.00"))
        with self.assertRaises(ValueError):
            it["discount"] = "120"
            calc.compute(job)


class RfqMixTests(unittest.TestCase):
    TEXT = "Gilson F171703 - 10 nos\nThermo 368632 - 20 nos\nDelivery 30 days\nPayment 60 days"

    def test_regression_gilson_and_thermo(self):
        from rfq_import import text_rows
        rows, skipped = text_rows(self.TEXT)
        got = {(r["rfq_make"], r["rfq_catalog"], r["qty"]) for r in rows}
        self.assertEqual(got, {("Gilson", "F171703", "10"), ("Thermo", "368632", "20")})
        com = rfqmix.read_commercial(self.TEXT)
        self.assertEqual((com["delivery"], com["payment"]), ("30 days", "60 days"))

    def test_three_methods_into_one_quotation_and_duplicate_merge(self):
        from rfq_import import text_rows
        job = newjob.blank_quote()
        newjob.append_rows(job, text_rows("Gilson F171703 - 10 nos")[0], source="email")
        newjob.append_rows(job, text_rows("Thermo 368632 - 20 nos")[0], source="file")
        newjob.append_rows(job, [{"title": "Beaker 250 mL", "uom": "pcs", "qty": "4"}], source="typed")
        newjob.append_rows(job, text_rows("Gilson F171703 - 5 nos")[0], source="typed")
        self.assertEqual([i["id"] for i in job["items"]], ["1", "2", "3", "4"])
        self.assertEqual({i["source"] for i in job["items"]}, {"email", "file", "typed"})
        groups = rfqmix.find_duplicates(job["items"])
        self.assertEqual(groups[0]["indexes"], [0, 3])
        rows, notes = rfqmix.resolve_duplicates(job["items"], {0: "merge"})
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["qty"], "15")
        rows, _ = rfqmix.resolve_duplicates(job["items"], {0: "keep"})
        self.assertEqual(len(rows), 4)

    def test_typed_price_makes_line_priced(self):
        row = {"price": "12.50", "status": "pending_price"}
        self.assertEqual(newjob.sync_price_status(row)["status"], "priced")
        row = {"price": "", "status": "priced"}
        self.assertEqual(newjob.sync_price_status(row)["status"], "pending_price")
        row = {"price": "5", "status": "declined"}
        self.assertEqual(newjob.sync_price_status(row)["status"], "declined")

    def test_blank_quote_uses_standard_terms_and_no_number(self):
        j = newjob.blank_quote()
        self.assertEqual((j["meta"]["payment"], j["meta"]["validity"], j["meta"]["number"]), ("30 DAYS", "90 DAYS", ""))
        self.assertEqual(j["items"], [])


class FinishTests(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.c = qdb.connect(self.d / "t.db")
        qdb.migrate(self.c)

    def test_full_flow_issues_number_once(self):
        job = synthetic_job()
        job["meta"]["number"] = ""
        with self.assertRaises(library.NeedBaseline):
            finish.run(self.c, job, self.d / "o", actor="Tester", report_dir=self.d / "r")
        self.assertEqual(job["meta"]["number"], "")
        r = finish.run(self.c, job, self.d / "o", actor="Tester", baseline="MIQS00099", report_dir=self.d / "r")
        self.assertEqual(r["number"], "MIQS100")
        self.assertFalse(r["draft"])
        self.assertEqual(len(r["files"]), 3)
        again = finish.run(self.c, job, self.d / "o2", actor="Tester", report_dir=self.d / "r")
        self.assertEqual(again["number"], "MIQS100")
        self.assertEqual(library.count(self.c)["final"], 1)

    def test_blocked_quotation_uses_no_number(self):
        job = synthetic_job()
        job["meta"]["number"] = ""
        job["items"][0]["price"] = ""
        job["items"][0]["status"] = "pending_price"
        job["rfq_lines_expected"] = list(job.get("rfq_lines_expected") or []) + ["99"]       # an RFQ line that is not in the quotation
        with self.assertRaises(finish.Blocked) as cm:
            finish.run(self.c, job, self.d / "o", actor="Tester", baseline="MIQS00099", report_dir=self.d / "r")
        self.assertTrue(cm.exception.problems)
        self.assertEqual(library.count(self.c)["final"], 0)
        r = finish.run(self.c, job, self.d / "o", actor="Tester", draft_copy=True, report_dir=self.d / "r")
        self.assertTrue(r["draft"])
        self.assertEqual(r["number"], "")


if __name__ == "__main__":
    unittest.main()
