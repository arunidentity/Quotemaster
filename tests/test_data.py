"""Data layer: migrations, imports (preview/mapping/dedupe/rollback), stock-first ranking, history, learning loop."""
import json, sqlite3, tempfile, unittest
from datetime import date
from decimal import Decimal as D
from pathlib import Path

from tests.common import *  # noqa
from qm import db as qdb, importer, matching, history, learning, pricing
from qm.policy import load_policy

SYN = ROOT / "data" / "synthetic"


def fresh():
    c = qdb.connect(); qdb.migrate(c); return c


def loaded():
    c = fresh()
    for kind, f, asof in (("stock", "SYNTHETIC_stock_2026-11-19.csv", "2026-11-19"), ("quotes", "SYNTHETIC_quotes.csv", None), ("invoices", "SYNTHETIC_invoices.csv", None)):
        pv = importer.preview(kind, SYN / f, db=c); assert pv["ok"] and not pv["errors"], pv.get("errors")
        importer.commit(c, pv, SYN / f, asof)
    return c


class Migrations(unittest.TestCase):
    def test_up_down_up_and_backup_restore(self):
        c = qdb.connect(); self.assertEqual(qdb.migrate(c), 10)
        self.assertEqual(qdb.rollback(c, 1), 1)
        tables = {r[0] for r in c.execute("select name from sqlite_master where type='table'")}
        self.assertNotIn("corrections", tables); self.assertIn("stock_items", tables)
        self.assertEqual(qdb.migrate(c), 10); self.assertEqual(qdb.rollback(c, 0), 0); self.assertEqual(qdb.migrate(c), 10)
        tmp = Path(tempfile.mkdtemp()); c2 = qdb.connect(tmp / "a.db"); qdb.migrate(c2); c2.execute("insert into audit_log(at,action) values('x','keep')"); c2.commit()
        qdb.backup(c2, tmp / "b.bak"); c2.execute("delete from audit_log"); c2.commit()
        qdb.restore(tmp / "b.bak", tmp / "r.db"); self.assertEqual(sqlite3.connect(tmp / "r.db").execute("select action from audit_log").fetchone()[0], "keep")


class Imports(unittest.TestCase):
    def test_mapping_suggestion_and_clean_import(self):
        pv = importer.preview("stock", SYN / "SYNTHETIC_stock_2026-11-19.csv")
        self.assertEqual(pv["mapping"]["sku"], "SKU"); self.assertEqual(pv["mapping"]["landed_cost"], "Landed Cost"); self.assertEqual(len(pv["valid"]), 6)

    def test_messy_csv_reports_errors_and_duplicates(self):
        c = fresh(); pv = importer.preview("stock", SYN / "SYNTHETIC_stock_messy.csv", db=c)
        reasons = " | ".join(e["reason"] for e in pv["errors"])
        for needle in ("missing required field 'sku'", "cannot be negative", "unreadable date", "qty_on_hand", "pack_size"):
            self.assertIn(needle, reasons)
        self.assertEqual(len(pv["dup_in_file"]), 2)
        self.assertEqual(sorted(d["identical"] for d in pv["dup_in_file"]), [False, True])      # exact dup vs conflicting dup are distinguished
        self.assertEqual([r["sku"] for r in pv["valid"]], ["SYN-5001", "SYN-5006"])
        self.assertEqual(pv["valid"][1]["landed_cost"], "2500.00"); self.assertEqual(pv["valid"][1]["cost_date"], "2026-11-01")   # 2,500.00 and day-first date parsed
        with self.assertRaises(ValueError): importer.commit(c, pv, SYN / "SYNTHETIC_stock_messy.csv", None)          # as-of date mandatory

    def test_unknown_stays_unknown_and_atp_not_assumed(self):
        c = loaded(); r = c.execute("select * from stock_items where sku='SYN-1003'").fetchone()
        self.assertIsNone(r["qty_reserved"]); self.assertIsNone(r["atp"]); self.assertIsNone(r["landed_cost"]); self.assertIsNone(r["cost_currency"])
        r1 = c.execute("select * from stock_items where sku='SYN-1001'").fetchone(); self.assertEqual(D(r1["atp"]), 100)

    def test_rollback_removes_rows_keeps_record(self):
        c = fresh(); f = SYN / "SYNTHETIC_stock_messy.csv"; pv = importer.preview("stock", f, db=c); b = importer.commit(c, pv, f, "2026-11-19")
        self.assertEqual(c.execute("select count(*) from stock_items").fetchone()[0], 2)
        self.assertEqual(importer.rollback_batch(c, b), 2); self.assertEqual(c.execute("select count(*) from stock_items").fetchone()[0], 0)
        self.assertEqual(c.execute("select status from import_batches").fetchone()[0], "rolled_back")
        with self.assertRaises(ValueError): importer.rollback_batch(c, b)
        self.assertIsNone(matching.latest_stock_batch(c))

    def test_history_is_append_only(self):
        c = loaded(); pv = importer.preview("quotes", SYN / "SYNTHETIC_quotes.csv", db=c)
        self.assertEqual(len(pv["valid"]), 0); self.assertEqual(len(pv["dup_in_db"]), 3)        # re-import never overwrites

    def test_unmapped_required_field_is_fatal(self):
        pv = importer.preview("quotes", SYN / "SYNTHETIC_quotes.csv", mapping={"quote_no": "Quote No"}); self.assertFalse(pv["ok"]); self.assertIn("offered_code", pv["fatal"])


class StockFirst(unittest.TestCase):
    def setUp(self): self.c = loaded()

    def rank(self, code, qty, **kw):
        return matching.rank(self.c, {"catalog": code, "rfq_qty": str(qty), "rfq_uom": kw.get("uom", "PK"), "qty": str(qty), "uom": kw.get("uom", "PK"), **kw.get("extra", {})})

    def test_exact_sufficient_stock_ranks_first_with_true_atp_and_snapshot(self):
        r = self.rank("SYN-1001", 50); top = r["candidates"][0]
        self.assertEqual((top["tier"], top["code"], top["atp"], top["snapshot_asof"]), (1, "SYN-1001", D("100"), "2026-11-19"))    # 120 on hand - 20 reserved
        self.assertIn("sufficient", " ".join(top["reasons"])); self.assertTrue(top["source"].startswith("SYNTHETIC_stock_2026-11-19.csv#row"))

    def test_insufficient_atp_is_not_tier_1(self):
        top = self.rank("SYN-1002", 50)["candidates"][0]; self.assertEqual(top["tier"], 3); self.assertIn("INSUFFICIENT", " ".join(top["reasons"]))

    def test_unknown_reserved_means_unknown_availability(self):
        top = self.rank("SYN-1003", 5, uom="EA")["candidates"][0]; self.assertEqual(top["tier"], 3); self.assertIsNone(top["sufficient"]); self.assertIn("unknown", " ".join(top["reasons"]))

    def test_format_variant_is_never_an_exact_match(self):
        top = self.rank("SYN-2001", 1, uom="EA")["candidates"][0]; self.assertEqual(top["tier"], 3); self.assertIn("FORMAT VARIANT", top["why"])

    def test_pack_mismatch_demotes(self):
        top = self.rank("SYN-1001", 5, extra={"rfq_spec": "Pack of 96 tips"})["candidates"][0]    # stock pack is 10
        self.assertEqual(top["tier"], 3); self.assertIn("PACK MISMATCH", " ".join(top["reasons"]))

    def test_unit_difference_not_silently_converted(self):
        top = self.rank("SYN-1001", 500, uom="EA")["candidates"][0]; self.assertIsNone(top["sufficient"]); self.assertIn("no silent conversion", " ".join(top["reasons"]))

    def test_nothing_found_says_research_needed(self):
        r = self.rank("SYN-9999", 1); self.assertEqual(r["candidates"], []); self.assertIn("external sourcing", r["message"])

    def test_cost_conversion_only_verifies_aed_landed_cost(self):
        self.assertTrue(pricing.verified_cost({"cost": matching.cost_from_candidate(self.rank("SYN-1001", 1)["candidates"][0])})[0] == D("40.00"))
        usd = self.rank("SYN-1004", 1, uom="BX")["candidates"][0]; self.assertIsNotNone(pricing.verified_cost({"cost": matching.cost_from_candidate(usd)})[1])
        none = self.rank("SYN-1003", 1, uom="EA")["candidates"][0]; self.assertFalse(matching.cost_from_candidate(none)["verified"])

    def test_approved_equivalence_ranks_tier2_with_evidence(self):
        self.c.execute("insert into equivalences(rfq_code,catalog_code,evidence,source,approved_by,approved_at) values('OLD-7777','SYN-3001','datasheet p4','SYNTHETIC','Tech','2026-11-19')"); self.c.commit()
        top = self.rank("OLD-7777", 5)["candidates"][0]; self.assertEqual((top["tier"], top["code"]), (2, "SYN-3001")); self.assertIn("approved equivalence", top["why"])


class History(unittest.TestCase):
    def setUp(self): self.c = loaded(); self.h = history.lookup(self.c, "SYN-1001", customer="SYNTHETIC CUSTOMER ONE", today=date(2026, 11, 19))

    def test_quotes_and_invoices_are_separate_and_labelled(self):
        self.assertEqual({x["kind"] for x in self.h["quoted"]}, {"QUOTED (not a sale)"}); self.assertEqual({x["kind"] for x in self.h["invoiced"]}, {"INVOICED SALE"})
        self.assertEqual(len(self.h["quoted"]), 2); self.assertTrue(all(x["source"].startswith("SYNTHETIC_") for x in self.h["quoted"] + self.h["invoiced"]))

    def test_void_excluded_credit_note_flagged_customers_masked(self):
        nos = {x["invoice_no"]: x for x in self.h["invoiced"]}; self.assertNotIn("SYNI-004", nos); self.assertTrue(nos["SYNI-003"]["is_return"])
        self.assertTrue(all(x["customer"].startswith("Customer-") for x in self.h["invoiced"] + self.h["quoted"]))
        self.assertEqual(history.lookup(self.c, "SYN-1001", reveal_customers=True, today=date(2026, 11, 19))["quoted"][0]["customer"], "SYNTHETIC CUSTOMER TWO")

    def test_quote_corroboration_and_staleness(self):
        q = {x["quote_no"]: x for x in self.h["quoted"]}
        self.assertTrue(q["SYNQ-001"]["corroborated_by_invoice"]); self.assertFalse(q["SYNQ-002"]["corroborated_by_invoice"])
        old = history.lookup(self.c, "SYN-1002", today=date(2026, 11, 19))["quoted"][0]; self.assertTrue(old["stale"]); self.assertEqual(history.lookup(self.c, "SYN-1002")["invoiced"], [])
        self.assertIn("quoted prices are reference only", history.lookup(self.c, "SYN-1002")["notes"][0])

    def test_suggestion_is_a_proposal_bound_by_floor(self):
        item = {"cost": {"landed_cost": "60.00", "verified": True, "currency": "AED"}}         # floor 70.59 > freshest invoice 49
        s = pricing.suggest_price(item, self.h, load_policy()); self.assertEqual(s["floor"], D("70.59")); self.assertEqual(s["suggested_unit_price"], D("70.59")); self.assertTrue(s["approval_required"])
        self.assertIn("below the GP floor", " ".join(s["basis"]))
        self.assertEqual(pricing.suggest_price({"cost": {"landed_cost": "30", "verified": True}}, self.h, load_policy())["suggested_unit_price"], D("49.00"))   # in-age invoice, above floor


class Learning(unittest.TestCase):
    def setUp(self):
        self.c = loaded(); self.ds = json.loads((SYN / "SYNTHETIC_golden_matching.json").read_text())

    def propose(self, frm, to):
        cid = learning.record_correction(self.c, "code_alias", "RFQ-1/1", "catalog", frm, to, "customer confirmed by email", "SYNTHETIC email", "Arun"); return learning.propose_rules(self.c)[0], cid

    def test_good_rule_quarantined_evaluated_promoted_rolled_back(self):
        rid, _ = self.propose("OLD-7777", "SYN-3001")
        self.assertEqual(self.c.execute("select status from rules where id=?", (rid,)).fetchone()[0], "quarantine")
        self.assertEqual(matching.rank(self.c, {"catalog": "OLD-7777", "rfq_qty": "5", "rfq_uom": "PK"})["candidates"], [])     # quarantined rule has NO effect
        with self.assertRaises(ValueError): learning.promote(self.c, rid, "Arun")                                               # not evaluated yet
        ev = learning.evaluate_rule(self.c, rid, self.ds); self.assertEqual(ev["verdict"], "PASS"); self.assertEqual(ev["holdout"]["fixed"], ["H2"]); self.assertEqual(ev["suite"]["regressions"], [])
        with self.assertRaises(ValueError): learning.promote(self.c, rid, " ")
        v = learning.promote(self.c, rid, "Arun", "approved after review")
        top = matching.rank(self.c, {"catalog": "OLD-7777", "rfq_qty": "5", "rfq_uom": "PK"})["candidates"][0]; self.assertEqual((top["code"], top["tier"]), ("SYN-3001", 2)); self.assertIn("learned rule", top["why"])
        self.assertEqual(v, 2)
        learning.rollback_ruleset(self.c, 1, "Arun")            # version 1 = baseline with no active rules
        self.assertEqual(self.c.execute("select status from rules where id=?", (rid,)).fetchone()[0], "retired")
        self.assertEqual(matching.rank(self.c, {"catalog": "OLD-7777", "rfq_qty": "5", "rfq_uom": "PK"})["candidates"], [])

    def test_bad_rule_fails_with_false_match_and_cannot_be_promoted(self):
        rid, _ = self.propose("SYN-9999", "SYN-1001")        # would turn a correct 'no match' into a false match
        ev = learning.evaluate_rule(self.c, rid, self.ds); self.assertEqual(ev["verdict"], "FAIL"); self.assertIn("S2", ev["suite"]["regressions"]); self.assertGreater(ev["suite"]["cand_false"], ev["suite"]["base_false"])
        with self.assertRaises(ValueError): learning.promote(self.c, rid, "Arun")
        self.assertEqual(self.c.execute("select status from rules where id=?", (rid,)).fetchone()[0], "quarantine")

    def test_corrections_need_provenance(self):
        for kw in ({"rationale": ""}, {"source": ""}, {"approver": ""}, {"approved": ""}):
            a = dict(kind="code_alias", rfq_ref="x", field="f", original="a", approved="b", rationale="r", source="s", approver="p"); a.update(kw)
            with self.assertRaises(ValueError): learning.record_correction(self.c, **a)

    def test_propose_is_idempotent(self):
        self.propose("A-1", "B-1"); self.assertEqual(learning.propose_rules(self.c), [])


if __name__ == "__main__":
    unittest.main()


class Workbench(unittest.TestCase):
    def test_suggestions_do_not_modify_the_job_and_apply_is_explicit(self):
        from qm import workbench
        from qm.schema import migrate_job
        import copy
        c = loaded(); job = migrate_job(fixture("gmsc_sterile")); job["items"][0].update({"catalog": "SYN-1001", "rfq_qty": "10", "rfq_uom": "PK", "price": "99.00"})
        before = copy.deepcopy(job); sug = workbench.suggest_for_job(job, c, today=date(2026, 11, 19))
        self.assertEqual(job, before)                                           # proposals never mutate
        s = sug[job["items"][0]["row_id"]]; self.assertEqual(s["stock"]["candidates"][0]["tier"], 1); self.assertTrue(s["price_proposal"]["approval_required"])
        self.assertEqual(job["items"][0]["price"], "99.00")
        workbench.apply_candidate(job, job["items"][0]["row_id"], s["stock"]["candidates"][0], "Arun")
        it = job["items"][0]; self.assertEqual(it["price"], "99.00"); self.assertEqual(it["cost"]["landed_cost"], "40.00"); self.assertEqual(it["stock_ref"]["as_of"], "2026-11-19")
        self.assertEqual(job["audit"][-1]["action"], "apply_stock_candidate"); self.assertIn("SYN-1001", workbench.format_suggestions(sug))
