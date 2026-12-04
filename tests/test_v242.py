"""Fast stock entry and the private local data pack. All fixtures are synthetic."""
import csv
from contextlib import closing
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from qm import db, identify, maintenance, starter


class FastStockTests(unittest.TestCase):
    def test_pack_search_upgrade_and_reinstall(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"QUOTEMASTER_HOME": tmp}):
            p = Path(tmp)
            path = p / "quotemaster.db"
            self.assertTrue(maintenance.startup(path)["ok"])
            pack = p / starter.PACK
            contacts = [{"name": "Synthetic QA Lab"}]
            digest = hashlib.sha256(json.dumps(contacts, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
            data = {"count": 1, "customers": contacts, "source": "synthetic", "sha256": digest}
            buf = io.StringIO()
            csv.writer(buf).writerows([["Description","Catalogue No","Closing Qty","Unit"],
                                       ["Syringe filter 0.45 µm","F-123",8,"PK"],
                                       ["Syringe filter 0.20 µm","F-123A",3,"PK"]])
            with ZipFile(pack, "w") as z:
                z.writestr("manifest.json", json.dumps({"format": "QuoteMaster-MILAB-1", "stock_asof": starter.DATE, "stock_rows": 2, "customer_rows": 1}))
                z.writestr("customers_seed.json", json.dumps(data))
                z.writestr("stock.csv", buf.getvalue())
            result = starter.install(pack, path)
            self.assertEqual(result["customers_added"], 1)
            self.assertEqual(result["stock_rows_added"], 2)
            self.assertEqual(starter.install(pack, path)["stock_rows_added"], 0)
            with closing(db.connect(path)) as c, c:
                stamp, rows = starter.search_stock(c, "f-123")
                self.assertEqual(stamp, starter.DATE)
                self.assertEqual(rows[0]["sku"], "F-123")
                self.assertEqual(len(starter.search_stock(c, "filter syringe")[1]), 2)
                self.assertFalse(starter.search_stock(c, "%%")[1])
                self.assertEqual(c.execute("SELECT COUNT(*) FROM stock_items WHERE atp IS NOT NULL").fetchone()[0], 0)
                c.execute("UPDATE import_batches SET snapshot_asof='2026-12-01' WHERE kind='stock'")
            self.assertEqual(starter.install(pack, path)["stock_rows_added"], 0)
            with closing(db.connect(path)) as c, c:
                self.assertEqual(starter.search_stock(c, "F-123")[0], "2026-12-01")
                self.assertEqual(c.execute("SELECT COUNT(*) FROM customers").fetchone()[0], 1)

    def test_exact_code_with_critical_conflict_is_not_applied(self):
        row = {"rfq_catalog": "Z-123", "rfq_title": "10 mL glass bottle"}
        candidate = {"exact": True, "basis": ["exact catalogue code Z-123"], "code": "Z-123",
                     "description": "50 mL plastic bottle", "label": "Conflicting volume and material"}
        with patch.object(identify, "_has_data", return_value=True), \
             patch.object(identify.recommend, "recommend", return_value={"candidates": [], "noncompliant": [candidate]}), \
             patch.object(identify.history, "lookup", return_value={"invoiced": [], "quoted": [], "notes": []}):
            res = identify.identify(object(), row)
            self.assertEqual(res["status"], identify.PROBABLE)
            self.assertIsNone(res["candidate"])
