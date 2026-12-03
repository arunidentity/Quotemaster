"""Home (V2.4.0): one big button, recent quotations, unfinished drafts. No graphs, no diagnostics."""
import tkinter as tk
from tkinter import ttk

import gui_theme
import gui_widgets as W
from gui_theme import colors, px
from qm import library


class HomePage(tk.Frame):
    def __init__(self, parent, ed):
        super().__init__(parent, bd=0, highlightthickness=0)
        self.ed = ed
        c = colors()
        self.columnconfigure(0, weight=1)
        self.columnconfigure(1, weight=1)
        self.rowconfigure(1, weight=1)
        top = W.Card(self, radius=16, pad=26)
        top.grid(row=0, column=0, columnspan=2, sticky="ew", padx=px(24), pady=(px(20), px(12)))
        tb = top.body
        tk.Label(tb, text="What would you like to do?", bg=c["surface"], fg=c["text"], font=gui_theme.font("h2", True)).pack(anchor="w")
        row = tk.Frame(tb, bg=c["surface"])
        row.pack(fill="x", pady=(px(14), 0))
        W.RoundButton(row, "Create New Quotation", "add", kind="success", outer="surface", command=ed.start_new_quote).pack(side="left", ipady=px(14), ipadx=px(18))
        W.RoundButton(row, "Open Saved Quotations", "open", kind="secondary", outer="surface", command=ed.show_saved).pack(side="left", padx=(px(12), 0), ipady=px(14), ipadx=px(10))
        # recent
        self.recent_card, self.recent = self._list("Recent quotations", 1, 0, "Open", self.open_recent)
        self.draft_card, self.drafts = self._list("Unfinished quotations", 1, 1, "Continue", self.open_draft)
        self.recent_rows, self.draft_rows = [], []

    def _list(self, title, row, col, action, fn):
        c = colors()
        card = W.Card(self, radius=14, pad=16)
        card.grid(row=row, column=col, sticky="nsew", padx=(px(24), px(8)) if col == 0 else (px(8), px(24)), pady=(0, px(18)))
        head = tk.Frame(card.body, bg=c["surface"])
        head.pack(fill="x", pady=(0, px(8)))
        tk.Label(head, text=title, bg=c["surface"], fg=c["text"], font=gui_theme.font("h3", True)).pack(side="left")
        W.RoundButton(head, action, kind="primary", compact=True, outer="surface", command=fn).pack(side="right")
        wrap = tk.Frame(card.body, bg=c["surface"])
        wrap.pack(fill="both", expand=True)
        tree = ttk.Treeview(wrap, columns=("a", "b", "c"), show="headings", selectmode="browse", height=9)
        for k, lab, w in (("a", "Quotation", 110), ("b", "Customer", 190), ("c", "Date", 100)):
            tree.heading(k, text=lab, anchor="w")
            tree.column(k, width=px(w), stretch=(k == "b"), anchor="w")
        ys = ttk.Scrollbar(wrap, command=tree.yview)
        tree.configure(yscrollcommand=ys.set)
        ys.pack(side="right", fill="y")
        tree.pack(side="left", fill="both", expand=True)
        tree.bind("<Double-1>", lambda e: fn())
        return card, tree

    def refresh(self):
        try:
            with self.ed.library_db() as db:
                self.recent_rows, self.draft_rows = library.recent(db, 12), library.drafts(db, 12)
        except Exception:
            self.recent_rows, self.draft_rows = [], []
        for tree, rows, draft in ((self.recent, self.recent_rows, False), (self.drafts, self.draft_rows, True)):
            tree.delete(*tree.get_children())
            for i, r in enumerate(rows):
                tree.insert("", "end", iid=str(i), values=((r["number"] or "Draft") if not draft else (r["rfq_ref"] or "Draft"), r["customer"] or "(no customer yet)", (r["updated_at"] or "")[:10]))

    def _row(self, tree, rows):
        s = tree.selection()
        if s:
            return rows[int(s[0])]
        if rows:
            return rows[0]
        return None

    def open_recent(self):
        r = self._row(self.recent, self.recent_rows)
        if r:
            self.ed.open_saved(r["quote_key"])

    def open_draft(self):
        r = self._row(self.drafts, self.draft_rows)
        if r:
            self.ed.open_saved(r["quote_key"])
