import unittest
from qm import db,intel

class MissingProfit(unittest.TestCase):
    def test_missing_profit_never_invents_margin(self):
        c=db.connect()
        self.addCleanup(c.close)
        db.migrate(c)
        i=c.execute("INSERT INTO import_batches(kind,imported_at) VALUES('invoices','2026-01-01')").lastrowid
        sql="INSERT INTO sales_mi_lines(batch_id,item,net_sales,recorded_cost,gross_profit) VALUES(?,'SAMPLEABC','100','70',?)"
        c.execute(sql,(i,None))
        self.assertFalse(intel.product_intel(c,'SAMPLEABC')['gp'])
        c.execute("UPDATE sales_mi_lines SET gross_profit='30'")
        self.assertEqual(intel.product_intel(c,'SAMPLEABC')['gp']['gp_pct'],'30.0')
        c.execute(sql,(i,None))
        self.assertFalse(intel.product_intel(c,'SAMPLEABC')['gp'])


class ProfitValidation(unittest.TestCase):
    """Blank, invalid, partial, inconsistent, bad-date and mixed-currency MI lines never produce a margin (synthetic rows)."""
    def setUp(self):
        self.c = db.connect()
        self.addCleanup(self.c.close)
        db.migrate(self.c)
        self.b = self.c.execute("INSERT INTO import_batches(kind,imported_at,currency,snapshot_asof) VALUES('invoices','2026-01-01','AED','2026-10-30')").lastrowid

    def add(self, net="100", cost="70", gp="30", date="2026-03-01", batch=None):
        self.c.execute("INSERT INTO sales_mi_lines(batch_id,item,net_sales,recorded_cost,gross_profit,sale_date) VALUES(?,?,?,?,?,?)", (batch or self.b, "SAMPLEABC", net, cost, gp, date))

    def gp(self):
        r = intel.product_intel(self.c, "SAMPLEABC")
        return r["gp"], r.get("gp_note")

    def test_valid_line_reports_currency_snapshot_and_basis(self):
        self.add()
        g, note = self.gp()
        self.assertEqual(g["gp_pct"], "30.0")
        self.assertEqual((g["currency"], g["snapshot_asof"]), ("AED", "2026-10-30"))
        self.assertIn("NOT a verified landed cost", g["basis"])
        self.assertIn("pack size not verified", g["basis"])

    def test_blank_invalid_and_partial_are_never_zero(self):
        for gp in ("", "   ", "n/a", "NaN", "inf", "abc"):
            self.c.execute("DELETE FROM sales_mi_lines")
            self.add(gp=gp)
            g, note = self.gp()
            self.assertFalse(g, gp)
            self.assertIn("unusable", note)
        self.c.execute("DELETE FROM sales_mi_lines")
        self.add()
        self.add(gp="")                              # one good line must not rescue a partial set
        self.assertFalse(self.gp()[0])
        self.c.execute("DELETE FROM sales_mi_lines")
        self.add(cost="")
        self.assertFalse(self.gp()[0])

    def test_inconsistent_profit_negative_sales_and_bad_dates(self):
        for kw in (dict(gp="55"), dict(net="0", cost="0", gp="0"), dict(net="-100", cost="-70", gp="-30"), dict(date="not-a-date"), dict(date="2099-01-01"), dict(date="1970-01-01")):
            self.c.execute("DELETE FROM sales_mi_lines")
            self.add(**kw)
            self.assertFalse(self.gp()[0], kw)

    def test_mixed_currency_and_rolled_back_batches(self):
        self.add()
        b2 = self.c.execute("INSERT INTO import_batches(kind,imported_at,currency) VALUES('invoices','2026-01-02','USD')").lastrowid
        self.add(batch=b2)
        g, note = self.gp()
        self.assertFalse(g)
        self.assertIn("more than one currency", note)
        self.c.execute("UPDATE import_batches SET status='rolled_back' WHERE id=?", (b2,))
        self.assertEqual(self.gp()[0]["gp_pct"], "30.0")        # a rolled-back import is not evidence
        self.c.execute("UPDATE import_batches SET status='rolled_back' WHERE id=?", (self.b,))
        self.assertFalse(self.gp()[0])

    def test_margin_never_reaches_customer_documents(self):
        from qm import docengine, docmeta, pdfdoc, xlsxdoc, exports
        import inspect
        for mod in (docengine, docmeta, pdfdoc, xlsxdoc, exports):
            src = inspect.getsource(mod).lower()
            for word in ("gross_profit", "recorded_cost", "mi_gross_profit", "landed_cost", "intel"):
                self.assertNotIn(word, src, "%s mentions %s" % (mod.__name__, word))
