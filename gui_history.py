"""Sales history search (2.4.0): invoice lines imported through the Data Center. INTERNAL - nothing here goes into a customer document."""
import tkinter as tk
from contextlib import closing
from tkinter import ttk

from qm import db as qdb, paths, saleshistory as S

COLS = (("invoice_date", "Date", 90), ("invoice_no", "Invoice", 110), ("customer", "Customer", 220), ("product", "Item description", 340), ("qty", "Qty", 60),
        ("uom", "Unit", 60), ("unit_price", "Rate", 80), ("currency", "Cur.", 45))


class SalesHistory:
    def __init__(self, parent):
        self.keys = {}
        self.win = w = tk.Toplevel(parent)
        w.title("Sales history (invoiced lines, internal)")
        w.geometry("1100x640")
        self.v = {k: tk.StringVar() for k in ("text", "code", "customer", "invoice", "frm", "to", "uom")}
        f = ttk.Frame(w, padding=10)
        f.pack(fill="x")
        for i, (k, lab, wd) in enumerate((("text", "Description words", 26), ("code", "Catalogue no.", 14), ("customer", "Customer", 24), ("invoice", "Invoice no.", 12),
                                          ("frm", "From YYYY-MM-DD", 12), ("to", "To", 12), ("uom", "Unit", 7))):
            ttk.Label(f, text=lab).grid(row=0, column=i, sticky="w", padx=3)
            e = ttk.Entry(f, textvariable=self.v[k], width=wd)
            e.grid(row=1, column=i, padx=3, sticky="w")
            e.bind("<Return>", lambda _e: self.search())
        ttk.Button(f, text="Search", command=self.search).grid(row=1, column=7, padx=8)
        self.link_code = tk.StringVar()
        ttk.Label(f, text="Selected line is catalogue no.").grid(row=2, column=0, sticky="w", padx=3, pady=(8, 0))
        ttk.Entry(f, textvariable=self.link_code, width=16).grid(row=2, column=1, padx=3, pady=(8, 0), sticky="w")
        ttk.Button(f, text="Approve this link", command=self.approve_link).grid(row=2, column=2, sticky="w", pady=(8, 0))
        ttk.Label(f, text="(links invoice wording to a catalogue number so its prices are used for that product; undo in the data tools)").grid(row=2, column=3, columnspan=5, sticky="w", pady=(8, 0))
        self.info = tk.StringVar(value="Type any of the fields and press Search. Every description word must be present (any order, partial words).")
        ttk.Label(w, textvariable=self.info, wraplength=1050, justify="left", padding=(10, 0)).pack(fill="x")
        self.tree = ttk.Treeview(w, columns=[c[0] for c in COLS], show="headings")
        for k, lab, wd in COLS:
            self.tree.heading(k, text=lab)
            self.tree.column(k, width=wd, anchor="w")
        sb = ttk.Scrollbar(w, command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y", pady=8)
        self.tree.pack(fill="both", expand=True, padx=10, pady=8)

    def approve_link(self):
        from tkinter import messagebox
        from qm import crosswalk
        sel = self.tree.selection()
        code = self.link_code.get().strip()
        if not sel or not code:
            messagebox.showinfo("Approve link", "Select an invoice line and type the catalogue number it is.", parent=self.win)
            return
        key = self.keys.get(sel[0])
        if not key:
            messagebox.showinfo("Approve link", "This line has no product key to link.", parent=self.win)
            return
        if not messagebox.askyesno("Approve link", "Approve that ALL invoice lines worded like this are catalogue no. %s?\nOnly do this if the wording, unit and pack really mean the same product." % code, parent=self.win):
            return
        with closing(qdb.connect(paths.db_path())) as db:
            crosswalk.approve(db, key, code, "operator", "approved from Sales history")
        messagebox.showinfo("Approve link", "Link approved. Its invoice prices now count as evidence for %s." % code, parent=self.win)

    def search(self):
        v = {k: x.get().strip() for k, x in self.v.items()}
        with closing(qdb.connect(paths.db_path())) as db:
            rows = S.search(db, v["text"], v["customer"], v["invoice"], v["frm"], v["to"], v["uom"], v["code"], limit=2000)
        st = S.stats(rows, v["uom"])
        self.tree.delete(*self.tree.get_children())
        self.keys = {}
        for r in rows:
            iid = self.tree.insert("", "end", values=tuple(r.get(c[0]) if r.get(c[0]) is not None else "" for c in COLS))
            self.keys[iid] = r.get("product_key")
        if not rows:
            self.info.set("No invoiced lines match.")
        elif st["n"]:
            self.info.set("%d line(s). Comparable (%s, AED, no returns): %d | last %s on %s | min %s | median %s | max %s | %d customer(s), %d active month(s). "
                          "%d line(s) in other units are not compared." % (len(rows), st["unit_kind"], st["n"], st["last"], st["last_date"], st["min"], st["median"], st["max"],
                                                                         st["customers"], st["active_months"], st["excluded_other_units"]))
        else:
            self.info.set("%d line(s); %s" % (len(rows), st["note"]))
