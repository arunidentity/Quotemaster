"""Safe upgrade of a populated V2.1 database to V2.2: automatic pre-migration backup, nothing lost, legacy history still usable."""
import sqlite3
from datetime import date
from pathlib import Path

from tests.common import *  # noqa
from tests.test_v21 import Home
from tests.test_data import SYN
from qm import db as qdb, importer, maintenance, paths, history, learning


class Upgrade(Home):
    def make_v21(self):
        db = paths.db_path()
        c = qdb.connect(db); self.assertEqual(qdb.migrate(c, 2), 2)
        for kind, f, asof in (("stock", "SYNTHETIC_stock_2026-11-19.csv", "2026-11-19"), ("quotes", "SYNTHETIC_quotes.csv", None), ("invoices", "SYNTHETIC_invoices.csv", None)):
            pv = importer.preview(kind, SYN / f, db=c); importer.commit(c, pv, SYN / f, asof)
        cid = learning.record_correction(c, "code_alias", "R1", "code", "ABC-1", "ABC-2", "why", "src", "AVT")
        learning.propose_rules(c)
        c.execute("INSERT INTO audit_log(at,actor,action,detail_json) VALUES('t','a','keepme','{}')"); c.commit()
        counts = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("stock_items", "quote_history", "invoice_history", "corrections", "rules", "audit_log", "import_batches")}
        c.close()
        return db, counts

    def test_upgrade_preserves_everything_and_backs_up_first(self):
        db, before = self.make_v21()
        self.assertGreater(before["invoice_history"], 0)
        st = maintenance.startup()
        self.assertTrue(st["ok"]); self.assertEqual(st["version"], 10)
        self.assertTrue(st["backup"] and Path(st["backup"]).is_file())
        b = sqlite3.connect(st["backup"])
        self.assertEqual(b.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0], 2)     # backup is the V2.1 state
        c = qdb.connect(db)
        after = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in before}
        self.assertEqual(after, before)
        self.assertEqual(c.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        self.assertEqual(c.execute("PRAGMA foreign_key_check").fetchall(), [])
        # legacy batches keep their kind and remain usable by the V2.1 history lookup
        self.assertTrue(c.execute("SELECT COUNT(*) FROM import_batches WHERE kind='invoices' AND status='committed'").fetchone()[0])
        code = c.execute("SELECT code FROM invoice_history WHERE code IS NOT NULL AND code<>'' LIMIT 1").fetchone()[0]
        h = history.lookup(c, code, customer=None, today=date(2026, 11, 29), max_age_days=3650)
        self.assertTrue(h["invoiced"] or h["notes"])

    def test_restore_returns_to_v21(self):
        db, before = self.make_v21()
        st = maintenance.startup()
        maintenance.restore(st["backup"])
        c = sqlite3.connect(paths.db_path())
        self.assertEqual(c.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0], 2)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM invoice_history").fetchone()[0], before["invoice_history"])

    def test_second_startup_is_idempotent(self):
        self.make_v21()
        maintenance.startup(); st = maintenance.startup()
        self.assertEqual(st["version"], 10); self.assertIsNone(st["backup"])
