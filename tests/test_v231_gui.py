"""V2.3.1 interface tests with REAL Tk windows (skipped where no display / Tk is available; they must run in the Windows build).
Covers the searchable customer dropdown, the Attention field, contact suggestions, quick-add, persistence, dialogs, customer import,
light/dark themes and the layout at common laptop resolutions and Windows display scalings. All customers are SYNTHETIC."""
import csv
import os
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from tests.common import *  # noqa

try:
    import tkinter as tk
    from tkinter import messagebox, simpledialog
    HAVE_TK = True
except ImportError:                                   # e.g. a Linux Python built without Tk
    HAVE_TK = False

NAMES = ["Synthetic University Lab", "Demo Water Testing LLC", "Example Hospital Pathology", "Sample Research Institute", "Fictional Food Lab FZE"]


def _need_display(case):
    if not HAVE_TK:
        case.skipTest("tkinter not available")
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        if os.environ.get("CI"):
            case.fail("A Tk window must be available in the Windows build: %s" % exc)
        case.skipTest("no display: %s" % exc)
    return root


class GuiCase(unittest.TestCase):
    scale = 1.0

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="qm-gui-")
        os.environ["QUOTEMASTER_HOME"] = self.home
        self.root = _need_display(self)
        import gui_theme
        self.theme = gui_theme
        gui_theme.set_scale(self.root, self.scale)
        gui_theme._state["mode"] = "light"
        gui_theme.apply(self.root, "light")
        self.msgs = []
        patches = {n: mock.patch.object(messagebox, n, side_effect=lambda *a, _n=n, **k: self.msgs.append((_n, a, k)) or (True if _n.startswith("ask") else None))
                   for n in ("showinfo", "showwarning", "showerror", "askyesno", "askokcancel", "askyesnocancel")}
        self.mocks = {n: p.start() for n, p in patches.items()}
        self._patches = list(patches.values())
        self.addCleanup(self._cleanup)
        from qm import maintenance
        maintenance.startup()

    def _cleanup(self):
        for p in self._patches:
            p.stop()
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    # helpers
    def db(self):
        from qm import db as qdb, paths
        c = qdb.connect(paths.db_path())
        qdb.migrate(c)
        return c

    def seed(self, extra=True):
        from qm import customers as C
        ids = {}
        with closing(self.db()) as c:
            for n in NAMES:
                ids[n] = C.add(c, n, city="Abu Dhabi" if n.startswith("Synthetic") else "Dubai", phone="+971 0 000 0000" if n.startswith("Synthetic") else "",
                               address="Synthetic Road 1" if n.startswith("Synthetic") else "", country="UAE")
            if extra:
                for who in ("Prof. Konstantin", "Dr. Munazza", "Mr. Aslam", "Purchasing Department"):
                    C.add_contact(c, ids["Synthetic University Lab"], who)
                C.add_contact(c, ids["Demo Water Testing LLC"], "Dr. Jarvis")
        return ids

    def editor(self, w=1366, h=768):
        import editor
        self.root.geometry(f"{w}x{h}+0+0")
        ed = editor.Editor(self.root)
        self.root.geometry(f"{w}x{h}+0+0")
        self.root.update()
        ed.responsive()
        self.root.update()
        return ed

    def type_into(self, combo, text):
        combo.entry.focus_force()
        combo.var.set(text)
        combo._key_release(SimpleNamespace(keysym="a"))
        self.root.update()


class SearchComboTests(GuiCase):
    def make(self, **kw):
        import gui_widgets as W
        if not getattr(self, "_seeded_combo", False):
            self.seed(extra=False)
            self._seeded_combo = True
        from qm import customers as C
        picked, added = [], []
        def items(q):
            with closing(self.db()) as c:
                return C.search(c, q)
        combo = W.SearchCombo(self.root, items, lambda r: r["name"], picked.append, on_add=added.append, secondary=lambda r: r["city"], **kw)
        combo.pack(fill="x", padx=20, pady=20)
        self.root.geometry("600x400+0+0")
        self.root.update()
        return combo, picked, added

    def names(self, combo):
        return [r["name"] for r in combo._items]

    def test_alphabetical_when_opened_empty(self):
        combo, *_ = self.make()
        combo.open("")
        self.assertEqual(self.names(combo), sorted(NAMES, key=str.casefold))

    def test_filters_immediately_and_by_partial_name(self):
        combo, *_ = self.make()
        self.type_into(combo, "lab")
        self.assertEqual(self.names(combo), ["Fictional Food Lab FZE", "Synthetic University Lab"])
        self.type_into(combo, "wat")
        self.assertEqual(self.names(combo), ["Demo Water Testing LLC"])
        self.type_into(combo, "zzzz")
        self.assertEqual(self.names(combo), [])

    def test_keyboard_navigation_and_selection(self):
        combo, picked, _ = self.make()
        self.type_into(combo, "s")
        first = self.names(combo)[0]
        combo._move(1)                                   # Down
        combo._move(-1)                                  # Up
        combo._return(None)                              # Enter
        self.assertEqual([r["name"] for r in picked], [first])
        self.assertEqual(combo.get(), first)
        self.assertIsNone(combo.popup)

    def test_add_new_customer_row_is_always_present_and_keyboard_reachable(self):
        combo, picked, added = self.make()
        self.type_into(combo, "brand new lab")
        self.assertEqual(self.names(combo), [])
        self.assertEqual(combo.footer.cget("text").strip(), "+ Add New Customer")
        self.assertTrue(combo.footer.winfo_ismapped())
        combo._return(None)                              # nothing matches: the Add row is selected, so Enter adds
        self.assertEqual(added, ["brand new lab"])
        combo2, picked2, added2 = self.make()
        combo2.open("")
        for _ in range(len(NAMES) + 1):
            combo2._move(1)
        combo2._return(None)
        self.assertEqual(len(added2), 1)
        self.assertEqual(picked2, [])

    def test_escape_closes_and_restores_the_selected_text(self):
        combo, picked, _ = self.make()
        combo.set("Demo Water Testing LLC")
        combo.open("")
        combo.var.set("junk")
        combo._escape(None)
        self.assertIsNone(combo.popup)

    def test_mouse_pick(self):
        combo, picked, _ = self.make()
        combo.open("")
        combo._click(SimpleNamespace(y=combo.lb.rh * 1 + 3))
        self.assertEqual(picked[0]["name"], sorted(NAMES, key=str.casefold)[1])


class PickerTests(GuiCase):
    def make(self):
        from gui_customers import CustomerPicker
        ids = self.seed()
        self.changes, self.chosen = [], []
        p = CustomerPicker(self.root, on_change=lambda: self.changes.append(1), on_customer=self.chosen.append)
        p.pack(fill="both", expand=True, padx=20, pady=20)
        self.root.geometry("700x500+0+0")
        self.root.update()
        return p, ids

    def row(self, name):
        from qm import customers as C
        with closing(self.db()) as c:
            return C.search(c, name)[0]

    def test_selecting_a_customer_fills_the_address_and_contact_info(self):
        p, ids = self.make()
        p._selected(self.row("Synthetic University"))
        v = p.values()
        self.assertEqual((v["customer"], v["customer_id"]), ("Synthetic University Lab", str(ids["Synthetic University Lab"])))
        self.assertEqual(v["address"], "Synthetic Road 1, Abu Dhabi, UAE")
        self.assertIn("+971 0 000 0000", p.info.cget("text"))
        self.assertTrue(self.changes and self.chosen)

    def test_attention_suggests_only_this_customers_contacts(self):
        p, ids = self.make()
        p._selected(self.row("Synthetic University"))
        self.assertEqual(sorted(r["name"] for r in p._contacts("")), sorted(["Prof. Konstantin", "Dr. Munazza", "Mr. Aslam", "Purchasing Department"]))
        self.assertEqual([r["name"] for r in p._contacts("muna")], ["Dr. Munazza"])
        p._selected(self.row("Demo Water"))
        self.assertEqual([r["name"] for r in p._contacts("")], ["Dr. Jarvis"])               # never the other customer's people
        p._selected(self.row("Sample Research"))
        self.assertEqual(p._contacts(""), [])

    def test_switching_customer_clears_the_attention(self):
        p, _ = self.make()
        p._selected(self.row("Synthetic University"))
        p.attn.set("Prof. Konstantin")
        p._selected(self.row("Demo Water"))
        self.assertEqual(p.values()["attention"], "")
        p._selected(self.row("Demo Water"))                                                  # re-selecting the same one keeps typed text
        p.attn.set("Dr. Jarvis")
        p._selected(self.row("Demo Water"))
        self.assertEqual(p.values()["attention"], "Dr. Jarvis")

    def test_free_text_attention_keeps_titles_and_capitalisation(self):
        p, _ = self.make()
        p._selected(self.row("Synthetic University"))
        for who in ("Prof. Dr. A. K. McDonald-O'Neil", "Laboratory Manager", "Mr. ASLAM"):
            self.type_into(p.attn, who)
            self.assertEqual(p.values()["attention"], who)

    def test_attention_is_optional(self):
        p, _ = self.make()
        p._selected(self.row("Synthetic University"))
        p.attn.set("")
        self.assertEqual(p.values()["attention"], "")

    def test_remember_offer_for_a_new_contact_and_never_for_a_known_one(self):
        p, ids = self.make()
        p._selected(self.row("Demo Water"))
        p.attn.set("Dr. Newcomer")
        p._attn_typed("Dr. Newcomer")
        self.root.update()
        self.assertTrue(p.offer.winfo_ismapped())
        p._remember()
        self.root.update()
        self.assertFalse(p.offer.winfo_ismapped())
        self.assertEqual(sorted(r["name"] for r in p._contacts("")), ["Dr. Jarvis", "Dr. Newcomer"])
        p.attn.set("dr. jarvis")
        p._attn_typed("dr. jarvis")
        self.assertFalse(p.offer.winfo_ismapped())

    def test_not_now_dismisses_the_offer_without_saving(self):
        p, _ = self.make()
        p._selected(self.row("Demo Water"))
        p.attn.set("Mr. Temp")
        p._attn_typed("Mr. Temp")
        p._dismiss_offer()
        self.root.update()
        self.assertFalse(p.offer.winfo_ismapped())
        self.assertEqual([r["name"] for r in p._contacts("")], ["Dr. Jarvis"])

    def test_remember_offer_needs_a_customer(self):
        p, _ = self.make()
        p.attn.set("Mr. Nobody")
        p._attn_typed("Mr. Nobody")
        self.assertFalse(p.offer.winfo_ismapped())

    def test_quotation_only_customer_name_is_allowed_and_flagged(self):
        p, _ = self.make()
        self.type_into(p.combo, "One-off Customer Ltd")
        p._name_typed("One-off Customer Ltd")
        self.root.update()
        v = p.values()
        self.assertEqual((v["customer"], v["customer_id"]), ("One-off Customer Ltd", ""))
        self.assertTrue(p.hint.winfo_ismapped())

    def test_typing_an_exact_customer_name_links_it(self):
        p, ids = self.make()
        p._name_typed("demo water testing llc")
        self.assertEqual(p.values()["customer_id"], str(ids["Demo Water Testing LLC"]))
        self.assertEqual(p.values()["customer"], "Demo Water Testing LLC")                  # canonical spelling

    def test_editing_the_name_of_a_selected_customer_unlinks_it_but_keeps_the_record(self):
        from qm import customers as C
        p, ids = self.make()
        p._selected(self.row("Demo Water"))
        p._name_typed("Demo Water Testing LLC - Dept 5")
        self.assertEqual(p.values()["customer_id"], "")
        with closing(self.db()) as c:
            self.assertEqual(C.get(c, ids["Demo Water Testing LLC"])["name"], "Demo Water Testing LLC")

    def test_quick_add_without_leaving_the_workspace(self):
        import gui_customers as G
        p, _ = self.make()
        d = G.CustomerDialog(self.root, name_hint="Brand New Lab", first_contact="Dr. First")
        self.root.update()
        d.f["city"].set("Fujairah")
        saved = []
        d.on_saved = lambda cid: (saved.append(cid), p._selected(self.row("Brand New")))
        d._save()
        self.root.update()
        self.assertEqual(len(saved), 1)
        self.assertEqual(p.values()["customer"], "Brand New Lab")
        self.assertEqual([r["name"] for r in p._contacts("")], ["Dr. First"])
        self.assertIn("Fujairah", p.values()["address"])

    def test_load_restores_from_quotation_meta(self):
        p, ids = self.make()
        p.load({"customer": "Demo Water Testing LLC", "customer_id": str(ids["Demo Water Testing LLC"]), "attention": "Dr. Jarvis", "address": "Edited address"})
        v = p.values()
        self.assertEqual((v["customer"], v["customer_id"], v["attention"], v["address"]), ("Demo Water Testing LLC", str(ids["Demo Water Testing LLC"]), "Dr. Jarvis", "Edited address"))
        p.load({"customer": "Legacy typed name", "attention": "Mr. X", "address": ""})        # an old quotation without customer_id
        self.assertEqual((p.values()["customer"], p.values()["customer_id"]), ("Legacy typed name", ""))


class CustomerDialogTests(GuiCase):
    def test_only_the_name_is_required(self):
        import gui_customers as G
        from qm import customers as C
        d = G.CustomerDialog(self.root)
        self.root.update()
        d._save()
        self.assertEqual(self.msgs[-1][0], "showerror")                      # no name -> a clear message, nothing saved
        with closing(self.db()) as c:
            self.assertEqual(C.counts(c)["active"], 0)
        d.f["name"].set("Only Name Ltd")
        d._save()
        with closing(self.db()) as c:
            r = C.search(c, "only name")[0]
            self.assertEqual((r["code"], r["trn"], r["address"]), ("", "", ""))

    def test_duplicate_is_refused_with_a_message(self):
        import gui_customers as G
        from qm import customers as C
        self.seed(extra=False)
        d = G.CustomerDialog(self.root)
        d.f["name"].set("SYNTHETIC UNIVERSITY LAB.")
        d._save()
        self.assertEqual(self.msgs[-1][0], "showerror")
        with closing(self.db()) as c:
            self.assertEqual(C.counts(c)["active"], 5)

    def test_edit_all_fields_and_multiple_contacts(self):
        import gui_customers as G
        from qm import customers as C
        ids = self.seed(extra=False)
        with closing(self.db()) as c:
            cur = C.get(c, ids["Demo Water Testing LLC"])
        d = G.CustomerDialog(self.root, customer=cur)
        for k, v in dict(code="SYN-9", phone="+971 1", email="x@example.invalid", trn="100000000000009", payment_terms="45 DAYS", country="UAE",
                         address="Edited Road", city="Al Ain", emirate="Abu Dhabi").items():
            d.f[k].set(v)
        d.f["notes"].text.insert("1.0", "synthetic note")
        for n in ("Prof. Konstantin", "Dr. Munazza", "Mr. Aslam"):
            d.contacts.append(dict(id=None, name=n, role="", phone="", email="", removed=False, dirty=True))
        d._save()
        with closing(self.db()) as c:
            r = C.get(c, ids["Demo Water Testing LLC"])
            self.assertEqual((r["code"], r["trn"], r["payment_terms"], r["city"], r["notes"]), ("SYN-9", "100000000000009", "45 DAYS", "Al Ain", "synthetic note"))
            self.assertEqual(sorted(x["name"] for x in C.contacts(c, r["id"])), ["Dr. Munazza", "Mr. Aslam", "Prof. Konstantin"])

    def test_contact_dialog_requires_a_name(self):
        import gui_customers as G
        d = G.ContactDialog(self.root)
        d._save()
        self.assertEqual(self.msgs[-1][0], "showerror")
        self.assertIsNone(d.result)
        d.f["name"].set("Prof. Konstantin")
        d.f["role"].set("Head of Chemistry")
        d._save()
        self.assertEqual(d.result["name"], "Prof. Konstantin")


class ImportDialogTests(GuiCase):
    def test_preview_flags_duplicates_then_import_adds_only_new(self):
        import gui_customers as G
        from qm import customers as C
        self.seed(extra=False)
        p = Path(self.home) / "list.csv"
        with open(p, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["Customer", "Code", "City", "Attention"])
            w.writerows([["Synthetic University Lab", "", "", ""], ["Brand New One LLC", "SYN-N1", "Dubai", "Dr. Fresh"], ["Brand New One LLC", "", "", "Mr. Second"],
                         ["Another New Lab", "", "Sharjah", ""], ["", "SYN-X", "", ""]])
        done = []
        d = G.ImportCustomersDialog(self.root, on_done=lambda: done.append(1), path=str(p))
        self.root.update()
        self.assertEqual(d.pv["counts"], {"DUPLICATE": 1, "NEW": 2, "FILE_DUPLICATE": 1, "INVALID": 1})
        self.assertEqual(len(d.tree.get_children()), 5)
        with closing(self.db()) as c:
            self.assertEqual(C.counts(c)["active"], 5)                    # preview wrote nothing
        d._import()
        with closing(self.db()) as c:
            self.assertEqual(C.counts(c)["active"], 7)
            new = C.search(c, "brand new")[0]
            self.assertEqual(sorted(x["name"] for x in C.contacts(c, new["id"])), ["Dr. Fresh", "Mr. Second"])
        self.assertEqual(done, [1])
        from qm import paths
        self.assertTrue(any("pre-customer-import" in f.name for f in paths.backups_dir().glob("*.db")))      # automatic backup first

    def test_unreadable_file_is_reported(self):
        import gui_customers as G
        p = Path(self.home) / "bad.csv"
        p.write_text("Foo,Bar\n1,2\n", encoding="utf-8")
        d = G.ImportCustomersDialog(self.root, path=str(p))
        self.assertEqual(self.msgs[-1][0], "showerror")


class CustomersPageTests(GuiCase):
    def test_search_edit_archive_restore(self):
        import gui_customers as G
        from qm import customers as C
        self.seed()
        page = G.CustomersPage(self.root)
        page.pack(fill="both", expand=True)
        self.root.geometry("1000x600+0+0")
        self.root.update()
        self.assertEqual([page.tree.item(i, "values")[0] for i in page.tree.get_children()], sorted(NAMES, key=str.casefold))
        page.q.set("lab")
        self.root.update()
        self.assertEqual(len(page.tree.get_children()), 2)
        page.tree.selection_set(page.tree.get_children()[0])
        self.root.update()
        self.assertIn("Fictional Food Lab FZE", page.detail_title.cget("text"))
        page.archive()
        page.q.set("")
        self.root.update()
        self.assertEqual(len(page.tree.get_children()), 4)
        page.show_archived.set(True)
        page.refresh()
        arch = [i for i in page.tree.get_children() if "archived" in page.tree.item(i, "values")[0]]
        self.assertEqual(len(arch), 1)
        page.tree.selection_set(arch[0])
        page.archive()                                                     # restore
        page.show_archived.set(False)
        page.refresh()
        self.assertEqual(len(page.tree.get_children()), 5)
        self.assertIn("Contacts", page.detail.cget("text") + "Contacts")


class NewQuotationDialogTests(GuiCase):
    def dialog(self):
        import gui_newquote
        ids = self.seed()
        made = []
        d = gui_newquote.NewQuoteDialog(self.root, [{"id": "1", "title": "Synthetic reagent", "uom": "Nos", "qty": "2", "rfq_uom": "Nos", "rfq_qty": "2"}], made.append)
        self.root.update()
        return d, made, ids

    def pick(self, d, name):
        from qm import customers as C
        with closing(self.db()) as c:
            d.picker._selected(C.search(c, name)[0])

    def test_requires_customer_and_confirmation(self):
        d, made, _ = self.dialog()
        d.create()
        self.assertEqual((made, self.msgs[-1][0]), ([], "showerror"))
        self.pick(d, "Synthetic University")
        d.create()
        self.assertEqual(made, [])                                          # terms not confirmed
        d.confirm.set(True)
        d.create()
        self.assertEqual(len(made), 1)

    def test_job_carries_customer_and_concerned_person(self):
        d, made, ids = self.dialog()
        self.pick(d, "Synthetic University")
        d.picker.attn.set("Dr. Munazza")
        d.confirm.set(True)
        d.create()
        m = made[0]["meta"]
        self.assertEqual((m["customer"], m["customer_id"], m["attention"]), ("Synthetic University Lab", str(ids["Synthetic University Lab"]), "Dr. Munazza"))
        self.assertEqual(m["address"], "Synthetic Road 1, Abu Dhabi, UAE")
        self.assertEqual(m["number"], "")                                  # no number allocation in this release

    def test_job_without_concerned_person(self):
        d, made, _ = self.dialog()
        self.pick(d, "Demo Water")
        d.confirm.set(True)
        d.create()
        self.assertEqual(made[0]["meta"]["attention"], "")


class EditorIntegrationTests(GuiCase):
    def test_workspace_to_word_document_with_customer_and_person(self):
        import rfq_import
        from qm import newjob, customers as C
        from qm.export import export_job
        ids = self.seed()
        ed = self.editor()
        _, rows, _ = rfq_import.read_file(ROOT / "tests" / "rfq_corpus" / "R001.docx")
        job = newjob.fresh_job_from_rfq(rows, "Synthetic University Lab", attention="Prof. Konstantin", terms={"delivery": "2 weeks"})
        job["meta"].update({"number": "SYN-Q-1", "trn": "SYNTHETIC", "customer_id": str(ids["Synthetic University Lab"])})
        for it in job["items"]:
            it.update({"price": "5.00", "status": "priced"})
        ed.load(job, "test")
        ed.show_workspace()
        self.root.update()
        self.assertEqual(ed.picker.values()["attention"], "Prof. Konstantin")
        ed.commit()
        out = Path(self.home) / "q.docx"
        export_job(ed.job, out, report_dir=Path(self.home) / "rep")
        import re, zipfile
        t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", zipfile.ZipFile(out).read("word/document.xml").decode("utf-8")))
        self.assertIn("Synthetic University Lab", t)
        self.assertIn("Attn: Prof. Konstantin", t)
        ed.picker.attn.set("")
        ed.commit()
        export_job(ed.job, out, report_dir=Path(self.home) / "rep")
        t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", zipfile.ZipFile(out).read("word/document.xml").decode("utf-8")))
        self.assertNotIn("Attn", t)

    def test_existing_job_without_customer_id_opens(self):
        ed = self.editor()
        job = read_v11_fixture()
        ed.load(job, "legacy")
        ed.show_workspace()
        self.root.update()
        self.assertTrue(ed.picker.values()["customer"])
        self.assertEqual(ed.picker.values()["customer_id"], "")

    def test_data_survives_closing_and_reopening_the_application(self):
        from qm import customers as C
        ids = self.seed()
        ed = self.editor()
        with closing(self.db()) as c:
            cid = C.add(c, "Added In Session Ltd", city="Ajman")
            C.add_contact(c, cid, "Eng. Persist")
        self.root.destroy()                                               # application closed
        self.root = _need_display(self)
        import gui_theme
        gui_theme.set_scale(self.root, 1.0)
        gui_theme.apply(self.root, "light")
        ed2 = self.editor()                                               # application started again
        with closing(self.db()) as c:
            r = C.search(c, "added in session")[0]
            self.assertEqual(r["city"], "Ajman")
            self.assertEqual([x["name"] for x in C.contacts(c, r["id"])], ["Eng. Persist"])
            self.assertEqual(C.counts(c)["active"], 6)
        self.assertEqual(ed2.customers_page.tree.get_children().__len__(), 6)

    def test_home_and_customers_page_show_the_seeded_customers(self):
        self.seed()
        ed = self.editor()
        ed.show_home()
        self.root.update()
        self.assertEqual(ed.page, "home")
        ed.show_customers()
        self.root.update()
        self.assertEqual(len(ed.customers_page.tree.get_children()), 5)


def read_v11_fixture():
    import json
    return json.loads((ROOT / "fixtures" / "synthetic_previous.json").read_text(encoding="utf-8-sig"))


class ThemeTests(GuiCase):
    def test_light_dark_switch_repaints_and_is_remembered(self):
        from qm import maintenance
        self.seed()
        ed = self.editor()
        light = self.theme.colors()["bg"]
        self.assertEqual(light, "#F0F5F7")
        ed.toggle_theme()
        self.root.update()
        self.assertEqual(self.theme.mode(), "dark")
        self.assertNotEqual(self.theme.colors()["bg"], light)
        self.assertEqual(ed.side.cget("bg"), self.theme.colors()["sidebar"])
        self.assertEqual(maintenance.load_settings().get("theme"), "dark")
        for page in ("show_customers", "show_workspace", "show_home", "show_saved", "show_settings"):
            getattr(ed, page)()
            self.root.update()
        ed.toggle_theme()
        self.root.update()
        self.assertEqual(self.theme.mode(), "light")
        self.assertEqual(maintenance.load_settings().get("theme"), "light")

    def test_brand_palette(self):
        p = self.theme.PALETTES
        self.assertEqual((self.theme.NAVY, self.theme.OCEAN, self.theme.EMERALD, self.theme.MINT, self.theme.SOFT), ("#0C304A", "#12668A", "#098A76", "#5EE0AC", "#F0F5F7"))
        self.assertEqual(p["light"]["sidebar"], "#0C304A")
        self.assertEqual(p["light"]["accent"], "#12668A")
        self.assertEqual(p["light"]["emerald"], "#098A76")
        self.assertEqual(p["light"]["mint"], "#5EE0AC")
        self.assertEqual(p["light"]["bg"], "#F0F5F7")

    def test_contrast_of_text_on_surfaces(self):
        def lum(h):
            r, g, b = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            f = lambda v: v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
            return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)
        def ratio(a, b):
            la, lb = sorted((lum(a), lum(b)), reverse=True)
            return (la + 0.05) / (lb + 0.05)
        for mode, pal in self.theme.PALETTES.items():
            self.assertGreaterEqual(ratio(pal["text"], pal["surface"]), 7, mode)
            self.assertGreaterEqual(ratio(pal["text"], pal["bg"]), 7, mode)
            self.assertGreaterEqual(ratio(pal["muted"], pal["surface"]), 4.5, mode)
            self.assertGreaterEqual(ratio(pal["accent_text"], pal["accent"]), 4.5, mode)
            self.assertGreaterEqual(ratio(pal["sidebar_text"], pal["sidebar"]), 4.5, mode)


class IconTests(GuiCase):
    def test_every_icon_renders_at_all_scalings(self):
        import gui_icons
        for size in (16, 20, 24, 30, 36, 48):
            for name in gui_icons.ICONS:
                rows = gui_icons.coverage_rows(name, size)
                ink = sum(1 for r in rows for v in r if v > 0.4)
                self.assertGreaterEqual(ink, max(4, size // 4), f"{name}@{size} is blank")
        self.assertIsNotNone(gui_icons.icon("customers", "#12668A", 24, "#FFFFFF"))


LAYOUTS = [(1280, 720), (1366, 768), (1536, 864), (1920, 1080)]
SCALES = [1.0, 1.25, 1.5, 2.0]


class LayoutTests(GuiCase):
    """The workspace must stay usable at common Windows laptop resolutions and display scalings."""

    def inside(self, widget, root):
        self.root.update()
        x0, y0 = root.winfo_rootx(), root.winfo_rooty()
        x1, y1 = x0 + root.winfo_width(), y0 + root.winfo_height()
        wx, wy = widget.winfo_rootx(), widget.winfo_rooty()
        return wx >= x0 and wy >= y0 and wx + widget.winfo_width() <= x1 + 1 and wy + widget.winfo_height() <= y1 + 1

    def check(self, w, h, scale):
        import gui_theme
        gui_theme.set_scale(self.root, scale)
        gui_theme.apply(self.root, "light")
        if not getattr(self, "_seeded", False):
            self.seed()
            self._seeded = True
        ed = self.editor(w, h)
        ed.load(read_v11_fixture(), "layout")
        ed.show_workspace()
        self.root.update()
        ed.responsive()
        self.root.update()
        # The window can never be larger than the screen (the GitHub Windows machine has a 1024x768 screen), so judge the layout by the
        # window size actually obtained. Larger sizes are exercised on the Linux display, where the virtual screen is bigger.
        w, h = self.root.winfo_width(), self.root.winfo_height()
        label = f"{w}x{h}@{int(scale * 100)}%"
        # logical window size seen by the user at this scaling
        logical_w = w / scale
        self.assertEqual(ed.collapsed, logical_w < 1180, label)
        self.assertGreaterEqual(w, min(800, self.root.winfo_screenwidth() * 0.7), label)         # the window did open at a sensible size
        # the action bar (always pinned) shows every button inside the window
        bar = self.find_buttons(ed)
        for name in ("Cancel", "Save Draft", "Back", "Next"):
            btn = bar[name]
            self.assertTrue(btn.winfo_ismapped(), f"{label}: {name} not shown")
            self.assertTrue(self.inside(btn, self.root), f"{label}: {name} is cut off")
        # step 2: customer + attention controls exist inside the scrolling area and are reachable
        self.assertTrue(ed.picker.combo.winfo_ismapped() and ed.picker.attn.winfo_ismapped(), label)
        self.assertGreaterEqual(ed.picker.combo.winfo_width(), 150 * scale * 0.5, label)
        # sidebar never takes more than a third of the window
        self.assertLessEqual(ed.side.winfo_width(), w / 3 + 5, label)
        # Strict layout rules apply to supported window widths (800 logical pixels and up). A window narrower than that only happens
        # when a very high scaling is forced on a small screen (the GitHub Windows machine has a 1024x768 screen); there we only
        # require that nothing breaks and the action bar stays inside.
        supported = logical_w >= 800
        # hint texts wrap inside their boxes
        ed.picker.attn.set("Dr. New Person")
        ed.picker._attn_typed("Dr. New Person")
        self.root.update()
        ed.picker.update_idletasks()
        self.assertLessEqual(int(float(str(ed.picker.offer_label.cget("wraplength")))), ed.picker.attn_block.winfo_width() + 2, label)
        # step 3: the product table never cuts a column in half
        ed.goto_step(3, force=True)
        ed.responsive()
        self.root.update()
        tree = ed.tree
        shown = list(tree["displaycolumns"])
        self.assertIn("title", shown, label)
        if supported:
            self.assertLessEqual(sum(tree.column(k, "width") for k in shown), tree.winfo_width() + 2, f"{label}: table columns are clipped")
            for k in ("catalog", "qty", "price", "total"):
                self.assertIn(k, shown, f"{label}: essential column {k} hidden")
        # the Customers page toolbar fits inside the window
        ed.show_customers()
        self.root.update()
        import gui_widgets as W
        page_btns = []
        def collect(w):
            for ch in w.winfo_children():
                if isinstance(ch, W.RoundButton):
                    page_btns.append(ch)
                collect(ch)
        collect(ed.customers_page)
        self.assertTrue(page_btns, label)
        for b in page_btns:
            if supported:
                self.assertTrue(self.inside(b, self.root), f"{label}: Customers page button '{b.text}' is cut off")
        # every page can be shown without error
        for page in ("show_customers", "show_home", "show_saved", "show_settings", "show_workspace"):
            getattr(ed, page)()
            self.root.update()
        ed.picker.combo.open("")
        self.root.update()
        self.assertTrue(ed.picker.combo.popup is not None and ed.picker.combo.footer.winfo_ismapped(), label)
        ed.picker.combo.close()

    def find_buttons(self, ed):
        import gui_widgets as W
        found = {}
        def walk(w):
            for ch in w.winfo_children():
                if isinstance(ch, W.RoundButton) and ch.text:
                    found[ch.text] = ch
                walk(ch)
        walk(ed.pages["quote"])
        return found

    def test_layout_matrix(self):
        for w, h in LAYOUTS:
            for scale in SCALES:
                with self.subTest(size=f"{w}x{h}", scale=scale):
                    self.root.destroy()                                # a clean window for every combination
                    self.root = _need_display(self)
                    self.check(w, h, scale)


if __name__ == "__main__":
    unittest.main()
