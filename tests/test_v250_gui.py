"""V2.5.0 Phase 2 GUI: sign-in, permissions in the navigation, coordinator submit, manager dashboard (bulk approve / return), users page."""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tests.test_v231_gui import GuiCase  # noqa: E402
from tests.test_v250_numbering import fresh_job  # noqa: E402
from qm import accounts, approvals, library, paths  # noqa: E402


def fill_and_submit(values):
    """Replacement for FormWindow.wait(): type the values, press the OK button, return the result."""
    def wait(self):
        for k, v in values.items():
            kind, w, opts = self.f[k]
            if kind == "choice":
                w.set(next(l for val, l in opts if val == v))
            else:
                w.set(v)
        self._ok()
        r = self.result
        if self.winfo_exists():
            self.destroy()
        return r
    return wait


class AccountsGui(GuiCase):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(accounts, "PBKDF2_ITER", 1000)
        p.start()
        self.addCleanup(p.stop)

    def make_users(self):
        with self.ed.library_db() as db:
            accounts.create_user(db, "admin", "Ada Admin", "administrator", "AdminPass1")
            adm = accounts.authenticate(db, "admin", "AdminPass1")
            self.users = {"admin": adm}
            for u, n, r in (("mona", "Mona Manager", "manager"), ("cora", "Cora Coordinator", "coordinator")):
                accounts.create_user(db, u, n, r, "Passw0rd-" + u, acting=adm)
                self.users[u] = accounts.authenticate(db, u, "Passw0rd-" + u)

    def nav_visible(self, key):
        return bool(self.ed.nav[key].winfo_manager())

    def test_navigation_follows_the_role_and_legacy_mode_hides_account_pages(self):
        self.ed = self.editor()
        self.assertTrue(self.ed.can("release"))                              # no accounts yet: earlier single-user behaviour
        self.assertFalse(self.nav_visible("approvals") or self.nav_visible("users"))
        self.make_users()
        self.assertFalse(self.ed.can("release"))                             # accounts exist, nobody signed in
        for who, appr, usr in (("cora", False, False), ("mona", True, False), ("admin", True, True)):
            self.ed.set_user(self.users[who])
            self.root.update()
            self.assertEqual((self.nav_visible("approvals"), self.nav_visible("users")), (appr, usr), who)
        self.assertIn("Ada Admin", self.ed.user_text.get())

    def test_sign_in_dialog_rejects_wrong_password_and_accepts_the_right_one(self):
        import gui_login
        self.ed = self.editor()
        self.make_users()
        with self.ed.library_db() as db:
            w = gui_login.FormWindow(self.root, "Sign in", (("username", "User name", "text", None), ("password", "Password", "password", None)),
                                     lambda v: accounts.authenticate(db, v["username"], v["password"]), "Sign in")
            w.f["username"][1].set("cora"); w.f["password"][1].set("nope")
            w._ok()
            self.assertIn("not correct", w.err.get())
            self.assertTrue(w.winfo_exists())
            w.f["password"][1].set("Passw0rd-cora")
            w._ok()
            self.assertEqual(w.result["role"], "coordinator")

    def test_first_run_creates_the_administrator(self):
        import gui_login
        self.ed = self.editor()
        with self.ed.library_db() as db:
            with mock.patch.object(gui_login.FormWindow, "wait", fill_and_submit({"name": "Owner", "username": "owner", "password": "OwnerPass12", "again": "OwnerPass12"})):
                u = gui_login.first_run_admin(self.root, db)
            self.assertEqual((u["role"], u["display_name"]), ("administrator", "Owner"))
            self.assertTrue(accounts.enabled(db))

    def test_coordinator_submits_and_manager_bulk_approves_from_the_dashboard(self):
        self.ed = self.editor()
        self.make_users()
        ed = self.ed
        ed.set_user(self.users["cora"])
        for i, cust in enumerate(("Alpha Lab", "Beta Lab")):
            j = fresh_job()
            j["meta"].update({"customer": cust, "number": ""})
            ed.load(j, "test")
            self.assertTrue(ed.gen_page.submit())
        self.assertGreaterEqual(self.mocks["showinfo"].call_count, 2)
        # the coordinator can not release: the Generate and Save path offers submission only
        with ed.library_db() as db:
            with self.assertRaises(accounts.PermissionDenied):
                approvals.pending(db, ed.user)
        ed.set_user(self.users["mona"])
        ed.show_approvals()
        self.root.update()
        page = ed.approvals_page
        self.assertEqual(len(page.rows), 2)
        self.assertEqual({r["prepared_by"] for r in page.rows}, {"Cora Coordinator"})
        page.tree.selection_set(page.tree.get_children()[:1])
        self.root.update()
        self.assertIn("Customer:", page.preview.get("1.0", "end"))
        page.select_all()
        page.ack.set(True)
        with mock.patch("tkinter.simpledialog.askstring", return_value="MIQS00099") as ask:     # first approval: the sequence's starting point is asked once
            page.approve()
        self.assertEqual(ask.call_count, 1)
        with ed.library_db() as db:
            nums = sorted(r[0] for r in db.execute("SELECT number FROM quote_library WHERE submit_state='approved'"))
        self.assertEqual(len(nums), 2)
        self.assertEqual(nums, ["MIQS100", "MIQS101"])
        self.assertEqual(len(page.rows), 0)

    def test_amber_needs_acknowledgement_in_the_dashboard(self):
        self.ed = self.editor()
        self.make_users()
        ed = self.ed
        j = fresh_job()
        j["meta"].update({"customer": "Gamma Lab", "number": ""})
        with ed.library_db() as db:
            library.set_baseline(db, "MIQS00099")
            approvals.submit(db, self.users["cora"], j)
        ed.set_user(self.users["mona"])
        ed.show_approvals()
        page = ed.approvals_page
        page.select_all()
        page.ack.set(False)
        page.approve()
        with ed.library_db() as db:
            self.assertEqual(library.count(db)["final"], 0)
        self.assertTrue(any(c[0] == "showwarning" for c in self.msgs))

    def test_return_with_comment_from_the_dashboard(self):
        import gui_login
        self.ed = self.editor()
        self.make_users()
        ed = self.ed
        j = fresh_job()
        j["meta"].update({"customer": "Delta Lab", "number": ""})
        with ed.library_db() as db:
            approvals.submit(db, self.users["cora"], j)
        ed.set_user(self.users["mona"])
        ed.show_approvals()
        page = ed.approvals_page
        page.select_all()
        with mock.patch.object(gui_login.FormWindow, "wait", fill_and_submit({"comment": "Please add freight."})):
            page.return_selected()
        with ed.library_db() as db:
            self.assertEqual(library.get(db, library.key_of(j))["decision_comment"], "Please add freight.")
        ed.set_user(self.users["cora"])
        ed.show_saved()
        self.root.update()
        self.assertIn("Returned", ed.saved_page.tree.item(ed.saved_page.tree.get_children()[0], "values")[6])

    def test_users_page_adds_a_user(self):
        import gui_login
        self.ed = self.editor()
        self.make_users()
        ed = self.ed
        ed.set_user(self.users["admin"])
        ed.show_users()
        with mock.patch.object(gui_login.FormWindow, "wait", fill_and_submit({"name": "Sam Engineer", "username": "sam", "role": "sales_engineer", "password": "SamPassw0rd", "again": "SamPassw0rd"})):
            ed.users_page.add_user()
        self.assertIn("sam", [u["username"] for u in ed.users_page.rows])
        with ed.library_db() as db:
            self.assertTrue(accounts.authenticate(db, "sam", "SamPassw0rd")["must_change"])


if __name__ == "__main__":
    unittest.main()


class DropDowns(GuiCase):
    def test_totals_and_first_column_heading_are_drop_downs_that_reach_the_document(self):
        from tkinter import ttk
        from qm import docmeta
        self.ed = self.editor()
        for key, vals in (("rfq_header", ("RFQ NO.", "ITEM")), ("totals_mode", ("summary", "vat note"))):
            w = self.ed.meta[key]
            self.assertIsInstance(w.combo, ttk.Combobox)
            self.assertEqual(tuple(w.combo.cget("values")), vals)
            self.assertEqual(str(w.combo.cget("state")), "readonly")
        self.ed.put(self.ed.meta["totals_mode"], "vat note")
        self.ed.put(self.ed.meta["rfq_header"], "ITEM")
        self.assertEqual(self.ed.get(self.ed.meta["totals_mode"]), "vat note")
        self.assertEqual(docmeta.totals_mode({"totals_mode": "vat note"}), "vat_note")
        self.assertEqual(docmeta.header_label({"rfq_header": "ITEM"}), "ITEM")
