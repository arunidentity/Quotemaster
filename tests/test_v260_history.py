"""QuoteMaster 2.6.0 - quotation intelligence and historical memory. Synthetic data only (no MILAB records)."""
import json
import shutil
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SYN = ROOT / "data" / "synthetic"

from qm import amend, bizload, db as qdb, hist_extract as X, hist_import as H, inbox, intel, privpack  # noqa: E402


def setcell(cell, lines):
    """Real MILAB quotes use one paragraph per line inside a cell (cell.text would make line breaks)."""
    if isinstance(lines, str):
        lines = lines.split("\n")
    cell.paragraphs[0].text = lines[0]
    for x in lines[1:]:
        cell.add_paragraph(x)


def make_quote(path, number="MIQS90001/26/AV", customer="TEST LAB LLC", attn="Mr. Ali Khan", rows=None, delivery="75 DAYS", date="02 December 2026", totals=True):
    import docx
    d = docx.Document()
    d.add_paragraph("QUOTATION")
    t0 = d.add_table(rows=1, cols=2)
    setcell(t0.cell(0, 0), f"PREPARED FOR\n{customer}\nAbu Dhabi, U.A.E\nAttn: {attn}")
    setcell(t0.cell(0, 1), f"QUOTE DETAILS\nDate: {date}\nQuotation No.: {number}\nRFQ: RFQ-77\nTRN: 100000000000003")
    rows = rows or [("1", "EA", "2", ["BOTTLE 500 ML", "PYREX | COO: Germany | Pack: each", "Blue cap"], "1516/08D", "20.00", "40.00"),
                    ("2", "PK", "3", ["TIPS 200 UL", "VWR | Pack: 10", ""], "0012-34", "50.00", "150.00"),
                    ("3", "EA", "1", ["MIXER", "GROUP | Pack: 1", ""], "MX-1", "-", "-")]
    t1 = d.add_table(rows=1, cols=7)
    for i, h in enumerate(["RFQ NO.", "UOM", "QTY", "DESCRIPTION / TECHNICAL DETAILS", "CATALOGUE REFERENCE", "UNIT PRICE (AED)", "AMOUNT (AED)"]):
        t1.cell(0, i).text = h
    for r in rows:
        cells = t1.add_row().cells
        for i, v in enumerate(r):
            setcell(cells[i], [x for x in v if x] if isinstance(v, list) else v)
    t2 = d.add_table(rows=3, cols=2)
    for i, (k, v) in enumerate((("Subtotal (AED)", "190.00" if totals else ""), ("VAT (5%)", "9.50" if totals else ""), ("Total including VAT (AED)", "199.50" if totals else ""))):
        t2.cell(i, 0).text, t2.cell(i, 1).text = k, v
    t3 = d.add_table(rows=4, cols=2)
    for i, (k, v) in enumerate((("SUPPLIER / MANUFACTURER", "VARIOUS"), ("DELIVERY", delivery), ("PAYMENT", "30 DAYS"), ("VALIDITY", "90 DAYS"))):
        t3.cell(i, 0).text, t3.cell(i, 1).text = k, v
    d.save(str(path))
    return path


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.c = qdb.connect()
        qdb.migrate(self.c)


class Extract(Base):
    def test_word_quotation_fields_and_traceability(self):
        p = make_quote(self.tmp / "MIQS90001-TEST_FINAL.docx")
        r = X.extract(p)
        self.assertTrue(r["is_quotation"])
        self.assertEqual((r["quote_no"], r["number_state"], r["customer_name"], r["attn"]), ("MIQS90001", "assigned", "TEST LAB LLC", "Mr. Ali Khan"))
        self.assertEqual((r["delivery"], r["payment"], r["validity"], r["date"], r["rfq_ref"]), ("75 DAYS", "30 DAYS", "90 DAYS", "2026-12-02", "RFQ-77"))
        L = r["lines"]
        self.assertEqual(len(L), 3)
        self.assertEqual((L[0]["catalogue"], L[0]["brand"], L[0]["coo"], L[0]["pack"], L[0]["unit_price"], L[0]["amount"]), ("1516/08D", "PYREX", "Germany", "each", Decimal("20.00"), Decimal("40.00")))
        self.assertEqual(L[1]["catalogue"], "0012-34")             # leading zeros and hyphen preserved exactly
        self.assertTrue(L[2]["no_quote"] and L[2]["unit_price"] is None)   # a dash is not a price
        self.assertTrue(all(l["src"].startswith("T1R") for l in L))

    def test_placeholder_number_is_not_invented(self):
        p = make_quote(self.tmp / "MIQS_X_DRAFT.docx", number="MIQS[TBC]/26/AV")
        r = X.extract(p)
        self.assertIsNone(r["quote_no"])
        self.assertEqual(r["number_state"], "placeholder")

    def test_non_quotation_docx_is_not_parsed(self):
        import docx
        d = docx.Document(); d.add_paragraph("Undertaking letter"); d.save(str(self.tmp / "u.docx"))
        self.assertFalse(X.extract(self.tmp / "u.docx")["is_quotation"])


class Import(Base):
    def test_import_duplicates_revisions_and_ledger_untouched(self):
        a = make_quote(self.tmp / "a_FINAL.docx")
        b = self.tmp / "copy_of_a.docx"
        shutil.copy(a, b)
        c = make_quote(self.tmp / "a_DRAFT.docx", delivery="30 DAYS")
        before = self.c.execute("SELECT COUNT(*) FROM numbering_ledger").fetchone()[0]
        H.import_paths(self.c, [a, b, c])
        docs = {r["name"]: r["doc_state"] for r in self.c.execute("SELECT name, doc_state FROM hist_documents")}
        self.assertEqual(docs["copy_of_a.docx"], "duplicate")                       # identical content, never double counted
        q = self.c.execute("SELECT status, is_canonical, delivery FROM hist_quotes ORDER BY id").fetchall()
        self.assertEqual(len(q), 2)
        self.assertEqual([x["is_canonical"] for x in q], [1, 0])                     # final beats draft; the draft is kept, superseded
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM numbering_ledger").fetchone()[0], before)   # import never touches the MIQS ledger
        self.assertEqual(self.c.execute("SELECT ledger_state FROM hist_number_audit WHERE quote_no='MIQS90001'").fetchone()[0], "not_in_ledger")
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM hist_conflicts WHERE kind='multiple_versions'").fetchone()[0], 1)

    def test_products_not_merged_across_packs(self):
        a = make_quote(self.tmp / "a_FINAL.docx", rows=[("1", "PK", "1", ["TIPS", "VWR | Pack: 10", ""], "T-1", "5.00", "5.00")])
        b = make_quote(self.tmp / "b_FINAL.docx", number="MIQS90002/26/AV", rows=[("1", "PK", "1", ["TIPS", "VWR | Pack: 96", ""], "T-1", "45.00", "45.00")])
        H.import_paths(self.c, [a, b])
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM hist_products WHERE cat_key='T-1'").fetchone()[0], 2)
        pi = intel.product_intel(self.c, "t1")                                        # code search ignores hyphens/case, storage keeps them
        self.assertEqual(len(pi["exact"]), 2)
        self.assertTrue(any("pack" in w for w in pi["warnings"]))

    def test_rollback_batch_removes_only_that_batch(self):
        a = make_quote(self.tmp / "a_FINAL.docx")
        b1 = H.import_paths(self.c, [a])
        b2 = H.import_paths(self.c, [make_quote(self.tmp / "z_FINAL.docx", number="MIQS90005/26/AV")])
        self.assertTrue(H.rollback_batch(self.c, b2))
        self.assertEqual([r[0] for r in self.c.execute("SELECT quote_no FROM hist_quotes")], ["MIQS90001"])
        self.assertEqual(self.c.execute("SELECT status FROM hist_batches WHERE id=?", (b2,)).fetchone()[0], "rolled_back")
        self.assertIsNotNone(b1)

    def test_customer_candidates_are_proposals_not_silent_merges(self):
        H.import_paths(self.c, [make_quote(self.tmp / "a_FINAL.docx")])
        row = self.c.execute("SELECT state, customer_id FROM hist_customer_candidates").fetchone()
        self.assertEqual((row["state"], row["customer_id"]), ("new", None))
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM customers").fetchone()[0], 0)
        self.assertEqual(self.c.execute("SELECT kind FROM hist_contact_candidates").fetchone()[0], "person")

    def test_adopt_numbers_is_explicit_and_audited(self):
        H.import_paths(self.c, [make_quote(self.tmp / "a_FINAL.docx")])
        done = H.adopt_numbers(self.c, ["MIQS90001"], "tester")
        self.assertEqual(done, ["MIQS90001"])
        self.assertEqual(self.c.execute("SELECT ledger_state, decision FROM hist_number_audit").fetchone()[:], ("in_ledger", "adopted"))
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM numbering_ledger WHERE event='adopted'").fetchone()[0], 1)


class Intelligence(Base):
    def setUp(self):
        super().setUp()
        H.import_paths(self.c, [make_quote(self.tmp / "q_FINAL.docx")])

    def test_history_search_filters(self):
        self.assertEqual(len(intel.history_search(self.c, customer="test lab")), 1)
        self.assertEqual(len(intel.history_search(self.c, catalogue="1516 08d")), 1)
        self.assertEqual(len(intel.history_search(self.c, text="bottle")), 1)
        self.assertEqual(len(intel.history_search(self.c, number="90001")), 1)
        self.assertEqual(len(intel.history_search(self.c, price_min=1000)), 0)

    def test_product_intel_exact_match_has_source_and_status(self):
        r = intel.product_intel(self.c, "1516/08D", today="2026-12-14")
        self.assertEqual(r["quoted"][0]["price"], "20.00")
        self.assertIn("q_FINAL.docx", r["quoted"][0]["src"])
        self.assertIn("no snapshot", r["stock"]["report"])                            # never claims live stock

    def test_job_from_history_issues_no_number(self):
        qid = self.c.execute("SELECT id FROM hist_quotes").fetchone()[0]
        job = intel.job_from_hist(self.c, qid, "duplicate", today="2026-12-14")
        self.assertEqual(job["meta"]["number"], "")
        self.assertEqual(len(job["items"]), 3)
        self.assertEqual(job["items"][0]["catalog"], "1516/08D")
        self.assertTrue(job["provenance"]["prices_need_operator_confirmation"])

    def test_compare_quotes(self):
        H.import_paths(self.c, [make_quote(self.tmp / "q2_FINAL.docx", number="MIQS90002/26/AV", rows=[("1", "EA", "2", ["BOTTLE 500 ML", "PYREX | Pack: each", ""], "1516/08D", "22.00", "44.00")])])
        a, b = [r[0] for r in self.c.execute("SELECT id FROM hist_quotes ORDER BY id")]
        cmp = intel.compare_quotes(self.c, a, b)
        row = next(x for x in cmp["lines"] if x["price_b"] and x["price_a"])
        self.assertEqual(row["change_pct"], 10.0)

    def test_rfq_match_never_applies_anything(self):
        m = intel.match_rfq(self.c, [{"no": "1", "catalogue": "1516/08D", "description": "reagent bottle"}], today="2026-12-14")
        self.assertTrue(m[0]["needs_confirmation"])
        self.assertEqual(m[0]["price"]["last"], "20.00")

    def test_price_calc_warnings(self):
        r = intel.price_calc(cost="100", currency="USD", target_margin_pct=20)
        self.assertIsNone(r["landed_cost"])
        self.assertTrue(any("exchange rate" in w for w in r["warnings"]))
        r = intel.price_calc(cost="100", currency="USD", fx_rate="3.67", freight="10", customs_pct="5", target_margin_pct=10, historical_price="300", today="2026-12-14", cost_date="2024-01-01")
        self.assertEqual(r["landed_cost"], "395.35")
        self.assertTrue(any("not marked as a verified" in w for w in r["warnings"]))
        self.assertTrue(any("older than 12 months" in w for w in r["warnings"]))
        self.assertTrue(any("BELOW the landed cost" in w for w in r["warnings"]))
        low = intel.price_calc(cost="100", target_margin_pct=5, cost_verified=True)
        self.assertTrue(any("below the 15% floor" in w for w in low["warnings"]))


class Amend(Base):
    def job(self):
        H.import_paths(self.c, [make_quote(self.tmp / "q_FINAL.docx")])
        j = intel.job_from_hist(self.c, self.c.execute("SELECT id FROM hist_quotes").fetchone()[0], "duplicate", today="2026-12-14")
        j["workflow"]["state"] = "APPROVED"
        return j

    def test_preview_changes_nothing_and_material_needs_confirmation(self):
        j = self.job()
        s = amend.Session(self.c, "k1")
        p = s.preview(j, "Change item 2 price to AED 450\nMake delivery 60 days\nMake it purple")
        self.assertTrue(p["material"])
        self.assertEqual(len(p["unrecognised"]), 1)
        self.assertEqual(j["items"][1]["price"], "50.00")
        with self.assertRaises(PermissionError):
            s.apply(j, "Change item 2 price to 450")
        new, p, inv = s.apply(j, "Change item 2 price to 450\nMake delivery 60 days", confirmed=True)
        self.assertEqual((new["items"][1]["price"], new["meta"]["delivery"]), ("450.00", "60 DAYS"))
        self.assertTrue(inv)
        self.assertEqual(new["workflow"]["state"], "DRAFT")                            # approval withdrawn by a material change

    def test_undo_redo_and_percentage(self):
        j = self.job()
        s = amend.Session(self.c, "k2")
        new, *_ = s.apply(j, "Increase all selling prices by 5 percent", confirmed=True)
        self.assertEqual((new["items"][0]["price"], new["items"][1]["price"]), ("21.00", "52.50"))
        self.assertEqual(s.undo()["items"][0]["price"], "20.00")
        self.assertEqual(s.redo()["items"][0]["price"], "21.00")
        self.assertEqual([h["state"] for h in s.history()], ["applied"])

    def test_remove_origin_attention_and_final_guard(self):
        j = self.job()
        new, ch = amend.apply_ops(j, amend.plan(j, "Remove the origin column\nReplace the attention person with Ms Alia Saleh")["ops"])
        self.assertEqual(new["meta"]["attention"], "Ms Alia Saleh")
        self.assertEqual(new["items"][0]["coo"], "")
        j["workflow"]["state"] = "FINAL"
        with self.assertRaises(amend.NeedsRevision):
            amend.invalidate_approval(j, "x")

    def test_unknown_item_is_reported_not_guessed(self):
        j = self.job()
        p = amend.plan(j, "Change item 99 price to 5")
        self.assertEqual(p["ops"], [])
        self.assertIn("not found", p["unrecognised"][0][1])


class Package(Base):
    def make_files(self):
        import openpyxl
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Invoice Items"
        ws.append(["Date", "Particulars", "Voucher No.", "Item Description", "Quantity", "Unit", "Rate", "Sales Value"])
        ws.append(["2026-03-01", "SYNTHETIC CUSTOMER ONE", "SYNI-1", "SYNTHETIC TIPS", 10, "PK", 5.0, 50.0])
        ws.append(["2026-03-02", "SYNTHETIC CUSTOMER TWO", "SYNI-2", "SYNTHETIC TUBES", 4, "PK", 12.5, 50.0])
        wb.save(self.tmp / "ITEM_WISE_SALES_test.xlsx")
        q = make_quote(self.tmp / "MIQS90001_FINAL.docx")
        return [(self.tmp / "ITEM_WISE_SALES_test.xlsx", "business"), (q, "quotation")]

    def test_build_verify_tamper(self):
        pkg = privpack.build_package(self.make_files(), self.tmp / "t.qmdata")
        self.assertEqual(privpack.verify(pkg), [])
        import zipfile
        bad = self.tmp / "bad.qmdata"
        with zipfile.ZipFile(pkg) as zi, zipfile.ZipFile(bad, "w") as zo:
            for n in zi.namelist():
                zo.writestr(n, zi.read(n) + (b"x" if n.startswith("quotation") else b""))
        self.assertTrue(privpack.verify(bad))
        with self.assertRaises(ValueError):
            privpack.activate(self.c, bad)

    def test_activate_is_complete_and_repeatable(self):
        pkg = privpack.build_package(self.make_files(), self.tmp / "t.qmdata", expected={"historical_quotations": 1})
        keep = self.tmp / "keep"
        saved = []
        r = privpack.activate(self.c, pkg, backup_fn=lambda: saved.append(1) or "bk", keep_dir=keep)
        self.assertGreater(r["summary"]["invoice_lines"], 0)
        self.assertEqual(r["summary"]["historical_quotations"], 1)
        self.assertTrue(all(x["ok"] for x in r["checks"]))
        self.assertEqual(saved, [1])
        path = self.c.execute("SELECT path FROM hist_documents WHERE doc_class='quotation'").fetchone()[0]
        self.assertTrue(Path(path).exists())                                           # the original stays openable after activation
        r2 = privpack.activate(self.c, pkg, keep_dir=keep)
        self.assertEqual(r2["summary"], r["summary"])                                  # second run: nothing doubled
        self.assertTrue(all(x["status"] == "already_imported" for x in r2["business"]))

    def test_package_is_never_a_tracked_file_type(self):
        self.assertIn("*.qmdata", (ROOT / ".gitignore").read_text())


class Inbox(Base):
    def test_scan_then_import_then_skip(self):
        box = self.tmp / "inbox"
        box.mkdir()
        make_quote(box / "MIQS90001_FINAL.docx")
        make_quote(box / "MIQS90002_FINAL.docx", number="MIQS90002/26/AV")
        (box / "notes.txt").write_text("hello")
        plan = inbox.scan(self.c, box)
        acts = {x["file"]: x["action"] for x in plan}
        self.assertEqual(acts["MIQS90001_FINAL.docx"], "import_quotation")
        self.assertEqual(acts["notes.txt"], "catalogue_only")
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM hist_documents").fetchone()[0], 0)    # scan writes nothing
        res = inbox.import_inbox(self.c, box, backup_fn=lambda: "bk")
        self.assertEqual(res["backup"], "bk")
        self.assertTrue(all(x["action"] == "skip" for x in inbox.scan(self.c, box) if x["file"].endswith(".docx")))

    def test_correction_is_logged_and_restores_trust_only_when_arithmetic_holds(self):
        H.import_paths(self.c, [make_quote(self.tmp / "a_FINAL.docx")])
        lid = self.c.execute("SELECT id FROM hist_lines WHERE rfq_no='1'").fetchone()[0]
        inbox.correct_line(self.c, lid, "catalogue", "1516/08D-X", "tester")
        self.assertEqual(self.c.execute("SELECT cat_key FROM hist_lines WHERE id=?", (lid,)).fetchone()[0], "1516/08D-X")
        log = self.c.execute("SELECT old_value, new_value, actor FROM hist_corrections").fetchone()
        self.assertEqual(tuple(log), ("1516/08D", "1516/08D-X", "tester"))
        with self.assertRaises(ValueError):
            inbox.correct_line(self.c, lid, "customer_name", "x", "t")


class Mirror(Base):
    def test_final_lines_feed_existing_quote_history(self):
        from qm import intel_mirror
        H.import_paths(self.c, [make_quote(self.tmp / "a_FINAL.docx"), make_quote(self.tmp / "b_DRAFT.docx", number="MIQS90009/26/AV")])
        n = intel_mirror.mirror_quote_history(self.c)
        self.assertEqual(n, 2)                                                         # only the final quotation's two priced, catalogued lines
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM quote_history WHERE quote_no='MIQS90009'").fetchone()[0], 0)
        self.assertEqual(intel_mirror.mirror_quote_history(self.c), 2)                  # idempotent


class GuiModule(unittest.TestCase):
    def test_gui_module_imports_with_mocked_tk_and_exposes_pages(self):
        tk = mock.MagicMock()
        with mock.patch.dict(sys.modules, {"tkinter": tk, "tkinter.ttk": tk.ttk, "tkinter.messagebox": tk.messagebox, "tkinter.filedialog": tk.filedialog}):
            sys.modules.pop("gui_intel", None)
            import gui_intel
            for name in ("IntelPage", "activation_wizard", "activate_dialog"):
                self.assertTrue(hasattr(gui_intel, name))
            sys.modules.pop("gui_intel", None)


if __name__ == "__main__":
    unittest.main()
