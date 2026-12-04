"""Step 1 of New Quote - Enter RFQ (V2.4.0).

Three ways to give QuoteMaster the customer's enquiry, usable together in ONE quotation:
  1. paste the e-mail text,  2. upload one or more files (PDF, Word, Excel, CSV, text, pictures/scans),  3. type the items or add them in the table.
Every method adds lines to the same quotation (`ed.job["items"]`). The original text is kept with the quotation. Commercial details found in an
e-mail (delivery, payment, validity, RFQ reference, concerned person) are only OFFERED - the user presses a button to use them."""
import tkinter as tk
from pathlib import Path
from decimal import Decimal, InvalidOperation
from subprocess import TimeoutExpired
from tkinter import filedialog, messagebox, ttk
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

import gui_theme
import gui_widgets as W
from gui_theme import colors, px
from qm import newjob, rfqmix

COLS = (("id", "No.", 44), ("make", "Make", 120), ("cat", "Cat. No.", 120), ("title", "Description", 330), ("qty", "Qty", 56), ("uom", "Unit", 56),
        ("src", "Came from", 100), ("check", "Check", 150))
EXAMPLE = "Gilson F171703 - 10 nos\nThermo 368632 - 20 nos\nDelivery 30 days\nPayment 60 days"


def _cap(parent, text, bg="surface"):
    return tk.Label(parent, text=text, bg=colors()[bg], fg=colors()["muted"], font=(gui_theme.FONT, 8, "bold"))


class LineDialog(tk.Toplevel):
    """Add or correct one item (plain language labels)."""

    def __init__(self, parent, item, on_ok, stock_pick=False):
        super().__init__(parent)
        c = colors()
        self.on_ok, self.item, self.stock_pick = on_ok, item, stock_pick
        self.title("Item details")
        self.configure(bg=c["bg"])
        self.transient(parent.winfo_toplevel())
        self.grab_set()
        card = W.Card(self, radius=12, pad=16)
        card.pack(fill="both", expand=True, padx=px(14), pady=px(14))
        self.f = {}
        fields = [("make", "Make (brand)"), ("catalog", "Catalogue number"), ("title", "Description"), ("qty", "Quantity"), ("uom", "Unit (for example pcs, box, pack)")]
        if stock_pick:
            fields.append(("price", "Your unit selling price in AED (optional)"))
        for key, label in fields:
            _cap(card.body, label.upper()).pack(anchor="w", pady=(px(6), px(2)))
            e = W.RoundEntry(card.body, width=46)
            e.pack(fill="x")
            e.set(str(item.get({"catalog": "rfq_catalog", "make": "rfq_make"}.get(key, key)) or item.get(key, "") or ""))
            self.f[key] = e
        bar = tk.Frame(card.body, bg=c["surface"])
        bar.pack(fill="x", pady=(px(14), 0))
        W.RoundButton(bar, "Save item", "check", kind="success", outer="surface", command=self._ok).pack(side="right")
        W.RoundButton(bar, "Cancel", kind="secondary", outer="surface", command=self.destroy).pack(side="right", padx=(0, px(8)))
        self.bind("<Escape>", lambda e: self.destroy())
        self.f["qty" if stock_pick else "title"].focus_set()
        self.bind("<Return>", lambda e: self._ok())

    def _ok(self):
        v = {k: w.get().strip() for k, w in self.f.items()}
        if not (v["title"] or v["catalog"]):
            messagebox.showerror("Item needs a description", "Type a description or a catalogue number.", parent=self)
            return
        if not v["qty"]:
            messagebox.showerror("Quantity needed", "Type the quantity the customer asked for.", parent=self)
            return
        try:
            q = Decimal(v["qty"].replace(",", ""))
            if not q.is_finite() or q <= 0:
                raise ValueError
        except (ValueError, InvalidOperation):
            messagebox.showerror("Quantity", "The quantity must be a number above zero, for example 10.", parent=self)
            return
        if self.stock_pick and not v["uom"]:
            messagebox.showerror("Unit needed", "The stock export may not specify a unit. Enter the actual unit you intend to quote.", parent=self)
            return
        if v.get("price"):
            try:
                price = Decimal(v["price"].replace(",", ""))
                if not price.is_finite() or price <= 0:
                    raise ValueError
            except (ValueError, InvalidOperation):
                messagebox.showerror("Price", "Enter a positive AED selling price, or leave it blank to price later.", parent=self)
                return
        self.on_ok(v)
        self.destroy()


class StockPicker(tk.Toplevel):
    """Keyboard-friendly stock lookup; book stock never becomes an ex-stock promise."""
    def __init__(self, parent, db_context, on_pick):
        super().__init__(parent)
        self.title("Find an item in MILAB stock")
        self.geometry("820x390")
        self.transient(parent)
        self.grab_set()
        self.db_context, self.on_pick, self.rows, self.pending = db_context, on_pick, [], None
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.query = tk.StringVar()
        field = ttk.Entry(self, textvariable=self.query)
        field.pack(fill="x", padx=12, pady=(12, 4))
        self.note = tk.StringVar(value="Type a catalogue number or at least two letters from the description.")
        ttk.Label(self, textvariable=self.note, wraplength=780).pack(fill="x", padx=12)
        self.tree = ttk.Treeview(self, columns=("code", "desc", "qty"), show="headings", selectmode="browse")
        for col, title, width in (("code", "Catalogue no.", 135), ("desc", "Description", 520), ("qty", "Book qty", 85)):
            self.tree.heading(col, text=title)
            self.tree.column(col, width=width, stretch=col == "desc")
        self.tree.pack(expand=True, fill="both", padx=12, pady=8)
        ttk.Button(self, text="Use selected item", command=self.pick).pack(anchor="e", padx=12, pady=(0, 12))
        self.query.trace_add("write", self.queue)
        field.bind("<Down>", lambda e: self.tree.focus_set())
        self.bind("<Escape>", lambda e: self.close())
        self.bind("<Return>", lambda e: self.pick())
        self.tree.bind("<Double-1>", lambda e: self.pick() if self.tree.identify_row(e.y) else None)
        field.focus_set()

    def queue(self, *_):
        if self.pending:
            self.after_cancel(self.pending)
        self.pending = self.after(110, self.search)

    def search(self):
        from qm.starter import search_stock
        if self.pending:
            self.after_cancel(self.pending)
            self.pending = None
        self.tree.delete(*self.tree.get_children())
        self.rows = []
        try:
            with self.db_context() as db:
                stamp, self.rows = search_stock(db, self.query.get())
        except Exception:
            self.note.set("Stock could not be opened. You can still enter the item manually.")
            return
        if stamp:
            self.note.set(f"Book stock as of {stamp}. Check current stock and reservations before promising delivery. {len(self.rows)} result(s).")
        else:
            self.note.set("No dated stock imported. You can still enter the item manually.")
        for i, r in enumerate(self.rows):
            self.tree.insert("", "end", iid=str(i), values=(r["sku"] or "", r["description"], r["qty_on_hand"] or ""))
        if self.rows:
            self.tree.selection_set("0")
            self.tree.focus("0")

    def close(self):
        if self.pending:
            self.after_cancel(self.pending)
            self.pending = None
        self.destroy()

    def pick(self):
        if self.pending:
            self.search()
        sel = self.tree.selection()
        if sel:
            row = self.rows[int(sel[0])]
            self.close()
            self.on_pick(row)


class RfqInputPage(tk.Frame):
    def __init__(self, parent, ed):
        super().__init__(parent, bd=0, highlightthickness=0)
        self.ed = ed
        c = colors()
        self.found = {}
        self.scroll = W.ScrollFrame(self)
        self.scroll.pack(fill="both", expand=True)
        body = self.scroll.inner
        body.columnconfigure(0, weight=1)
        pad = px(20)
        # ---- 1 paste
        a = W.Card(body, radius=12, pad=14)
        a.grid(row=0, column=0, sticky="ew", padx=pad, pady=(px(14), px(8)))
        tk.Label(a.body, text="1   Paste the customer's e-mail", bg=c["surface"], fg=c["text"], font=(gui_theme.FONT, 11, "bold")).pack(anchor="w")
        tk.Label(a.body, text="Copy the whole e-mail and paste it here (Ctrl+V). QuoteMaster finds the items, customer and terms.", bg=c["surface"], fg=c["muted"], font=gui_theme.font("small")).pack(anchor="w", pady=(0, px(6)))
        self.email_box = W.RoundText(a.body, height=6)
        self.email_box.pack(fill="x")
        W.RoundButton(a.body, "Read this e-mail", "search", kind="primary", outer="surface", command=self.read_email).pack(anchor="e", pady=(px(8), 0))
        # ---- 2 upload
        b = W.Card(body, radius=12, pad=14)
        b.grid(row=1, column=0, sticky="ew", padx=pad, pady=(0, px(8)))
        tk.Label(b.body, text="2   Upload a file", bg=c["surface"], fg=c["text"], font=(gui_theme.FONT, 11, "bold")).pack(side="left")
        W.RoundButton(b.body, "Choose file(s)", "import", kind="primary", outer="surface", command=self.upload).pack(side="right")
        tk.Label(b.body, text="PDF, Word, Excel, CSV, text, e-mail file, photo or scan", bg=c["surface"], fg=c["muted"], font=gui_theme.font("small")).pack(side="left", padx=px(14))
        # ---- 3 type
        t = W.Card(body, radius=12, pad=14)
        t.grid(row=2, column=0, sticky="ew", padx=pad, pady=(0, px(8)))
        tk.Label(t.body, text="3   Type the items", bg=c["surface"], fg=c["text"], font=(gui_theme.FONT, 11, "bold")).pack(anchor="w")
        tk.Label(t.body, text="One item per line, for example:  " + EXAMPLE.split("\n")[0] + "   (you may add Delivery and Payment lines too)", bg=c["surface"], fg=c["muted"], font=gui_theme.font("small")).pack(anchor="w", pady=(0, px(6)))
        self.type_box = W.RoundText(t.body, height=4)
        self.type_box.pack(fill="x")
        row = tk.Frame(t.body, bg=c["surface"])
        row.pack(fill="x", pady=(px(8), 0))
        W.RoundButton(row, "Add these items", "add", kind="primary", outer="surface", command=self.read_typed).pack(side="right")
        W.RoundButton(row, "Search MILAB stock", "search", kind="success", outer="surface", command=self.add_stock).pack(side="left")
        W.RoundButton(row, "Add one item by hand", "add", kind="secondary", outer="surface", command=self.add_line).pack(side="right", padx=(0, px(8)))
        # ---- found details
        self.found_card = W.Card(body, radius=12, pad=12)
        self.found_text = tk.StringVar()
        tk.Label(self.found_card.body, textvariable=self.found_text, bg=c["surface"], fg=c["text"], font=gui_theme.font("body"), justify="left", anchor="w", wraplength=px(760)).pack(side="left", fill="x", expand=True)
        W.RoundButton(self.found_card.body, "Use these details", "check", kind="success", outer="surface", command=self.apply_found).pack(side="right")
        # ---- table
        d = W.Card(body, radius=12, pad=14)
        d.grid(row=4, column=0, sticky="nsew", padx=pad, pady=(0, px(14)))
        head = tk.Frame(d.body, bg=c["surface"])
        head.pack(fill="x", pady=(0, px(6)))
        self.count = tk.StringVar(value="Items in this quotation: 0")
        tk.Label(head, textvariable=self.count, bg=c["surface"], fg=c["text"], font=(gui_theme.FONT, 11, "bold")).pack(side="left")
        for text, icon, fn in (("Remove", "archive", self.remove_line), ("Duplicate", "add", self.dup_line), ("Correct item", "edit", self.edit_line), ("Check repeated items", "checks", self.check_dups)):
            W.RoundButton(head, text, icon, kind="secondary", compact=True, outer="surface", command=fn).pack(side="right", padx=(px(6), 0))
        wrap = tk.Frame(d.body, bg=c["surface"])
        wrap.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(wrap, columns=[x[0] for x in COLS], show="headings", selectmode="browse", height=8)
        for k, lab, w in COLS:
            self.tree.heading(k, text=lab, anchor="w")
            self.tree.column(k, width=px(w), minwidth=px(36), stretch=(k == "title"), anchor="w")
        ys = ttk.Scrollbar(wrap, command=self.tree.yview)
        self.tree.configure(yscrollcommand=ys.set)
        ys.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        gui_theme.tag_rows(self.tree)
        self.tree.bind("<Double-1>", lambda e: self.edit_line())
        self.note = tk.StringVar(value="Amber lines need a look: the enquiry did not state everything clearly. Double-click a line to correct it.")
        tk.Label(d.body, textvariable=self.note, bg=c["surface"], fg=c["muted"], font=gui_theme.font("small"), anchor="w", justify="left", wraplength=px(900)).pack(anchor="w", pady=(px(6), 0))

    # ------------------------------------------------------------------ table
    @property
    def items(self):
        return self.ed.job["items"]

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        warn = {}
        for w in rfqmix.quantity_warnings(self.items):
            warn.setdefault(w.split(":")[0].replace("Line ", "").strip(), []).append(w.split(": ", 1)[-1])
        dup_idx = {i for g in rfqmix.find_duplicates(self.items) for i in g["indexes"]}
        for i, it in enumerate(self.items):
            ex = it.get("extraction") or {}
            flags = list(warn.get(str(it.get("id")), []))
            if ex.get("needs_review"):
                flags.append("please check")
            if i in dup_idx:
                flags.append("repeated?")
            if not str(it.get("rfq_catalog") or it.get("catalog") or "").strip() and not ex:
                pass
            self.tree.insert("", "end", iid=str(i), tags=("warn",) if flags else (("odd",) if i % 2 == 0 else ("even",)),
                             values=(it.get("id", ""), it.get("rfq_make") or it.get("make", ""), it.get("rfq_catalog") or it.get("catalog", ""), it.get("title", ""),
                                     it.get("qty", ""), it.get("uom", ""), it.get("source", ""), ", ".join(flags)))
        self.count.set("Items in this quotation: %d" % len(self.items))

    def _sel(self):
        s = self.tree.selection()
        if not s:
            messagebox.showinfo("Choose an item", "Click an item in the table first.", parent=self.ed.root)
            return None
        return int(s[0])

    def _touch(self):
        self.ed.current = None
        newjob.sync_expected(self.ed.job)
        self.ed.changed()
        self.refresh()

    def add_stock(self):
        def pick(row):
            entry = {"catalog": row["sku"], "make": row["manufacturer"], "title": row["description"], "uom": row["uom"]}
            LineDialog(self.ed.root, entry, lambda v: self.add_offer_line(v, "MILAB stock lookup"), stock_pick=True)
        StockPicker(self.ed.root, self.ed.library_db, pick)

    def add_offer_line(self, v, source):
        from qm.workflow import record_price_edit
        row = {"title": v["title"], "uom": v["uom"] or "EA", "qty": v["qty"], "rfq_uom": v["uom"], "rfq_qty": v["qty"],
               "rfq_title": v["title"], "rfq_make": v["make"], "rfq_catalog": v["catalog"]}
        it = newjob.append_rows(self.ed.job, [row], source=source)[0]
        if v.get("price"):
            record_price_edit(self.ed.job, it["row_id"], v["price"], "operator", "Unit selling price entered in quote")
            newjob.sync_price_status(it)
        self._touch()

    def add_line(self):
        LineDialog(self.ed.root, {}, lambda v: self.add_offer_line(v, "typed"))

    def edit_line(self):
        i = self._sel()
        if i is None:
            return
        it = self.items[i]

        def ok(v):
            it.update({"title": v["title"], "qty": v["qty"], "rfq_qty": v["qty"], "uom": v["uom"] or "EA", "rfq_uom": v["uom"],
                       "rfq_make": v["make"], "rfq_catalog": v["catalog"], "rfq_title": v["title"]})
            if not it.get("make"):
                it["make"] = v["make"]
            if not it.get("catalog"):
                it["catalog"] = v["catalog"]
            it.pop("identification", None)
            self._touch()
        LineDialog(self.ed.root, it, ok)

    def dup_line(self):
        i = self._sel()
        if i is None:
            return
        import copy
        new = copy.deepcopy(self.items[i])
        new.pop("identification", None)
        new["row_id"] = "r%d" % (len(self.items) + 1)
        new["id"] = str(len(self.items) + 1)
        new["source"] = "copy"
        self.items.insert(i + 1, new)
        self.renumber()

    def remove_line(self):
        i = self._sel()
        if i is None:
            return
        if messagebox.askyesno("Remove item", "Remove this item from the quotation?", parent=self.ed.root):
            del self.items[i]
            self.renumber()

    def renumber(self):
        for n, it in enumerate(self.items, 1):
            it["id"] = str(n)
        self._touch()

    def check_dups(self, quiet=False):
        groups = rfqmix.find_duplicates(self.items)
        if not groups:
            if not quiet:
                messagebox.showinfo("Repeated items", "No repeated items were found.", parent=self.ed.root)
            return
        decisions = {}
        for g in groups:
            ids = ", ".join(str(self.items[i].get("id")) for i in g["indexes"])
            names = "\n".join("   %s. %s" % (self.items[i].get("id"), (self.items[i].get("title") or self.items[i].get("rfq_catalog") or "")[:70]) for i in g["indexes"])
            ans = messagebox.askyesnocancel("Repeated item", "Items %s look like the same product (%s):\n\n%s\n\nYes = merge them into one line (quantities are added).\nNo = keep them as separate lines." % (ids, g["why"], names), parent=self.ed.root)
            if ans is None:
                return
            decisions[g["indexes"][0]] = "merge" if ans else "keep"
        rows, notes = rfqmix.resolve_duplicates(self.items, decisions)
        self.ed.job["items"][:] = rows
        self._touch()
        if notes:
            messagebox.showinfo("Repeated items", "\n".join(notes), parent=self.ed.root)

    # ------------------------------------------------------------------ inputs
    def _remember_source(self, kind, name, text):
        j = self.ed.job
        j.setdefault("rfq_source", []).append({"kind": kind, "name": name, "text": text})

    def _review(self, title, source, rows, skipped, kind, name):
        from rfq_review import Review

        def accept(out, window):
            newjob.append_rows(self.ed.job, out, source=kind)
            self._remember_source(kind, name, source)
            self._touch()
            self.ed.root.after(150, lambda: self.check_dups(quiet=True))
            return True
        Review(self.ed.root, title, accept, source, rows, skipped, accept_label="Add these lines to the quotation")

    def read_email(self):
        raw = self.email_box.text.get("1.0", "end-1c").strip()
        if not raw:
            messagebox.showinfo("E-mail", "Paste the customer's e-mail into the box first.", parent=self.ed.root)
            return
        from rfq_import import text_rows
        try:
            rows, skipped = text_rows(raw)
        except ValueError as exc:
            messagebox.showerror("E-mail", str(exc), parent=self.ed.root)
            return
        self.offer_found(rfqmix.read_commercial(raw))
        if not rows:
            self._remember_source("email", "pasted e-mail", raw)
            messagebox.showinfo("E-mail", "No items could be read from this e-mail automatically.\nThe e-mail text is kept. Add the items in box 3 or with 'Add one item by hand'.", parent=self.ed.root)
            return
        self._review("Check the items found in the e-mail", raw, rows, skipped, "email", "pasted e-mail")
        self.email_box.text.delete("1.0", "end")

    def read_typed(self):
        raw = self.type_box.text.get("1.0", "end-1c").strip()
        if not raw:
            messagebox.showinfo("Items", "Type the items first, one per line, for example:\n\n" + EXAMPLE, parent=self.ed.root)
            return
        from rfq_import import text_rows
        try:
            rows, skipped = text_rows(raw)
        except ValueError as exc:
            messagebox.showerror("Items", str(exc), parent=self.ed.root)
            return
        self.offer_found(rfqmix.read_commercial(raw))
        if not rows:
            messagebox.showinfo("Items", "No item could be read. Write each line like:  Gilson F171703 - 10 nos", parent=self.ed.root)
            return
        self._review("Check the typed items", raw, rows, skipped, "typed", "typed text")
        self.type_box.text.delete("1.0", "end")

    def upload(self):
        paths_ = filedialog.askopenfilenames(parent=self.ed.root, title="Choose the enquiry file(s)", filetypes=[
            ("Enquiry files", ("*.pdf", "*.docx", "*.doc", "*.docm", "*.rtf", "*.xlsx", "*.xlsm", "*.csv", "*.tsv", "*.txt", "*.eml", "*.jpg", "*.jpeg", "*.png", "*.tif", "*.tiff")),
            ("All files", "*.*")])
        from rfq_import import read_file
        for path in paths_:
            name = Path(path).name
            try:
                source, rows, skipped = W.run_with_progress(self.ed.root, "Reading the enquiry…", lambda p=path: read_file(p), "Finding the items in " + name)
            except (OSError, ValueError, ParseError, KeyError, BadZipFile, TimeoutExpired) as exc:
                messagebox.showerror("Could not read the file", "%s\n\n%s\n\nYou can add the items by typing them in box 3." % (name, exc), parent=self.ed.root)
                continue
            if not (source or "").strip():
                messagebox.showerror("Could not read the file", "No readable text was found in %s.\nFor a scan, check the photo is clear, or type the items in box 3." % name, parent=self.ed.root)
                continue
            self.offer_found(rfqmix.read_commercial(source))
            if not rows:
                self._remember_source("file", name, source)
                messagebox.showinfo("No items found", "No items could be read from %s.\nAdd them in box 3 or by hand." % name, parent=self.ed.root)
                continue
            self._review("Check the items found in " + name, source, rows, skipped, "file", name)

    # ------------------------------------------------------------------ details found in the e-mail
    def offer_found(self, found):
        useful = {k: v for k, v in found.items() if v and k in ("delivery", "payment", "validity", "rfq_ref", "concerned", "organisation")}
        if not useful:
            return
        self.found.update(useful)
        labels = (("organisation", "Customer"), ("concerned", "Concerned person"), ("rfq_ref", "Enquiry reference"), ("delivery", "Delivery"), ("payment", "Payment"), ("validity", "Validity"))
        self.found_text.set("Found in the enquiry:   " + "   |   ".join("%s: %s" % (lab, self.found[k]) for k, lab in labels if self.found.get(k)))
        self.found_card.grid(row=3, column=0, sticky="ew", padx=px(20), pady=(0, px(8)))

    def apply_found(self):
        self.ed.apply_found(self.found)
        self.found_card.grid_forget()
        self.found = {}
