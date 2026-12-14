"""V2.3.1 Customer Master: records, search, duplicates, contacts, bulk import, persistence, upgrade safety and the
customer / concerned-person details on the generated Word and PDF quotations. All customers here are SYNTHETIC."""
import csv
import os
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

from tests.common import *  # noqa
from qm import customers as C, db as qdb, maintenance, paths


def home():
    h = tempfile.mkdtemp(prefix="qm-v231-")
    os.environ["QUOTEMASTER_HOME"] = h
    return Path(h)


def mem():
    c = qdb.connect()
    qdb.migrate(c)
    return c


NAMES = ["Synthetic University Lab", "Demo Water Testing LLC", "Example Hospital Pathology", "Sample Research Institute", "Fictional Food Lab FZE"]


class Records(unittest.TestCase):
    def setUp(self):
        self.c = mem()

    def test_only_the_name_is_mandatory(self):
        cid = C.add(self.c, "  Synthetic   University Lab ")
        r = C.get(self.c, cid)
        self.assertEqual(r["name"], "Synthetic University Lab")
        self.assertEqual((r["code"], r["address"], r["trn"], r["payment_terms"]), ("", "", "", ""))
        with self.assertRaises(ValueError):
            C.add(self.c, "   ")

    def test_all_fields_round_trip_and_edit(self):
        cid = C.add(self.c, "Demo Water Testing LLC", code="SYN-C-001", address="Synthetic Street 1", city="Al Ain", emirate="Abu Dhabi",
                    country="UAE", phone="+971 0 000 0000", email="info@example.invalid", trn="000000000000000", payment_terms="30 DAYS", notes="synthetic")
        r = C.get(self.c, cid)
        self.assertEqual((r["city"], r["emirate"], r["country"], r["trn"], r["payment_terms"]), ("Al Ain", "Abu Dhabi", "UAE", "000000000000000", "30 DAYS"))
        C.update(self.c, cid, phone="+971 0 111 1111", notes="edited")
        r = C.get(self.c, cid)
        self.assertEqual((r["phone"], r["notes"], r["name"]), ("+971 0 111 1111", "edited", "Demo Water Testing LLC"))
        self.assertGreaterEqual(r["updated_at"], r["created_at"])

    def test_archive_hides_but_keeps_and_restore(self):
        cid = C.add(self.c, "Example Hospital Pathology")
        C.archive(self.c, cid)
        self.assertEqual(C.search(self.c, ""), [])
        self.assertEqual([r["name"] for r in C.search(self.c, "", include_archived=True)], ["Example Hospital Pathology"])
        C.add(self.c, "Example Hospital Pathology")            # an archived customer does not block re-use of the name
        with self.assertRaises(C.DuplicateCustomer):           # but two ACTIVE ones with the same name are not allowed
            C.restore(self.c, cid)

    def test_alphabetical_and_partial_search(self):
        for n in NAMES:
            C.add(self.c, n)
        self.assertEqual([r["name"] for r in C.search(self.c)], sorted(NAMES, key=str.casefold))
        self.assertEqual([r["name"] for r in C.search(self.c, "lab")], ["Fictional Food Lab FZE", "Synthetic University Lab"])
        self.assertEqual([r["name"] for r in C.search(self.c, "WATER")], ["Demo Water Testing LLC"])
        self.assertEqual([r["name"] for r in C.search(self.c, "samp res")], ["Sample Research Institute"])       # words in any part, any order
        self.assertEqual(C.search(self.c, "nothing like this"), [])
        # names that START with the typed text come first
        self.assertEqual(C.search(self.c, "s")[0]["name"], "Sample Research Institute")

    def test_search_finds_by_code_city_and_contact(self):
        a = C.add(self.c, "Sample Research Institute", code="SYN-77", city="Ras Al Khaimah")
        C.add_contact(self.c, a, "Dr. Munazza")
        self.assertEqual(len(C.search(self.c, "SYN-77")), 1)
        self.assertEqual(len(C.search(self.c, "khaimah")), 1)
        self.assertEqual(len(C.search(self.c, "munazza")), 1)

    def test_duplicates_exact_possible_code_and_trn(self):
        C.add(self.c, "Al Synthetic Trading L.L.C.", code="SYN-1", trn="100 000 000 000 003")
        for n in ("AL SYNTHETIC TRADING LLC", "al synthetic   trading l.l.c"):
            with self.assertRaises(C.DuplicateCustomer):
                C.add(self.c, n)
        with self.assertRaises(C.DuplicateCustomer) as cm:
            C.add(self.c, "A Completely Different Name", code="syn-1")
        self.assertIn("customer code", str(cm.exception))
        d = C.find_duplicates(self.c, "Another Different Name", trn="100000000000003")      # shared TRN: branch / group company -> review, never block
        self.assertEqual((len(d["exact"]), len(d["possible"])), (0, 1))
        self.assertIn("TRN", d["possible"][0]["why"])
        d = C.find_duplicates(self.c, "Al Synthetic Trading")
        self.assertEqual((len(d["exact"]), len(d["possible"])), (0, 1))     # only the legal form differs: warn, do not block
        C.add(self.c, "Al Synthetic Trading")

    def test_multiple_contacts_per_customer_keep_exact_text(self):
        a = C.add(self.c, "Synthetic University Lab")
        for n in ("Prof. Konstantin", "Dr. Munazza", "Mr. Aslam", "Dr. Jarvis", "Purchasing Department", "Laboratory Manager"):
            C.add_contact(self.c, a, n)
        got = [x["name"] for x in C.contacts(self.c, a)]
        self.assertEqual(sorted(got), sorted(["Prof. Konstantin", "Dr. Munazza", "Mr. Aslam", "Dr. Jarvis", "Purchasing Department", "Laboratory Manager"]))
        with self.assertRaises(C.DuplicateCustomer):
            C.add_contact(self.c, a, "dr. munazza")
        C.update_contact(self.c, C.find_contact(self.c, a, "Mr. Aslam")["id"], phone="+971 0 222")
        self.assertEqual(C.find_contact(self.c, a, "mr. aslam")["phone"], "+971 0 222")

    def test_contacts_never_leak_between_customers(self):
        a = C.add(self.c, "Synthetic University Lab")
        b = C.add(self.c, "Demo Water Testing LLC")
        C.add_contact(self.c, a, "Prof. Konstantin")
        C.add_contact(self.c, b, "Dr. Jarvis")
        C.add_contact(self.c, b, "Prof. Konstantin")              # same person name at another customer is a separate record
        self.assertEqual([x["name"] for x in C.contacts(self.c, a)], ["Prof. Konstantin"])
        self.assertEqual(sorted(x["name"] for x in C.contacts(self.c, b)), ["Dr. Jarvis", "Prof. Konstantin"])
        self.assertIsNone(C.find_contact(self.c, a, "Dr. Jarvis"))
        C.touch_contact(self.c, a, "Dr. Jarvis")                  # touching a name that is not a's contact changes nothing
        self.assertIsNone(C.contacts(self.c, a)[0]["last_used_at"])

    def test_suggestions_put_recently_used_first(self):
        a = C.add(self.c, "Synthetic University Lab")
        for n in ("Dr. Munazza", "Mr. Aslam", "Dr. Jarvis"):
            C.add_contact(self.c, a, n)
        C.touch_contact(self.c, a, "Mr. Aslam")
        self.assertEqual(C.contacts(self.c, a)[0]["name"], "Mr. Aslam")

    def test_apply_to_meta_fills_only_what_exists(self):
        a = C.add(self.c, "Synthetic University Lab", address="Synthetic Road", city="Abu Dhabi", emirate="Abu Dhabi", country="UAE", payment_terms="60 DAYS")
        meta = {"customer": "old", "attention": "Mr. Keep", "payment": "30 DAYS", "address": "old address"}
        C.apply_to_meta(meta, C.get(self.c, a))
        self.assertEqual((meta["customer"], meta["address"], meta["payment"], meta["attention"]), ("Synthetic University Lab", "Synthetic Road, Abu Dhabi, UAE", "60 DAYS", "Mr. Keep"))
        b = C.add(self.c, "Demo Water Testing LLC")                 # nothing but a name: address cleared, payment terms untouched
        C.apply_to_meta(meta, C.get(self.c, b))
        self.assertEqual((meta["customer"], meta["address"], meta["payment"]), ("Demo Water Testing LLC", "", "60 DAYS"))


class BulkImport(unittest.TestCase):
    def setUp(self):
        self.c = mem()
        self.tmp = Path(tempfile.mkdtemp())

    def csv(self, rows, name="c.csv", delimiter=","):
        p = self.tmp / name
        with open(p, "w", newline="", encoding="utf-8") as f:
            csv.writer(f, delimiter=delimiter).writerows(rows)
        return p

    def test_preview_writes_nothing_and_classifies(self):
        C.add(self.c, "Synthetic University Lab", trn="100000000000001")
        C.add(self.c, "Al Example Trading LLC")
        p = self.csv([["Customer Name", "Customer Code", "City", "TRN", "Attention", "Contact Email"],
                      ["Demo Water Testing LLC", "SYN-1", "Dubai", "", "Dr. Jarvis", "j@example.invalid"],
                      ["demo water testing llc", "", "", "", "Mr. Aslam", ""],                      # same customer again in the file: second contact
                      ["SYNTHETIC UNIVERSITY LAB", "", "", "", "", ""],                              # exact duplicate of the database
                      ["Another Name", "", "", "100 000 000 000 001", "", ""],                        # same TRN as an existing customer
                      ["Al Example Trading", "", "", "", "", ""],                                    # possible duplicate (legal form)
                      ["", "SYN-9", "", "", "", ""]])                                                # no name
        before = self.c.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
        pv = C.preview(self.c, p)
        self.assertTrue(pv["ok"])
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM customers").fetchone()[0], before)
        st = [r["status"] for r in pv["rows"]]
        self.assertEqual(st, ["NEW", "FILE_DUPLICATE", "DUPLICATE", "POSSIBLE", "POSSIBLE", "INVALID"])
        self.assertEqual(pv["counts"], {"NEW": 1, "FILE_DUPLICATE": 1, "DUPLICATE": 1, "POSSIBLE": 2, "INVALID": 1})
        self.assertEqual(pv["mapping"]["contact_name"], "Attention")
        self.assertIn("TRN", pv["rows"][3]["message"] + pv["rows"][3]["match"]["why"])

    def test_commit_skip_adds_contacts_and_never_overwrites(self):
        a = C.add(self.c, "Synthetic University Lab", city="Original City")
        p = self.csv([["Company", "City", "Contact Person", "Phone"],
                      ["Demo Water Testing LLC", "Dubai", "Dr. Jarvis", "+971 1"],
                      ["Demo Water Testing LLC", "", "Mr. Aslam", ""],
                      ["Synthetic University Lab", "Other City", "Prof. Konstantin", ""],
                      ["Al Example Trading", "", "", ""]])
        res = C.commit(self.c, C.preview(self.c, p))
        self.assertEqual((res["added"], res["skipped"], res["contacts"]), (2, 1, 3))
        self.assertEqual(C.get(self.c, a)["city"], "Original City")                  # not overwritten
        d = C.search(self.c, "demo water")[0]
        self.assertEqual(sorted(x["name"] for x in C.contacts(self.c, d["id"])), ["Dr. Jarvis", "Mr. Aslam"])
        self.assertEqual([x["name"] for x in C.contacts(self.c, a)], ["Prof. Konstantin"])
        res2 = C.commit(self.c, C.preview(self.c, p))                                  # importing the same file again adds nothing
        self.assertEqual((res2["added"], res2["contacts"]), (0, 0))
        self.assertEqual(C.counts(self.c)["active"], 3)

    def test_commit_fill_only_empty_fields(self):
        a = C.add(self.c, "Synthetic University Lab", city="Original City")
        p = self.csv([["Customer", "City", "Emirate", "Payment Terms"], ["Synthetic University Lab", "Other City", "Dubai", "45 DAYS"]])
        res = C.commit(self.c, C.preview(self.c, p), duplicates="fill")
        r = C.get(self.c, a)
        self.assertEqual((res["filled"], r["city"], r["emirate"], r["payment_terms"]), (1, "Original City", "Dubai", "45 DAYS"))

    def test_possible_duplicates_need_an_explicit_choice(self):
        C.add(self.c, "Al Example Trading LLC")
        p = self.csv([["Customer"], ["Al Example Trading"]])
        self.assertEqual(C.commit(self.c, C.preview(self.c, p))["possible_skipped"], 1)
        self.assertEqual(C.counts(self.c)["active"], 1)
        self.assertEqual(C.commit(self.c, C.preview(self.c, p), import_possible=True)["added"], 1)

    def test_excel_and_semicolon_csv_and_missing_name_column(self):
        import openpyxl
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["Client", "Telephone", "Region", "Remarks"])
        ws.append(["Fictional Food Lab FZE", "+971 3", "Sharjah", "synthetic"])
        x = self.tmp / "c.xlsx"
        wb.save(x)
        res = C.commit(self.c, C.preview(self.c, x))
        r = C.search(self.c, "fictional")[0]
        self.assertEqual((res["added"], r["phone"], r["emirate"], r["notes"]), (1, "+971 3", "Sharjah", "synthetic"))
        res = C.commit(self.c, C.preview(self.c, self.csv([["Customer", "City"], ["Semicolon Lab", "Ajman"]], "s.csv", ";")))
        self.assertEqual(res["added"], 1)
        bad = C.preview(self.c, self.csv([["Foo", "Bar"], ["1", "2"]], "b.csv"))
        self.assertFalse(bad["ok"])
        self.assertIn("customer name", bad["error"])


class Persistence(unittest.TestCase):
    """Customers live in the same database file as everything else: they survive restart, upgrade, uninstall + reinstall."""

    def test_survive_restart_backup_and_upgrade_from_2_3_0(self):
        home()
        # a 2.3.0-era database: schema 3 with some business data
        db = paths.db_path()
        c = qdb.connect(db)
        qdb.migrate(c, 3)
        c.execute("INSERT INTO audit_log(at,actor,action,detail_json) VALUES('t','a','keepme','{}')")
        c.commit()
        c.close()
        st = maintenance.startup()                              # the app starts: automatic backup FIRST, then migration to 4
        self.assertTrue(st["ok"] and st["version"] == 10, st)
        self.assertTrue(st["backup"] and Path(st["backup"]).is_file())
        self.assertEqual(sqlite3.connect(st["backup"]).execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0], 3)
        c = qdb.connect(db)
        qdb.migrate(c)
        cid = C.add(c, "Synthetic University Lab", city="Abu Dhabi")
        C.add_contact(c, cid, "Prof. Konstantin")
        c.close()
        # "restart": brand-new connections and a second start-up
        st = maintenance.startup()
        self.assertEqual((st["version"], st["backup"]), (10, None))
        c = qdb.connect(db)
        self.assertEqual(C.search(c, "synthetic")[0]["city"], "Abu Dhabi")
        self.assertEqual([x["name"] for x in C.contacts(c, cid)], ["Prof. Konstantin"])
        self.assertEqual(c.execute("SELECT COUNT(*) FROM audit_log WHERE action='keepme'").fetchone()[0], 1)
        self.assertEqual(c.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        self.assertEqual(c.execute("PRAGMA foreign_key_check").fetchall(), [])
        c.close()

    def test_customers_lie_outside_the_install_folder(self):
        h = home()
        self.assertTrue(str(paths.db_path()).startswith(str(h)))
        self.assertNotIn(str(paths.app_root()), str(paths.db_path()))

    def test_rollback_to_2_3_0_schema_is_possible(self):
        c = mem()
        C.add(c, "Synthetic University Lab")
        self.assertEqual(qdb.rollback(c, 3), 3)
        self.assertNotIn("customers", {r[0] for r in c.execute("select name from sqlite_master where type='table'")})

    def test_no_customer_data_ships_with_the_app(self):
        c = mem()
        self.assertEqual(c.execute("SELECT COUNT(*) FROM customers").fetchone()[0], 0)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM customer_contacts").fetchone()[0], 0)


class Documents(unittest.TestCase):
    """The customer and the concerned person appear correctly in the Word and PDF quotation."""

    def job(self, customer="Synthetic University Lab", attention="Prof. Konstantin"):
        from qm import newjob
        rows = [{"id": "1", "title": "Synthetic reagent", "uom": "Nos", "qty": "2", "rfq_uom": "Nos", "rfq_qty": "2"}]
        job = newjob.fresh_job_from_rfq(rows, customer, attention=attention, terms={"delivery": "2 weeks"})
        job["items"][0].update({"price": "10.00", "status": "priced"})
        job["meta"].update({"number": "SYN-Q-1", "trn": "SYNTHETIC"})
        return job

    def build(self, job, pdf=False):
        from qm.export import export_job
        out = Path(tempfile.mkdtemp()) / "q.docx"
        res = export_job(job, out, pdf=pdf, report_dir=Path(tempfile.mkdtemp()))
        return out, res

    def text(self, docx):
        _, paras = docx_tables(docx)
        return paras

    def box_text(self, docx):
        tabs, paras = docx_tables(docx)
        return "\n".join(" ".join(p for p in c for p in p if True) for t in tabs for r in t for c in r[:1])

    def flat(self, docx):
        import re
        xml = zipfile.ZipFile(docx).read("word/document.xml").decode("utf-8")
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", xml))

    def test_word_with_customer_and_concerned_person(self):
        home()
        c = mem()
        cid = C.add(c, "Synthetic University Lab", address="Synthetic Road", city="Abu Dhabi", country="UAE")
        job = self.job()
        C.apply_to_meta(job["meta"], C.get(c, cid))
        job["meta"]["attention"] = "Prof. Konstantin"
        out, _ = self.build(job)
        t = self.flat(out)
        self.assertIn("Synthetic University Lab", t)
        self.assertIn("Synthetic Road, Abu Dhabi, UAE", t)
        self.assertIn("Attn: Prof. Konstantin", t)

    def test_titles_spelling_and_capitalisation_are_preserved(self):
        home()
        for who in ("Dr. Munazza", "Mr. Aslam", "Dr. Jarvis", "Purchasing Department", "Laboratory Manager", "Prof. Dr. A. K. McDonald-O'Neil"):
            out, _ = self.build(self.job(attention=who))
            self.assertIn("Attn: " + who.replace("&", "&amp;"), self.flat(out), who)

    def test_word_without_concerned_person_has_no_attn_line(self):
        home()
        out, res = self.build(self.job(attention=""))
        t = self.flat(out)
        self.assertIn("Synthetic University Lab", t)
        self.assertNotIn("Attn", t)
        self.assertTrue(Path(res["report"]).exists())

    def test_customer_without_address_still_exports(self):
        home()
        job = self.job()
        job["meta"]["address"] = ""
        out, _ = self.build(job)
        self.assertIn("Synthetic University Lab", self.flat(out))

    def test_pdf_with_customer_and_concerned_person(self):
        from qm import converters
        if not converters.libreoffice() and not converters.word_available():
            self.skipTest("no PDF converter on this machine")
        home()
        out, res = self.build(self.job(), pdf=True)
        pdf = Path(res["pdf"] if res["pdf"] and Path(res["pdf"]).suffix == ".pdf" else out.with_suffix(".pdf"))
        self.assertTrue(pdf.exists(), res)
        from pypdf import PdfReader
        text = " ".join((p.extract_text() or "") for p in PdfReader(str(pdf)).pages)
        flat = " ".join(text.split())
        self.assertIn("Synthetic University Lab", flat)
        self.assertIn("Attn: Prof. Konstantin", flat)

    def test_commercial_totals_unchanged_by_customer_fields(self):
        from qm.calc import compute
        a = compute(self.job())["main"]["total"]
        b = compute(self.job(customer="Another", attention=""))["main"]["total"]
        self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main()
