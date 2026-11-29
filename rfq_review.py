"""Review and correct the automatically extracted RFQ lines before they start a quotation (V2.3).
Every line shows what was found, how confident the extraction is and what the RFQ did not state."""
import tkinter as tk
from tkinter import messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from rfq_import import make_item, text_rows

try:
    import gui_theme
except Exception:                      # tests with a mocked tkinter
    gui_theme = None

COLUMNS = (("id", "Line", 46), ("rfq_make", "Make", 140), ("rfq_catalog", "Cat. No.", 110), ("title", "Description", 260),
           ("qty", "Qty", 56), ("rfq_uom", "Unit", 56), ("conf", "Check", 90))
FIELDS = (("id", "RFQ line"), ("rfq_make", "Manufacturer"), ("rfq_catalog", "Catalogue number"), ("title", "Description (as written)"),
          ("qty", "Quantity"), ("rfq_uom", "Unit"), ("rfq_material", "Body material (optional)"))


class Review:
    def __init__(self, parent, title, accept, source="", rows=(), skipped=0, paste=False):
        self.accept = accept
        self.rows = [dict(r) for r in rows]
        self.current = None
        self.window = tk.Toplevel(parent)
        self.window.title(title)
        self.window.geometry("1240x760")
        self.window.minsize(960, 640)
        self.window.transient(parent)
        self.window.grab_set()
        panel = ttk.Frame(self.window, padding=16)
        panel.pack(fill="both", expand=True)
        head = ttk.Frame(panel)
        head.pack(fill="x", pady=(0, 10))
        ttk.Label(head, text="Review the extracted RFQ lines", style="H2.TLabel").pack(anchor="w")
        ttk.Label(head, text="QuoteMaster found these lines automatically. Amber lines need a look (low confidence or something "
                             "the RFQ does not state). Nothing is invented: blank means the RFQ does not say it.", style="Muted.TLabel").pack(anchor="w")
        actions = ttk.Frame(panel)
        actions.pack(side="bottom", fill="x")
        ttk.Button(actions, text="Cancel", command=self.window.destroy).pack(side="right")
        ttk.Button(actions, text="Create quotation from these lines", style="Accent.TButton", command=self.submit).pack(side="right", padx=8)
        self.status = tk.StringVar()
        ttk.Label(panel, textvariable=self.status, wraplength=1100).pack(side="bottom", anchor="w", pady=(6, 6))
        panes = ttk.Panedwindow(panel, orient="horizontal")
        panes.pack(fill="both", expand=True)
        original = ttk.Frame(panes, padding=(0, 0, 10, 0))
        review = ttk.Frame(panes, padding=(10, 0, 0, 0))
        panes.add(original, weight=2)
        panes.add(review, weight=5)

        ttk.Label(original, text="E-mail text (Ctrl+V to paste)" if paste else "Original document text").pack(anchor="w")
        self.source = ScrolledText(original, width=34, height=20, wrap="word", undo=paste)
        self.source.pack(fill="both", expand=True, pady=6)
        self.source.insert("1.0", source)
        if paste:
            ttk.Button(original, text="Find RFQ lines", style="Accent.TButton", command=self.detect).pack(anchor="w")
        else:
            self.source.configure(state="disabled")

        listing = ttk.Frame(review)
        listing.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(listing, columns=[c[0] for c in COLUMNS], show="headings", selectmode="browse", height=7)
        for key, label, width in COLUMNS:
            self.tree.heading(key, text=label, anchor="w")
            self.tree.column(key, width=width, stretch=key == "title", anchor="w")
        scroll = ttk.Scrollbar(listing, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.select)
        if gui_theme:
            gui_theme.tag_rows(self.tree)

        fields = ttk.Frame(review, padding=(0, 10, 0, 0))
        fields.pack(fill="x")
        for c in range(4):
            fields.columnconfigure(c, weight=1)
        self.variables = {}
        for i, (key, label) in enumerate(FIELDS):
            box = ttk.Frame(fields, padding=(0, 0, 10, 6))
            if key == "title":
                box.grid(row=2, column=0, columnspan=4, sticky="ew")
            else:
                idx = [k for k, _ in FIELDS if k != "title"].index(key)
                box.grid(row=idx // 3, column=idx % 3, sticky="ew")
            ttk.Label(box, text=label, style="Muted.TLabel").pack(anchor="w")
            value = tk.StringVar()
            self.variables[key] = value
            ttk.Entry(box, textvariable=value).pack(fill="x")
        self.notes_label = tk.StringVar()
        ttk.Label(review, textvariable=self.notes_label, style="Muted.TLabel", wraplength=760, justify="left").pack(anchor="w", pady=(2, 4))
        ttk.Label(review, text="Specifications / notes from the RFQ", style="Muted.TLabel").pack(anchor="w")
        self.notes = ScrolledText(review, width=30, height=3, wrap="word")
        self.notes.pack(fill="x")
        buttons = ttk.Frame(review)
        buttons.pack(fill="x", pady=8)
        ttk.Button(buttons, text="Add line", command=self.add).pack(side="left")
        ttk.Button(buttons, text="Remove line", command=self.remove).pack(side="left", padx=6)

        self.rebuild()
        self.set_status(skipped, paste)
        if paste:
            self.source.focus_set()

    def set_status(self, skipped, paste=False):
        need = sum(1 for r in self.rows if (r.get("extraction") or {}).get("needs_review"))
        if self.rows:
            msg = f"{len(self.rows)} line(s) found automatically" + (f"; {need} need a look (amber)" if need else "; all fields found with high confidence") + \
                  ". Select a line to correct it. Then create the quotation: every line is checked against your stock and sales history."
        elif paste:
            msg = "Paste the enquiry (e-mail, table or list), then click Find RFQ lines."
        else:
            msg = "No RFQ lines were recognised in this document. Use Add line and type the lines from the original text on the left."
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
        ex = row.get("extraction") or {}
        conf = ex.get("confidence")
        check = "" if conf is None else ("check" if ex.get("needs_review") else "ok") + (f" {conf:.0%}" if conf else "")
        return tuple(row.get(k, "") for k, _, _ in COLUMNS[:-1]) + (check,)

    def tags(self, row):
        ex = row.get("extraction") or {}
        if not ex:
            return ()
        return ("warn",) if ex.get("needs_review") else ("ok",)

    def load_line(self, index):
        self.current = index
        row = self.rows[index] if index is not None else {}
        for key, value in self.variables.items():
            value.set(row.get(key, "") if key != "rfq_uom" else (row.get("rfq_uom") or ""))
        self.notes.delete("1.0", "end")
        self.notes.insert("1.0", row.get("rfq_spec", ""))
        ex = row.get("extraction") or {}
        self.notes_label.set(("Found in: " + ex["source"][:220] + ("" if not ex.get("notes") else "\n" + "; ".join(ex["notes"]))) if ex.get("source") else "")

    def commit(self):
        if self.current is None:
            return
        row = self.rows[self.current]
        for key, value in self.variables.items():
            row[key] = value.get().strip()
        row["rfq_title"] = row.get("title", "")
        row["rfq_spec"] = self.notes.get("1.0", "end-1c").strip()
        self.tree.item(str(self.current), values=self.values(row), tags=self.tags(row))

    def select(self, _):
        selected = self.tree.selection()
        if selected and int(selected[0]) != self.current:
            self.commit()
            self.load_line(int(selected[0]))

    def rebuild(self, index=0):
        self.tree.delete(*self.tree.get_children())
        for i, row in enumerate(self.rows):
            self.tree.insert("", "end", iid=str(i), values=self.values(row), tags=self.tags(row))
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
            out = []
            for row in self.rows:
                r = make_item(row.get("id", ""), row.get("title", ""), row.get("rfq_uom", ""), row.get("qty", ""), row.get("rfq_spec", ""),
                              row.get("rfq_material", ""), row.get("rfq_make", ""), row.get("rfq_catalog", ""))
                if row.get("extraction"):
                    r["extraction"] = row["extraction"]
                out.append(r)
            if not out:
                raise ValueError("Add at least one RFQ line.")
            if len({r["id"].casefold() for r in out}) != len(out):
                raise ValueError("Give each RFQ line a unique item number.")
        except ValueError as exc:
            messagebox.showerror("Review RFQ lines", str(exc), parent=self.window)
            return
        if self.accept(out, self.window):
            self.window.destroy()
