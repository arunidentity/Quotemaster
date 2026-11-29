"""2.4.0 Data Center tabs (Overview, Customers) and the customer dialog's branch / alias fields with REAL Tk windows (synthetic data)."""
import unittest
from contextlib import closing

from tests.common import *  # noqa
from tests.test_v231_gui import GuiCase
from tests.test_v24_activation import LEDGER, book, load


class DataCenterTabs(GuiCase):
    def test_overview_and_customer_activation_from_the_window(self):
        import gui_datacenter
        from qm import activate
        with closing(self.db()) as c:
            load(c, "customer_list", book({"Sheet1": LEDGER}), asof="2026-11-25")
        dcw = gui_datacenter.DataCenter(self.root)
        self.root.update()
        text = dcw.overview.text.get("1.0", "end")
        self.assertIn("Customer list (Tally address book): 5 rows", text)
        self.assertIn("No inventory snapshot imported", text)
        nb = dcw.win.winfo_children()[0]
        names = [nb.tab(i, "text") for i in nb.tabs()]
        self.assertEqual(names[0], "Overview")
        self.assertIn("Customers (Tally + prospects)", names)
        dcw.win.destroy()
        with closing(self.db()) as c:
            r = activate.run_ledger_activation(c)
            self.assertEqual(r["added"], 5)

    def test_customer_dialog_saves_branch_and_aliases(self):
        import gui_customers
        from qm import activate, customers as C
        with closing(self.db()) as c:
            cid = C.add(c, "Synthetic University Lab")
            other = C.add(c, "Demo Water Testing LLC")
        saved = []
        with closing(self.db()) as c:
            row = C.get(c, cid)
        dlg = gui_customers.CustomerDialog(self.root, customer=row, on_saved=saved.append)
        dlg.f["branch"].set("Main campus")
        dlg.f["aliases"].set("SUL Abu Dhabi; Demo Water Testing LLC")          # the second is another customer's name: refused
        dlg._save()
        with closing(self.db()) as c:
            self.assertEqual(C.get(c, cid)["branch"], "Main campus")
            self.assertEqual(activate.aliases(c, cid), ["SUL Abu Dhabi"])
            self.assertEqual(activate.resolve(c, "demo water testing llc")["id"], other)
        self.assertTrue(saved)


if __name__ == "__main__":
    unittest.main()


class HistoryWindow(GuiCase):
    def test_search_window_shows_results_and_comparable_statistics(self):
        import gui_history
        with closing(self.db()) as c:
            rows = [["Date", "Particulars", "Voucher No.", "Item", "Quantity", "UOM", "Rate", "Value"],
                    ["2026-05-01", "Alpha Labs LLC", "INV-1", "SYNTHETIC TUBE 1.5 ML", 10, "PKT", 5, 50], ["2026-06-01", "Alpha Labs LLC", "INV-2", "SYNTHETIC TUBE 1.5 ML", 5, "PKT", 7, 35]]
            load(c, "invoice_items", book({"S": rows}))
        w = gui_history.SalesHistory(self.root)
        w.v["text"].set("tube 1.5")
        w.search()
        self.assertEqual(len(w.tree.get_children()), 2)
        self.assertIn("last 7", w.info.get())
        w.win.destroy()

    def test_approved_link_makes_invoice_prices_count_for_that_catalogue_number(self):
        import gui_history
        from qm import priceintel
        with closing(self.db()) as c:
            rows = [["Date", "Particulars", "Voucher No.", "Item", "Quantity", "UOM", "Rate", "Value"],
                    ["2026-09-01", "Alpha Labs LLC", "INV-9", "SYNTHETIC TUBE 1.5 ML NATURAL", 10, "PKT", 9, 90]]
            load(c, "invoice_items", book({"S": rows}))
        w = gui_history.SalesHistory(self.root)
        w.v["text"].set("tube")
        w.search()
        w.tree.selection_set(w.tree.get_children()[0])
        w.link_code.set("SYN-T15")
        w.approve_link()
        with closing(self.db()) as c:
            ev = priceintel.collect(c, {"rfq_uom": "PKT"}, {"code": "SYN-T15", "description": "x"}, customer="Alpha Labs LLC")
        self.assertEqual(len(ev["invoiced"]), 1)
        self.assertEqual(ev["invoiced"][0]["basis"], "approved crosswalk")
        self.assertTrue(ev["invoiced"][0]["same_customer"])
        w.win.destroy()
