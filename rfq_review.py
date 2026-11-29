"""Review and correct RFQ rows before they reach the quotation."""
import tkinter as tk
from tkinter import messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from rfq_import import make_item, text_rows


class Review:
    def __init__(self, parent, title, accept, source="", rows=(), skipped=0, paste=False):
        self.accept = accept
        self.rows = list(rows)
        self.current = None
        self.window = tk.Toplevel(parent)
        self.window.title(title)
        self.window.geometry("1020x720")
        self.window.minsize(850, 650)
        self.window.transient(parent)
        self.window.grab_set()
        panel = ttk.Frame(self.window, padding=12)
        panel.pack(fill="both", expand=True)
        panes = ttk.Panedwindow(panel, orient="horizontal")
        panes.pack(fill="both", expand=True)
        original = ttk.Frame(panes, padding=(0, 0, 8, 0))
        review = ttk.Frame(panes, padding=(8, 0, 0, 0))
        panes.add(original, weight=2)
        panes.add(review, weight=3)

        ttk.Label(original, text="Email text (Ctrl+V to paste)" if paste else "Source preview").pack(anchor="w")
        self.source = ScrolledText(original, width=34, height=20, wrap="word", undo=paste)
        self.source.pack(fill="both", expand=True, pady=6)
        self.source.insert("1.0", source)
        if paste:
            ttk.Button(original, text="Find RFQ lines", command=self.detect).pack(anchor="w")
        else:
            self.source.configure(state="disabled")

        ttk.Label(review, text="Check every line against the source before importing.").pack(anchor="w")
        listing = ttk.Frame(review)
        listing.pack(fill="both", expand=True, pady=6)
        self.tree = ttk.Treeview(listing, columns=("id", "title", "uom", "qty"), show="headings", selectmode="browse", height=8)
        for key, label, width in (("id", "Line", 52), ("title", "Description", 220), ("uom", "Unit", 64), ("qty", "Quantity", 74)):
            self.tree.heading(key, text=label)
            self.tree.column(key, width=width, stretch=key == "title")
        scroll = ttk.Scrollbar(listing, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.select)

        fields = ttk.Frame(review)
        fields.pack(fill="x")
        fields.columnconfigure(1, weight=1)
        self.variables = {}
        for i, (key, label) in enumerate((("id", "RFQ line"), ("title", "Description"), ("uom", "Unit"),
                                          ("qty", "Quantity"), ("material", "Body material"))):
            ttk.Label(fields, text=label).grid(row=i, column=0, sticky="w", padx=(0, 8), pady=2)
            value = tk.StringVar()
            self.variables[key] = value
            ttk.Entry(fields, textvariable=value).grid(row=i, column=1, sticky="ew", pady=2)
        ttk.Label(review, text="Source specifications / notes").pack(anchor="w", pady=(5, 0))
        self.notes = ScrolledText(review, width=30, height=4, wrap="word")
        self.notes.pack(fill="x")
        buttons = ttk.Frame(review)
        buttons.pack(fill="x", pady=6)
        ttk.Button(buttons, text="Add line", command=self.add).pack(side="left")
        ttk.Button(buttons, text="Remove line", command=self.remove).pack(side="left", padx=6)

        self.status = tk.StringVar()
        ttk.Label(panel, textvariable=self.status, wraplength=790).pack(anchor="w", pady=(9, 5))
        actions = ttk.Frame(panel)
        actions.pack(fill="x")
        ttk.Button(actions, text="Cancel", command=self.window.destroy).pack(side="right")
        ttk.Button(actions, text="Import reviewed lines", command=self.submit).pack(side="right", padx=8)
        self.rebuild()
        self.set_status(skipped, paste)
        if paste:
            self.source.focus_set()

    def set_status(self, skipped, paste=False):
        if skipped:
            msg = f"{len(self.rows)} lines found. {skipped} rows could not be mapped. Check the source and add or correct lines before importing."
        elif self.rows:
            msg = f"{len(self.rows)} candidate lines found. Select any line to correct its fields or notes."
        elif paste:
            msg = "Paste the RFQ or item table, then click Find RFQ lines. For free-form text, add lines from the source using the form."
        else:
            msg = "No item table could be mapped automatically. Use Add line and fill the fields from the source preview."
        self.status.set(msg)

    def detect(self):
        raw = self.source.get("1.0", "end-1c").strip()
        if not raw:
            self.status.set("Paste the RFQ text first.")
            return
        if self.rows and not messagebox.askyesno("Find lines again", "Replace the current review rows with a new extraction?", parent=self.window):
            return
        self.rows, skipped = text_rows(raw)
        self.rebuild()
        self.set_status(skipped)

    def values(self, row):
        return tuple(row.get(k, "") for k in ("id", "title", "uom", "qty"))

    def load_line(self, index):
        self.current = index
        row = self.rows[index] if index is not None else {}
        for key, value in self.variables.items():
            value.set(row.get("rfq_material" if key == "material" else key, ""))
        self.notes.delete("1.0", "end")
        self.notes.insert("1.0", row.get("rfq_spec", ""))

    def commit(self):
        if self.current is None:
            return
        row = self.rows[self.current]
        for key, value in self.variables.items():
            row["rfq_material" if key == "material" else key] = value.get().strip()
        row["rfq_spec"] = self.notes.get("1.0", "end-1c").strip()
        self.tree.item(str(self.current), values=self.values(row))

    def select(self, _):
        selected = self.tree.selection()
        if selected and int(selected[0]) != self.current:
            self.commit()
            self.load_line(int(selected[0]))

    def rebuild(self, index=0):
        self.tree.delete(*self.tree.get_children())
        for i, row in enumerate(self.rows):
            self.tree.insert("", "end", iid=str(i), values=self.values(row))
        if self.rows:
            self.tree.selection_set(str(index))
            self.tree.see(str(index))
            self.load_line(index)
        else:
            self.load_line(None)

    def add(self):
        self.commit()
        self.rows.append({})
        self.rebuild(len(self.rows) - 1)

    def remove(self):
        if self.current is not None:
            index = self.current
            del self.rows[index]
            self.rebuild(min(index, len(self.rows) - 1))

    def submit(self):
        self.commit()
        try:
            rows = [make_item(*self.values(row), row.get("rfq_spec", ""), row.get("rfq_material", "")) for row in self.rows]
            if not rows:
                raise ValueError("Add at least one RFQ line.")
            if len({r["id"].casefold() for r in rows}) != len(rows):
                raise ValueError("Give each RFQ line a unique item number.")
        except ValueError as exc:
            messagebox.showerror("Review RFQ lines", str(exc), parent=self.window)
            return
        if self.accept(rows, self.window):
            self.window.destroy()

