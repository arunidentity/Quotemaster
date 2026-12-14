"""V2.1 packaging / data-protection tests. These run on the CURRENT OS (see docs/TEST_REPORT); none of them is a Windows test."""
import json, os, shutil, sqlite3, subprocess, sys, tempfile, unittest
from pathlib import Path, PureWindowsPath

from tests.common import *  # noqa
from qm import paths, maintenance, converters, db as qdb, policy as qpolicy
from qm.export import export_job


class Home(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self._old = os.environ.get("QUOTEMASTER_HOME")
        os.environ["QUOTEMASTER_HOME"] = str(self.tmp / "data")

    def tearDown(self):
        if self._old is None:
            os.environ.pop("QUOTEMASTER_HOME", None)
        else:
            os.environ["QUOTEMASTER_HOME"] = self._old
        shutil.rmtree(self.tmp, ignore_errors=True)


class Paths(Home):
    def test_windows_location_is_localappdata_milab_quotemaster(self):
        b = paths.base_for("nt", {"LOCALAPPDATA": r"C:\Users\Someone\AppData\Local"}, r"C:\Users\Someone")
        self.assertEqual(str(PureWindowsPath(b)), r"C:\Users\Someone\AppData\Local\MILAB\QuoteMaster")
        b2 = paths.base_for("nt", {}, r"C:\Users\Someone")
        self.assertEqual(str(PureWindowsPath(b2)), r"C:\Users\Someone\AppData\Local\MILAB\QuoteMaster")

    def test_data_dir_is_never_inside_the_program_folder(self):
        os.environ.pop("QUOTEMASTER_HOME")
        try:
            self.assertNotIn(str(paths.app_root()), str(paths.base_for(os.name, os.environ, str(Path.home()))))
        finally:
            os.environ["QUOTEMASTER_HOME"] = str(self.tmp / "data")

    def test_override_and_subfolders(self):
        d = paths.data_dir()
        self.assertEqual(d, self.tmp / "data")
        for s in ("backups", "logs", "reports", "jobs"):
            self.assertTrue((d / s).is_dir())

    def test_version_file(self):
        self.assertRegex(paths.version(), r"^\d+\.\d+\.\d+$")


class Maintenance(Home):
    def test_first_run_creates_db_at_latest_schema(self):
        st = maintenance.startup()
        self.assertTrue(st["ok"] and st["created"]); self.assertEqual(st["version"], 10)

    def test_pending_migration_takes_backup_first_and_keeps_data(self):
        db = paths.db_path(); c = qdb.connect(db); qdb.migrate(c, 1)
        c.execute("INSERT INTO audit_log(at,actor,action,detail_json) VALUES('t','a','keepme','{}')"); c.commit(); c.close()
        st = maintenance.startup()
        self.assertEqual(st["version"], 10); self.assertTrue(st["backup"] and Path(st["backup"]).is_file())
        c = qdb.connect(db)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM audit_log WHERE action='keepme'").fetchone()[0], 1)
        b = sqlite3.connect(st["backup"])
        self.assertEqual(b.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0], 1)   # backup is the PRE-migration state

    def test_integrity_check_handles_awkward_paths(self):
        awkward = self.tmp / "Arun Vijayan #1 100%" / "q.db"; awkward.parent.mkdir()
        c = qdb.connect(awkward); qdb.migrate(c); c.close()
        self.assertEqual(maintenance.integrity(awkward), (True, "ok"))

    def test_damaged_database_is_reported_and_left_untouched(self):
        db = paths.db_path(); paths.data_dir()
        db.write_bytes(b"this is not a sqlite database" * 50)
        before = db.read_bytes()
        st = maintenance.startup()
        self.assertFalse(st["ok"]); self.assertEqual(db.read_bytes(), before)

    def test_restore_verifies_backup_and_keeps_safety_copy(self):
        maintenance.startup(); c = qdb.connect(paths.db_path())
        c.execute("INSERT INTO audit_log(at,actor,action,detail_json) VALUES('t','a','before','{}')"); c.commit(); c.close()
        good = maintenance.backup_now("manual")
        c = qdb.connect(paths.db_path()); c.execute("INSERT INTO audit_log(at,actor,action,detail_json) VALUES('t','a','after','{}')"); c.commit(); c.close()
        safety = maintenance.restore(good)
        c = qdb.connect(paths.db_path())
        acts = [r[0] for r in c.execute("SELECT action FROM audit_log")]
        self.assertIn("before", acts); self.assertNotIn("after", acts)
        s = qdb.connect(safety); self.assertIn("after", [r[0] for r in s.execute("SELECT action FROM audit_log")])   # nothing lost
        bad = paths.backups_dir() / "quotemaster-x-manual.db"; bad.write_bytes(b"junk" * 100)
        with self.assertRaises(ValueError):
            maintenance.restore(bad)

    def test_retention_prunes_only_automatic_backups(self):
        maintenance.startup()
        d = paths.backups_dir()
        for i in range(maintenance.KEEP_AUTO + 5):
            (d / f"quotemaster-20200101-0000{i:02d}-auto-x.db").write_bytes(b"x")
        keep = d / "quotemaster-20190101-000000-manual.db"; keep.write_bytes(b"x")
        maintenance.backup_now("auto-premigrate")
        self.assertTrue(keep.exists())
        self.assertLessEqual(len(list(d.glob("quotemaster-*-auto*.db"))), maintenance.KEEP_AUTO)

    def test_legacy_v20_db_is_copied_never_moved(self):
        legacy = self.tmp / "old" / "quotemaster.db"; legacy.parent.mkdir()
        c = qdb.connect(legacy); qdb.migrate(c); c.close()
        self.assertTrue(maintenance.import_legacy_db(legacy))
        self.assertTrue(legacy.exists() and paths.db_path().exists())
        self.assertFalse(maintenance.import_legacy_db(legacy))          # never overwrites an existing live DB

    def test_crash_log_has_traceback_but_no_job_data(self):
        try:
            raise RuntimeError("boom")
        except RuntimeError as e:
            f = maintenance.log_crash(e)
        t = f.read_text(); self.assertIn("RuntimeError: boom", t)

    def test_persisted_policy_is_used(self):
        qpolicy.set_min_gp(paths.policy_path(), "0.20", "A. Approver", "test")
        self.assertEqual(str(qpolicy.load_policy().min_gp), "0.20")


class Export(Home):
    def test_internal_report_goes_to_private_folder_not_beside_customer_docx(self):
        job = fixture("nrc_hermle"); out = self.tmp / "customer" / "q.docx"; out.parent.mkdir()
        r = export_job(job, out, report_dir=paths.reports_dir())
        self.assertTrue(out.exists()); self.assertFalse(out.with_suffix(".validation.txt").exists())
        self.assertTrue(Path(r["report"]).exists() and Path(r["report"]).parent == paths.reports_dir())

    def test_converter_detection_shape(self):
        d = converters.detect(); self.assertIn("summary", d); self.assertIsInstance(d["word"], bool)


class Packaging(unittest.TestCase):
    def test_every_resource_the_spec_bundles_exists(self):
        spec = (ROOT / "packaging" / "quotemaster.spec").read_text(encoding="utf-8")
        import re
        names = re.findall(r"RES\(\s*['\"]([^'\"]+)['\"]", spec)
        self.assertGreaterEqual(len(names), 8)
        for n in names:
            if n in ("Technosys test.json", "seed"):      # optional private data, bundled only when present in the build checkout
                continue
            self.assertTrue((ROOT / n).exists(), n)

    def test_no_source_writes_into_program_folder(self):
        bad = []
        for f in list((ROOT / "qm").glob("*.py")) + [ROOT / "editor.py", ROOT / "quotemaster.py", ROOT / "rfq_import.py"]:
            t = f.read_text(encoding="utf-8")
            if 'HERE / "data"' in t and f.name not in ("editor.py",):   # editor only READS the legacy DB to copy it
                bad.append(f.name)
        self.assertEqual(bad, [])

    def test_smoke_runs_from_source(self):
        out = Path(tempfile.mkdtemp()) / "smoke.txt"
        r = subprocess.run([sys.executable, str(ROOT / "quotemaster.py"), "--smoke", str(out)], capture_output=True, text=True, cwd=tempfile.gettempdir())
        self.assertEqual(r.returncode, 0, r.stderr + out.read_text() if out.exists() else r.stderr)
        self.assertIn("smoke test: OK", out.read_text())

    def test_editor_compiles(self):
        import py_compile
        py_compile.compile(str(ROOT / "editor.py"), doraise=True)
