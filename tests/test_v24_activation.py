"""2.4.0 real-data activation, tested ONLY with synthetic workbooks (no MILAB data is in the repository)."""
import subprocess
import tempfile
import unittest
from datetime import date
from pathlib import Path

import openpyxl

from qm import activate as A, customers as C, datacenter as dc, datastatus, db as qdb, priceintel, recommend, saleshistory as S

ROOT = Path(__file__).resolve().parent.parent


def mem():
    c = qdb.connect()
    qdb.migrate(c)
    return c


def book(sheets):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(r)
    f = tempfile.mktemp(suffix=".xlsx")
    wb.save(f)
    return f


def load(c, profile, f, asof=None, sheet=None, defaults=None, cur="AED"):
    pv = dc.preview(profile, f, sheet=sheet, db=c)
    assert pv["ok"], pv
    return pv, dc.commit(c, pv, snapshot_asof=asof, currency=cur, backup=False, defaults=defaults)


LEDGER = [["Particulars", "Address", "Phone", "Email", "GSTIN/TRN"],
          ["Alpha Labs LLC", "Dubai", "04 000 0000", "", "100000000000001"],
          ["Alpha Labs", "Dubai branch", "", "", ""],                       # similar name (legal form) -> review, never merged
          ["Beta Water Testing", "Abu Dhabi", "", "beta@example.invalid", "100000000000002"],
          ["Beta Water Testing - Sharjah", "Sharjah", "", "", "100000000000002"],     # same TRN -> review
          ["Gamma Research", "", "", "", ""]]


class Customers(unittest.TestCase):
    def setUp(self):
        self.c = mem()
        load(self.c, "customer_list", book({"Sheet1": LEDGER}), asof="2026-11-25")

    def test_activation_idempotent_and_never_auto_merges(self):
        r1 = A.customers_from_ledger(self.c)
        self.assertEqual(r1["added"], 5)
        self.assertGreaterEqual(r1["review"], 2)                         # similar name + shared TRN
        n = self.c.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
        r2 = A.customers_from_ledger(self.c)
        self.assertEqual((r2["added"], r2["review"]), (0, 0))
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM customers").fetchone()[0], n)
        self.assertEqual({r["customer_type"] for r in self.c.execute("SELECT customer_type FROM customers")}, {"existing"})

    def test_manual_edits_and_contacts_survive_reimport(self):
        A.customers_from_ledger(self.c)
        g = A.resolve(self.c, "Gamma Research")
        C.update(self.c, g["id"], address="Typed by hand", phone="123")
        C.add_contact(self.c, g["id"], "Dr. Typed Person")
        self.c.execute("UPDATE ledger_customers SET address='Changed in file', phone='999' WHERE name='Gamma Research'")
        A.customers_from_ledger(self.c)
        g = C.get(self.c, g["id"])
        self.assertEqual((g["address"], g["phone"]), ("Typed by hand", "123"))
        self.assertEqual([x["name"] for x in C.contacts(self.c, g["id"])], ["Dr. Typed Person"])

    def test_review_keep_separate_and_merge_with_alias(self):
        A.customers_from_ledger(self.c)
        items = A.review_list(self.c)
        self.assertTrue(items)
        sim = next(i for i in items if "similar name" in i["reason"])
        a, b = sim["a"], sim["b"]
        C.add_contact(self.c, b["id"], "Dr. B Contact")
        A.review_resolve(self.c, sim["id"], "merge")
        self.assertEqual(C.get(self.c, b["id"])["status"], "archived")
        self.assertEqual(A.resolve(self.c, b["name"])["id"], a["id"])         # old name still resolves, through the alias
        self.assertIn("Dr. B Contact", [x["name"] for x in C.contacts(self.c, a["id"])])
        trn = next(i for i in A.review_list(self.c) if "TRN" in i["reason"])
        A.review_resolve(self.c, trn["id"], "separate")
        self.assertEqual(C.get(self.c, trn["a"]["id"])["status"], "active")
        self.assertEqual(C.get(self.c, trn["b"]["id"])["status"], "active")

    def test_prospect_workbook_is_not_customers_and_repeats_cleanly(self):
        A.customers_from_ledger(self.c)
        hdr = ["Site ID", "Account / lab site", "Organisation group", "Emirate", "City / area", "Published emails", "Published phones", "Website", "Address", "Record status",
               "Tally customer name (matched)", "Tally match type"]
        sm = [hdr,
              ["MS-1", "Alpha Labs LLC (Dubai site)", "Alpha", "Dubai", "Dubai", "a@example.invalid", "", "", "", "Active", "Alpha Labs LLC", "Exact"],
              ["MS-2", "Totally New Lab", "", "Sharjah", "Sharjah", "n@example.invalid", "", "", "", "Active", "", ""],
              ["MS-3", "Gamma Research Centre", "", "Dubai", "", "", "", "", "", "Active", "Gamma Research", "Approximate - review"]]
        ct = [["Site ID", "Account / lab site", "Type", "Contact / value", "Designation"], ["MS-2", "Totally New Lab", "Named person", "Dr. Prospect", "Head"],
              ["MS-2", "Totally New Lab", "Email", "n@example.invalid", ""]]
        f = book({"Site Master": sm, "Contacts": [r + [None] * (8 - len(r)) for r in ct]})
        r = A.prospects_from_workbook(self.c, f)
        self.assertEqual((r["aliases"], r["contacts"]), (1, 1))
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM customers WHERE customer_type='prospect'").fetchone()[0], 2)
        self.assertEqual(A.resolve(self.c, "Alpha Labs LLC (Dubai site)")["customer_type"], "existing")       # exact Tally match -> alias, not a new row
        before = self.c.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
        r2 = A.prospects_from_workbook(self.c, f)
        self.assertEqual((r2["added"], r2["contacts"], r2["aliases"]), (0, 0, 0))
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM customers").fetchone()[0], before)
        self.assertTrue(any(i["reason"].startswith("2027 workbook matched") for i in A.review_list(self.c)))
        rows = C.search(self.c, "re")                                                                  # prospects sort after customers
        types = [x["customer_type"] for x in rows]
        self.assertEqual(types, sorted(types, key=lambda t: t == "prospect"))

    def test_search_finds_aliases_and_unmatched_invoice_customers(self):
        A.customers_from_ledger(self.c)
        g = A.resolve(self.c, "Gamma Research")
        A.add_alias(self.c, g["id"], "GRC Dubai")
        self.assertEqual([r["name"] for r in C.search(self.c, "grc")], ["Gamma Research"])
        load(self.c, "invoice_items", book({"S": [["Date", "Particulars", "Voucher No.", "Item", "Quantity", "UOM", "Rate", "Value"],
                                               ["2026-05-01", "GRC Dubai", "INV-1", "SYNTHETIC TUBE 1.5 ML", 10, "PCS", 5, 50],
                                               ["2026-05-02", "Unknown Buyer", "INV-2", "SYNTHETIC TUBE 1.5 ML", 1, "PCS", 6, 6]]}))
        self.assertEqual([r["customer"] for r in A.unmatched_invoice_customers(self.c)], ["Unknown Buyer"])


class Inventory(unittest.TestCase):
    def test_movement_workbook_headers_and_snapshot_rules(self):
        c = mem()
        hdr = ["Item Name1", "Item Name2", "Cat No", "Cat No 2", "Opening Qty", "Opening Value", "Last Purch Date", "Last Purch Party", "In Qty", "Out Qty",
               "Last Sold Date", "Last Sold Customer", "Closing Qty", "Closing Amt", "Last Sold Price"]
        rows = [hdr,
                ["SYNTHETIC SYRINGE FILTER 0.45UM", "x", "SF045", "SF-045", 5, 100, None, None, 2, 1, "2026-10-01", "Alpha Labs LLC", 6, 120, 30],
                ["SYNTHETIC TUBE", "x", None, None, 0, 0, None, None, 0, 0, None, None, 0, 0, None],
                ["SYNTHETIC BOTTLE", "x", "B1", "B1", 1, 10, None, None, 0, 0, None, None, 1, 10, None]]
        f = book({"Export  ": rows})
        pv, bid = load(c, "inventory_movement", f, asof="2026-11-25", sheet="Export  ")
        self.assertEqual(len(pv["valid"]), 3)
        r = c.execute("SELECT * FROM stock_items WHERE sku='SF-045'").fetchone()
        self.assertEqual((r["alt_code"], r["qty_on_hand"], r["closing_value"], r["last_sale_rate"]), ("SF045", "6", "120", "30"))
        self.assertIsNone(r["atp"])                                          # reserved quantity unknown: physical stock is never available-to-promise
        self.assertEqual(c.execute("SELECT COUNT(*) FROM stock_items WHERE qty_flag LIKE '%NO_CATALOGUE_CODE%'").fetchone()[0], 1)
        with self.assertRaises(ValueError):                                  # same snapshot date twice needs an explicit replace
            dc.commit(c, dc.preview("inventory_movement", f, sheet="Export  ", db=c), snapshot_asof="2026-11-25", currency="AED", backup=False, allow_reimport=True)
        b2 = dc.commit(c, dc.preview("inventory_movement", f, sheet="Export  ", db=c), snapshot_asof="2026-11-25", currency="AED", backup=False, allow_reimport=True, supersede=True)
        self.assertEqual(c.execute("SELECT status FROM import_batches WHERE id=?", (bid,)).fetchone()[0], "superseded")
        self.assertEqual(c.execute("SELECT COUNT(*) FROM stock_items WHERE batch_id=?", (b2,)).fetchone()[0], 3)        # history kept, current has no duplicates

    def test_exact_catalogue_in_title_comes_first_and_is_labelled(self):
        c = mem()
        hdr = ["Item Name1", "Cat No", "Cat No 2", "Closing Qty", "Closing Amt"]
        f = book({"Export  ": [hdr, ["TUBE 0.2ML STRIPS-AB-0266", "AB0266", "AB-0266", 1, 10], ["MICROCENTRIFUGE TUBE 0.2ML FLAT CAP-P3030", "P3030", "P3030", 50, 90]]})
        load(c, "inventory_movement", f, asof="2026-11-25", sheet="Export  ")
        out = recommend.recommend(c, {"id": "1", "title": "TUBE 0.2ML STRIPS-AB-0266", "qty": "2"})
        self.assertTrue(out["candidates"][0]["exact"])
        self.assertEqual(out["candidates"][0]["code"], "AB-0266")
        self.assertIn("SHORT", out["candidates"][0]["qty_text"])             # exact match, but only 1 on hand for 2: shown, not hidden or replaced silently


class PriceLists(unittest.TestCase):
    def test_import_for_any_manufacturer_and_commercial_fields(self):
        c = mem()
        hdr = ["Brand", "Order No", "Description", "Pack", "Currency", "List Price", "Discount %", "Valid from"]
        f = book({"Prices": [["Price list (synthetic)"], [], hdr, ["SynthCo", "SC-100", "Tube", "500", "EUR", 100, "20%", "2020-01-01"], ["SynthCo", "SC-101", "Tube 2", "250", "EUR", 50, 0.1, "2020-01-01"],
                             ["SynthCo", "", "no code", "1", "EUR", 1, None, None], ["SynthCo", "SC-102", "no price", "1", "EUR", None, None, None]]})
        pv, bid = load(c, "price_list", f, cur="EUR", defaults={"list_version": "v1"})
        self.assertEqual(pv["header_row"], 3)
        self.assertEqual(len(pv["valid"]), 2)
        self.assertEqual(len(pv["errors"]), 2)
        r = c.execute("SELECT * FROM price_list_items WHERE sku='SC-100'").fetchone()
        self.assertEqual((r["net_price"], r["discount"], r["list_version"], r["currency"]), ("80", "20", "v1", "EUR"))
        self.assertEqual(c.execute("SELECT net_price FROM price_list_items WHERE sku='SC-101'").fetchone()[0], "45")      # 0.1 read as 10 %
        cand = {"code": "SC-100", "description": "Tube", "book_unit_value": None}
        ev = priceintel.collect(c, {"rfq_uom": "Pack"}, cand, today=date(2026, 11, 29))
        cf = priceintel.commercial_fields(ev, None, "Pack")
        self.assertEqual((str(cf["supplier_list_price"]), str(cf["discounted_purchase_price"])), ("100", "80"))
        self.assertIsNone(cf["verified_landed_cost"])
        self.assertIsNone(cf["gp_pct_verified"])                             # a price list is not a landed cost: no verified GP
        flags = " ".join(cf["flags"])
        self.assertIn("stale", flags)
        self.assertIn("currency is EUR", flags)
        self.assertIn("no verified landed cost", flags)
        self.assertEqual(cf["min_gp_target_pct"], 15)
        dc.rollback_batch(c, bid)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM price_list_items").fetchone()[0], 0)


class History(unittest.TestCase):
    def test_search_stats_alias_aware_and_overview(self):
        c = mem()
        rows = [["Date", "Particulars", "Voucher No.", "Item", "Quantity", "UOM", "Rate", "Value"]]
        for i, (cust, rate) in enumerate((("Alpha Labs LLC", 10), ("Alpha Labs LLC", 12), ("Beta Water", 11), ("Beta Water", 30))):
            rows.append([f"2026-0{i + 1}-05", cust, f"INV-{i}", "SYNTHETIC SYRINGE FILTER 0.45UM", 10, "PKT" if i < 3 else "BOX", rate, rate * 10])
        load(c, "invoice_items", book({"S": rows}))
        self.assertEqual(len(S.search(c, text="filter 0.45")), 4)
        self.assertEqual(len(S.search(c, text="filter", customer="beta")), 2)
        st = S.stats(S.search(c, text="filter"), "PKT")
        self.assertEqual((st["n"], str(st["min"]), str(st["max"]), str(st["last"])), (3, "10", "12", "11"))        # the BOX line is a different unit: excluded
        self.assertEqual(st["excluded_other_units"], 1)
        self.assertEqual(len(S.search(c, invoice_no="inv-2")), 1)
        ov = datastatus.overview(c, today=date(2026, 11, 29))
        self.assertEqual(ov["counts"]["sales_lines"], 4)
        self.assertTrue(any("No inventory snapshot" in w for w in ov["warnings"]))


class Privacy(unittest.TestCase):
    def test_no_data_files_are_tracked_in_the_repository(self):
        out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split("\n")
        bad = [f for f in out if f.lower().endswith((".xlsx", ".xlsm", ".xls", ".db", ".sqlite")) and not f.startswith(("fixtures/", "tests/", "legacy_v11_original/", "MILAB Layout"))]
        self.assertEqual(bad, [])
        gi = (ROOT / ".gitignore").read_text() if (ROOT / ".gitignore").exists() else ""
        for pat in ("*.db", "Tally_Excel_Files", "MILAB_private"):
            self.assertIn(pat, gi)


if __name__ == "__main__":
    unittest.main()
