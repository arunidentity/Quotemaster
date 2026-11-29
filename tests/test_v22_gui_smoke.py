"""GUI logic smoke tests with a MOCK tkinter (the sandbox has no Tk). They prove the screens' wiring and calls into the tested
logic modules; they do NOT prove appearance or real Windows behaviour (see docs/WINDOWS_GUI_VALIDATION.md)."""
import importlib, os, sys, tempfile, types, unittest
from pathlib import Path
from unittest import mock

from tests.common import *  # noqa


class Var:
    def __init__(self, master=None, value=""):
        self.v = value
    def get(self): return self.v
    def set(self, v): self.v = v


def fake_tk():
    tk = mock.MagicMock(name="tkinter")
    tk.StringVar, tk.BooleanVar = Var, Var
    ttk = mock.MagicMock(name="ttk")
    for n in ("filedialog", "messagebox", "simpledialog"):
        setattr(tk, n, mock.MagicMock(name=n))
    tk.ttk = ttk
    ttk.Treeview.side_effect = lambda *a, **k: mock.MagicMock(name="Treeview")      # distinct widgets, as in real Tk
    ttk.Combobox.side_effect = lambda *a, **k: mock.MagicMock(name="Combobox")
    return tk, ttk


class GuiSmoke(unittest.TestCase):
    def setUp(self):
        self.tk, self.ttk = fake_tk()
        self.patch = mock.patch.dict(sys.modules, {"tkinter": self.tk, "tkinter.ttk": self.ttk, "tkinter.filedialog": self.tk.filedialog,
                                                   "tkinter.messagebox": self.tk.messagebox, "tkinter.simpledialog": self.tk.simpledialog})
        self.patch.start()
        for m in ("gui_newquote", "gui_datacenter", "gui_stockprice"):
            sys.modules.pop(m, None)
        self.home = tempfile.mkdtemp(); os.environ["QUOTEMASTER_HOME"] = self.home
        self.tk.messagebox.askyesno.return_value = True

    def tearDown(self):
        self.patch.stop()
        for m in ("gui_newquote", "gui_datacenter", "gui_stockprice"):
            sys.modules.pop(m, None)

    def test_all_modules_compile(self):
        import py_compile
        for f in ("editor.py", "rfq_review.py", "gui_newquote.py", "gui_datacenter.py", "gui_stockprice.py"):
            py_compile.compile(str(ROOT / f), doraise=True)

    def test_new_quote_dialog_requires_customer_and_confirmation(self):
        gn = importlib.import_module("gui_newquote")
        got = []
        d = gn.NewQuoteDialog(mock.MagicMock(), [{"id": "1", "title": "x", "uom": "pcs", "qty": "2"}], got.append)
        d.create(); self.assertEqual(got, [])                       # no customer
        d.v["customer"].set("ACME LLC"); d.create(); self.assertEqual(got, [])   # terms not confirmed
        d.confirm.set(True); d.create()
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["meta"]["customer"], "ACME LLC")
        self.assertEqual(got[0]["meta"]["number"], "")
        self.assertEqual(got[0]["meta"]["payment"], "30 DAYS")

    def test_data_center_import_rollback_flow(self):
        from tests.test_v22_core import ls
        gd = importlib.import_module("gui_datacenter")
        w = gd.DataCenter(mock.MagicMock())
        self.tk.filedialog.askopenfilename.return_value = str(ls("*Inventory*Movement*.xlsx"))
        w.choose()
        self.assertEqual(w.vars["sheet"].get().strip(), "Export")          # data sheet, not the cover sheet
        self.assertIn("inventory_movement", w.vars["source"].get())
        self.assertEqual(w.vars["header"].get(), "4")
        w.preview()
        self.assertTrue(w.pv["ok"] and w.pv["valid"])
        w.vars["asof"].set("2026-11-27")
        w.commit()                                                          # no currency -> refused
        self.assertEqual(len(w.conn.execute("SELECT 1 FROM import_batches").fetchall()), 0)
        w.vars["currency"].set("AED"); w.commit()
        self.assertEqual(w.conn.execute("SELECT status FROM import_batches").fetchone()[0], "committed")
        w.tree.selection.return_value = ("1",)
        w.rollback()
        self.assertEqual(w.conn.execute("SELECT status FROM import_batches").fetchone()[0], "rolled_back")

    def test_stock_prices_screen_applies_candidate_then_price(self):
        from tests.test_v22_core import ls, load, RFQ
        from qm import db as qdb, newjob
        gs = importlib.import_module("gui_stockprice")
        c = qdb.connect(); qdb.migrate(c)
        from qm import paths; c.close()
        conn = qdb.connect(paths.db_path()); qdb.migrate(conn); load(conn, False); conn.close()
        rows = [{"id": "1", "title": RFQ[2][0], "rfq_title": RFQ[2][0], "uom": "pcs", "rfq_uom": "pcs", "qty": "200", "rfq_qty": "200"}]
        job = newjob.fresh_job_from_rfq(rows, "ACME", "", "", "", None, "")
        changed = []
        w = gs.StockPrices(mock.MagicMock(), job, lambda: changed.append(1))
        w.lines.selection.return_value = (job["items"][0]["row_id"],)
        w.load_line()
        self.assertTrue(w.state)
        w.cands.selection.return_value = ("0",)
        w.load_evidence(); w.use()
        self.assertTrue(job["items"][0]["catalog"])
        self.assertEqual(job["items"][0]["price"], "")                     # price untouched by applying stock
        w.price.set("12.50"); w.apply_price()
        self.assertEqual(job["items"][0]["price"], "12.50"); self.assertEqual(job["items"][0]["status"], "priced")
        self.assertTrue(changed)
