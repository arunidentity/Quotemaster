"""Editable QuoteMaster desktop window."""
from pathlib import Path
from contextlib import contextmanager
import json
import os
import shutil
import sys
import tempfile
from subprocess import TimeoutExpired
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from qm import paths, maintenance, converters
from quotemaster import HERE, META, FIELDS, MULTI, blank, read_json, render, validation, export_pdf
from qm.schema import migrate_job, new_job
from qm.export import export_job, internal_report
from qm.gates import evaluate, traffic
from qm import workflow as wf
from tkinter import simpledialog
from rfq_import import read_file
from rfq_review import Review
import gui_theme
from gui_dashboard import Dashboard


NAV = [("WORK", [("dashboard", "Dashboard", "show_dashboard"), ("import", "Import RFQ file", "import_rfq"), ("paste", "Paste e-mail enquiry", "paste_rfq"),
                 ("workspace", "Quotation workspace", "show_workspace")]),
       ("CHECK", [("stock", "Stock and prices", "stock_prices"), ("checks", "Review checks", "review"), ("release", "Release and approval", "release"),
                  ("export", "Export quotation", "export")]),
       ("DATA", [("datacenter", "Data Center", "data_center"), ("finance", "Finance check", "finance_check"), ("backup", "Backup and data", "data_menu")])]
ITEM_COLUMNS = (("id", "RFQ", 46, False), ("make", "Make", 140, False), ("catalog", "Cat. No.", 110, False), ("qty", "Qty", 60, False),
                ("uom", "Unit", 60, False), ("title", "Description", 280, True), ("match", "Identification", 130, False), ("sugg", "Suggested AED", 116, False))
STATUS_TAG = {"VERIFIED": "ok", "PROBABLE": "warn", "SUGGESTION": "warn", "NOT FOUND": "bad", "NO LOCAL DATA": "muted"}


class Editor:
    def __init__(self, root):
        self.root = root
        root.title("QuoteMaster %s | MILAB" % paths.version())
        root.geometry("1280x800")
        root.minsize(1000, 680)
        gui_theme.apply(root, gui_theme.load_mode())
        self.job = new_job()
        self.current = None
        self.dirty = False
        self.page = None
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.columnconfigure(1, weight=1)
        root.rowconfigure(0, weight=1)
        self.build_sidebar()
        main = ttk.Frame(root)
        main.grid(row=0, column=1, sticky="nsew")
        main.columnconfigure(0, weight=1)
        main.rowconfigure(1, weight=1)
        header = ttk.Frame(main, style="Header.TFrame", padding=(24, 14))
        header.grid(row=0, column=0, sticky="ew")
        header.columnconfigure(0, weight=1)
        self.page_title = tk.StringVar(value="Dashboard")
        self.page_sub = tk.StringVar(value="")
        ttk.Label(header, textvariable=self.page_title, style="H1.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(header, textvariable=self.page_sub, style="HeaderMuted.TLabel").grid(row=1, column=0, sticky="w")
        self.state_chip = ttk.Label(header, text="", style="ChipInfo.TLabel")
        self.state_chip.grid(row=0, column=1, rowspan=2, sticky="e", padx=(8, 0))
        ttk.Separator(main).grid(row=0, column=0, sticky="sew")
        content = ttk.Frame(main, padding=(20, 16, 20, 8))
        content.grid(row=1, column=0, sticky="nsew")
        content.columnconfigure(0, weight=1)
        content.rowconfigure(0, weight=1)
        self.status = tk.StringVar()
        bar = ttk.Frame(main, style="Header.TFrame", padding=(24, 6))
        bar.grid(row=2, column=0, sticky="ew")
        ttk.Label(bar, textvariable=self.status, style="HeaderMuted.TLabel").pack(side="left")
        ttk.Label(bar, text="Data: %s" % paths.data_dir(), style="HeaderMuted.TLabel").pack(side="right")
        self.pages = {"dashboard": ttk.Frame(content), "workspace": ttk.Frame(content)}
        for p in self.pages.values():
            p.grid(row=0, column=0, sticky="nsew")
        self.build_workspace(self.pages["workspace"])
        self.dashboard = Dashboard(self, self.pages["dashboard"])
        self.load(new_job(), "New quotation")
        self.show_dashboard()

    # ------------------------------------------------------------------ shell
    def build_sidebar(self):
        side = ttk.Frame(self.root, style="Sidebar.TFrame", width=232)
        side.grid(row=0, column=0, sticky="ns")
        side.grid_propagate(False)
        side.pack_propagate(False)
        top = ttk.Frame(side, style="Sidebar.TFrame", padding=(20, 22, 20, 18))
        top.pack(fill="x")
        ttk.Label(top, text="QuoteMaster", style="SidebarTitle.TLabel").pack(anchor="w")
        ttk.Label(top, text="MILAB sales assistant", style="SidebarMuted.TLabel").pack(anchor="w")
        ttk.Label(top, text="Version %s" % paths.version(), style="SidebarMuted.TLabel").pack(anchor="w")
        self.nav = {}
        for section, items in NAV:
            ttk.Label(side, text=section, style="SidebarSection.TLabel", padding=(20, 12, 0, 4)).pack(fill="x")
            for key, label, fn in items:
                b = ttk.Button(side, text=label, style="Nav.TButton", command=lambda f=fn: getattr(self, f)())
                b.pack(fill="x")
                self.nav[key] = b
        bottom = ttk.Frame(side, style="Sidebar.TFrame", padding=(12, 12))
        bottom.pack(side="bottom", fill="x")
        self.theme_btn = ttk.Button(bottom, text="", style="Nav.TButton", command=self.toggle_theme)
        self.theme_btn.pack(fill="x")
        self.theme_btn.configure(text="Dark mode" if gui_theme.mode() == "light" else "Light mode")

    def set_nav(self, key):
        for k, b in self.nav.items():
            b.configure(style="NavActive.TButton" if k == key else "Nav.TButton")

    def toggle_theme(self):
        m = "dark" if gui_theme.mode() == "light" else "light"
        gui_theme.apply(self.root, m)
        gui_theme.save_mode(m)
        self.theme_btn.configure(text="Dark mode" if m == "light" else "Light mode")
        for w in (self.internal, *[x for x in self.fields.values() if isinstance(x, tk.Text)], self.ident_text):
            gui_theme.restyle_text(w)
        gui_theme.tag_rows(self.tree)
        self.dashboard.refresh()

    def show_dashboard(self):
        self.commit()
        self.pages["dashboard"].tkraise()
        self.page = "dashboard"
        self.set_nav("dashboard")
        self.page_title.set("Dashboard")
        self.page_sub.set("Import an enquiry and QuoteMaster extracts, identifies and prepares the lines for your review.")
        self.state_chip.grid_remove()
        self.dashboard.refresh()

    def show_workspace(self):
        self.pages["workspace"].tkraise()
        self.page = "workspace"
        self.set_nav("workspace")
        m = self.job.get("meta", {})
        self.page_title.set("Quotation workspace")
        self.page_sub.set("%s  ·  %d line(s)" % (m.get("customer") or "No customer yet", len(self.job.get("items", []))))
        self.state_chip.grid()
        self.update_chip()

    def update_chip(self):
        try:
            job = migrate_job(self.job)
            w = job["workflow"]
            light = traffic(evaluate(job), w["waivers"], w["acks"])
            st = wf.effective_state(job)
        except Exception:
            light, st = "RED", "DRAFT"
        style = {"GREEN": "ChipOk.TLabel", "AMBER": "ChipWarn.TLabel", "RED": "ChipBad.TLabel"}[light]
        self.state_chip.configure(text="%s  ·  release check %s" % (st, light), style=style)

    # ------------------------------------------------------------------ workspace
    def build_workspace(self, page):
        page.columnconfigure(0, weight=1)
        page.rowconfigure(1, weight=1)
        tools = ttk.Frame(page)
        tools.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        ttk.Button(tools, text="Identify products", style="Accent.TButton", command=self.identify_products).pack(side="left")
        ttk.Button(tools, text="Accept suggested prices", command=self.accept_prices).pack(side="left", padx=6)
        ttk.Button(tools, text="Stock and prices", command=self.stock_prices).pack(side="left")
        for label, fn in (("Export quotation", self.export), ("Save job", self.save), ("Open job", self.open), ("New", self.new)):
            ttk.Button(tools, text=label, style="Accent.TButton" if label.startswith("Export") else "TButton", command=fn).pack(side="right", padx=(6, 0))
        self.tabs = ttk.Notebook(page)
        self.tabs.grid(row=1, column=0, sticky="nsew")
        self.item_tab, meta_tab, review_tab = [ttk.Frame(self.tabs, style="Surface.TFrame", padding=14) for _ in range(3)]
        for tab, label in ((self.item_tab, "Items and identification"), (meta_tab, "Quotation details"), (review_tab, "Quotation review notes")):
            self.tabs.add(tab, text=label)
        self.meta = self.inputs(meta_tab, META, set(), 3)
        ttk.Label(meta_tab, text="Prices are in AED. Enter VAT explicitly. Blank prices stay pending.", style="SurfaceMuted.TLabel").pack(anchor="w", pady=12)
        self.test_layout = tk.BooleanVar()
        ttk.Checkbutton(meta_tab, text="Use historical Technosys page flow", variable=self.test_layout, style="Surface.TCheckbutton",
                        command=self.changed).pack(anchor="w")
        self.internal = self.textbox(review_tab, height=13)
        self.internal.pack(fill="both", expand=True)
        split = ttk.Panedwindow(self.item_tab, orient="vertical")
        split.pack(fill="both", expand=True)
        upper, lower = ttk.Frame(split, style="Surface.TFrame"), ttk.Frame(split, style="Surface.TFrame", padding=(0, 10, 0, 0))
        split.add(upper, weight=3)
        split.add(lower, weight=2)
        upper.columnconfigure(0, weight=1)
        upper.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(upper, columns=[c[0] for c in ITEM_COLUMNS], show="headings", selectmode="browse", height=10)
        for key, label, width, stretch in ITEM_COLUMNS:
            self.tree.heading(key, text=label, anchor="w")
            self.tree.column(key, width=width, minwidth=40, stretch=stretch, anchor="w")
        ys = ttk.Scrollbar(upper, command=self.tree.yview)
        self.tree.configure(yscrollcommand=ys.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        gui_theme.tag_rows(self.tree)
        self.tree.bind("<<TreeviewSelect>>", self.select)
        buttons = ttk.Frame(upper, style="Surface.TFrame")
        buttons.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        ttk.Button(buttons, text="Add line", command=self.add).pack(side="left")
        ttk.Button(buttons, text="Remove line", command=self.remove).pack(side="left", padx=6)
        ttk.Button(buttons, text="Read original RFQ line", command=self.source).pack(side="left")
        ttk.Label(buttons, text="Green = verified in your stock or sales · Amber = check · Red = not found locally",
                  style="SurfaceMuted.TLabel").pack(side="right")
        detail = ttk.Notebook(lower)
        detail.pack(fill="both", expand=True)
        offer, req, ident, rev = [ttk.Frame(detail, style="Surface.TFrame", padding=10) for _ in range(4)]
        for tab, label in ((offer, "Offer (customer sees)"), (ident, "Identification and price evidence"), (req, "Requested in RFQ"), (rev, "Internal technical review")):
            detail.add(tab, text=label)
        self.fields = {}
        self.fields.update(self.inputs(offer, {k: FIELDS[k] for k in ("title", "make", "catalog", "qty", "uom", "price", "offer_material", "note")}, set(), 4))
        self.fields.update(self.inputs(offer, {"spec": FIELDS["spec"]}, {"spec"}, 1))
        self.fields.update(self.inputs(req, {k: FIELDS[k] for k in ("id", "rfq_qty", "rfq_uom", "rfq_material")}, set(), 4))
        self.fields.update(self.inputs(rev, {"review": FIELDS["review"]}, {"review"}, 1))
        ib = ttk.Frame(ident, style="Surface.TFrame")
        ib.pack(fill="x", pady=(0, 6))
        ttk.Button(ib, text="Use suggested price for this line", command=lambda: self.accept_prices(current_only=True)).pack(side="left")
        ttk.Button(ib, text="Check manufacturer website", command=self.open_online).pack(side="left", padx=6)
        ttk.Label(ib, text="Opens your browser; nothing is copied into the quotation automatically.", style="SurfaceMuted.TLabel").pack(side="left", padx=6)
        self.ident_text = tk.Text(ident, height=7, wrap="word")
        self.ident_text.pack(fill="both", expand=True)
        self.ident_text.configure(state="disabled")

    def row_values(self, row):
        idn = row.get("identification") or {}
        sug = (row.get("price_suggestion") or {}).get("suggested", "")
        return (row.get("id", ""), row.get("make", ""), row.get("catalog", ""), row.get("qty", ""), row.get("uom", ""), row.get("title", ""),
                idn.get("status", ""), sug)

    def row_tags(self, row):
        st = (row.get("identification") or {}).get("status")
        return (STATUS_TAG[st],) if st in STATUS_TAG else ()

    def show_identification(self, row):
        idn = row.get("identification") or {}
        lines = []
        if not idn:
            lines.append("Not identified yet. Click 'Identify products' to check this line against your stock, sales and quotation history.")
        else:
            lines.append("%s - %s" % (idn.get("status"), idn.get("label", "")))
            if idn.get("description"):
                lines.append("Description on record: %s (%s)" % (idn["description"], idn.get("source", "")))
            if idn.get("description_source"):
                lines.append("Line title: " + idn["description_source"])
            for s in idn.get("suggestions") or []:
                lines.append("  suggestion: %s  %s  %s" % (s.get("code"), s.get("manufacturer") or "", s.get("description")))
            p = idn.get("price") or {}
            if p:
                lines.append("")
                lines.append("Suggested unit price: %s AED (needs your approval)" % p["suggested"] if p.get("suggested") else "No price suggestion: enter the price yourself.")
                lines += ["  " + b for b in p.get("basis", [])]
        ex = row.get("extraction") or {}
        if ex:
            lines += ["", "Extracted from the RFQ with confidence %.0f%% (%s)" % (100 * ex.get("confidence", 0), ex.get("strategy", "")),
                      "Source: " + ex.get("source", "")] + ["Note: " + n for n in ex.get("notes", [])]
        self.ident_text.configure(state="normal")
        self.ident_text.delete("1.0", "end")
        self.ident_text.insert("1.0", "\n".join(lines))
        self.ident_text.configure(state="disabled")

    def db(self):
        from qm import db as qdb
        conn = qdb.connect(paths.db_path())
        qdb.migrate(conn)
        return conn

    def identify_job(self, job):
        from qm import identify
        try:
            summary = identify.auto_identify(job, self.db())
        except Exception as exc:
            return "Identification unavailable: %s" % exc
        return ", ".join("%d %s" % (n, k.lower()) for k, n in sorted(summary.items())) or "no lines"

    def identify_products(self):
        self.commit()
        if not self.job["items"]:
            messagebox.showinfo("Identify products", "Import or add RFQ lines first.")
            return
        self.job = migrate_job(self.job)
        msg = self.identify_job(self.job)
        self.refill(self.current or 0)
        self.changed()
        self.status.set("Identification: " + msg + ". Prices are suggestions until you accept them.")
        self.update_chip()

    def accept_prices(self, current_only=False):
        from qm import identify
        self.commit()
        rows = None
        if current_only:
            if self.current is None:
                return
            rows = [self.job["items"][self.current].get("row_id")]
        pending = [i for i in self.job["items"] if (i.get("price_suggestion") or {}).get("suggested") and not str(i.get("price", "")).strip()
                   and (rows is None or i.get("row_id") in rows)]
        if not pending:
            messagebox.showinfo("Suggested prices", "No line has an open price suggestion. Lines that already have a price are never changed.")
            return
        actor = simpledialog.askstring("Accept suggested prices", "%d line(s) will receive the suggested price.\nYour name (recorded in the price log):" % len(pending), parent=self.root)
        if not actor:
            return
        self.job = migrate_job(self.job)
        done = identify.accept_suggested_prices(self.job, actor.strip(), rows)
        self.refill(self.current or 0)
        self.changed()
        self.status.set("%d suggested price(s) accepted by %s and logged. Approval is still required before release." % (len(done), actor.strip()))
        self.update_chip()

    def open_online(self):
        import webbrowser
        if self.current is None:
            return
        self.commit_row()
        row = self.job["items"][self.current]
        url = (row.get("identification") or {}).get("online")
        if not url:
            from qm import identify
            url = identify.online_link(row.get("make", ""), row.get("catalog", ""), row.get("title", ""))
        if url:
            webbrowser.open(url)

    def sample_rfq(self):
        f = paths.app_root() / "assets" / "samples" / "Sample RFQ - Gilson and Thermo.docx"
        self.import_rfq(str(f))

    def changed(self, *_):

        self.dirty = True

    def textbox(self, parent, height):
        widget = tk.Text(parent, height=height, width=25, wrap="word", undo=True)
        widget.bind("<KeyRelease>", self.changed)
        return widget

    def inputs(self, parent, labels, multi, cols):
        frame = ttk.Frame(parent, style="Surface.TFrame")
        frame.pack(fill="x")
        widgets = {}
        for i, (key, label) in enumerate(labels.items()):
            row, col = divmod(i, cols)
            frame.columnconfigure(col, weight=1, uniform="f%d" % id(frame))
            field = ttk.Frame(frame, padding=(0, 0, 12, 8), style="Surface.TFrame")
            field.grid(row=row, column=col, sticky="new")
            ttk.Label(field, text=label, style="SurfaceMuted.TLabel").pack(anchor="w", pady=(0, 2))
            if key in multi:
                widgets[key] = self.textbox(field, 3)
                widgets[key].pack(fill="x")
            else:
                var = tk.StringVar()
                var.trace_add("write", self.changed)
                ttk.Entry(field, textvariable=var).pack(fill="x")
                widgets[key] = var
        return widgets

    def put(self, widget, value):
        if isinstance(widget, tk.Text):
            widget.delete("1.0", "end")
            widget.insert("1.0", value)
        else:
            widget.set(value)

    def get(self, widget):
        return (widget.get("1.0", "end-1c") if isinstance(widget, tk.Text) else widget.get()).strip()

    def commit_row(self):
        if self.current is not None:
            row = self.job["items"][self.current]
            row.update({k: self.get(w) for k, w in self.fields.items()})
            self.tree.item(str(self.current), values=self.row_values(row), tags=self.row_tags(row))

    def commit(self):
        self.commit_row()
        self.job["meta"].update({k: self.get(w) for k, w in self.meta.items()})
        self.job["reference_test"] = self.test_layout.get()
        self.job["review"] = self.get(self.internal)

    def fill_row(self, index):
        self.current = index
        row = self.job["items"][index] if index is not None else {}
        dirty = self.dirty
        for key, widget in self.fields.items():
            self.put(widget, row.get(key, ""))
        self.show_identification(row)
        self.dirty = dirty

    def refill(self, index=0):
        self.tree.delete(*self.tree.get_children())
        for i, row in enumerate(self.job["items"]):
            self.tree.insert("", "end", iid=str(i), values=self.row_values(row), tags=self.row_tags(row))
        if self.job["items"]:
            self.tree.selection_set(str(index))
            self.tree.see(str(index))
            self.fill_row(index)
        else:
            self.fill_row(None)

    def select(self, _):
        choice = self.tree.selection()
        if choice and int(choice[0]) != self.current:
            self.commit_row()
            self.fill_row(int(choice[0]))

    def load(self, job, status):
        if not isinstance(job.get("meta"), dict) or not isinstance(job.get("items"), list):
            raise ValueError("Choose a saved QuoteMaster job.")
        job = migrate_job(job)          # V1.1 jobs open unchanged (layout stays "v11"); new fields are added, none removed
        text_keys = set(META) | set(FIELDS)
        records = [job["meta"], *job["items"]]
        if not all(isinstance(row, dict) and all(isinstance(v, str) for k, v in row.items() if k in text_keys) for row in records):
            raise ValueError("QuoteMaster job fields must contain text.")
        self.job = job
        self.current = None
        for key, widget in self.meta.items():
            self.put(widget, job["meta"].get(key, ""))
        self.test_layout.set(bool(job.get("reference_test")))
        self.put(self.internal, job.get("review", ""))
        self.refill()
        self.status.set(status)
        self.dirty = False

    def replace_ok(self):
        return not self.dirty or messagebox.askyesno("Unsaved edits", "Discard changes to the current job?")

    def close(self):
        if self.replace_ok():
            self.root.destroy()

    def new(self):
        if self.replace_ok():
            self.load(new_job(), "New quotation")
            self.tabs.select(0)
            self.show_workspace()

    def open(self):
        path = filedialog.askopenfilename(filetypes=[("QuoteMaster job", "*.json")])
        if path and self.replace_ok():
            try:
                self.load(read_json(path), Path(path).name)
                self.show_workspace()
            except (ValueError, OSError, AttributeError) as exc:
                messagebox.showerror("Could not open job", str(exc))

    def sample(self):
        if self.replace_ok():
            f = HERE / "Technosys test.json"
            if f.exists():
                self.load(read_json(f), "Technosys historical reproduction")
            else:
                self.load(read_json(HERE / "fixtures" / "synthetic_previous.json"), "Synthetic example quotation (the private Technosys sample is not installed)")
            self.tabs.select(0)

    def import_rfq(self, path=None):
        path = path or filedialog.askopenfilename(filetypes=[
            ("RFQ files", ("*.docx", "*.doc", "*.docm", "*.rtf", "*.pdf", "*.xlsx", "*.xlsm", "*.eml", "*.txt", "*.csv", "*.tsv")),
            ("Word files", ("*.docx", "*.doc", "*.docm", "*.rtf")), ("PDF files", "*.pdf"), ("Excel files", ("*.xlsx", "*.xlsm")),
            ("E-mail files", "*.eml"), ("Text files", ("*.txt", "*.csv", "*.tsv")),
        ])
        if not path:
            return
        try:
            source, rows, skipped = read_file(path)
        except (OSError, ValueError, ParseError, KeyError, BadZipFile, TimeoutExpired) as exc:
            messagebox.showerror("Could not import RFQ", str(exc))
            return
        if not source.strip():
            messagebox.showerror("Could not import RFQ", "No readable text was found. For a scan, run OCR or enter the RFQ lines manually.")
            return
        Review(self.root, f"Review RFQ · {Path(path).name}", self.accept_rfq, source, rows, skipped)

    def paste_rfq(self):
        Review(self.root, "Paste an RFQ from email", self.accept_rfq, paste=True)

    def accept_rfq(self, rows, parent):
        """A reviewed RFQ ALWAYS starts a brand-new quotation (new customer details, no number, no old terms or item data)."""
        if not self.replace_ok():
            return False
        from gui_newquote import NewQuoteDialog
        rfq_text = "\n".join("%s|%s|%s|%s" % (r.get("id"), r.get("title"), r.get("uom"), r.get("qty")) for r in rows)

        def created(job):
            msg = self.identify_job(job)
            self.load(job, "New quotation from RFQ: %d lines. Identification: %s. Review the lines, accept or enter prices, then export." % (len(rows), msg))
            self.dirty = True
            self.tabs.select(self.item_tab)
            self.show_workspace()
            try:
                parent.destroy()
            except Exception:
                pass
        NewQuoteDialog(parent, rows, created, rfq_text)
        return False

    def stock_prices(self):
        from gui_stockprice import StockPrices
        self.commit()
        if not self.job["items"]:
            messagebox.showinfo("Stock and prices", "Add or import RFQ lines first.")
            return
        self.job = migrate_job(self.job)

        def changed():
            self.refill(self.current or 0)
            self.changed()
        StockPrices(self.root, self.job, changed)

    def data_center(self):
        from gui_datacenter import DataCenter
        DataCenter(self.root)

    def finance_check(self):
        """INTERNAL reconciliation of the imported finance records (never part of a customer document)."""
        from qm import db as qdb, finance
        path = paths.db_path()
        if not path.exists():
            self.display("Finance check", "No data has been imported yet. Use Data Center first.")
            return
        conn = qdb.connect(path)
        qdb.migrate(conn)
        self.display("Finance reconciliation - INTERNAL", finance.render_markdown(finance.reconcile_all(conn)))

    def add(self):
        self.commit_row()
        self.job["items"].append({})
        self.refill(len(self.job["items"]) - 1)
        self.changed()

    def remove(self):
        if self.current is not None and messagebox.askyesno("Remove item", "Remove the selected quotation line?"):
            index = self.current
            del self.job["items"][index]
            self.refill(min(index, len(self.job["items"]) - 1))
            self.changed()

    def save(self):
        self.commit()
        path = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("QuoteMaster job", "*.json")], initialdir=str(paths.data_dir() / "jobs"))
        if path:
            try:
                Path(path).write_text(json.dumps(self.job, ensure_ascii=False, indent=2), encoding="utf-8")
            except OSError as exc:
                messagebox.showerror("Could not save job", str(exc))
                return
            self.dirty = False
            self.status.set("Saved " + Path(path).name)

    def display(self, title, contents):
        popup = tk.Toplevel(self.root)
        popup.title(title)
        popup.geometry("790x540")
        panel = ttk.Frame(popup, padding=12)
        panel.pack(fill="both", expand=True)
        text = self.textbox(panel, 20)
        scroll = ttk.Scrollbar(panel, command=text.yview)
        scroll.pack(side="right", fill="y")
        text.configure(yscrollcommand=scroll.set)
        text.pack(fill="both", expand=True)
        text.insert("1.0", contents)
        text.configure(state="disabled")

    def source(self):
        self.commit_row()
        row = self.job["items"][self.current] if self.current is not None else {}
        self.display("RFQ line", row.get("rfq_title", "") + "\n\n" + (row.get("rfq_spec") or "No original RFQ text on this line."))

    def review(self):
        self.commit()
        try:
            self.display("Internal validation", validation(self.job))
        except ValueError as exc:
            messagebox.showerror("Review quotation inputs", str(exc))

    def export(self):
        self.commit()
        path = filedialog.asksaveasfilename(defaultextension=".docx", filetypes=[("Editable Word quotation", "*.docx")])
        if not path:
            return
        file = Path(path)
        if file.resolve() == (HERE / "MILAB Layout.docx").resolve():
            messagebox.showerror("Choose another filename", "The MILAB layout file is used for future quotes.")
            return
        try:
            result = export_job(self.job, file, report_dir=paths.reports_dir())
        except (OSError, ValueError, RuntimeError) as exc:
            messagebox.showerror("Could not export quotation", str(exc))
            return
        if result["label"]:
            messagebox.showwarning("Exported as DRAFT",
                f"Release status is {result['traffic']} ({result['state']}). The Word file is marked DRAFT and is not an approved offer.\n"
                "Use Release status to see what blocks approval.")
        self.status.set("Saved Word quotation (%s). Internal validation (cost/margin) kept privately in %s" % (result["state"], paths.reports_dir()))
        if not result["label"]:                       # released quotation: remember it as QUOTED history (not a sale)
            try:
                from qm import db as qdb, crosswalk
                qc = qdb.connect(paths.db_path())
                qdb.migrate(qc)
                crosswalk.archive_quote(qc, self.job)
            except Exception:
                pass
        if messagebox.askyesno("Export PDF", "Also save a PDF?"):
            try:
                how = export_pdf(file)
                self.status.set("Saved Word and PDF (%s). Internal validation kept in the private reports folder." % how)
            except (OSError, RuntimeError) as exc:
                messagebox.showerror("PDF export", f"Word quotation and validation are saved.\n\n{exc}")

    def suggestions(self):
        """Read-only: stock-first candidates, quoted-vs-sold history and price proposals from the local database."""
        from qm import db as qdb, workbench
        self.commit()
        path = paths.db_path()
        if not path.exists():
            self.display("Stock and history", "No verified stock data and no verified sales history: no database has been imported yet.\n"
                         "Import a dated stock list with: QuoteMaster.exe --import stock FILE --asof YYYY-MM-DD --commit  (data folder: %s)" % paths.data_dir())
            return
        conn = qdb.connect(path)
        qdb.migrate(conn)
        self.display("Stock and history (proposals only - nothing is applied)", workbench.format_suggestions(workbench.suggest_for_job(migrate_job(self.job), conn)))

    def data_menu(self):
        """Backup / restore / open data folder. Restore always keeps a safety copy of the current database."""
        conv = converters.detect()["summary"]
        info = "Data folder:\n%s\n\n%s\n\nBackups kept: %d\n\nYes = back up the database now.\nNo = restore from a backup.\nCancel = close." % (
            paths.data_dir(), conv, len(maintenance.list_backups()))
        ans = messagebox.askyesnocancel("Backup and data", info)
        if ans is True:
            try:
                f = maintenance.backup_now("manual")
                messagebox.showinfo("Backup", ("Backup saved:\n%s" % f) if f else "There is no database yet, so there is nothing to back up.")
            except Exception as exc:
                messagebox.showerror("Backup failed", str(exc))
        elif ans is False:
            f = filedialog.askopenfilename(title="Choose a backup to restore", initialdir=str(paths.backups_dir()), filetypes=[("QuoteMaster backup", "*.db")])
            if f and messagebox.askyesno("Restore", "Replace the current database with this backup?\nThe current database is saved first as a pre-restore backup."):
                try:
                    safety = maintenance.restore(f)
                    messagebox.showinfo("Restored", "Database restored." + ("\nPrevious database saved as:\n%s" % safety if safety else ""))
                except Exception as exc:
                    messagebox.showerror("Restore failed", str(exc))

    def release(self):
        """Show findings; let a named approver waive/acknowledge and approve. All actions are logged in the job."""
        self.commit()
        job = self.job = migrate_job(self.job)
        findings = evaluate(job)
        w = job["workflow"]
        head = "State: %s   Light: %s\n\n" % (wf.effective_state(job), traffic(findings, w["waivers"], w["acks"]))
        self.display("Release status", head + internal_report(job, None, findings))
        red = [f for f in findings if f["severity"] == "RED"]
        if not messagebox.askyesno("Approve", "Record an approval for this quotation now?\n(RED items need a documented waiver by the right role.)"):
            return
        actor = simpledialog.askstring("Approver", "Your name (recorded in the audit log):", parent=self.root)
        role = simpledialog.askstring("Role", "Role: technical_approver or commercial_approver", parent=self.root)
        if not actor or not role:
            return
        waivers = []
        for f in red:
            if f["waivable"]:
                reason = simpledialog.askstring("Waiver", f["message"] + "\n\nReason for waiving (leave empty to refuse):", parent=self.root)
                if reason:
                    waivers.append({"key": f["key"], "reason": reason, "role": f["roles"][0]})
        try:
            wf.approve(job, actor.strip(), role.strip(), waivers=waivers, ack_all=messagebox.askyesno(
                "Acknowledge", "Acknowledge all AMBER items (unverified margin, open review notes, ...)?"))
            self.dirty = True
            self.status.set("APPROVED by %s. Save the job to keep the approval." % actor)
        except wf.GateError as exc:
            messagebox.showerror("Not approved", str(exc) + "\n\n" + "\n".join(f["message"] for f in exc.findings[:8]))


@contextmanager
def desktop_root():
    try:
        root = tk.Tk()
    except tk.TclError:
        # Tcl in the packaged Codex runtime may need its scripts outside WindowsApps.
        source = Path(sys.base_prefix) / "tcl"
        version = f"{tk.TclVersion:g}"
        libraries = {"TCL_LIBRARY": f"tcl{version}", "TK_LIBRARY": f"tk{version}"}
        if not all((source / folder).is_dir() for folder in libraries.values()):
            raise
        with tempfile.TemporaryDirectory(prefix="quotemaster-tk-", ignore_cleanup_errors=True) as local:
            previous = {key: os.environ.get(key) for key in libraries}
            try:
                for key, folder in libraries.items():
                    target = Path(local) / folder
                    shutil.copytree(source / folder, target)
                    os.environ[key] = target.as_posix()
                yield tk.Tk()
            finally:
                for key, value in previous.items():
                    if value is None:
                        os.environ.pop(key, None)
                    else:
                        os.environ[key] = value
    else:
        yield root


def _report_exception(exc_type, exc, tb):
    """Show an understandable error and write a traceback (no job content) to the logs folder."""
    try:
        exc.__traceback__ = tb
        f = maintenance.log_crash(exc)
        messagebox.showerror("QuoteMaster hit an unexpected problem",
                             "Your saved files are not affected.\n\n%s: %s\n\nA technical log was written to:\n%s" % (exc_type.__name__, exc, f))
    except Exception:
        pass


def launch(smoke_out=None):
    maintenance.import_legacy_db(HERE / "data" / "quotemaster.db")   # one-time COPY of a V2.0 source-folder database; original left in place
    st = maintenance.startup()
    with desktop_root() as root:
        root.report_callback_exception = _report_exception
        ed = Editor(root)
        if not st["ok"]:
            messagebox.showwarning("Database problem", st["message"])
        if smoke_out:                       # CI: open the real window, let it draw, close it, record the result
            def done():
                try:
                    ed.status.set("smoke")
                    from gui_datacenter import DataCenter
                    from gui_newquote import NewQuoteDialog
                    from gui_stockprice import StockPrices
                    from qm import newjob
                    import rfq_import
                    raw, rows, skipped = rfq_import.read_file(paths.app_root() / "assets" / "samples" / "Sample RFQ - Gilson and Thermo.pdf")
                    review = Review(root, "smoke", lambda r, p: False, raw, rows, skipped)
                    for win in (DataCenter(root).win,
                                NewQuoteDialog(root, [{"id": "1", "title": "x", "uom": "pcs", "qty": "1"}], lambda j: None).win,
                                StockPrices(root, newjob.fresh_job_from_rfq([{"id": "1", "title": "x", "uom": "pcs", "qty": "1"}], "SMOKE"), lambda: None).win,
                                review.window):
                        win.update()
                        win.destroy()
                    job = newjob.fresh_job_from_rfq(rows, "SMOKE CUSTOMER")
                    ident = ed.identify_job(job)
                    ed.load(job, "smoke")
                    ed.show_workspace()
                    root.update()
                    ed.toggle_theme()
                    root.update()
                    ed.toggle_theme()
                    ed.show_dashboard()
                    root.update()
                    if len(ed.tree.get_children()) != 2:
                        raise RuntimeError("workspace did not show the 2 extracted lines")
                    Path(smoke_out).write_text("GUI_SMOKE_OK\nextracted %d lines; identification: %s\n%s\n" % (len(rows), ident, st), encoding="utf-8")
                except Exception as exc:
                    Path(smoke_out).write_text("GUI_SMOKE_FAILED %r\n" % (exc,), encoding="utf-8")
                finally:
                    root.destroy()
            root.after(1500, done)
        root.mainloop()
