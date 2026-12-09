"""Opportunity Radar logic and draft-link tests using synthetic local records only."""
import unittest
from datetime import date

from qm import customers, db, opportunities


TODAY = date(2026, 12, 9)


def batch(conn, kind, source_type, filename, asof="2026-12-01"):
    cur = conn.execute("INSERT INTO import_batches(kind,filename,imported_at,snapshot_asof,status,source_type,currency) VALUES(?,?,?,?,?,?,?)",
                       (kind, filename, "2026-12-02T00:00:00+00:00", asof, "committed", source_type, "AED"))
    return cur.lastrowid


class OpportunityRadar(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect()
        db.migrate(self.conn)
        self.customer_id = customers.add(self.conn, "Synthetic Alpha Laboratory", address="Test Road", emirate="Dubai")
        inv = batch(self.conn, "invoices", "invoice_items", "synthetic-invoices.xlsx", "2026-12-01")
        self.conn.execute("""INSERT INTO invoice_history(batch_id,invoice_no,invoice_date,customer,line_no,code,product,qty,uom,
                          unit_price,currency,is_credit_note,is_void,source_ref,sales_value,product_key,dedupe_key,sales_name)
                          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                          (inv, "INV-OLD-1", "2026-01-01", "Synthetic Alpha Laboratory", "1", "SKU-001",
                           "Syringe filter 0.45 um", "2", "box", "10", "AED", 0, 0, "invoices.xlsx#row2", "20",
                           "syringe filter 0 45 um", "old-line-1", "Synthetic Owner"))
        # A credit note must not create an opportunity or inflate historical invoiced value.
        self.conn.execute("""INSERT INTO invoice_history(batch_id,invoice_no,invoice_date,customer,line_no,code,product,qty,uom,
                          unit_price,currency,is_credit_note,is_void,source_ref,sales_value,product_key,dedupe_key)
                          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                          (inv, "CN-OLD-2", "2026-02-01", "Synthetic Alpha Laboratory", "1", "SKU-001",
                           "Syringe filter 0.45 um", "50", "box", "100", "AED", 1, 0, "invoices.xlsx#row3", "5000",
                           "syringe filter 0 45 um", "credit-line-2"))
        # A recent buyer is not labelled as a lapsed customer.
        self.conn.execute("""INSERT INTO invoice_history(batch_id,invoice_no,invoice_date,customer,line_no,code,product,qty,uom,
                          unit_price,currency,is_credit_note,is_void,source_ref,sales_value,product_key,dedupe_key)
                          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                          (inv, "INV-NEW-3", "2026-12-01", "Synthetic Beta Laboratory", "1", "SKU-002",
                           "Glass beaker 250 mL", "1", "pcs", "5", "AED", 0, 0, "invoices.xlsx#row4", "5",
                           "glass beaker 250 ml", "new-line-3"))
        stock = batch(self.conn, "stock", "inventory_movement", "synthetic-stock.xlsx", "2026-12-01")
        self.conn.execute("""INSERT INTO stock_items(batch_id,sku,manufacturer,description,uom,qty_on_hand,qty_reserved,atp,
                          opening_qty,qty_in,qty_out,last_sale_date,source_ref)
                          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                          (stock, "SKU-001", "Synthetic Maker", "Syringe filter 0.45 um", "box", "5", None, None,
                           "2", "8", "5", "2026-01-01", "stock.xlsx#row2"))
        po = batch(self.conn, "pending_po", "pending_po", "synthetic-pending-po.xlsx", "2026-12-01")
        self.conn.execute("""INSERT INTO pending_po_lines(batch_id,po_date,po_no,party,item,code,uom,ordered_qty,pending_qty,
                          rate,pending_amount,due_date,flag,source_ref)
                          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                          (po, "2026-11-01", "PO-SYN-01", "Synthetic Alpha Laboratory", "Syringe filter 0.45 um",
                           "SKU-001", "box", "10", "4", "10", "40", "2026-12-15", "open", "po.xlsx#row2"))
        supplier = batch(self.conn, "quotes", "supplier_quote", "synthetic-supplier-quotes.xlsx", "2026-12-01")
        self.conn.execute("""INSERT INTO supplier_prices(batch_id,supplier,quote_ref,quote_date,valid_until,sku,description,uom,
                          pack_size,unit_price,currency,price_basis,landed_cost,source_ref)
                          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                          (supplier, "Synthetic Supplier", "Q-1", "2026-11-15", "2027-01-01", "SKU-001",
                           "Syringe filter 0.45 um", "box", "100", "7.50", "AED", "per box", None, "supplier.xlsx#row2"))
        maker = batch(self.conn, "quotes", "price_list", "synthetic-manufacturer-list.xlsx", "2026-12-01")
        self.conn.execute("""INSERT INTO price_list_items(batch_id,manufacturer,list_version,effective_date,sku,description,currency,
                          list_price,discount,net_price,pack_size,uom,source_ref)
                          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                          (maker, "Synthetic Maker", "2026", "2026-10-01", "SKU-001", "Syringe filter 0.45 um", "AED",
                           "9.00", "10", "8.10", "100", "box", "maker.xlsx#row2"))
        self.conn.commit()

    def tearDown(self):
        self.conn.close()

    def test_separates_recovery_stock_and_pending_po_evidence(self):
        result = opportunities.build(self.conn, today=TODAY)
        rows = result["opportunities"]
        self.assertEqual(result["counts"]["customer_recovery"], 1)
        self.assertEqual(result["counts"]["dropped_product"], 1)
        self.assertEqual(result["counts"]["stock_selling"], 1)
        self.assertEqual(result["counts"]["pending_po"], 1)
        recent = [r for r in rows if r["customer"] == "Synthetic Beta Laboratory"]
        self.assertFalse(any(r["kind"] in ("customer_recovery", "dropped_product") for r in recent))
        old = next(r for r in rows if r["kind"] == "stock_selling")
        self.assertEqual(old["historical_aed"], 20)
        self.assertEqual(old["stock"]["closing_qty"], "5")
        self.assertIsNone(old["stock"]["atp"])
        self.assertEqual(old["historical_price"]["rate"], 10)
        self.assertEqual({p["type"] for p in old["price_signals"]}, {"Supplier quote", "Manufacturer list (not landed cost)"})
        po = next(r for r in rows if r["kind"] == "pending_po")
        self.assertEqual(po["pending_qty"], 4)
        self.assertIsNone(po["quote_product"])

    def test_followup_review_is_audited_and_persists_across_refresh(self):
        row = next(r for r in opportunities.build(self.conn, today=TODAY)["opportunities"] if r["kind"] == "customer_recovery")
        saved = opportunities.save_review(self.conn, row["key"], "approved_to_contact", "Call after live stock check", "QA owner", "synthetic-invoices.xlsx")
        refreshed = next(r for r in opportunities.build(self.conn, today=TODAY)["opportunities"] if r["key"] == row["key"])
        self.assertEqual(refreshed["review"]["status"], "approved_to_contact")
        self.assertEqual(refreshed["review"]["owner"], "QA owner")
        self.assertEqual(refreshed["review"]["note"], "Call after live stock check")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM opportunity_review_events WHERE opportunity_key=?", (row["key"],)).fetchone()[0], 1)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM audit_log WHERE action='opportunity_review'").fetchone()[0], 1)
        self.assertEqual(saved["status"], "approved_to_contact")

    def test_quote_draft_uses_confirmed_history_but_no_price_or_quantity(self):
        row = next(r for r in opportunities.build(self.conn, today=TODAY)["opportunities"] if r["kind"] == "stock_selling")
        job = opportunities.quote_draft(row, today=TODAY, terms={"payment": "30 DAYS"})
        self.assertEqual(job["meta"]["customer"], "Synthetic Alpha Laboratory")
        self.assertEqual(job["meta"]["payment"], "30 DAYS")
        self.assertEqual(job["meta"]["number"], "")
        self.assertEqual(len(job["items"]), 1)
        self.assertEqual(job["items"][0]["catalog"], "SKU-001")
        self.assertEqual(job["items"][0]["price"], "")
        self.assertEqual(job["items"][0]["qty"], "")
        self.assertEqual(job["provenance"]["created_from"], "opportunity_radar")

    def test_ambiguous_duplicate_stock_code_is_not_recommended(self):
        self.conn.execute("INSERT INTO stock_items(batch_id,sku,description,uom,qty_on_hand) VALUES(?,?,?,?,?)",
                          (self.conn.execute("SELECT batch_id FROM stock_items LIMIT 1").fetchone()[0], "SKU-001", "Different pack", "box", "3"))
        self.conn.commit()
        result = opportunities.build(self.conn, today=TODAY)
        self.assertEqual(result["counts"]["stock_selling"], 0)


if __name__ == "__main__":
    unittest.main()
