"""V2.5.0 Phase 2: accounts, roles, permissions, submission, bulk approval, return, invalidation, audit."""
import json
import sys
import tempfile
import unittest
import uuid
from copy import deepcopy
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from qm import accounts, activity, approvals, db as qdb, finish, library, numbering, release  # noqa: E402
from tests.test_v250_numbering import fresh_job  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(accounts, "PBKDF2_ITER", 1000)
        p.start()
        self.addCleanup(p.stop)
        self.d = Path(tempfile.mkdtemp(prefix="qm-v250a-"))
        self.c = qdb.connect(self.d / "t.db")
        qdb.migrate(self.c)
        self.addCleanup(self.c.close)
        library.set_baseline(self.c, "MIQS00099")

    def users(self):
        a = accounts.create_user(self.c, "admin", "Ada Admin", "administrator", "AdminPass1")
        adm = accounts.authenticate(self.c, "admin", "AdminPass1")
        self.admin = adm
        self.mgr = accounts.create_user(self.c, "mona", "Mona Manager", "manager", "ManagerPass1", acting=adm)
        self.mgr2 = accounts.create_user(self.c, "mark", "Mark Manager", "manager", "ManagerPass2", acting=adm)
        self.coord = accounts.create_user(self.c, "cora", "Cora Coordinator", "coordinator", "CoordPass1", acting=adm)
        self.se = accounts.create_user(self.c, "sam", "Sam Engineer", "sales_engineer", "EngineerPass1", acting=adm)
        return adm

    def job(self, customer="Synthetic University Lab"):
        j = fresh_job()
        j["meta"]["customer"] = customer
        j["meta"]["number"] = ""
        return j

    def submit(self, user, **kw):
        j = self.job(**kw)
        with mock.patch.object(finish, "problems", return_value=([], None)):
            approvals.submit(self.c, user, j)
        return j


class Accounts(Base):
    def test_legacy_mode_until_first_admin(self):
        self.assertFalse(accounts.enabled(self.c))
        accounts.require(self.c, None, "release")                       # earlier single-user behaviour is unchanged
        with self.assertRaises(ValueError):
            accounts.create_user(self.c, "bob", "Bob", "manager", "BobsPassword1")      # first account must be an administrator
        self.users()
        self.assertTrue(accounts.enabled(self.c))
        with self.assertRaises(accounts.PermissionDenied):
            accounts.require(self.c, None, "release")

    def test_passwords_are_hashed_and_checked(self):
        self.users()
        row = self.c.execute("SELECT * FROM users WHERE username='mona'").fetchone()
        self.assertNotIn("ManagerPass1", json.dumps(dict(row)))
        self.assertEqual(len(row["pw_hash"]), 64)
        self.assertNotEqual(row["pw_hash"], self.c.execute("SELECT pw_hash FROM users WHERE username='mark'").fetchone()[0])
        with self.assertRaises(accounts.AuthError):
            accounts.authenticate(self.c, "mona", "wrong")
        with self.assertRaises(accounts.AuthError):
            accounts.authenticate(self.c, "nobody", "ManagerPass1")
        self.assertEqual(accounts.authenticate(self.c, "MONA", "ManagerPass1")["role"], "manager")   # user names ignore case
        with self.assertRaises(ValueError):
            accounts.create_user(self.c, "short", "S", "coordinator", "abc", acting=self.admin)

    def test_lockout_after_five_failures(self):
        self.users()
        for _ in range(5):
            with self.assertRaises(accounts.AuthError):
                accounts.authenticate(self.c, "cora", "bad-password")
        with self.assertRaises(accounts.AuthError) as cm:
            accounts.authenticate(self.c, "cora", "CoordPass1")          # even the right password is refused while locked
        self.assertIn("locked", str(cm.exception))
        self.c.execute("UPDATE users SET locked_until='2000-01-01T00:00:00+00:00' WHERE username='cora'")
        self.assertEqual(accounts.authenticate(self.c, "cora", "CoordPass1")["username"], "cora")

    def test_permission_matrix(self):
        self.users()
        P = accounts.can
        self.assertTrue(all(P(self.coord, x) for x in ("prepare", "submit")))
        self.assertFalse(any(P(self.coord, x) for x in ("approve", "release", "return", "manage_users", "view_dashboard")))
        self.assertFalse(any(P(self.se, x) for x in ("approve", "release", "manage_users", "view_dashboard")))
        self.assertTrue(all(P(self.mgr, x) for x in ("approve", "return", "release", "view_dashboard")))
        self.assertFalse(P(self.mgr, "manage_users"))
        self.assertTrue(P(self.admin, "manage_users"))

    def test_only_administrator_manages_users_and_last_admin_is_protected(self):
        self.users()
        with self.assertRaises(accounts.PermissionDenied):
            accounts.create_user(self.c, "x1", "X", "coordinator", "SomePass123", acting=self.mgr)
        with self.assertRaises(ValueError):
            accounts.update_user(self.c, self.admin, self.admin["id"], role="manager")
        with self.assertRaises(ValueError):
            accounts.update_user(self.c, self.admin, self.admin["id"], active=False)

    def test_demoted_or_disabled_user_loses_rights_immediately(self):
        self.users()
        accounts.update_user(self.c, self.admin, self.mgr["id"], role="coordinator")
        with self.assertRaises(accounts.PermissionDenied):
            accounts.require(self.c, self.mgr, "approve")               # the stale session object still says manager
        accounts.update_user(self.c, self.admin, self.mgr2["id"], active=False)
        with self.assertRaises(accounts.PermissionDenied):
            accounts.require(self.c, self.mgr2, "approve")
        with self.assertRaises(accounts.AuthError):
            accounts.authenticate(self.c, "mark", "ManagerPass2")

    def test_password_change_and_reset(self):
        self.users()
        accounts.change_password(self.c, self.coord, "CoordPass1", "NewCoordPass2")
        self.assertEqual(accounts.authenticate(self.c, "cora", "NewCoordPass2")["username"], "cora")
        with self.assertRaises(accounts.AuthError):
            accounts.change_password(self.c, self.coord, "wrong", "AnotherPass3")
        accounts.admin_set_password(self.c, self.admin, self.coord["id"], "ResetPass123")
        self.assertTrue(accounts.authenticate(self.c, "cora", "ResetPass123")["must_change"])

    def test_activity_log_is_chained_append_only_and_has_no_passwords(self):
        self.users()
        try:
            accounts.authenticate(self.c, "cora", "bad-pass-attempt")
        except accounts.AuthError:
            pass
        self.assertTrue(activity.verify(self.c)["ok"])
        blob = json.dumps([dict(r) for r in self.c.execute("SELECT * FROM activity_log")])
        for secret in ("CoordPass1", "AdminPass1", "bad-pass-attempt"):
            self.assertNotIn(secret, blob)
        with self.assertRaises(Exception):
            self.c.execute("DELETE FROM activity_log")


class Submission(Base):
    def test_coordinator_prepares_and_submits_but_cannot_release_or_approve(self):
        self.users()
        j = self.job()
        with self.assertRaises(accounts.PermissionDenied):
            finish.run(self.c, j, self.d / "o", actor="x", report_dir=self.d / "r", user=self.coord)
        self.assertEqual(library.count(self.c), {"draft": 0, "final": 0})       # nothing was stored, no number used
        self.submit(self.coord)
        with self.assertRaises(accounts.PermissionDenied):
            approvals.approve_selected(self.c, self.coord, [library.search(self.c)[0]["quote_key"]])
        with self.assertRaises(accounts.PermissionDenied):
            approvals.pending(self.c, self.coord)
        # a coordinator may still save a DRAFT-labelled copy: that never uses a number
        r = finish.run(self.c, self.job(), self.d / "o", actor="x", report_dir=self.d / "r", user=self.coord, draft_copy=True)
        self.assertTrue(r["draft"])

    def test_submit_requires_no_number_and_queue_shows_the_facts(self):
        self.users()
        self.submit(self.coord)
        q = approvals.pending(self.c, self.mgr)
        self.assertEqual(len(q), 1)
        row = q[0]
        self.assertEqual((row["customer"], row["prepared_by"], row["total"]), ("Synthetic University Lab", "Cora Coordinator", "719.25"))
        self.assertTrue(row["submitted_at"])
        self.assertGreaterEqual(row["amber"], 1)
        self.assertEqual(self.c.execute("SELECT number FROM quote_library").fetchone()[0], "")
        self.assertIn("Synthetic University Lab", approvals.preview(self.c, self.mgr, row["key"]))

    def test_submit_refuses_red_findings(self):
        self.users()
        j = self.job()
        j["items"][0]["price"] = ""
        j["items"][0]["status"] = "pending_price"
        j["rfq_lines_expected"] = list(j.get("rfq_lines_expected") or []) + ["99"]
        with self.assertRaises(approvals.ApprovalError):
            approvals.submit(self.c, self.coord, j)
        self.assertEqual(library.count(self.c), {"draft": 0, "final": 0})


class BulkApproval(Base):
    def test_bulk_approves_unique_sequential_numbers_in_one_operation(self):
        self.users()
        for c in ("A", "B", "C"):
            self.submit(self.coord, customer="Customer " + c)
        keys = [p["key"] for p in approvals.pending(self.c, self.mgr)]
        res = approvals.approve_selected(self.c, self.mgr, keys, ack_amber=True, report_dir=self.d / "r")
        self.assertTrue(all(r["ok"] for r in res), res)
        self.assertEqual(sorted(r["number"] for r in res), ["MIQS100", "MIQS101", "MIQS102"])
        self.assertEqual(approvals.pending(self.c, self.mgr), [])
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM quote_library WHERE submit_state='approved' AND status='final'").fetchone()[0], 3)
        ev = [e["event"] for e in activity.history(self.c, events=("approved",))]
        self.assertEqual(len(ev), 3)
        self.assertTrue(numbering.verify(self.c)["ok"] and activity.verify(self.c)["ok"])

    def test_amber_exceptions_are_not_bulk_approved_without_acknowledgement(self):
        self.users()
        self.submit(self.coord)
        keys = [p["key"] for p in approvals.pending(self.c, self.mgr)]
        res = approvals.approve_selected(self.c, self.mgr, keys, report_dir=self.d / "r")
        self.assertFalse(res[0]["ok"])
        self.assertIn("acknowledg", res[0]["reason"])
        self.assertEqual(library.count(self.c)["final"], 0)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM numbering_ledger WHERE event='issued'").fetchone()[0], 0)

    def test_red_findings_block_even_with_acknowledgement_and_do_not_stop_others(self):
        self.users()
        self.submit(self.coord, customer="Good")
        self.submit(self.coord, customer="Bad")
        q = {p["customer"]: p["key"] for p in approvals.pending(self.c, self.mgr)}
        real = release.check

        def check(job, policy=None):
            r = real(job, policy)
            if job["meta"].get("customer") == "Bad":
                r["red"] = [{"severity": "RED", "code": "BELOW_MIN_MARGIN", "message": "Line 1: GP 3% vs minimum 15%", "row": None}]
            return r
        with mock.patch.object(release, "check", check), mock.patch.object(approvals.release, "check", check):
            res = approvals.approve_selected(self.c, self.mgr, [q["Bad"], q["Good"]], ack_amber=True, report_dir=self.d / "r")
        by = {r["customer"]: r for r in res}
        self.assertFalse(by["Bad"]["ok"])
        self.assertIn("mandatory", by["Bad"]["reason"])
        self.assertTrue(by["Good"]["ok"])
        self.assertEqual(by["Good"]["number"], "MIQS100")                # the failed one did not burn a number
        self.assertEqual(self.c.execute("SELECT submit_state FROM quote_library WHERE customer='Bad'").fetchone()[0], "submitted")

    def test_a_gate_failure_inside_release_rolls_back_only_that_quotation(self):
        self.users()
        self.submit(self.coord, customer="One")
        self.submit(self.coord, customer="Two")
        keys = [p["key"] for p in approvals.pending(self.c, self.mgr)]
        from qm import workflow as wf
        real = release.release
        calls = {"n": 0}

        def flaky(job, *a, **k):
            calls["n"] += 1
            if calls["n"] == 1:
                raise wf.GateError("simulated gate failure")
            return real(job, *a, **k)
        with mock.patch.object(finish.release, "release", flaky):
            res = approvals.approve_selected(self.c, self.mgr, keys, ack_amber=True, report_dir=self.d / "r")
        self.assertEqual([r["ok"] for r in res], [False, True])
        self.assertEqual(res[1]["number"], "MIQS100")

    def test_edit_after_submission_withdraws_it_and_approval_is_refused(self):
        self.users()
        j = self.submit(self.coord)
        key = library.key_of(j)
        j["meta"]["footer"] = "EDITED AFTER SUBMISSION"
        library.save_draft(self.c, j)
        self.assertEqual(self.c.execute("SELECT submit_state FROM quote_library").fetchone()[0], "")
        self.assertEqual(approvals.pending(self.c, self.mgr), [])
        res = approvals.approve_selected(self.c, self.mgr, [key], ack_amber=True)
        self.assertFalse(res[0]["ok"])
        self.assertEqual(activity.history(self.c, key, events=("submission_withdrawn",))[0]["event"], "submission_withdrawn")

    def test_tampered_stored_quotation_is_refused(self):
        self.users()
        j = self.submit(self.coord)
        key = library.key_of(j)
        row = self.c.execute("SELECT job_json FROM quote_library").fetchone()[0]
        d = json.loads(row)
        d["items"][0]["price"] = "1.00"
        self.c.execute("UPDATE quote_library SET job_json=?", (json.dumps(d),))
        res = approvals.approve_selected(self.c, self.mgr, [key], ack_amber=True)
        self.assertFalse(res[0]["ok"])
        self.assertIn("changed after", res[0]["reason"])

    def test_edit_after_approval_invalidates_it_and_keeps_the_number(self):
        self.users()
        j = self.submit(self.coord)
        key = library.key_of(j)
        approvals.approve_selected(self.c, self.mgr, [key], ack_amber=True, report_dir=self.d / "r")
        stored = library.load_job(self.c, key)
        self.assertEqual(stored["meta"]["number"], "MIQS100")
        stored["meta"]["footer"] = "MATERIAL EDIT"
        library.save_draft(self.c, stored)
        row = self.c.execute("SELECT submit_state, status, revision, number FROM quote_library").fetchone()
        self.assertEqual((row["submit_state"], row["status"], row["revision"], row["number"]), ("", "draft", 2, "MIQS100"))
        self.assertEqual(activity.history(self.c, key, events=("approval_invalidated",))[0]["event"], "approval_invalidated")
        with mock.patch.object(finish, "problems", return_value=([], None)):
            approvals.submit(self.c, self.coord, stored)                # the edited revision goes back through approval
        res = approvals.approve_selected(self.c, self.mgr, [key], ack_amber=True, report_dir=self.d / "r")
        self.assertTrue(res[0]["ok"], res)
        self.assertEqual((res[0]["number"], library.get(self.c, key)["revision"]), ("MIQS100", 2))
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM numbering_ledger WHERE event='issued'").fetchone()[0], 1)

    def test_self_approval_refused_unless_site_allows(self):
        self.users()
        self.submit(self.mgr)
        key = approvals.pending(self.c, self.mgr2)[0]["key"]
        res = approvals.approve_selected(self.c, self.mgr, [key], ack_amber=True)
        self.assertFalse(res[0]["ok"])
        self.assertIn("another Manager", res[0]["reason"])
        res = approvals.approve_selected(self.c, self.mgr2, [key], ack_amber=True, report_dir=self.d / "r")
        self.assertTrue(res[0]["ok"])
        self.submit(self.mgr, customer="Second")
        approvals.set_self_approval(self.c, self.admin, True)
        key2 = [p["key"] for p in approvals.pending(self.c, self.mgr)][0]
        self.assertTrue(approvals.approve_selected(self.c, self.mgr, [key2], ack_amber=True, report_dir=self.d / "r")[0]["ok"])

    def test_same_quotation_selected_twice_or_approved_twice_gets_one_number(self):
        self.users()
        j = self.submit(self.coord)
        key = library.key_of(j)
        res = approvals.approve_selected(self.c, self.mgr, [key, key], ack_amber=True, report_dir=self.d / "r")
        self.assertEqual(len(res), 1)
        again = approvals.approve_selected(self.c, self.mgr2, [key], ack_amber=True)
        self.assertFalse(again[0]["ok"])
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM numbering_ledger WHERE event='issued'").fetchone()[0], 1)


class ReturnForCorrection(Base):
    def test_return_needs_a_comment_reaches_the_preparer_and_can_be_resubmitted(self):
        self.users()
        j = self.submit(self.coord)
        key = library.key_of(j)
        with self.assertRaises(approvals.ApprovalError):
            approvals.return_for_correction(self.c, self.mgr, key, "  ")
        with self.assertRaises(accounts.PermissionDenied):
            approvals.return_for_correction(self.c, self.coord, key, "no rights")
        approvals.return_for_correction(self.c, self.mgr, key, "Delivery should be 4 weeks, not 2.")
        self.assertEqual(approvals.pending(self.c, self.mgr), [])
        mine = approvals.my_returned(self.c, self.coord)
        self.assertEqual([m["decision_comment"] for m in mine], ["Delivery should be 4 weeks, not 2."])
        self.assertEqual(self.c.execute("SELECT number FROM quote_library").fetchone()[0], "")      # no number was used
        j["meta"]["delivery"] = "4 WEEKS"
        with mock.patch.object(finish, "problems", return_value=([], None)):
            approvals.submit(self.c, self.coord, j)
        self.assertEqual(len(approvals.pending(self.c, self.mgr)), 1)
        self.assertEqual(approvals.my_returned(self.c, self.coord), [])
        hist = approvals.audit_history(self.c, self.mgr, library.key_of(j))
        self.assertEqual([h["event"] for h in reversed(hist)], ["submitted", "returned", "submitted"])
        self.assertEqual(hist[1]["comment"], "Delivery should be 4 weeks, not 2.")


if __name__ == "__main__":
    unittest.main()
