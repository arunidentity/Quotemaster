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
