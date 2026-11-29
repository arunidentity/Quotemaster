"""Demonstrates the V2.1 -> V2.2 database upgrade on SYNTHETIC data and prints evidence (counts before/after, backup, integrity)."""
import os, sys, tempfile, sqlite3
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["QUOTEMASTER_HOME"] = tempfile.mkdtemp(prefix="qm-upgrade-demo-")
from qm import db as qdb, importer, maintenance, paths, learning
SYN = ROOT / "data" / "synthetic"
c = qdb.connect(paths.db_path()); qdb.migrate(c, 2)                       # the V2.1 schema (migrations 001-002 only)
for kind, f, asof in (("stock", "SYNTHETIC_stock_2026-11-19.csv", "2026-11-19"), ("quotes", "SYNTHETIC_quotes.csv", None), ("invoices", "SYNTHETIC_invoices.csv", None)):
    pv = importer.preview(kind, SYN / f, db=c); importer.commit(c, pv, SYN / f, asof)
learning.record_correction(c, "code_alias", "R1", "code", "A-1", "A-2", "demo", "demo", "AVT"); c.commit()
T = ("stock_items", "quote_history", "invoice_history", "import_batches", "corrections", "audit_log")
before = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in T}
print("V2.1 database:", paths.db_path(), "schema version", c.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]); print("rows before :", before); c.close()
st = maintenance.startup()
print("first start of V2.2 ->", {k: st[k] for k in ("ok", "version", "message")}); print("automatic pre-migration backup:", Path(st["backup"]).name)
c = qdb.connect(paths.db_path())
after = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in T}
print("rows after  :", after)
print("all V2.1 rows preserved:", all(after[t] >= before[t] for t in T), "| integrity:", c.execute("PRAGMA integrity_check").fetchone()[0], "| FK violations:", len(c.execute("PRAGMA foreign_key_check").fetchall()))
b = sqlite3.connect(st["backup"]); print("backup is the V2.1 state (schema version %s, %d invoice lines)" % (b.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0], b.execute("SELECT COUNT(*) FROM invoice_history").fetchone()[0]))
maintenance.restore(st["backup"])
print("restore-from-backup test: schema version back to", sqlite3.connect(paths.db_path()).execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0])
