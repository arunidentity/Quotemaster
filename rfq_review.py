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
    def __init__(self, parent, title, accept, source="", rows=(), skipped=0, paste=False, accept_label="Create quotation from these lines"):
        import gui_widgets as W
        from gui_theme import colors, px, font
        self.accept = accept
        self.rows = [dict(r) for r in rows]
        self.current = None
        c = colors()
        self.window = tk.Toplevel(parent)
        self.window.title(title)
        sw, sh = self.window.winfo_screenwidth(), self.window.winfo_screenheight()
        self.window.geometry("%dx%d" % (min(px(1240), sw - px(40)), min(px(780), sh - px(90))))
        self.window.minsize(min(px(900), sw - px(40)), min(px(560), sh - px(90)))
        self.window.configure(bg=c["bg"])
        self.window.transient(parent)
        self.window.grab_set()
        actions = tk.Frame(self.window, bg=c["bg"])
        actions.pack(side="bottom", fill="x", padx=px(18), pady=px(12))
        W.RoundButton(actions, accept_label, "check", kind="success", command=self.submit).pack(side="right")
        W.RoundButton(actions, "Cancel", kind="secondary", command=self.window.destroy).pack(side="right", padx=(0, px(8)))
        self.status = tk.StringVar()
        tk.Label(actions, textvariable=self.status, bg=c["bg"], fg=c["muted"], font=font("small"), justify="left", anchor="w", wraplength=px(760)).pack(side="left")
        head = tk.Frame(self.window, bg=c["bg"])
        head.pack(fill="x", padx=px(20), pady=(px(14), px(6)))
        tk.Label(head, text="Review the extracted RFQ lines", bg=c["bg"], fg=c["text"], font=font("h2", True)).pack(anchor="w")
        tk.Label(head, text="QuoteMaster found these lines automatically. Amber lines need a look (low confidence or something the RFQ does not state). "
                            "Nothing is invented: blank means the RFQ does not say it.", bg=c["bg"], fg=c["muted"], font=font("small"), wraplength=px(1100), justify="left").pack(anchor="w")
        panes = ttk.Panedwindow(self.window, orient="horizontal")
        panes.pack(fill="both", expand=True, padx=px(20), pady=(0, px(4)))
        left = W.Card(panes, radius=12, pad=12)
        right = W.Card(panes, radius=12, pad=14)
        panes.add(left, weight=2)
        panes.add(right, weight=5)

        tk.Label(left.body, text="E-MAIL TEXT  (Ctrl+V to paste)" if paste else "ORIGINAL DOCUMENT TEXT", bg=c["surface"], fg=c["muted"], font=(font("small")[0], 8, "bold")).pack(anchor="w", pady=(0, px(4)))
        if paste:
            W.RoundButton(left.body, "Find RFQ lines", "search", kind="primary", outer="surface", command=self.detect).pack(side="bottom", anchor="w", pady=(px(8), 0))
        wrap = tk.Frame(left.body, bg=c["surface"])
        wrap.pack(fill="both", expand=True)
        self.source = tk.Text(wrap, width=34, height=20, wrap="word", undo=paste, bd=0, highlightthickness=0, padx=px(6), pady=px(4))
        ys = ttk.Scrollbar(wrap, command=self.source.yview)
        self.source.configure(yscrollcommand=ys.set)
        ys.pack(side="right", fill="y")
        self.source.pack(fill="both", expand=True)
        self.source.insert("1.0", source)
        if not paste:
            self.source.configure(state="disabled")

        rb = right.body
        listing = tk.Frame(rb, bg=c["surface"])
        listing.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(listing, columns=[x[0] for x in COLUMNS], show="headings", selectmode="browse", height=7)
        for key, label, width in COLUMNS:
            self.tree.heading(key, text=label, anchor="w")
            self.tree.column(key, width=px(width), stretch=key == "title", anchor="w")
        scroll = ttk.Scrollbar(listing, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.select)
        if gui_theme:
            gui_theme.tag_rows(self.tree)

        fields = tk.Frame(rb, bg=c["surface"])
        fields.pack(fill="x", pady=(px(10), 0))
        for col in range(3):
            fields.columnconfigure(col, weight=1, uniform="rf")
        self.variables = {}
        order = [k for k, _ in FIELDS if k != "title"]
        for key, label in FIELDS:
            box = tk.Frame(fields, bg=c["surface"])
            if key == "title":
                box.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(0, px(6)))
            else:
                idx = order.index(key)
                box.grid(row=idx // 3, column=idx % 3, sticky="ew", padx=(0, px(8)), pady=(0, px(6)))
            tk.Label(box, text=label.upper(), bg=c["surface"], fg=c["muted"], font=(font("small")[0], 8, "bold")).pack(anchor="w", pady=(0, px(2)))
            value = tk.StringVar()
            self.variables[key] = value
            W.RoundEntry(box, textvariable=value).pack(fill="x")
        self.notes_label = tk.StringVar()
        tk.Label(rb, textvariable=self.notes_label, bg=c["surface"], fg=c["muted"], font=font("small"), wraplength=px(760), justify="left", anchor="w").pack(anchor="w", pady=(0, px(4)))
        tk.Label(rb, text="SPECIFICATIONS / NOTES FROM THE RFQ", bg=c["surface"], fg=c["muted"], font=(font("small")[0], 8, "bold")).pack(anchor="w", pady=(0, px(2)))
        nb = W.RoundText(rb, height=3)
        nb.pack(fill="x")
        self.notes = nb.text
        buttons = tk.Frame(rb, bg=c["surface"])
        buttons.pack(fill="x", pady=(px(8), 0))
        W.RoundButton(buttons, "Add line", "add", kind="secondary", compact=True, outer="surface", command=self.add).pack(side="left")
        W.RoundButton(buttons, "Remove line", "archive", kind="secondary", compact=True, outer="surface", command=self.remove).pack(side="left", padx=px(6))
        gui_theme.restyle_text(self.source)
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
            return ("odd",)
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
