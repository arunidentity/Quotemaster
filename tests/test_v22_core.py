"""V2.2 core: fresh-RFQ isolation, Data Center import, finance reconciliation, spec-first recommendation, price evidence,
crosswalk, quote archive. All data is synthetic (generated on the fly)."""
import json, sys, tempfile, unittest
from datetime import date
from decimal import Decimal as D
from pathlib import Path

from tests.common import *  # noqa
from qm import db as qdb, datacenter as dc, finance, recommend, priceintel as pi, crosswalk as cw, newjob, specs

sys.path.insert(0, str(ROOT / "tools"))
import make_tally_synthetic as gen

_TMP = None
_FILES = None


def files():
    global _TMP, _FILES
    if _FILES is None:
        _TMP = tempfile.TemporaryDirectory()
        gen.write_all(Path(_TMP.name), gen.build(0.05, 7))
        _FILES = Path(_TMP.name)
    return _FILES


def ls(pattern):
    return next(files().glob(pattern))


def mem():
    c = qdb.connect(); qdb.migrate(c); return c


def load(c, with_invoices=True):
    pv = dc.preview("inventory_movement", ls("*Inventory*Movement*.xlsx"), "Export  ", db=c)
    dc.commit(c, pv, snapshot_asof="2026-11-27", currency="AED", backup=False)
    if with_invoices:
        pv = dc.preview("invoice_items", ls("*Sales_Data*.xlsx"), "Invoice Items", db=c)
        dc.commit(c, pv, currency="AED", backup=False)


RFQ = [("Borosilicate glass reagent bottle, 500 mL, GL45 cap", "pcs", "20"), ("Sterile filter pipette tips, 1000 µL, racked, 96 tips/rack", "packs", "10"),
       ("Polypropylene centrifuge tubes, 50 mL, sterile", "pcs", "200"), ("Disposable nitrile gloves, powder-free, size M", "boxes", "50"), ("LDPE wash bottles, 500 mL", "pcs", "30")]


def item(t, u="pcs", q="1"):
    return {"title": t, "rfq_title": t, "rfq_uom": u, "rfq_qty": q, "uom": u, "qty": q, "rfq_spec": ""}


class FreshJob(unittest.TestCase):
    def rows(self):
        return [{"title": t, "qty": q, "uom": u} for t, u, q in RFQ]

    def test_no_leak_from_previous_customer(self):
        prev = fixture("synthetic_previous")
        nj = newjob.fresh_job_from_rfq(self.rows(), "NEW CUSTOMER LLC", "Ms New", "Dubai", "RFQ-77", None, "", date(2026, 11, 29))
        self.assertEqual(newjob.find_leaks(nj, prev), [])
        blob = json.dumps(nj).lower()
        for m in newjob.identity_markers(prev):
            self.assertNotIn(m.lower(), blob)

    def test_five_items_qty_uom_kept(self):
        nj = newjob.fresh_job_from_rfq(self.rows(), "X", "", "", "", None, "", date(2026, 11, 29))
        self.assertEqual(len(nj["items"]), 5)
        self.assertEqual([i["qty"] for i in nj["items"]], ["20", "10", "200", "50", "30"])
        self.assertEqual([i["uom"] for i in nj["items"]], ["pcs", "packs", "pcs", "boxes", "pcs"])
        self.assertTrue(all(i["status"] == "pending_price" and i["price"] == "" for i in nj["items"]))
        self.assertEqual(nj["meta"]["number"], "")

    def test_default_terms(self):
        nj = newjob.fresh_job_from_rfq(self.rows(), "X", "", "", "", None, "", date(2026, 11, 29))
        self.assertEqual(newjob.STANDARD_TERMS_DEFAULT["payment"], "30 DAYS")
        self.assertEqual(newjob.STANDARD_TERMS_DEFAULT["validity"], "90 DAYS")


class DataCenter(unittest.TestCase):
    def test_total_rows_excluded_and_controls(self):
        c = mem()
        pv = dc.preview("inventory_movement", ls("*Inventory*Movement*.xlsx"), "Export  ", db=c)
        self.assertEqual(pv["header_row"], 4)
        self.assertFalse(any((r.get("item_name") or "").strip().lower() in ("total", "grand total") for r in pv["valid"]))

    def test_atp_null_and_flags(self):
        c = mem(); load(c, False)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM stock_items WHERE atp IS NOT NULL").fetchone()[0], 0)
        self.assertGreater(c.execute("SELECT COUNT(*) FROM stock_items WHERE qty_flag LIKE '%NEGATIVE%'").fetchone()[0], 0)

    def test_same_file_reimport_blocked_and_rollback(self):
        c = mem(); load(c, False)
        pv = dc.preview("inventory_movement", ls("*Inventory*Movement*.xlsx"), "Export  ", db=c)
        with self.assertRaises(Exception):
            dc.commit(c, pv, snapshot_asof="2026-11-27", currency="AED", backup=False)
        bid = c.execute("SELECT id FROM import_batches WHERE kind='stock'").fetchone()[0]
        dc.rollback_batch(c, bid)
        self.assertEqual(c.execute("SELECT status FROM import_batches WHERE id=?", (bid,)).fetchone()[0], "rolled_back")
        self.assertIsNone(recommend._latest_batch(c))

    def test_currency_required(self):
        c = mem()
        pv = dc.preview("invoice_items", ls("*Sales_Data*.xlsx"), "Invoice Items", db=c)
        with self.assertRaises(Exception):
            dc.commit(c, pv, currency="", backup=False)

    def test_invoice_totals_match_audit(self):
        c = mem(); load(c)
        yt = finance.invoice_year_totals(c)
        tot = sum(D(str(v)) for v in (yt["by_year"].values() if "by_year" in yt else yt.values()) if isinstance(v, (int, float, D, str)))
        self.assertEqual(D(str(tot)).quantize(D("0.01")), D("122021508.77"))

    def test_derived_report_refused(self):
        c = mem()
        with self.assertRaises(Exception):
            pv = dc.preview("derived_report", ls("*Churn*.xlsx"), None, db=c)
            dc.commit(c, pv, currency="AED", backup=False)


class Recommend(unittest.TestCase):
    def test_all_five_have_tier1_and_compliant(self):
        c = mem(); load(c, False)
        for t, u, q in RFQ:
            r = recommend.recommend(c, item(t, u, q))
            self.assertTrue(r["candidates"], t)
            self.assertTrue(all(x["tier"] <= 2 for x in r["candidates"]))
            self.assertTrue(all(x["technical"]["conflicts"] for x in r["noncompliant"]))

    def _controlled(self, desc, code="BWP0500P"):
        c = mem()
        cur = c.execute("INSERT INTO import_batches(kind,filename,sha256,imported_at,snapshot_asof,status,source_type) VALUES('stock','t','x','2026-11-27','2026-11-27','committed','inventory_movement')")
        c.execute("INSERT INTO stock_items(batch_id,sku,manufacturer,description,uom,qty_on_hand) VALUES(?,?,?,?,?,?)", (cur.lastrowid, code, "AZLON", desc, "PCS", "100"))
        c.commit(); return c

    def test_ldpe_requirement_never_tier1_with_pp_bottle(self):
        c = self._controlled("WASH BOTTLE PP 500ML AZLON")
        r = recommend.recommend(c, item("LDPE wash bottles, 500 mL", "pcs", "30"))
        self.assertFalse([x for x in r["candidates"] if x["tier"] == 1])
        self.assertFalse(r["candidates"])
        nc = r["noncompliant"]
        self.assertTrue(nc and nc[0]["tier"] == 3)
        self.assertIn("material", [k["attr"] for k in nc[0]["technical"]["conflicts"]])

    def test_exact_code_cannot_override_spec_conflict(self):
        c = self._controlled("WASH BOTTLE PP 500ML AZLON")
        r = recommend.recommend(c, item("LDPE wash bottle 500 mL code BWP0500P"))
        self.assertFalse([x for x in r["candidates"] if x["tier"] == 1])

    def test_apply_candidate_never_sets_price_and_flags_equivalence(self):
        c = self._controlled("WASH BOTTLE PP 500ML AZLON")
        it = item("LDPE wash bottles, 500 mL", "pcs", "30")
        r = recommend.recommend(c, it)
        job = {"items": [dict(it, row_id="r1", price="")], "audit": []}
        recommend.apply_candidate(job, "r1", r["noncompliant"][0], "tester", it)
        self.assertEqual(job["items"][0]["price"], "")
        self.assertTrue(job["items"][0].get("equivalence"))


class Prices(unittest.TestCase):
    def setUp(self):
        self.c = mem(); load(self.c)
        self.it = item(*RFQ[1][:1], "packs", "10")
        self.cand = recommend.recommend(self.c, self.it)["candidates"][0]
        self.today = date(2026, 11, 29)

    def test_no_invoice_without_approval_but_suggestions_labelled(self):
        ev = pi.collect(self.c, self.it, self.cand, today=self.today)
        self.assertEqual(ev["invoiced"], [])
        self.assertTrue(ev["suggested"])
        self.assertTrue(all("unapproved" in g["status"] for g in ev["suggested"]))
        p = pi.propose_price(ev)
        self.assertIsNone(p["suggested_unit_price"])
        self.assertEqual(p["margin"], "MARGIN UNVERIFIABLE")

    def test_crosswalk_approval_and_revoke(self):
        links = cw.suggest(self.c, self.cand["code"], self.cand["description"])
        self.assertTrue(links)
        k = links[0]["norm_key"]
        with self.assertRaises(ValueError):
            cw.approve(self.c, k, self.cand["code"], "")
        cw.approve(self.c, k, self.cand["code"], "AVT", "same product")
        ev = pi.collect(self.c, self.it, self.cand, today=self.today)
        self.assertTrue(ev["invoiced"] and all(e["basis"] == "approved crosswalk" for e in ev["invoiced"]))
        cw.revoke(self.c, k, self.cand["code"])
        self.assertEqual(pi.collect(self.c, self.it, self.cand, today=self.today)["invoiced"], [])

    def test_unit_mismatch_not_comparable_and_book_value_not_cost(self):
        links = cw.suggest(self.c, self.cand["code"], self.cand["description"])
        cw.approve(self.c, links[0]["norm_key"], self.cand["code"], "AVT")
        ev = pi.collect(self.c, self.it, self.cand, today=self.today)
        self.assertTrue(all(e["unit_match"] != "SAME" for e in ev["invoiced"]))
        self.assertEqual(ev["comparable"], [])
        self.assertEqual(pi.propose_price(ev)["margin"], "MARGIN UNVERIFIABLE")
        self.assertIsNone(pi.verified_cost_from(ev))

    def test_margin_floor_with_verified_cost(self):
        ev = {"comparable": [{"unit_price": D("100"), "date": "2026-10-01", "voucher": "V", "basis": "approved crosswalk", "qty": "1", "uom": "PCS", "same_customer": False}],
              "stats": {"n": 1}}
        p = pi.propose_price(ev, cost={"verified": True, "landed_cost": "90"})
        self.assertEqual(p["suggested_unit_price"], D("105.89"))   # raised to the 15% GP floor
        p = pi.propose_price(ev, cost={"verified": False, "landed_cost": "90"})
        self.assertEqual(p["margin"], "MARGIN UNVERIFIABLE")

    def test_quote_archive_idempotent_and_needs_number(self):
        job = newjob.fresh_job_from_rfq([{"title": "x", "qty": "1", "uom": "pcs"}], "ACME", "", "", "R1", None, "", self.today)
        self.assertEqual(cw.archive_quote(self.c, job), 0)
        job["meta"]["number"] = "MIQS-T-1"
        self.assertEqual(cw.archive_quote(self.c, job), 1)
        self.assertEqual(cw.archive_quote(self.c, job), 0)


if __name__ == "__main__":
    unittest.main()


class Learning(unittest.TestCase):
    def _db(self):
        c = mem()
        cur = c.execute("INSERT INTO import_batches(kind,filename,sha256,imported_at,snapshot_asof,status,source_type) VALUES('stock','t','x','2026-11-27','2026-11-27','committed','inventory_movement')")
        for sku, d in (("PP500", "WASH BOTTLE PP 500ML"), ("LD500", "WASH BOTTLE LDPE 500ML"), ("LD250", "WASH BOTTLE LDPE 250ML"), ("TUBE50", "CENTRIFUGE TUBE PP 50ML STERILE")):
            c.execute("INSERT INTO stock_items(batch_id,sku,description,uom,qty_on_hand) VALUES(?,?,?,?,?)", (cur.lastrowid, sku, d, "PCS", "100"))
        c.commit(); return c

    DATA = {"engine": "recommend", "version": "SYN-1",
            "suite": [{"id": "s1", "title": "LDPE wash bottles, 500 mL", "expected_code": "LD500"}, {"id": "s2", "title": "Sterile PP centrifuge tubes 50 mL", "expected_code": "TUBE50"},
                      {"id": "s3", "title": "PP wash bottle 500 mL", "expected_code": "PP500"}],
            "holdout": [{"id": "h1", "title": "LDPE wash bottle 250 mL", "expected_code": "LD250"}]}

    def test_block_rule_quarantine_eval_promote_rollback(self):
        from qm import learning
        c = self._db()
        # operator rejects the PP bottle for an LDPE-looking free-text requirement (e.g. a mislabelled RFQ)
        rid = learning.propose_candidate_block(c, "wash bottle 500 mL", "PP500", "customer insists LDPE only", "RFQ test", "AVT")
        self.assertEqual(c.execute("SELECT status FROM rules WHERE id=?", (rid,)).fetchone()[0], "quarantine")
        with self.assertRaises(ValueError):
            learning.promote(c, rid, "AVT")                   # no passing evaluation yet
        ev = learning.evaluate_rule(c, rid, self.DATA)
        # blocking PP500 for 'wash bottle 500 mL' would not match the 'PP wash bottle 500 mL' key -> no regression, but nothing is fixed either
        self.assertEqual(ev["verdict"], "FAIL")
        self.assertEqual(ev["suite"]["regressions"], [])

    def test_regression_detected(self):
        from qm import learning
        c = self._db()
        rid = learning.propose_candidate_block(c, "PP wash bottle 500 mL", "PP500", "wrong", "RFQ test", "AVT")
        ev = learning.evaluate_rule(c, rid, self.DATA)
        self.assertIn("s3", ev["suite"]["regressions"])
        self.assertEqual(ev["verdict"], "FAIL")
        with self.assertRaises(ValueError):
            learning.promote(c, rid, "AVT")
        self.assertEqual(c.execute("SELECT status FROM rules WHERE id=?", (rid,)).fetchone()[0], "quarantine")

    def test_false_substitution_fix_promotes_and_rolls_back(self):
        from qm import learning
        c = self._db()
        data = json.loads(json.dumps(self.DATA))
        # a deliberately loose requirement that offers the 250 mL bottle too is not possible (capacity conflict), so use a
        # requirement the engine over-offers: unspecified material -> PP500 and LD500 both tier 1; expected only LD500
        data["suite"].append({"id": "s4", "title": "wash bottle 500 mL", "expected_code": "LD500"})
        rid = learning.propose_candidate_block(c, "wash bottle 500 mL", "PP500", "customer standard is LDPE", "RFQ test", "AVT")
        ev = learning.evaluate_rule(c, rid, data)
        self.assertEqual(ev["suite"]["regressions"], [])
        self.assertGreater(ev["suite"]["base_false"], ev["suite"]["cand_false"])
        self.assertEqual(ev["verdict"], "PASS")
        v = learning.promote(c, rid, "AVT", "reviewed")
        r = recommend.recommend(c, item("wash bottle 500 mL"))
        self.assertNotIn("PP500", [x["code"] for x in r["candidates"]])
        learning.rollback_ruleset(c, v - 1, "AVT")
        r = recommend.recommend(c, item("wash bottle 500 mL"))
        self.assertIn("PP500", [x["code"] for x in r["candidates"]])

    def test_hard_conflict_beats_alias_rule(self):
        c = self._db()
        c.execute("INSERT INTO rules(rule_type,payload_json,status,created_at) VALUES('code_alias',?,'active','t')", (json.dumps({"from": "LDPE-WB-500", "to": "PP500"}),))
        c.commit()
        r = recommend.recommend(c, item("LDPE wash bottle LDPE-WB-500 500 mL"))
        self.assertNotIn("PP500", [x["code"] for x in r["candidates"]])


class FinanceAudit(unittest.TestCase):
    """Reproduce the independent audit's figures on the calibrated SYNTHETIC workbooks (arithmetic check only)."""
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(ROOT / "tools"))
        import run_reconciliation as rr
        cls.c, cls.log = rr.import_all(files())
        cls.rep = finance.reconcile_all(cls.c)
        cls.md = finance.render_markdown(cls.rep)

    def test_every_file_imported_without_rejects(self):
        self.assertFalse([l for l in self.log if "not found" in l or "CANNOT" in l])
        self.assertTrue(all(" 0 rejected" in l for l in self.log))

    def test_audit_numbers_in_report(self):
        for needle in ("26,852,500.34", "32,694,413.08", "33,197,492.55", "29,277,102.80", "122,021,508.77", "22,600,820.14", "15,048,747.79", "7,552,072.35", "33.42%",
                       "24,658,836.75", "2,058,016.61", "5,373,677.43", "7,230,130.59", "1,856,453.16", "8,952,850.38", "2,443,640.91", "9,132,273.95", "4,490,127.13", "4,642,146.82"):
            self.assertIn(needle, self.md, needle)

    def test_conflicts_not_resolved_silently(self):
        self.assertIn("UNDETERMINED", self.md)
        self.assertIn("UNRECONCILED", self.md)
        self.assertIn("not a purchase ledger", self.md.replace("It is not a purchase ledger", "not a purchase ledger"))

    def test_voucher_decomposition_has_no_unexplained_remainder(self):
        self.assertIn("**0.00**", self.md.split("Unexplained remainder")[1][:40])


class DataCenterEdges(unittest.TestCase):
    def test_leading_zero_and_hyphen_codes_preserved(self):
        c = mem(); load(c, False)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM stock_items WHERE sku='0045-12'").fetchone()[0], 1)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM stock_items WHERE sku='DUR-1812-8'").fetchone()[0], 1)

    def test_duplicate_code_rows_kept_and_flagged_not_merged(self):
        c = mem(); load(c, False)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM stock_items WHERE sku='DUP-001'").fetchone()[0], 2)

    def test_negative_stock_flagged_and_never_offered(self):
        c = mem(); load(c, False)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM stock_items WHERE sku='NEG-0001' AND qty_flag LIKE '%NEGATIVE%'").fetchone()[0], 1)
        r = recommend.recommend(c, item("NEG-0001"))
        self.assertFalse([x for x in r["candidates"] if x["tier"] == 1])
        self.assertTrue(all("NOT IN STOCK" in x["qty_text"] for x in r["candidates"]))
        self.assertIn("NO positive closing quantity", r["message"])

    def test_rejected_rows_exportable_and_snapshot_supersede(self):
        import csv
        c = mem(); load(c, False)
        pv = dc.preview("inventory_movement", ls("*Inventory*Movement*.xlsx"), "Export  ", db=c)
        dc.commit(c, pv, snapshot_asof="2026-11-27", currency="AED", backup=False, supersede=True, allow_reimport=True)
        st = [r[0] for r in c.execute("SELECT status FROM import_batches ORDER BY id")]
        self.assertEqual(st, ["superseded", "committed"])
        dest = Path(tempfile.mkdtemp()) / "rej.csv"
        dc.export_rejects(c, c.execute("SELECT MAX(id) FROM import_batches").fetchone()[0], dest)
        self.assertTrue(dest.exists())

    def test_backup_made_before_commit_on_file_database(self):
        import os
        home = tempfile.mkdtemp(); os.environ["QUOTEMASTER_HOME"] = home
        try:
            from qm import paths
            c = qdb.connect(paths.db_path()); qdb.migrate(c)
            pv = dc.preview("inventory_movement", ls("*Inventory*Movement*.xlsx"), "Export  ", db=c)
            bid = dc.commit(c, pv, snapshot_asof="2026-11-27", currency="AED")
            self.assertTrue(c.execute("SELECT pre_import_backup FROM import_batches WHERE id=?", (bid,)).fetchone()[0])
        finally:
            os.environ.pop("QUOTEMASTER_HOME", None)
