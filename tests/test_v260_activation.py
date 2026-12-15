"""QuoteMaster 2.6.0 - staged private-data activation. SYNTHETIC data only: the Tally-style workbooks come from tools/make_tally_synthetic.py
and the quotations are generated here. No MILAB record is read or written."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from qm import accounts, activate, activation as A, customers as C, db as qdb, maintenance, paths, privpack  # noqa: E402
from tests.test_v260_history import make_quote  # noqa: E402

_SYN = {}


def synthetic_dir():
    if "d" not in _SYN:
        d = Path(tempfile.mkdtemp(prefix="qm_syn_"))
        subprocess.run([sys.executable, str(ROOT / "tools" / "make_tally_synthetic.py"), str(d), "--scale", "0.02"], check=True, capture_output=True)
        _SYN["d"] = d
    return _SYN["d"]


def tearDownModule():
    if "d" in _SYN:
        shutil.rmtree(_SYN.pop("d"), ignore_errors=True)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="qm_act_t_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = self.tmp / "home"
        self._env = os.environ.get("QUOTEMASTER_HOME")
        os.environ["QUOTEMASTER_HOME"] = str(self.home)
        self.addCleanup(self._restore_env)
        self.live = paths.db_path()
        paths.data_dir()
        c = qdb.connect(self.live)
        qdb.migrate(c)
        c.close()

    def _restore_env(self):
        if self._env is None:
            os.environ.pop("QUOTEMASTER_HOME", None)
        else:
            os.environ["QUOTEMASTER_HOME"] = self._env

    def db(self):
        return qdb.connect(self.live)

    def files(self, with_quotes=True, undated_stock=False):
        s = synthetic_dir()
        out = [(s / "SYN_Customer_List.xlsx", "business"), (s / "SYN_Item_Wise_Sales_Data.xlsx", "business")]
        if undated_stock:
            shutil.copy(s / "SYN_Stock_List_Oct2026.xlsx", self.tmp / "SYN_Stock_List.xlsx")
            out.append((self.tmp / "SYN_Stock_List.xlsx", "business"))
        else:
            out.append((s / "SYN_Stock_List_Oct2026.xlsx", "business"))
        if with_quotes:
            out.append((make_quote(self.tmp / "MIQS90001_FINAL.docx"), "quotation"))
            out.append((make_quote(self.tmp / "MIQS90002_FINAL.docx", number="MIQS90002/26/AV", customer="OTHER TEST LAB", rows=[
                ("1", "EA", "5", ["BEAKER 250 ML", "PYREX | Pack: each", ""], "1000/250", "12.00", "60.00")]), "quotation"))
        return out

    def package(self, name="p.qmdata", **kw):
        return privpack.build_package(self.files(**kw), self.tmp / name)

    def snap_confirm(self, pkg):
        pv = A.preview(pkg)
        return {"currency": "AED", "snapshots": {r["file"]: (r["asof"] or "2026-10-30") for r in pv["business"] if r.get("needs_snapshot_date")}}


def zip_with(path, members, manifest_files=None, manifest_extra=None):
    """Hand-built package so tests can make deliberately bad ones."""
    import hashlib
    man = {"format": privpack.FORMAT, "built_at": "2026-12-01", "files": manifest_files if manifest_files is not None else []}
    man.update(manifest_extra or {})
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for arc, data in members:
            z.writestr(arc, data)
            if manifest_files is None:
                role = arc.split("/")[0]
                man["files"].append({"arc": arc, "role": role, "name": arc, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()})
        z.writestr("MANIFEST.json", json.dumps(man))
    return path


class Populates(Base):
    def test_fresh_database_gets_a_populated_customer_picker_that_survives_restart(self):
        pkg = self.package()
        r = A.run(pkg, self.snap_confirm(pkg))
        self.assertGreater(r["customer_count"], 0)
        self.assertEqual(r["customer_count"], r["persisted_customers"])
        self.assertIsNotNone(r["backup"])
        self.assertEqual(r["summary"]["historical_quotations"], 2)
        c = self.db()                                                       # "restart": a brand-new connection reads the picker
        try:
            hits = C.search(c, "")
            self.assertEqual(len(hits), r["customer_count"])
            self.assertTrue(any(x["customer_type"] == "existing" for x in hits))
            self.assertGreater(c.execute("SELECT COUNT(*) FROM hist_quotes").fetchone()[0], 0)
        finally:
            c.close()
        self.assertEqual(A.recover(self.live), None)                         # nothing left to recover

    def test_repeat_is_a_noop_no_duplicate_documents_or_batches(self):
        pkg = self.package()
        conf = self.snap_confirm(pkg)
        A.run(pkg, conf)
        c = self.db()
        n1 = [c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("hist_documents", "hist_batches", "hist_quotes", "customers", "invoice_history", "import_batches")]
        c.close()
        r2 = A.run(pkg, conf)
        c = self.db()
        n2 = [c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("hist_documents", "hist_batches", "hist_quotes", "customers", "invoice_history", "import_batches")]
        c.close()
        self.assertEqual(n1, n2)
        self.assertEqual(r2["new_documents"], 0)
        self.assertTrue(all(b["status"] == "already_imported" for b in r2["business"]))


class Preserves(Base):
    def test_populated_database_manual_contacts_users_and_numbering_survive(self):
        c = self.db()
        accounts.create_user(c, "boss", "The Boss", "administrator", "correct-horse-1")
        admin = accounts.public(c.execute("SELECT * FROM users WHERE username='boss'").fetchone())
        accounts.create_user(c, "mgr", "Mgr", "manager", "correct-horse-2", acting=admin)
        cid = C.add(c, "My Manual Customer LLC", phone="123", email="x@example.com")
        C.add_contact(c, cid, "Mr. Hand Typed", role="Buyer")
        # a Tally customer with the same name but a blank phone: only blanks may be filled, nothing typed may change
        users_before = [tuple(r) for r in c.execute("SELECT * FROM users")]
        ledger_before = c.execute("SELECT COUNT(*) FROM numbering_ledger").fetchone()[0]
        c.close()
        pkg = self.package()
        r = A.run(pkg, self.snap_confirm(pkg), user=admin)
        c = self.db()
        try:
            self.assertEqual([tuple(x) for x in c.execute("SELECT * FROM users")], users_before)          # accounts never reset
            self.assertEqual(c.execute("SELECT COUNT(*) FROM numbering_ledger").fetchone()[0], ledger_before)
            self.assertEqual(c.execute("SELECT phone FROM customers WHERE id=?", (cid,)).fetchone()[0], "123")
            self.assertEqual(C.contacts(c, cid)[0]["name"], "Mr. Hand Typed")
        finally:
            c.close()
        self.assertGreater(r["customer_count"], 1)

    def test_import_issues_zero_miqs_numbers(self):
        c = self.db()
        before = c.execute("SELECT COUNT(*) FROM numbering_ledger").fetchone()[0]
        c.close()
        pkg = self.package()
        A.run(pkg, self.snap_confirm(pkg))
        c = self.db()
        self.assertEqual(c.execute("SELECT COUNT(*) FROM numbering_ledger").fetchone()[0], before)
        c.close()


class Permission(Base):
    def test_only_administrator_when_accounts_are_on(self):
        c = self.db()
        accounts.create_user(c, "boss", "The Boss", "administrator", "correct-horse-1")
        adm = accounts.public(c.execute("SELECT * FROM users WHERE username='boss'").fetchone())
        accounts.create_user(c, "mgr", "Mgr", "manager", "correct-horse-2", acting=adm)
        mgr = accounts.public(c.execute("SELECT * FROM users WHERE username='mgr'").fetchone())
        c.close()
        pkg = self.package()
        conf = self.snap_confirm(pkg)
        for who in (None, mgr):
            with self.assertRaises(accounts.PermissionDenied):
                A.run(pkg, conf, user=who)
        c = self.db()
        self.assertEqual(c.execute("SELECT COUNT(*) FROM customers").fetchone()[0], 0)       # refused before anything happened
        c.close()
        self.assertGreater(A.run(pkg, conf, user=adm)["customer_count"], 0)


class Confirmation(Base):
    def test_currency_and_dates_are_never_assumed(self):
        pkg = self.package(undated_stock=True)
        pv = A.preview(pkg)
        need = [r for r in pv["business"] if r.get("needs_snapshot_date") and r["asof"] is None]
        self.assertTrue(need, "a snapshot without a date in its name must be flagged")
        with self.assertRaises(A.ActivationError):
            A.run(pkg, {"snapshots": {}})                                   # no currency
        with self.assertRaises(A.ActivationError):
            A.run(pkg, {"currency": "ZZZ", "snapshots": {}})
        with self.assertRaises(A.ActivationError):
            A.run(pkg, {"currency": "AED", "snapshots": {}})                # undated snapshot not confirmed
        for bad in ("not-a-date", (date.today() + timedelta(days=3)).isoformat(), "2001-01-01"):
            with self.assertRaises(A.ActivationError):
                A.run(pkg, {"currency": "AED", "snapshots": {need[0]["file"]: bad}})
        c = self.db()
        self.assertEqual(c.execute("SELECT COUNT(*) FROM customers").fetchone()[0], 0)
        c.close()

    def test_confirmed_date_is_the_one_stored(self):
        pkg = self.package(undated_stock=True)
        conf = self.snap_confirm(pkg)
        need = [r for r in A.preview(pkg)["business"] if r.get("needs_snapshot_date") and r["asof"] is None][0]
        conf["snapshots"][need["file"]] = "2026-11-19"
        A.run(pkg, conf)
        c = self.db()
        try:
            self.assertTrue(c.execute("SELECT 1 FROM import_batches WHERE snapshot_asof='2026-11-19'").fetchone())
        finally:
            c.close()


class Hostile(Base):
    def refuses(self, pkg, **kw):
        with self.assertRaises(A.ActivationError) as cm:
            A.inspect(pkg, **kw)
        c = self.db()
        self.assertEqual(c.execute("SELECT COUNT(*) FROM customers").fetchone()[0], 0)
        c.close()
        return str(cm.exception)

    def test_unsafe_paths_links_and_extra_content(self):
        good = (b"PK\x03\x04" + b"0" * 30)
        for arc in ("business/../evil.xlsx", "/abs/x.xlsx", "business\\..\\x.xlsx", "C:/x.xlsx", "business/a/b/c/d.xlsx"):
            self.refuses(zip_with(self.tmp / "u.qmdata", [(arc, good)]))
        self.assertIn("not in its manifest", self.refuses(self._extra()))

    def _extra(self):
        import hashlib
        good = b"PK\x03\x04" + b"0" * 30
        return zip_with(self.tmp / "e.qmdata", [("business/a.xlsx", good), ("business/sneaky.xlsx", good)],
                        manifest_files=[{"arc": "business/a.xlsx", "role": "business", "name": "a", "size": len(good), "sha256": hashlib.sha256(good).hexdigest()}])

    def test_executables_wrong_magic_and_disallowed_types(self):
        self.refuses(zip_with(self.tmp / "m1.qmdata", [("business/a.xlsx", b"MZ\x90\x00" + b"0" * 40)]))
        self.refuses(zip_with(self.tmp / "m2.qmdata", [("business/a.exe", b"PK\x03\x04" + b"0" * 40)]))
        self.refuses(zip_with(self.tmp / "m3.qmdata", [("quotation/a.pdf", b"not a pdf")]))
        self.refuses(zip_with(self.tmp / "m4.qmdata", [("quotation/a.xlsx", b"PK\x03\x04" + b"0" * 40)]))       # xlsx is not a quotation type
        self.refuses(zip_with(self.tmp / "m5.qmdata", [("other/a.xlsx", b"PK\x03\x04" + b"0" * 40)]))

    def test_checksum_size_and_missing_member(self):
        pkg = self.package()
        bad = self.tmp / "bad.qmdata"
        with zipfile.ZipFile(pkg) as zi, zipfile.ZipFile(bad, "w") as zo:
            for n in zi.namelist():
                d = zi.read(n)
                zo.writestr(n, d[:-1] + bytes([d[-1] ^ 1]) if n.startswith("quotation") else d)
        self.assertIn("checksum", self.refuses(bad))
        notzip = self.tmp / "nz.qmdata"
        notzip.write_bytes(b"hello")
        self.refuses(notzip)

    def test_limits_size_count_and_ratio(self):
        pkg = self.package()
        self.assertIn("larger", self.refuses(pkg, limits={"max_package_bytes": 100}))
        self.refuses(pkg, limits={"max_members": 1})
        self.refuses(pkg, limits={"max_member_bytes": 100})
        self.refuses(pkg, limits={"max_total_bytes": 100})
        bomb = b"PK\x03\x04" + b"\x00" * (8 * 1024 * 1024)
        self.assertIn("compression", self.refuses(zip_with(self.tmp / "b.qmdata", [("business/z.xlsx", bomb)]), limits={"max_ratio": 20}))

    def test_symlink_and_encrypted_flags(self):
        p = self.tmp / "l.qmdata"
        with zipfile.ZipFile(p, "w") as z:
            zi = zipfile.ZipInfo("business/link.xlsx")
            zi.external_attr = (0o120777 << 16)
            z.writestr(zi, "target")
            z.writestr("MANIFEST.json", json.dumps({"format": privpack.FORMAT, "files": []}))
        self.assertIn("link", self.refuses(p))

    def test_activate_refuses_hostile_package_without_touching_the_database(self):
        p = zip_with(self.tmp / "h.qmdata", [("business/../../evil.xlsx", b"PK\x03\x04" + b"0" * 30)])
        before = self.live.read_bytes()
        with self.assertRaises(A.ActivationError):
            A.run(p, {"currency": "AED", "snapshots": {}})
        self.assertEqual(self.live.read_bytes(), before)
        self.assertFalse((self.home.parent / "evil.xlsx").exists())


class Recovery(Base):
    def test_cancel_leaves_live_unchanged_and_removes_new_originals(self):
        pkg = self.package()
        conf = self.snap_confirm(pkg)
        before = self.live.read_bytes()
        n = {"i": 0}

        def cancel():
            n["i"] += 1
            return n["i"] >= 2                                              # allow the import, cancel just before promotion
        with self.assertRaises(A.ActivationError):
            A.run(pkg, conf, cancel=cancel)
        self.assertEqual(self.live.read_bytes(), before)
        self.assertEqual(list((self.home / "history_sources").glob("*")) if (self.home / "history_sources").exists() else [], [])
        self.assertEqual(list((self.home / "activation").glob("staging-*.db")), [])
        self.assertIsNone(A.recover(self.live))
        A.run(pkg, conf)                                                    # and a fresh attempt still works
        c = self.db()
        self.assertGreater(c.execute("SELECT COUNT(*) FROM customers").fetchone()[0], 0)
        c.close()

    def test_failure_during_import_changes_nothing(self):
        from unittest import mock
        pkg = self.package()
        before = self.live.read_bytes()
        with mock.patch.object(A.hist_import, "import_paths", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                A.run(pkg, self.snap_confirm(pkg))
        self.assertEqual(self.live.read_bytes(), before)
        self.assertEqual(A._read_journal()["state"], "failed")

    def test_crash_right_after_promotion_rolls_forward_when_new_database_is_whole(self):
        from unittest import mock
        pkg = self.package()
        conf = self.snap_confirm(pkg)
        c = self.db()
        before = c.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
        c.close()
        real, n = A._marker, {"i": 0}

        def die_once(c, act_id):
            n["i"] += 1
            if n["i"] == 1:
                raise KeyboardInterrupt("simulated power cut right after the switch")
            return real(c, act_id)
        with mock.patch.object(A, "_marker", side_effect=die_once):
            with self.assertRaises(KeyboardInterrupt):
                A.run(pkg, conf)
        self.assertEqual(A._read_journal()["state"], "recovered")
        self.assertIn("completed", A._read_journal()["note"])
        self.assertTrue(list((self.home / "history_sources").glob("*")))              # originals kept: the new database references them
        c = self.db()
        self.assertGreater(c.execute("SELECT COUNT(*) FROM customers").fetchone()[0], before)
        c.close()

    def test_crash_before_the_switch_commits_leaves_the_old_database(self):
        before = self.live.read_bytes()
        # simulate: journal says promoting, but the staged copy never reached the live file
        A._write_journal({"id": "feedface0000", "state": "promoting", "backup": None, "new_originals": []})
        self.assertIn("exactly as it was", A.recover(self.live))
        self.assertEqual(self.live.read_bytes(), before)

    def test_crash_with_damaged_live_database_restores_the_pre_activation_backup(self):
        bk = maintenance.backup_now("pre-activation", self.live)
        c = self.db()
        C.add(c, "Kept In Backup")
        c.close()
        bk = maintenance.backup_now("pre-activation", self.live)
        self.live.write_bytes(b"this is not a database")
        A._write_journal({"id": "deadbeef0000", "state": "promoting", "backup": str(bk), "new_originals": []})
        self.assertIn("rolled back", A.recover(self.live))
        c = self.db()
        self.assertEqual([x["name"] for x in C.search(c, "")], ["Kept In Backup"])
        c.close()
        self.assertTrue(list(self.home.glob("*.damaged-*")))                           # the damaged file was kept as a safety copy, not destroyed

    def test_unfinished_staging_is_discarded_on_restart(self):
        stg = A._act_dir() / "staging-x.db"
        stg.write_bytes(b"partial")
        A._write_journal({"id": "x", "state": "staging", "staged": str(stg), "work": str(self.tmp / "nowork"), "new_originals": []})
        self.assertIn("discarded", A.recover(self.live))
        self.assertFalse(stg.exists())

    def test_live_change_during_staging_is_refused(self):
        pkg = self.package()
        conf = self.snap_confirm(pkg)
        real = A._run_import

        def sneaky(*a, **k):
            c = self.db()
            C.add(c, "Added by someone else while staging")
            c.close()
            return real(*a, **k)
        from unittest import mock
        with mock.patch.object(A, "_run_import", side_effect=sneaky):
            with self.assertRaises(A.ActivationError) as cm:
                A.run(pkg, conf)
        self.assertIn("changed while", str(cm.exception))
        c = self.db()
        self.assertEqual(c.execute("SELECT COUNT(*) FROM customers").fetchone()[0], 1)           # their change is intact, ours was not applied
        c.close()

    def test_pre_activation_backup_is_restorable(self):
        c = self.db()
        C.add(c, "Existing Customer")
        c.close()
        pkg = self.package()
        r = A.run(pkg, self.snap_confirm(pkg))
        maintenance.restore(r["backup"], self.live)
        c = self.db()
        self.assertEqual([x["name"] for x in C.search(c, "")], ["Existing Customer"])
        c.close()


class Originals(Base):
    def test_links_survive_moving_to_another_pc_and_restore(self):
        pkg = self.package()
        A.run(pkg, self.snap_confirm(pkg))
        c = self.db()
        paths_before = [r[0] for r in c.execute("SELECT path FROM hist_documents WHERE doc_state='unique' AND doc_class='quotation'")]
        c.close()
        self.assertTrue(paths_before and all(Path(p).is_file() for p in paths_before))
        # "another PC": copy the whole data folder somewhere else and start from there
        new_home = self.tmp / "other_pc" / "QM"
        shutil.copytree(self.home, new_home)
        shutil.rmtree(self.home)
        os.environ["QUOTEMASTER_HOME"] = str(new_home)
        c = qdb.connect(paths.db_path())
        try:
            self.assertFalse(Path(c.execute("SELECT path FROM hist_documents WHERE doc_class='quotation'").fetchone()[0]).exists())     # broken by the move
            rel = A.relink_originals(c)
            self.assertEqual(rel["relinked"], len(paths_before))
            self.assertEqual(A.verify_originals(c), {"checked": rel["checked"], "ok": rel["checked"], "missing": 0, "corrupt": 0})
            for (p,) in c.execute("SELECT path FROM hist_documents WHERE doc_class='quotation'"):
                self.assertTrue(Path(p).is_file())
                self.assertIn("other_pc", p)
        finally:
            c.close()

    def test_tampered_original_is_reported_not_relinked(self):
        pkg = self.package()
        A.run(pkg, self.snap_confirm(pkg))
        f = next((self.home / "history_sources").glob("*"))
        f.write_bytes(f.read_bytes() + b"tamper")
        c = self.db()
        try:
            self.assertEqual(A.verify_originals(c)["corrupt"], 1)
            self.assertEqual(A.relink_originals(c)["corrupt"], 1)
        finally:
            c.close()


class Ambiguous(Base):
    def test_possible_duplicates_are_queued_not_merged(self):
        pkg = self.package()
        c = self.db()
        C.add(c, "Synthetic Look-alike Trading LLC", trn="100000000000999")
        c.close()
        r = A.run(pkg, self.snap_confirm(pkg))
        self.assertIn("review_queue", r)
        c = self.db()
        try:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM customers WHERE name LIKE 'Synthetic Look-alike%'").fetchone()[0], 1)
        finally:
            c.close()


class Gui(Base):
    def setUp(self):
        super().setUp()
        try:
            import tkinter as tk
            self.root = tk.Tk()
        except Exception:
            self.skipTest("tkinter not available")
        self.addCleanup(self.root.destroy)

    def test_dialog_preview_confirm_and_activate_populates_picker(self):
        from unittest import mock
        import gui_intel
        pkg = self.package()
        shown = []
        with mock.patch.object(gui_intel.filedialog, "askopenfilename", return_value=str(pkg)), \
                mock.patch.object(gui_intel.messagebox, "showinfo", side_effect=lambda *a, **k: shown.append(("info", a))), \
                mock.patch.object(gui_intel.messagebox, "showerror", side_effect=lambda *a, **k: shown.append(("error", a))):
            win = gui_intel.activate_dialog(self.root)
            q = win.qm
            c = self.db()
            self.assertEqual(c.execute("SELECT COUNT(*) FROM customers").fetchone()[0], 0)        # preview wrote nothing
            c.close()
            q["go"]()                                                                              # not confirmed yet
            self.assertEqual(shown[-1][0], "info")
            c = self.db()
            self.assertEqual(c.execute("SELECT COUNT(*) FROM customers").fetchone()[0], 0)
            c.close()
            q["confirmed"].set(True)
            q["go"]()                                                                              # confirmed but no currency chosen
            self.assertEqual(shown[-1][0], "error")
            self.assertIn("currency", shown[-1][1][1].lower())
            q["currency"].set("AED")
            for k, v in q["dates"].items():
                if not v.get():
                    v.set("2026-10-30")
            q["go"]()
        self.assertEqual(shown[-1][0], "info", shown[-1])
        self.assertIn("Customers now in the Customer Master", shown[-1][1][1])
        c = self.db()
        self.assertGreater(c.execute("SELECT COUNT(*) FROM customers").fetchone()[0], 0)
        c.close()




class SavedQuotesArchive(Base):
    """Saved Quotes shows imported historical quotations next to editable jobs, clearly labelled, and the History shortcut leads to the history tab."""
    def setUp(self):
        super().setUp()
        try:
            import tkinter as tk
            self.root = tk.Tk()
        except Exception:
            self.skipTest("tkinter not available")
        self.addCleanup(self.root.destroy)

    def test_archived_rows_are_labelled_and_history_shortcut_works(self):
        from unittest import mock
        import editor
        from tkinter import messagebox
        pkg = self.package()
        A.run(pkg, self.snap_confirm(pkg))
        with mock.patch.object(messagebox, "showinfo"), mock.patch.object(messagebox, "askyesno", return_value=True):
            ed = editor.Editor(self.root)
            ed.show_saved()
            self.root.update()
            sp = ed.saved_page
            kinds = [sp.tree.set(i, "kind") for i in sp.tree.get_children()]
            self.assertEqual(kinds.count("ARCHIVED document"), 2)
            self.assertNotIn("Editable job", kinds)
            self.assertIn("2 archived document(s)", sp.count.get())
            sp.src.set("jobs")
            sp.search()
            self.assertEqual(len(sp.tree.get_children()), 0)                    # the filter really separates the two kinds
            sp.src.set("all")
            sp.q.var.set("OTHER TEST LAB")
            sp.search()
            self.assertEqual(len(sp.tree.get_children()), 1)
            row = sp.tree.get_children()[0]
            sp.tree.selection_set(row)
            shown = []
            with mock.patch.object(ed, "display", side_effect=lambda t, x: shown.append(x)):
                sp.view()
            self.assertIn("ARCHIVED DOCUMENT", shown[0])
            ed.show_history()                                                   # visible shortcut
            self.root.update()
            self.assertEqual(ed.page, "intel")
            nb = ed.intel_page.nb
            self.assertEqual(nb.tab(nb.select(), "text"), "Quotation History")
            self.assertIn("history", ed.nav)




class AfterActivation(Base):
    """What a user can do on first use once the package is activated (synthetic quotations, real code paths)."""
    def setUp(self):
        super().setUp()
        pkg = self.package()
        self.res = A.run(pkg, self.snap_confirm(pkg))
        self.c = self.db()
        self.addCleanup(self.c.close)

    def test_every_catalogue_code_in_the_imported_quotations_can_be_looked_up(self):
        from qm import intel
        codes = [r[0] for r in self.c.execute("SELECT DISTINCT catalogue FROM hist_lines WHERE catalogue IS NOT NULL AND catalogue<>''")]
        self.assertGreaterEqual(len(codes), 3)
        for code in codes:
            r = intel.product_intel(self.c, code)
            self.assertTrue(r["quoted"] or r["exact"], "no history for %s" % code)
        self.assertTrue(intel.product_intel(self.c, "1516-08d")["quoted"])                  # punctuation / case do not matter
        self.assertFalse(intel.product_intel(self.c, "NO-SUCH-CODE-1")["quoted"])         # an unknown code is reported, not guessed

    def test_customer_history_rfq_match_and_original_file_retrieval(self):
        from qm import intel
        c360 = intel.customer_360(self.c, "TEST LAB LLC")
        self.assertTrue(c360)
        m = intel.match_rfq(self.c, [{"no": "1", "catalogue": "1516/08D", "description": "BOTTLE 500 ML", "qty": "2", "uom": "EA"}], customer="TEST LAB LLC")
        self.assertTrue(m[0]["exact"])
        self.assertTrue(m[0]["needs_confirmation"])                                          # nothing is applied automatically
        qid = self.c.execute("SELECT id FROM hist_quotes WHERE quote_no='MIQS90001'").fetchone()[0]
        d = intel.quote_detail(self.c, qid)
        self.assertTrue(Path(d["quote"]["docpath"]).is_file())                               # the original document can be retrieved
        self.assertTrue(Path(d["quote"]["docpath"]).read_bytes().startswith(b"PK"))

    def test_quote_from_history_issues_no_number_and_amendment_preview_changes_nothing(self):
        from qm import amend, intel
        qid = self.c.execute("SELECT id FROM hist_quotes WHERE quote_no='MIQS90001'").fetchone()[0]
        n0 = self.c.execute("SELECT COUNT(*) FROM numbering_ledger").fetchone()[0]
        job = intel.job_from_hist(self.c, qid, "duplicate", today="2026-12-14")
        self.assertFalse(job["meta"].get("number"))
        job["workflow"]["state"] = "APPROVED"
        before = json.dumps(job, sort_keys=True)
        p = amend.Session(self.c, "k").preview(job, "Change item 2 price to AED 450")
        self.assertTrue(p["material"])
        self.assertEqual(json.dumps(job, sort_keys=True), before)                            # preview is read-only
        new, p, inv = amend.Session(self.c, "k2").apply(job, "Change item 2 price to 450", confirmed=True)
        self.assertTrue(inv)
        self.assertEqual(new["workflow"]["state"], "DRAFT")                                  # approval invalidated by a material change
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM numbering_ledger").fetchone()[0], n0)

    def test_business_intelligence_tabs_exist(self):
        try:
            import tkinter  # noqa: F401
        except ImportError:
            self.skipTest("tkinter not available")
        import gui_intel
        src = Path(gui_intel.__file__).read_text(encoding="utf-8")
        for tab in ("Product Intelligence", "Customer 360", "Quotation History", "Amend by instruction", "Knowledge Inbox", "Update Business Database", "Private data and backup"):
            self.assertIn('"%s"' % tab, src)


if __name__ == "__main__":
    unittest.main()
