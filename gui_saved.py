"""Saved Quotes (V2.4.0): the library of every quotation - search, open, continue, revise, duplicate, re-export, import old folders."""
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import gui_theme
import gui_widgets as W
from gui_theme import colors, px
from qm import library

COLS = (("number", "Quotation", 100), ("customer", "Customer", 260), ("rfq_ref", "Enquiry ref.", 120), ("quote_date", "Date", 110), ("status", "Status", 80),
        ("revision", "Rev.", 44), ("approval", "Approval", 150), ("total", "Total AED", 100))
APPROVAL = {"submitted": "Waiting for approval", "returned": "Returned - see comment", "approved": "Approved"}


def ed_open_file(page):
    return lambda: page.ed.open_file()


class SavedPage(tk.Frame):
    def __init__(self, parent, ed):
        super().__init__(parent, bd=0, highlightthickness=0)
        self.ed = ed
        self.rows = []
        self.page_size = 500
        self.limit = self.page_size
        c = colors()
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        tools = W.Card(self, radius=12, pad=12)
        tools.grid(row=0, column=0, sticky="ew", padx=px(22), pady=(px(16), px(8)))
        t = tools.body
        self.q = W.RoundEntry(t, width=40, placeholder="Search: quotation number, customer, catalogue number or description", icon="search")
        self.q.pack(side="left", fill="x", expand=True)
        self.q.var.trace_add("write", lambda *a: self.after(250, self.search))
        self.status = tk.StringVar(value="All")
        for text, val in (("All", "All"), ("Finished", "final"), ("Drafts", "draft")):
            tk.Radiobutton(t, text=text, variable=self.status, value=val, command=self.search, bg=c["surface"], fg=c["text"], selectcolor=c["entry"], activebackground=c["surface"],
                           font=gui_theme.font("body")).pack(side="left", padx=(px(10), 0))
        tk.Label(t, text="From", bg=c["surface"], fg=c["muted"], font=gui_theme.font("small")).pack(side="left", padx=(px(14), px(4)))
        self.d1 = W.RoundEntry(t, width=11, placeholder="YYYY-MM-DD")
        self.d1.pack(side="left")
        tk.Label(t, text="to", bg=c["surface"], fg=c["muted"], font=gui_theme.font("small")).pack(side="left", padx=px(4))
        self.d2 = W.RoundEntry(t, width=11, placeholder="YYYY-MM-DD")
        self.d2.pack(side="left")
        for e in (self.d1, self.d2):
            e.var.trace_add("write", lambda *a: self.after(400, self.search))
        body = W.Card(self, radius=12, pad=12)
        body.grid(row=1, column=0, sticky="nsew", padx=px(22), pady=(0, px(8)))
        wrap = tk.Frame(body.body, bg=c["surface"])
        wrap.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(wrap, columns=[x[0] for x in COLS], show="headings", selectmode="browse")
        for k, lab, w in COLS:
            self.tree.heading(k, text=lab, anchor="w")
            self.tree.column(k, width=px(w), stretch=(k == "customer"), anchor="w")
        ys = ttk.Scrollbar(wrap, command=self.tree.yview)
        self.tree.configure(yscrollcommand=ys.set)
        ys.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<Double-1>", lambda e: self.open())
        self.count = tk.StringVar()
        tk.Label(body.body, textvariable=self.count, bg=c["surface"], fg=c["muted"], font=gui_theme.font("small")).pack(anchor="w", pady=(px(6), 0))
        bar = tk.Frame(self, bg=c["bg"])
        bar.grid(row=2, column=0, sticky="ew", padx=px(22), pady=(0, px(14)))
        self.bar = bar
        for text, icon, kind, fn in (("Show more", "chevron", "ghost", self.more), ("Open a file", "open", "ghost", ed_open_file(self)), ("Import old quotations", "import", "ghost", self.import_old), ("Version history", "checks", "ghost", self.history), ("View", "search", "secondary", self.view),
                                     ("Copy for a new enquiry", "add", "secondary", self.duplicate), ("Open / continue", "open", "success", self.open)):
            W.RoundButton(bar, text, icon, kind=kind, command=fn).pack(side="right", padx=(px(8), 0))

    def refresh(self):
        self.limit = self.page_size
        self.search(keep_limit=True)

    def more(self):
        self.limit += self.page_size
        self.search(keep_limit=True)

    def search(self, keep_limit=False):
        if not keep_limit:
            self.limit = self.page_size
        st = self.status.get()
        try:
            with self.ed.library_db() as db:
                flt = (self.q.get().strip(), None if st == "All" else st, self.d1.get().strip() or None, self.d2.get().strip() or None)
                self.rows = library.search(db, *flt, limit=self.limit)
                self.matching = library.matching_count(db, *flt)
                tot = library.count(db)
        except Exception as exc:
            self.rows, tot = [], {"draft": 0, "final": 0}
            self.count.set("The list could not be read: %s" % exc)
            return
        self.tree.delete(*self.tree.get_children())
        for i, r in enumerate(self.rows):
            self.tree.insert("", "end", iid=str(i), values=(r["number"] or "-", r["customer"], r["rfq_ref"], r["quote_date"], "Finished" if r["status"] == "final" else "Draft", r["revision"],
                                                          APPROVAL.get(r["submit_state"], "") or ("Files not finished" if r["export_state"] in ("pending", "failed") and r["status"] == "final" else ""), r["total"] or ""))
        self.count.set("Showing %d of %d matching (%d quotations in total: %d finished, %d drafts)%s" % (len(self.rows), self.matching, tot["final"] + tot["draft"], tot["final"], tot["draft"],
                                                                                                         "   -   click 'Show more' for older ones" if self.matching > len(self.rows) else ""))

    def _sel(self):
        s = self.tree.selection()
        if not s:
            messagebox.showinfo("Choose a quotation", "Click a quotation in the list first.", parent=self.ed.root)
            return None
        return self.rows[int(s[0])]

    def open(self):
        r = self._sel()
        if r:
            self.ed.open_saved(r["quote_key"])

    def view(self):
        r = self._sel()
        if not r:
            return
        with self.ed.library_db() as db:
            job = library.load_job(db, r["quote_key"])
        m = job["meta"]
        with self.ed.library_db() as db:
            drow = library.get(db, r["quote_key"]) or {}
        lines = (["MANAGER'S COMMENT: %s (%s)" % (drow["decision_comment"], drow.get("decided_by", "")), ""] if drow.get("submit_state") == "returned" and drow.get("decision_comment") else []) + ["%s   %s" % (m.get("number") or "Draft", m.get("customer", "")), "Date: %s    Enquiry: %s    Revision: %s" % (m.get("date", ""), m.get("rfq_ref", ""), job.get("revision", 1)), ""]
        for it in job["items"]:
            lines.append("%s. %s %s  -  %s %s  @ %s" % (it.get("id"), it.get("make", ""), it.get("catalog", ""), it.get("qty", ""), it.get("uom", ""), it.get("price", "") or "price not set"))
            if it.get("title"):
                lines.append("     " + it["title"])
        self.ed.display("Quotation " + (m.get("number") or "(draft)"), "\n".join(lines))

    def duplicate(self):
        r = self._sel()
        if r:
            self.ed.copy_saved(r["quote_key"])

    def history(self):
        r = self._sel()
        if not r:
            return
        with self.ed.library_db() as db:
            revs = library.revisions(db, r["quote_key"])
        text = "Current version: revision %s\n\n" % r["revision"] + ("\n".join("Revision %s   %s   %s   %s" % (v["revision"], v["number"] or "-", v["saved_at"][:16], v["note"]) for v in revs) if revs else "No earlier versions.")
        self.ed.display("Version history", text)

    def import_old(self):
        f = filedialog.askdirectory(parent=self.ed.root, title="Choose the folder that holds your old QuoteMaster quotations (.json)")
        if not f:
            return
        with self.ed.library_db() as db:
            res = library.import_folder(db, f)
        messagebox.showinfo("Import finished", "Added: %s\nAlready in the list: %s\nCould not be read: %s" % (res["added"], res["skipped"], res["unreadable"]), parent=self.ed.root)
        self.search()
