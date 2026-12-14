"""V2.5.0 Phase 2: cross-computer approval exchange (authority machine + offline preparers)."""
import json
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from qm import accounts, activity, approvals, db as qdb, exchange, finish, library, numbering  # noqa: E402
from tests.test_v250_numbering import fresh_job  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(accounts, "PBKDF2_ITER", 1000)
        p.start()
        self.addCleanup(p.stop)
        self.d = Path(tempfile.mkdtemp(prefix="qm-v250x-"))
        # the authority computer
        self.auth = qdb.connect(self.d / "authority.db"); qdb.migrate(self.auth); self.addCleanup(self.auth.close)
        library.set_baseline(self.auth, "MIQS00099")
        accounts.create_user(self.auth, "admin", "Ada Admin", "administrator", "AdminPass1")
        self.admin = accounts.authenticate(self.auth, "admin", "AdminPass1")
        self.mgr = accounts.create_user(self.auth, "mona", "Mona Manager", "manager", "ManagerPass1", acting=self.admin)
        for u, n in (("cora", "Cora Coordinator"), ("sam", "Sam Engineer")):
            accounts.create_user(self.auth, u, n, "coordinator" if u == "cora" else "sales_engineer", "Passw0rd-" + u, acting=self.admin)
        self.pair = {u: exchange.issue_pairing(self.auth, self.admin, u) for u in ("cora", "sam")}
        # two preparer computers (their own databases, no manager rights)
        self.cora_db = qdb.connect(self.d / "cora.db"); qdb.migrate(self.cora_db); self.addCleanup(self.cora_db.close)
        self.sam_db = qdb.connect(self.d / "sam.db"); qdb.migrate(self.sam_db); self.addCleanup(self.sam_db.close)
        self.share = self.d / "share"

    def job(self, customer):
        j = fresh_job()
        j["meta"]["customer"] = customer
        j["meta"]["number"] = ""
        return j

    def send(self, who, job):
        return exchange.export_submission(job, self.pair[who], self.share)


class Packages(Base):
    def test_submission_roundtrip_queues_for_the_manager_without_a_number(self):
        j = self.job("Offline Customer")
        j["meta"]["number"] = "MIQS99999"                                  # a number typed on an offline computer must never reach the sequence
        p = self.send("cora", j)
        r = exchange.import_package(self.auth, p)
        self.assertEqual(r["status"], "imported")
        q = approvals.pending(self.auth, self.mgr)
        self.assertEqual([(x["customer"], x["prepared_by"]) for x in q], [("Offline Customer", "Cora Coordinator")])
        self.assertEqual(self.auth.execute("SELECT number FROM quote_library").fetchone()[0], "")

    def test_tampered_wrong_site_wrong_key_and_disabled_user_are_refused_and_logged(self):
        p = self.send("cora", self.job("X"))
        # tampered content
        t = self.d / "t.qmpkg"
        with zipfile.ZipFile(p) as zin, zipfile.ZipFile(t, "w") as zout:
            for n in zin.namelist():
                data = zin.read(n)
                if n == "job.json":
                    d = json.loads(data); d["items"][0]["price"] = "0.01"; data = json.dumps(d, sort_keys=True).encode()
                zout.writestr(n, data)
        with self.assertRaises(exchange.ExchangeError):
            exchange.import_package(self.auth, t)
        # wrong key (sam's key, cora's name)
        bad = dict(self.pair["cora"], key=self.pair["sam"]["key"])
        with self.assertRaises(exchange.ExchangeError):
            exchange.import_package(self.auth, exchange.export_submission(self.job("Y"), bad, self.share))
        # wrong installation
        other = dict(self.pair["cora"], site_id="f" * 32)
        with self.assertRaises(exchange.ExchangeError):
            exchange.import_package(self.auth, exchange.export_submission(self.job("Z"), other, self.share))
        # disabled sender
        accounts.update_user(self.auth, self.admin, accounts.list_users(self.auth)[1]["id"] if False else self.auth.execute("SELECT id FROM users WHERE username='sam'").fetchone()[0], active=False)
        with self.assertRaises(exchange.ExchangeError):
            exchange.import_package(self.auth, self.send("sam", self.job("S")))
        self.assertEqual(library.count(self.auth), {"draft": 0, "final": 0})
        rej = [h for h in activity.history(self.auth, events=("package_rejected",))]
        self.assertEqual(len(rej), 4)
        with self.assertRaises(exchange.ExchangeError):
            exchange.import_package(self.auth, self.d / "nonexistent.qmpkg")

    def test_only_issued_pairings_work_and_only_administrators_issue_them(self):
        with self.assertRaises(accounts.PermissionDenied):
            exchange.issue_pairing(self.auth, self.mgr, "cora")
        with self.assertRaises(exchange.ExchangeError):
            exchange.issue_pairing(self.auth, self.admin, "nobody")

    def test_importing_the_same_package_twice_is_harmless(self):
        p = self.send("cora", self.job("Dup"))
        self.assertEqual(exchange.import_package(self.auth, p)["status"], "imported")
        self.assertEqual(exchange.import_package(self.auth, p)["status"], "duplicate")
        self.assertEqual(library.count(self.auth)["draft"], 1)


class Numbering(Base):
    def test_two_offline_preparers_and_bulk_approval_give_unique_sequential_numbers(self):
        a, b, c = self.job("Alpha"), self.job("Beta"), self.job("Gamma")
        for who, j in (("cora", a), ("sam", b), ("cora", c)):
            self.send(who, j)
        res = exchange.import_folder(self.auth, self.share)
        self.assertEqual([r["status"] for r in res], ["imported"] * 3)
        keys = [x["key"] for x in approvals.pending(self.auth, self.mgr)]
        out = approvals.approve_selected(self.auth, self.mgr, keys, ack_amber=True, report_dir=self.d / "r")
        self.assertEqual(sorted(r["number"] for r in out), ["MIQS100", "MIQS101", "MIQS102"])
        self.assertTrue(numbering.verify(self.auth)["ok"])

    def test_decision_comes_back_and_the_preparer_adopts_the_authority_number(self):
        j = self.job("Round Trip")
        self.send("cora", j)
        exchange.import_folder(self.auth, self.share)
        key = approvals.pending(self.auth, self.mgr)[0]["key"]
        approvals.approve_selected(self.auth, self.mgr, [key], ack_amber=True, report_dir=self.d / "r")
        dec = exchange.export_decision(self.auth, self.mgr, key, self.d / "out")
        # the preparer's computer
        library.save_draft(self.cora_db, j)
        r = exchange.apply_decision(self.cora_db, dec, self.pair["cora"])
        self.assertEqual((r["decision"], r["number"]), ("approved", "MIQS100"))
        row = library.get(self.cora_db, key)
        self.assertEqual((row["number"], row["status"], row["submit_state"]), ("MIQS100", "final", "approved"))
        # a decision for someone else, or tampered, is refused
        with self.assertRaises(exchange.ExchangeError):
            exchange.apply_decision(self.cora_db, dec, self.pair["sam"])
        # and the preparer's computer can not change that number
        j2 = library.load_job(self.cora_db, key)
        j2["meta"]["number"] = "MIQS12345"
        with self.assertRaises(library.NumberNotIssued):
            library.finalize(self.cora_db, j2)

    def test_returned_decision_carries_the_comment_and_keeps_the_preparers_edits(self):
        j = self.job("Needs Work")
        self.send("sam", j)
        exchange.import_folder(self.auth, self.share)
        key = approvals.pending(self.auth, self.mgr)[0]["key"]
        approvals.return_for_correction(self.auth, self.mgr, key, "Please add freight to the offer.")
        dec = exchange.export_decision(self.auth, self.mgr, key, self.d / "out")
        library.save_draft(self.sam_db, j)
        j["meta"]["delivery"] = "my local edit after sending"
        library.save_draft(self.sam_db, j)
        r = exchange.apply_decision(self.sam_db, dec, self.pair["sam"])
        self.assertEqual((r["decision"], r["comment"]), ("returned", "Please add freight to the offer."))
        self.assertEqual(library.load_job(self.sam_db, key)["meta"]["delivery"], "my local edit after sending")
        self.assertEqual(library.get(self.sam_db, key)["submit_state"], "returned")


class Conflicts(Base):
    def test_resubmission_by_same_preparer_replaces_and_archives_the_older_version(self):
        j = self.job("Edited Twice")
        exchange.import_package(self.auth, self.send("cora", j))
        j["meta"]["delivery"] = "3 WEEKS"
        r = exchange.import_package(self.auth, self.send("cora", j))
        self.assertEqual(r["status"], "superseded")
        self.assertEqual(len(approvals.pending(self.auth, self.mgr)), 1)
        self.assertEqual(len(library.revisions(self.auth, library.key_of(j))), 1)
        self.assertEqual(library.load_job(self.auth, library.key_of(j))["meta"]["delivery"], "3 WEEKS")

    def test_different_preparer_for_the_same_waiting_quotation_is_a_conflict(self):
        j = self.job("Contested")
        exchange.import_package(self.auth, self.send("cora", j))
        j2 = json.loads(json.dumps(j)); j2["meta"]["delivery"] = "SAM'S VERSION"
        with self.assertRaises(exchange.ExchangeError) as cm:
            exchange.import_package(self.auth, self.send("sam", j2))
        self.assertIn("Cora Coordinator already submitted", str(cm.exception))
        self.assertEqual(library.load_job(self.auth, library.key_of(j))["meta"]["delivery"], j["meta"]["delivery"])
        self.assertTrue([h for h in activity.history(self.auth, events=("package_rejected",)) if "conflict" in h["comment"] or "already submitted" in h["comment"]])

    def test_stale_submission_after_release_is_refused_but_a_new_revision_is_accepted_with_same_number(self):
        j = self.job("Released")
        exchange.import_package(self.auth, self.send("cora", j))
        key = approvals.pending(self.auth, self.mgr)[0]["key"]
        approvals.approve_selected(self.auth, self.mgr, [key], ack_amber=True, report_dir=self.d / "r")
        with self.assertRaises(exchange.ExchangeError) as cm:
            exchange.import_package(self.auth, self.send("cora", j))       # preparer re-sends an old copy that never saw the approval
        self.assertIn("MIQS100", str(cm.exception))
        rev = library.load_job(self.auth, key)                              # preparer received the decision and revises it
        rev["revision"] = 2
        rev["meta"]["footer"] = "REVISED"
        r = exchange.import_package(self.auth, self.send("cora", rev))
        self.assertIn(r["status"], ("imported", "superseded"))
        row = library.get(self.auth, key)
        self.assertEqual((row["number"], row["submit_state"]), ("MIQS100", "submitted"))
        self.assertEqual(self.auth.execute("SELECT COUNT(*) FROM numbering_ledger WHERE event='issued'").fetchone()[0], 1)

    def test_import_folder_sorts_files_and_survives_garbage(self):
        self.send("cora", self.job("Good"))
        self.share.mkdir(exist_ok=True)
        (self.share / "junk.qmpkg").write_bytes(b"not a zip")
        res = {r["file"].split("-")[0] if r["file"] != "junk.qmpkg" else "junk": r["status"] for r in exchange.import_folder(self.auth, self.share)}
        self.assertEqual(res["junk"], "refused")
        self.assertEqual(res["QM"], "imported")
        self.assertTrue((self.share / "refused" / "junk.qmpkg.txt").exists())
        self.assertTrue(list((self.share / "imported").glob("*.qmpkg")))


if __name__ == "__main__":
    unittest.main()
