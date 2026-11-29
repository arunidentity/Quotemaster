"""The eight mandatory acceptance tests from the mission brief + the four reference-quotation regressions.
Document assertions read the GENERATED .docx back (not the engine's internal numbers)."""
import importlib.util, json, shutil, subprocess, sys, tempfile, unittest, zipfile
from decimal import Decimal as D
from pathlib import Path

from tests.common import *  # noqa
from qm import calc, docengine, gates, pricing, workflow as wf
from qm.export import export_job
from qm.schema import migrate_job, canonical_hash
from qm.policy import load_policy
from qm import db as qdb, matching, history


class T1_Technosys(unittest.TestCase):
    """Unresolved material deviation can never silently become FINAL."""

    def setUp(self):
        self.job = migrate_job(read_v11())
        self.tmp = Path(tempfile.mkdtemp())

    def test_deviation_is_red_and_blocks_approval(self):
        fs = gates.evaluate(self.job)
        red = [f for f in fs if f["severity"] == "RED"]
        self.assertEqual([f["code"] for f in red], ["CRITICAL_DEVIATION"])
        self.assertIn("LDPE", red[0]["message"]); self.assertIn("PP", red[0]["message"])
        with self.assertRaises(wf.GateError):
            wf.approve(self.job, "Arun", "commercial_approver", ack_all=True)

    def test_wrong_role_cannot_waive(self):
        key = [f for f in gates.evaluate(self.job) if f["severity"] == "RED"][0]["key"]
        with self.assertRaises(wf.GateError):
            wf.approve(self.job, "Arun", "commercial_approver", waivers=[{"key": key, "reason": "ok"}], ack_all=True)
        with self.assertRaises(wf.GateError):   # empty reason
            wf.approve(self.job, "Arun", "technical_approver", waivers=[{"key": key, "reason": " "}], ack_all=True)

    def test_unapproved_export_is_unmistakably_draft(self):
        res = export_job(self.job, self.tmp / "t.docx")
        self.assertEqual(res["label"], "DRAFT"); self.assertEqual(res["traffic"], "RED")
        _, paras = docx_tables(self.tmp / "t.docx")
        self.assertTrue(any("QUOTATION - DRAFT" in p for p in paras))
        self.assertIn("CRITICAL_DEVIATION", Path(res["report"]).read_text(encoding="utf-8"))

    def test_waiver_then_approve_then_edit_reverts_to_draft(self):
        key = [f for f in gates.evaluate(self.job) if f["severity"] == "RED"][0]["key"]
        wf.approve(self.job, "Arun", "technical_approver", waivers=[{"key": key, "reason": "Customer accepted PP by email"}], ack_all=True)
        self.assertEqual(wf.effective_state(self.job), "APPROVED")
        self.assertTrue(wf.verify_audit(self.job))
        res = export_job(self.job, self.tmp / "a.docx")
        self.assertEqual(res["label"], ""); self.assertEqual(wf.effective_state(self.job), "APPROVED")
        wf.finalize(self.job, "Arun"); self.assertEqual(wf.effective_state(self.job), "FINAL")
        self.job["items"][0]["price"] = "7.50"          # silent price change after FINAL
        self.assertEqual(wf.effective_state(self.job), "DRAFT")
        self.assertEqual(export_job(self.job, self.tmp / "b.docx")["label"], "DRAFT")

    def test_audit_chain_detects_tampering(self):
        wf.request_review(self.job, "Arun"); wf.request_review(self.job, "Arun")
        self.assertTrue(wf.verify_audit(self.job))
        self.job["audit"][0]["actor"] = "someone else"
        self.assertFalse(wf.verify_audit(self.job))


class T2_NRC(unittest.TestCase):
    def test_main_alternative_separate(self):
        job = migrate_job(fixture("nrc_hermle"))
        c = calc.compute(job)
        self.assertEqual(c["main"]["subtotal"], D("42500.00")); self.assertEqual(c["main"]["vat"], D("2125.00")); self.assertEqual(c["main"]["total"], D("44625.00"))
        alt = list(c["alternatives"].values()); self.assertEqual(len(alt), 1); self.assertEqual(alt[0]["subtotal"], D("56000.00"))
        tmp = Path(tempfile.mkdtemp()); out = tmp / "n.docx"; docengine.build(job, out, label="")
        s = summary(out)
        self.assertEqual(num(s["Subtotal (AED)"]), 42500); self.assertEqual(num(s["VAT (5%)"]), D("2125")); self.assertEqual(num(s["Total including VAT (AED)"]), D("44625"))
        rows = schedule(out)
        self.assertEqual([" ".join(r[0]) for r in rows if len(r) == 7][1:], ["1", "ALT"])
        main_row = [r for r in rows if len(r) == 7][1]
        self.assertEqual(len(main_row[4]), 5)                       # five catalogue references on the parent SET
        self.assertEqual(" ".join(main_row[5]), "42,500.00")
        self.assertTrue(any("MAIN OFFER only" in p for p in docx_tables(out)[1]))
        xml = all_xml_text(out); self.assertNotIn("98,500", xml); self.assertNotIn("98500", xml)   # never main+alt
        self.assertEqual([k for k in job["items"][0] if k == "price"], ["price"])
        self.assertTrue(all("price" not in c_ for c_ in job["items"][0].get("components", [])))  # no invented component price breakdown

    def test_warranty_per_manufacturer_retained(self):
        out = Path(tempfile.mkdtemp()) / "n.docx"; docengine.build(migrate_job(fixture("nrc_hermle")), out, label="")
        self.assertIn("HERMLE: 3 YEARS  |  EPPENDORF: 1 YEAR", all_xml_text(out))


class T3_Khalifa(unittest.TestCase):
    def setUp(self):
        self.job = migrate_job(fixture("khalifa_university")); self.out = Path(tempfile.mkdtemp()) / "k.docx"
        docengine.build(self.job, self.out, label="")

    def test_22_lines_preserved_in_order_with_statuses(self):
        rows = [r for r in schedule(self.out) if len(r) == 7][1:]
        self.assertEqual([" ".join(r[0]) for r in rows], [str(i) for i in range(1, 23)])
        r9, r16 = rows[8], rows[15]
        self.assertIn("DISCONTINUED", " ".join(r9[3])); self.assertEqual(" ".join(r9[5]), ""); self.assertEqual(" ".join(r9[6]), "")
        self.assertIn("NO QUOTE", " ".join(r16[3])); self.assertEqual(" ".join(r16[5]), ""); self.assertEqual(" ".join(r16[6]), "")
        priced = [r for r in rows if " ".join(r[6]).strip()]
        self.assertEqual(len(priced), 20)
        for r in priced:
            self.assertEqual(num(" ".join(r[2])) * num(" ".join(r[5])), num(" ".join(r[6])))   # qty x price = amount, from the DOCX
        self.assertEqual(sum(num(" ".join(r[6])) for r in priced), D("12570.00"))

    def test_totals(self):
        s = summary(self.out)
        self.assertEqual(num(s["Subtotal (AED)"]), D("12570.00")); self.assertEqual(num(s["VAT (5%)"]), D("628.50")); self.assertEqual(num(s["Total including VAT (AED)"]), D("13198.50"))
        c = calc.compute(self.job)
        self.assertEqual(c["excluded"], ["9", "16"])                # excluded lines carry no value and do not break the maths

    def test_status_taxonomy_is_distinct(self):
        st = {i["id"]: i["status"] for i in self.job["items"]}
        self.assertEqual((st["9"], st["16"], st["1"]), ("discontinued", "no_quote", "priced"))
        for bad in ("pending_price", "declined", "excluded"):
            j = migrate_job(fixture("khalifa_university")); j["items"][0]["status"] = bad
            if bad == "pending_price": j["items"][0]["price"] = ""
            codes = {f["code"] for f in gates.evaluate(j)}
            self.assertTrue(codes & {"PENDING_PRICE", "EXCLUSION_UNCONFIRMED"}, bad)

    def test_missing_rfq_line_blocks_and_requires_approved_exclusion(self):
        j = migrate_job(fixture("khalifa_university")); j["items"] = [i for i in j["items"] if i["id"] != "7"]
        self.assertIn("RFQ_LINE_MISSING", {f["code"] for f in gates.evaluate(j)})
        j["rfq_lines_excluded"] = [{"id": "7", "reason": "customer withdrew line", "approved_by": "Arun"}]
        self.assertNotIn("RFQ_LINE_MISSING", {f["code"] for f in gates.evaluate(j)})
        self.assertNotIn("RFQ_LINE_MISSING", {f["code"] for f in gates.evaluate(migrate_job(fixture("khalifa_university")))})

    def test_pack_and_sterility_text_preserved(self):
        rows = [r for r in schedule(self.out) if len(r) == 7][1:]
        blob = " ".join(" ".join(r[3]) for r in rows)
        for needle in ("Pack: 10 racks x 96 tips", "Pack: 1000 per pack", "STERILE"):
            self.assertIn(needle, blob)


class T3b_PendingPrice(unittest.TestCase):
    """A main line still awaiting a price must make the totals unknown - never a partial, plausible-looking sum."""
    def test_pending_main_line_nulls_totals_and_is_red(self):
        job = migrate_job(fixture("khalifa_university"))
        target = [i for i in job["items"] if i["status"] == "priced"][0]
        target["status"] = "pending_price"; target["price"] = ""
        m = calc.compute(job)["main"]
        self.assertIsNone(m["subtotal"]); self.assertIsNone(m["vat"]); self.assertIsNone(m["total"])
        codes = [f["code"] for f in gates.evaluate(job)["findings"]] if isinstance(gates.evaluate(job), dict) else [f["code"] for f in gates.evaluate(job)]
        self.assertIn("PENDING_PRICE", codes)
        out = Path(tempfile.mkdtemp()) / "p.docx"
        docengine.build(job, str(out), "DRAFT")
        s = summary(out)
        self.assertEqual(s["Subtotal (AED)"].strip(), "Pending")


class T4_GMSC(unittest.TestCase):
    def test_selective_quote_keeps_rfq_numbers(self):
        job = migrate_job(fixture("gmsc_sterile")); out = Path(tempfile.mkdtemp()) / "g.docx"; docengine.build(job, out, label="")
        rows = [r for r in schedule(out) if len(r) == 7][1:]
        self.assertEqual([" ".join(r[0]) for r in rows], ["3", "4", "5"])
        self.assertEqual([num(" ".join(r[6])) for r in rows], [600, 5000, 3300])
        self.assertEqual([num(" ".join(r[2])) * num(" ".join(r[5])) for r in rows], [600, 5000, 3300])
        s = summary(out); self.assertEqual((num(s["Subtotal (AED)"]), num(s["VAT (5%)"]), num(s["Total including VAT (AED)"])), (D("8900"), D("445"), D("9345")))
        self.assertEqual([i["row_id"] for i in job["items"]], ["r1", "r2", "r3"])   # internal ids distinct from RFQ numbers
        self.assertEqual([i["id"] for i in job["items"]], ["3", "4", "5"])

    def test_terms_come_from_metadata_not_defaults(self):
        job = migrate_job(fixture("gmsc_sterile")); job["meta"].update({"delivery": "7 DAYS", "payment": "ADVANCE", "validity": "10 DAYS"})
        out = Path(tempfile.mkdtemp()) / "g.docx"; docengine.build(job, out, label=""); x = all_xml_text(out)
        for v in ("7 DAYS", "ADVANCE", "10 DAYS"): self.assertIn(v, x)
        for v in ("90 DAYS", "60 DAYS", "1 YEAR"): self.assertNotIn(v, x)
        job["meta"].update({"delivery": "", "payment": "", "validity": ""})
        self.assertGreaterEqual(len([f for f in gates.evaluate(job) if f["code"] == "MISSING_META"]), 3)


class T5_Liwa(unittest.TestCase):
    def test_totals_and_requested_vs_proposed(self):
        job = migrate_job(fixture("liwa_university")); out = Path(tempfile.mkdtemp()) / "l.docx"; docengine.build(job, out, label="")
        s = summary(out); self.assertEqual((num(s["SUBTOTAL (AED)"] if "SUBTOTAL (AED)" in s else s["Subtotal (AED)"]), ), (D("22150"),))
        self.assertEqual(num(s["VAT (5%)"]), D("1107.50")); self.assertEqual(num(s.get("TOTAL INCLUDING VAT (AED)", s.get("Total including VAT (AED)"))), D("23257.50"))
        self.assertEqual([" ".join(r[6]) for r in schedule(out)[1:]], ["5,600.00", "1,700.00", "5,900.00", "8,950.00"])
        self.assertEqual(schedule(out)[0][0][0], "ITEM")
        self.assertEqual(job["items"][0]["requested_ref"], "Labnet BioPette A Starter Kit P3960-SK4")   # requested product kept separately
        self.assertIn("Proposed make: GILSON", job["items"][0]["make"]); self.assertIn("Manufacturer specified: BENCHMARK", job["items"][3]["make"])

    def test_equivalence_cannot_be_asserted_without_evidence(self):
        job = migrate_job(fixture("liwa_university"))
        fs = gates.evaluate(job)
        subs = [f for f in fs if f["code"] == "UNAPPROVED_SUBSTITUTION"]
        self.assertEqual(sorted(f["rfq_no"] for f in subs), ["1", "2", "3"])        # row 4 (customer-specified) is not a substitution
        self.assertEqual(len([f for f in fs if f["code"] == "EQUIVALENCE_WORDING"]), 3)
        with self.assertRaises(wf.GateError): wf.approve(job, "A", "commercial_approver", ack_all=True)
        for it in job["items"][:3]:
            it["equivalence"].update({"evidence": "Manufacturer datasheet comparison on file", "approved_by": "Tech approver", "claim": "verified_equivalent"})
        self.assertFalse([f for f in gates.evaluate(job) if f["code"] in ("UNAPPROVED_SUBSTITUTION", "EQUIVALENCE_WORDING")])


class T6_MissingData(unittest.TestCase):
    def test_no_stock_or_history_is_stated_not_invented(self):
        c = qdb.connect(); qdb.migrate(c)
        r = matching.rank(c, {"catalog": "SYN-1001", "rfq_qty": "5", "rfq_uom": "EA"})
        self.assertFalse(r["stock_data"]); self.assertEqual(r["candidates"], []); self.assertIn("No verified stock data", r["message"])
        h = history.lookup(c, "SYN-1001"); self.assertEqual((h["invoiced"], h["quoted"]), ([], [])); self.assertIn("No verified sales history", h["notes"][0])


class T7_Margin(unittest.TestCase):
    def test_no_cost_means_no_margin_approval(self):
        a = pricing.assess_line({}, D("100"), D("0.15")); self.assertEqual(a["status"], "UNVERIFIABLE"); self.assertIn("Margin unverifiable; price approval required", a["message"])
        job = migrate_job(fixture("gmsc_sterile")); f = [x for x in gates.evaluate(job) if x["code"] == "MARGIN_UNVERIFIABLE"]
        self.assertEqual(len(f), 1); self.assertEqual(f[0]["severity"], "AMBER")
        s = pricing.suggest_price({}, {"invoiced": [], "quoted": []}, load_policy()); self.assertIsNone(s["suggested_unit_price"]); self.assertTrue(s["approval_required"])
        self.assertIn("Margin unverifiable", " ".join(s["basis"]))

    def test_zero_cost_and_foreign_currency_do_not_verify(self):
        for cost in ({"landed_cost": "0", "verified": True}, {"landed_cost": "10", "verified": True, "currency": "USD"}, {"landed_cost": "10", "verified": False}):
            self.assertEqual(pricing.assess_line({"cost": cost}, D("100"), D("0.15"))["status"], "UNVERIFIABLE")

    def test_floor_is_margin_not_markup(self):
        self.assertEqual(pricing.price_floor(D("100"), D("0.15")), D("117.65"))          # markup of 15% would be 115.00
        self.assertGreaterEqual(pricing.gross_profit_pct(D("117.65"), D("100")), D("0.15"))
        self.assertLess(pricing.gross_profit_pct(D("117.64"), D("100")), D("0.15"))
        for cost in ("1.00", "37.37", "2500", "0.07"):
            f = pricing.price_floor(D(cost), D("0.15")); self.assertGreaterEqual(pricing.gross_profit_pct(f, D(cost)), D("0.15"))

    def test_below_margin_is_red_and_only_commercial_can_waive(self):
        job = migrate_job(fixture("gmsc_sterile"))
        job["items"][0]["cost"] = {"landed_cost": "1.15", "verified": True, "currency": "AED"}     # price 1.20 -> GP 4.2%
        job["items"][1]["cost"] = {"landed_cost": "10.00", "verified": True, "currency": "AED"}    # price 20 -> GP 50%
        red = [f for f in gates.evaluate(job) if f["code"] == "BELOW_MIN_MARGIN"]
        self.assertEqual([f["rfq_no"] for f in red], ["3"])
        with self.assertRaises(wf.GateError): wf.approve(job, "A", "technical_approver", waivers=[{"key": red[0]["key"], "reason": "x", "role": "technical_approver"}], ack_all=True)
        wf.approve(job, "A", "commercial_approver", waivers=[{"key": red[0]["key"], "reason": "Strategic first order, MD approved"}], ack_all=True)
        self.assertEqual(wf.effective_state(job), "APPROVED")

    def test_policy_change_needs_authoriser(self):
        from qm import policy
        p = Path(tempfile.mkdtemp()) / "policy.json"
        with self.assertRaises(ValueError): policy.set_min_gp(p, "0.10", "", "reason")
        policy.set_min_gp(p, "0.12", "MD", "Board decision"); self.assertEqual(policy.load_policy(p).min_gp, D("0.12")); self.assertEqual(policy.load_policy(p)["log"][0]["by"], "MD")


class T8_BackwardCompat(unittest.TestCase):
    def test_v11_job_opens_without_loss(self):
        raw = read_v11(); job = migrate_job(raw)
        self.assertEqual(job["meta"].items() >= raw["meta"].items(), True)
        for a, b in zip(raw["items"], job["items"]):
            for k, v in a.items(): self.assertEqual(b[k], v, k)
        self.assertEqual(job["layout"], "v11"); self.assertEqual(job["review"], raw["review"]); self.assertEqual(job["reference_test"], raw["reference_test"])
        self.assertEqual(migrate_job(job), job)          # idempotent
        json.dumps(job)                                   # still serialisable

    def test_v11_layout_output_identical_to_pristine_v11(self):
        spec = importlib.util.spec_from_file_location("v11orig", ROOT / "legacy_v11_original" / "quotemaster_v1_1_ORIGINAL.py")
        orig = importlib.util.module_from_spec(spec); spec.loader.exec_module(orig)
        tmp = Path(tempfile.mkdtemp()); raw = read_v11()
        orig.render(raw, tmp / "orig.docx", template=ROOT / "MILAB Layout.docx")
        from qm import legacy_v11
        legacy_v11.render(raw, tmp / "new.docx")
        for part in ("word/document.xml", "word/footer1.xml", "word/footer2.xml", "word/styles.xml"):
            self.assertEqual(zipfile.ZipFile(tmp / "orig.docx").read(part), zipfile.ZipFile(tmp / "new.docx").read(part), part)
        self.assertEqual(orig.validation(raw), legacy_v11.validation(raw))

    def test_v11_cli_and_launcher_unchanged(self):
        if not (ROOT / "Technosys test.json").exists() or not (ROOT / "legacy_v11_original" / "QuoteMaster v1.1.zip").exists():
            self.skipTest("private/legacy reference files are not in this repository")
        tmp = Path(tempfile.mkdtemp())
        r = subprocess.run([sys.executable, str(ROOT / "quotemaster.py"), "--generate", str(ROOT / "Technosys test.json"), "--out", str(tmp / "x.docx")], capture_output=True, text=True, cwd=tmp)
        self.assertEqual(r.returncode, 0, r.stderr); self.assertTrue((tmp / "x.docx").exists()); self.assertTrue((tmp / "x.validation.txt").exists())
        self.assertEqual((ROOT / "Start QuoteMaster.cmd").read_bytes(), zipfile.ZipFile(ROOT / "legacy_v11_original" / "QuoteMaster v1.1.zip").read("Start QuoteMaster.cmd"))
        self.assertEqual((ROOT / "MILAB Layout.docx").read_bytes(), zipfile.ZipFile(ROOT / "legacy_v11_original" / "QuoteMaster v1.1.zip").read("MILAB Layout.docx"))


if __name__ == "__main__":
    unittest.main()
