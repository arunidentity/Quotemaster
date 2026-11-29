"""Data Center tabs added in 2.4.0: Overview (what is loaded / warnings) and Customers (activate the Tally list, import the prospect
workbook, review possible duplicates, unmatched invoice names). Everything here is local; nothing is sent anywhere."""
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from qm import activate, customers as C, datastatus


def install(dc, nb):
    Overview(dc, nb)
    CustomersTab(dc, nb)


class Overview:
    def __init__(self, dc, nb):
        self.dc = dc
        self.frame = ttk.Frame(nb, padding=10)
        nb.insert(0, self.frame, text="Overview")
        top = ttk.Frame(self.frame)
        top.pack(fill="x")
        ttk.Button(top, text="Refresh", command=self.refresh).pack(side="left")
        self.text = tk.Text(self.frame, wrap="word")
        self.text.pack(fill="both", expand=True, pady=6)
        self.refresh()
        dc.overview = self

    def refresh(self):
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("end", datastatus.render(datastatus.overview(self.dc.conn)))
        self.text.configure(state="disabled")


class CustomersTab:
    def __init__(self, dc, nb):
        self.dc = dc
        self.frame = f = ttk.Frame(nb, padding=10)
        nb.add(f, text="Customers (Tally + prospects)")
        ttk.Label(f, justify="left", wraplength=900, text=(
            "1. Import 'Customer list (Tally address book)' on the Import tab, then press the first button: customers are added to the Customer Master "
            "(searchable dropdown, contacts, Attention). Pressing it again never creates duplicates and never overwrites what you typed.\n"
            "2. Optional: import the 2027 prospect workbook. Prospects are leads, NOT customers, and never mix with invoices.\n"
            "3. Possible duplicates (similar name, shared TRN) are never merged automatically: review them below.")).pack(anchor="w")
        bt = ttk.Frame(f)
        bt.pack(fill="x", pady=8)
        ttk.Button(bt, text="Add Tally customer list to Customer Master", command=self.ledger).pack(side="left")
        ttk.Button(bt, text="Import 2027 prospect workbook...", command=self.prospects).pack(side="left", padx=6)
        ttk.Button(bt, text="Invoice customers not in the master", command=self.unmatched).pack(side="left")
        self.out = tk.Text(f, height=6, wrap="word")
        self.out.pack(fill="x")
        ttk.Label(f, text="Possible duplicates awaiting your decision").pack(anchor="w", pady=(8, 2))
        self.tree = ttk.Treeview(f, columns=("a", "b", "why"), show="headings", height=9)
        for c, t, w in (("a", "Customer A (kept if merged)", 300), ("b", "Customer B", 300), ("why", "Why flagged", 280)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w)
        self.tree.pack(fill="both", expand=True)
        rb = ttk.Frame(f)
        rb.pack(fill="x", pady=6)
        ttk.Button(rb, text="Keep both (different customers)", command=lambda: self.decide("separate")).pack(side="left")
        ttk.Button(rb, text="Same customer: merge B into A", command=lambda: self.decide("merge")).pack(side="left", padx=6)
        ttk.Button(rb, text="Refresh list", command=self.refresh).pack(side="left")
        self.items = {}
        self.refresh()

    def say(self, text):
        self.out.delete("1.0", "end")
        self.out.insert("end", text)

    def _refresh_all(self):
        self.refresh()
        if getattr(self.dc, "overview", None):
            self.dc.overview.refresh()

    def ledger(self):
        try:
            r = activate.run_ledger_activation(self.dc.conn)
        except Exception as exc:
            messagebox.showerror("Nothing was changed", str(exc), parent=self.dc.win)
            return
        self.say("Tally customer list: %(rows)d rows. Added %(added)d new customers, filled blanks of %(filled)d, unchanged %(unchanged)d, "
                 "%(review)d possible duplicates queued for review.\nA backup was taken first (%(backup)s)." % r)
        self._refresh_all()

    def prospects(self):
        f = filedialog.askopenfilename(parent=self.dc.win, filetypes=[("Excel", "*.xlsx")])
        if not f:
            return
        try:
            r = activate.run_prospect_import(self.dc.conn, f)
        except Exception as exc:
            messagebox.showerror("Nothing was changed", str(exc), parent=self.dc.win)
            return
        self.say("Prospect workbook: %(rows)d sites. Added %(added)d prospects, %(aliases)d linked to existing Tally customers as aliases, %(contacts)d named contacts, "
                 "%(review)d possible duplicates queued. Prospects are leads, not customers.\nA backup was taken first (%(backup)s)." % r)
        self._refresh_all()

    def unmatched(self):
        rows = activate.unmatched_invoice_customers(self.dc.conn)
        self.say("%d invoice customer name(s) match no customer in the master:\n" % len(rows) + "\n".join("  %s (%d lines)" % (r["customer"], r["lines"]) for r in rows[:40]) +
                 "\nAdd them as customers, or add the name as an alias of the right customer (Customers page).")

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        self.items = {}
        for r in activate.review_list(self.dc.conn):
            iid = str(r["id"])
            self.items[iid] = r
            self.tree.insert("", "end", iid=iid, values=(r["a"]["name"] + " [%s]" % r["a"]["customer_type"], r["b"]["name"] + " [%s]" % r["b"]["customer_type"], r["reason"]))

    def decide(self, how):
        s = self.tree.selection()
        if not s:
            messagebox.showinfo("Select a pair", "Select a pair first.", parent=self.dc.win)
            return
        if how == "merge" and not messagebox.askyesno("Merge", "Treat these as the SAME customer? B is archived, its name becomes an alias of A and its contacts move to A.", parent=self.dc.win):
            return
        activate.review_resolve(self.dc.conn, int(s[0]), how)
        self._refresh_all()
