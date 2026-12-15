"""Exercise the same activation entry point that the Windows CLI packages."""
from contextlib import closing
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import TestCase

from tests.test_v260_activation import ROOT, synthetic_dir, tearDownModule as cleanup_synthetic


class ActivationCLI(TestCase):
    def test_preview_confirm_restart_repeat_and_restore(self):
        self.addCleanup(cleanup_synthetic)
        with tempfile.TemporaryDirectory(prefix="qm_cli_test_") as tmp:
            root = Path(tmp)
            home = root / "home"
            env = dict(os.environ, QUOTEMASTER_HOME=str(home))
            package = root / "test.qmdata"
            package_args = ("--activate-private", str(package))

            def cli(*args):
                proc = subprocess.run(
                    [sys.executable, str(ROOT / "quotemaster.py"), *args],
                    cwd=ROOT, env=env, text=True, capture_output=True, timeout=90,
                )
                self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
                return proc.stdout

            def counts():
                with closing(sqlite3.connect(home / "quotemaster.db")) as db:
                    return tuple(
                        db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                        for t in ("customers", "hist_quotes", "invoice_history", "import_batches")
                    )

            cli("--customer-add", "Existing CLI Customer", "--contact", "Buyer")
            original = cli("--customer-list")
            original_counts = counts()
            cli("--build-private-package", str(package), "--from-dir", str(synthetic_dir()))
            preview = cli(*package_args)
            self.assertIn("PREVIEW ONLY", preview)
            report, _ = json.JSONDecoder().raw_decode(preview.lstrip())
            self.assertEqual(cli("--customer-list"), original)
            self.assertEqual(counts(), original_counts)
            self.assertFalse(list((home / "backups").glob("*pre-activation*.db")))

            snapshots = [arg for row in report["business"]
                         if row.get("status") == "ok" and row.get("needs_snapshot_date")
                         for arg in ("--snapshot-date", f'{row["file"]}=2026-10-30')]
            self.assertTrue(snapshots)
            confirm = (*package_args, "--currency", "AED", *snapshots)
            self.assertIn("package checks: all passed", cli(*confirm))
            customer_list = cli("--customer-list")
            self.assertIn("Existing CLI Customer\tBuyer", customer_list)
            imported_counts = counts()
            self.assertGreater(imported_counts[0], original_counts[0])
            self.assertGreater(imported_counts[2], original_counts[2])
            backups = list((home / "backups").glob("*pre-activation*.db"))
            self.assertTrue(backups)

            cli(*confirm)
            self.assertEqual(cli("--customer-list"), customer_list)
            self.assertEqual(counts(), imported_counts)
            cli("--restore", str(backups[0]))
            self.assertEqual(cli("--customer-list"), original)
            self.assertEqual(counts(), original_counts)
