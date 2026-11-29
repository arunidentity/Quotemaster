"""QuoteMaster desktop window (V2.3.1): sidebar navigation, dashboard, Customers page and the quotation workspace
(A customer information, B quotation information, C product information, D quotation actions)."""
from pathlib import Path
from contextlib import contextmanager, closing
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
import gui_widgets as W
import gui_icons
import gui_dialogs
from gui_theme import colors, px
from gui_dashboard import Dashboard
from gui_customers import CustomerPicker, CustomersPage

NAV = [("WORK", [("dashboard", "Dashboard", "dashboard", "show_dashboard"), ("import", "Import RFQ file", "import", "import_rfq"),
                 ("paste", "Paste e-mail enquiry", "paste", "paste_rfq"), ("workspace", "Quotation workspace", "workspace", "show_workspace"),
                 ("customers", "Customers", "customers", "show_customers")]),
       ("CHECK", [("stock", "Stock and prices", "stock", "stock_prices"), ("checks", "Review checks", "checks", "review"),
                  ("release", "Release and approval", "release", "release"), ("export", "Export quotation", "export", "export")]),
       ("DATA", [("datacenter", "Data Center", "data", "data_center"), ("history", "Sales history", "search", "sales_history"), ("finance", "Finance check", "finance", "finance_check"),
                 ("backup", "Backup and data", "backup", "data_menu")])]
ITEM_COLUMNS = (("id", "RFQ", 46, False), ("make", "Make", 130, False), ("catalog", "Cat. No.", 110, False), ("qty", "Qty", 56, False),
                ("uom", "Unit", 56, False), ("title", "Description", 240, True), ("match", "Identification", 130, False), ("sugg", "Suggested AED", 116, False))
DROP_ORDER = ("uom", "make", "match", "id")     # hidden first when the table is narrow (the same data is in the line details below)
STATUS_TAG = {"VERIFIED": "ok", "PROBABLE": "warn", "SUGGESTION": "warn", "NOT FOUND": "bad", "NO LOCAL DATA": "muted"}
QUOTE_FIELDS = (("number", "Quotation reference"), ("date", "Quotation date"), ("rfq_ref", "Customer enquiry reference"), ("validity", "Validity"),
                ("payment", "Payment terms"), ("delivery", "Delivery terms"), ("vat", "VAT %"))
MORE_FIELDS = (("trn", "MILAB TRN"), ("footer", "Short customer name for footer"), ("intro", "Opening line"), ("supplier", "Supplier / manufacturer"),
               ("freight", "Freight / shipping details"), ("warranty", "Warranty"), ("origin", "Country of origin"), ("sign_name", "MILAB contact name"),
               ("sign_detail", "MILAB contact role and phone"))


def section_title(parent, icon, text, bg="surface"):
    f = tk.Frame(parent, bg=colors()[bg])
    img = gui_icons.icon(icon, colors()["accent"] if gui_theme.mode() == "light" else colors()["mint"], px(18), colors()[bg])
    lab = tk.Label(f, image=img, bg=colors()[bg])
    lab.image = img
    lab.pack(side="left", padx=(0, px(8)))
    tk.Label(f, text=text, bg=colors()[bg], fg=colors()["text"], font=(gui_theme.FONT, 10, "bold")).pack(side="left")
    return f


class Editor:
    def __init__(self, root):
        self.root = root
        root.title("QuoteMaster %s | MILAB" % paths.version())
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        w, h = min(px(1320), sw - px(30)), min(px(820), sh - px(80))
        root.geometry("%dx%d+%d+%d" % (w, h, max(0, (sw - w) // 2), max(0, (sh - h) // 3)))
        root.minsize(min(px(860), sw - px(30)), min(px(540), sh - px(80)))
        gui_theme.apply(root, gui_theme.load_mode())
        self.job = new_job()
        self.current = None
        self.dirty = False
        self.page = None
        self.collapsed = False
        self._resize_job = None
        self._offer_seen = set()
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.columnconfigure(1, weight=1)
        root.rowconfigure(0, weight=1)
        self.build_sidebar()
        main = tk.Frame(root, bd=0, highlightthickness=0, bg=colors()["bg"])
        main.grid(row=0, column=1, sticky="nsew")
        main.columnconfigure(0, weight=1)
        main.rowconfigure(1, weight=1)
        self.main = main
        header = ttk.Frame(main, style="Header.TFrame", padding=(px(26), px(14)))
        header.grid(row=0, column=0, sticky="ew")
        header.columnconfigure(0, weight=1)
        self.page_title = tk.StringVar(value="Dashboard")
        self.page_sub = tk.StringVar(value="")
        ttk.Label(header, textvariable=self.page_title, style="H1.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(header, textvariable=self.page_sub, style="HeaderMuted.TLabel").grid(row=1, column=0, sticky="w")
        self.state_chip = ttk.Label(header, text="", style="ChipInfo.TLabel")
        self.state_chip.grid(row=0, column=1, rowspan=2, sticky="e", padx=(8, 0))
        sep = tk.Frame(main, height=1, bg=colors()["border"])
        sep.grid(row=0, column=0, sticky="sew")
        self._sep = sep
        content = tk.Frame(main, bd=0, highlightthickness=0, bg=colors()["bg"])
        content.grid(row=1, column=0, sticky="nsew")
        content.columnconfigure(0, weight=1)
        content.rowconfigure(0, weight=1)
        self.content = content
        self.status = tk.StringVar()
        bar = ttk.Frame(main, style="Header.TFrame", padding=(px(26), px(6)))
        bar.grid(row=2, column=0, sticky="ew")
        ttk.Label(bar, textvariable=self.status, style="HeaderMuted.TLabel").pack(side="left")
        ttk.Label(bar, text="Data folder: %s" % paths.data_dir(), style="HeaderMuted.TLabel").pack(side="right")
        self.pages = {"dashboard": tk.Frame(content, bd=0, highlightthickness=0), "workspace": tk.Frame(content, bd=0, highlightthickness=0),
                      "customers": tk.Frame(content, bd=0, highlightthickness=0)}
        for p in self.pages.values():
            p.grid(row=0, column=0, sticky="nsew")
        self.build_workspace(self.pages["workspace"])
        self.dashboard = Dashboard(self, self.pages["dashboard"])
        self.customers_page = CustomersPage(self.pages["customers"], self)
        self.customers_page.pack(fill="both", expand=True, padx=px(22), pady=px(16))
        self.load(new_job(), "New quotation")
        self.show_dashboard()
        self.restyle_pages()
        root.bind("<Configure>", self._on_resize, add="+")

    # ------------------------------------------------------------------ shell
    def restyle_pages(self):
        c = colors()
        self.root.configure(bg=c["bg"])
        self.main.configure(bg=c["bg"])
        self.content.configure(bg=c["bg"])
        self._sep.configure(bg=c["border"])
        for p in self.pages.values():
            p.configure(bg=c["bg"])
        self.side.configure(bg=c["sidebar"])
        for w in self.side.winfo_children():          # the logo row and the bottom row are plain frames
            if isinstance(w, (tk.Frame, tk.Label)) and not isinstance(w, W.RoundButton):
                w.configure(bg=c["sidebar"])
                for ch in w.winfo_children():
                    if isinstance(ch, (tk.Frame, tk.Label)) and not isinstance(ch, W.RoundButton):
                        ch.configure(bg=c["sidebar"])

    def build_sidebar(self):
        c = colors()
        self.side = tk.Frame(self.root, bg=c["sidebar"], width=px(240), bd=0, highlightthickness=0)
        self.side.grid(row=0, column=0, sticky="ns")
        self.side.grid_propagate(False)
        self.side.pack_propagate(False)
        top = tk.Frame(self.side, bg=c["sidebar"])
        top.pack(fill="x", padx=px(18), pady=(px(22), px(16)))
        self.logo_img = gui_icons.icon("logo", c["mint"], px(30), c["sidebar"])
        self.logo_label = tk.Label(top, image=self.logo_img, bg=c["sidebar"])
        self.logo_label.pack(side="left")
        self.brand = tk.Frame(top, bg=c["sidebar"])
        self.brand.pack(side="left", padx=(px(10), 0))
        ttk.Label(self.brand, text="QuoteMaster", style="SidebarTitle.TLabel").pack(anchor="w")
        ttk.Label(self.brand, text="MILAB  ·  v%s" % paths.version(), style="SidebarMuted.TLabel").pack(anchor="w")
        self.nav, self.nav_sections = {}, []
        for section, items in NAV:
            lab = ttk.Label(self.side, text=section, style="SidebarSection.TLabel", padding=(px(22), px(14), 0, px(4)))
            lab.pack(fill="x")
            self.nav_sections.append(lab)
            for key, label, icon, fn in items:
                b = W.RoundButton(self.side, label, icon, kind="nav", command=lambda f=fn: getattr(self, f)(), anchor="w")
                b.pack(fill="x", padx=px(10), pady=px(1))
                self.nav[key] = b
        bottom = tk.Frame(self.side, bg=c["sidebar"])
        bottom.pack(side="bottom", fill="x", padx=px(10), pady=px(14))
        self.theme_btn = W.RoundButton(bottom, "Dark mode", "moon", kind="nav", command=self.toggle_theme, anchor="w")
        self.theme_btn.pack(fill="x")
        self._sync_theme_button()

    def _sync_theme_button(self):
        light = gui_theme.mode() == "light"
        self.theme_btn.configure_button(text="Dark mode" if light else "Light mode", icon="moon" if light else "sun")

    def set_nav(self, key):
        for k, b in self.nav.items():
            b.set_active(k == key)

    def toggle_theme(self):
        m = "dark" if gui_theme.mode() == "light" else "light"
        gui_theme.apply(self.root, m)
        gui_theme.save_mode(m)
        self.restyle_pages()
        self._sync_theme_button()
        self.logo_img = gui_icons.icon("logo", colors()["mint"], px(30), colors()["sidebar"])
        self.logo_label.configure(image=self.logo_img)
        gui_theme.tag_rows(self.tree)
        self.refill(self.current or 0) if self.job.get("items") else None
        self.dashboard.refresh()
        self.update_chip()

    def _on_resize(self, event):
        if event.widget is not self.root:
            return
        if self._resize_job:
            self.root.after_cancel(self._resize_job)
        self._resize_job = self.root.after(120, self.responsive)

    def responsive(self):
        """Collapse the sidebar to icons on narrow windows; stack customer / quotation sections when the workspace is narrow."""
        self._resize_job = None
        logical = self.root.winfo_width() / gui_theme.scale()
        collapse = logical < 1180
        if collapse != self.collapsed:
            self.collapsed = collapse
            self.side.configure(width=px(72) if collapse else px(240))
            self.brand.pack_forget() if collapse else self.brand.pack(side="left", padx=(px(10), 0))
            for lab in self.nav_sections:
                lab.pack_forget() if collapse else None
            if not collapse:
                self.rebuild_nav_labels()
            for b in self.nav.values():
                b.set_icon_only(collapse)
            self.theme_btn.set_icon_only(collapse)
        avail = (self.root.winfo_width() - (px(72) if collapse else px(240))) / gui_theme.scale()
        self.layout_sections(avail < 900, avail)
        # labels disappear step by step on crowded bars (hover shows the name): secondary buttons first, then all of them
        for text, (b, level) in self.action_buttons.items():
            b.set_icon_only(avail < (1160 if level == 1 else 700))
        for b, level in self.product_buttons:
            b.set_icon_only(avail < (1260 if level == 1 else 800))
        if avail < 820:
            self.action_chip.pack_forget()
        elif not self.action_chip.winfo_manager():
            self.action_chip.pack(side="left")

    def rebuild_nav_labels(self):
        """Re-pack the section captions in their original order after the sidebar was collapsed."""
        for w in list(self.side.pack_slaves()):
            if w is not self.side.winfo_children()[0]:
                w.pack_forget()
        i = 0
        for section, items in NAV:
            self.nav_sections[i].pack(fill="x")
            for key, *_ in items:
                self.nav[key].pack(fill="x", padx=px(10), pady=px(1))
            i += 1
        bottoms = [w for w in self.side.winfo_children() if isinstance(w, tk.Frame) and self.theme_btn in w.winfo_children()]
        for w in bottoms:
            w.pack_forget()
            w.pack(side="bottom", fill="x", padx=px(10), pady=px(14))

    def show_page(self, name, key, title, sub):
        self.pages[name].tkraise()
        self.page = name
        self.set_nav(key)
        self.page_title.set(title)
        self.page_sub.set(sub)

    def show_dashboard(self):
        self.commit()
        self.show_page("dashboard", "dashboard", "Dashboard", "Import an enquiry and QuoteMaster extracts, identifies and prepares the lines for your review.")
        self.state_chip.grid_remove()
        self.dashboard.refresh()

    def show_workspace(self):
        m = self.job.get("meta", {})
        self.show_page("workspace", "workspace", "Quotation workspace", "%s  ·  %d line(s)" % (m.get("customer") or "No customer yet", len(self.job.get("items", []))))
        self.state_chip.grid()
        self.update_chip()
        self.responsive()

    def show_customers(self):
        self.show_page("customers", "customers", "Customers", "Your permanent customer list and their concerned persons. Stored only on this computer.")
        self.state_chip.grid_remove()
        self.customers_page.refresh()

    def update_chip(self):
        try:
            job = migrate_job(self.job)
            w = job["workflow"]
            light = traffic(evaluate(job), w["waivers"], w["acks"])
            st = wf.effective_state(job)
        except Exception:
            light, st = "RED", "DRAFT"
        style = {"GREEN": "ChipOk.TLabel", "AMBER": "ChipWarn.TLabel", "RED": "ChipBad.TLabel"}[light]
        text = "%s  ·  release check %s" % (st, light)
        self.state_chip.configure(text=text, style=style)
        if hasattr(self, "action_chip"):
            self.action_chip.configure(text=text, style={"GREEN": "SurfaceOk.TLabel", "AMBER": "SurfaceMuted.TLabel", "RED": "SurfaceBad.TLabel"}[light])

    # ------------------------------------------------------------------ workspace
    def build_workspace(self, page):
        c = colors()
        page.columnconfigure(0, weight=1)
        page.rowconfigure(0, weight=1)
        # Section D (actions) is pinned to the bottom; sections A-C scroll when the window is small
        actions = W.Card(page, radius=12, pad=10, padx=14)
        actions.grid(row=1, column=0, sticky="ew", padx=px(20), pady=(0, px(12)))
        ab = actions.body
        self.action_chip = ttk.Label(ab, text="", style="SurfaceMuted.TLabel")
        self.action_chip.pack(side="left")
        self.action_buttons = {}
        for text, icon, kind, fn, padx, level in (("Export quotation", "export", "success", self.export, 0, 2), ("Release and approval", "release", "primary", self.release, 8, 2),
                                                  ("Review checks", "checks", "secondary", self.review, 8, 1), ("Save job", "save", "secondary", self.save, 8, 1),
                                                  ("Open", "open", "ghost", self.open, 8, 1), ("New", "new", "ghost", self.new, 4, 1)):
            b = W.RoundButton(ab, text, icon, kind=kind, outer="surface", command=fn)
            b.pack(side="right", padx=(0, px(padx)))
            self.action_buttons[text] = (b, level)
        self.scroll = W.ScrollFrame(page)
        self.scroll.grid(row=0, column=0, sticky="nsew")
        inner = self.scroll.inner
        inner.columnconfigure(0, weight=3, uniform="top")
        inner.columnconfigure(1, weight=4, uniform="top")
        inner.rowconfigure(1, weight=1)
        # ---- A customer information
        self.card_a = W.Card(inner, radius=12, pad=13)
        a = self.card_a.body
        section_title(a, "customers", "A   CUSTOMER INFORMATION").pack(anchor="w", pady=(0, px(6)))
        self.picker = CustomerPicker(a, on_change=self.changed, on_customer=self.customer_chosen)
        self.picker.pack(fill="x")
        # ---- B quotation information
        self.card_b = W.Card(inner, radius=12, pad=13)
        b = self.card_b.body
        section_title(b, "workspace", "B   QUOTATION INFORMATION").pack(anchor="w", pady=(0, px(6)))
        self.meta = self.inputs(b, dict(QUOTE_FIELDS), set(), 3)
        self.more_open = tk.BooleanVar(value=False)
        self.more_btn = W.RoundButton(b, "More quotation details", "chevron", kind="ghost", compact=True, outer="surface", command=self.toggle_more)
        self.more_btn.pack(anchor="w", pady=(px(2), 0))
        self.more_frame = tk.Frame(b, bg=c["surface"])
        self.meta.update(self.inputs(self.more_frame, dict(MORE_FIELDS), set(), 3))
        self.test_layout = tk.BooleanVar()
        W.CheckBox(self.more_frame, "Use historical Technosys page flow", self.test_layout, command=self.changed).pack(anchor="w", pady=(px(4), 0))
        # ---- C product information
        self.card_c = W.Card(inner, radius=12, pad=16)
        cc = self.card_c.body
        head = tk.Frame(cc, bg=c["surface"])
        head.pack(fill="x", pady=(0, px(8)))
        section_title(head, "stock", "C   PRODUCT INFORMATION").pack(side="left")
        self.product_buttons = []
        for text, icon, kind, fn, level, gap in (("Stock and prices", "stock", "ghost", self.stock_prices, 1, 0), ("Accept suggested prices", "check", "secondary", self.accept_prices, 2, 6),
                                                  ("Identify products", "search", "primary", self.identify_products, 2, 6), ("Paste enquiry", "paste", "secondary", self.paste_rfq, 1, 6),
                                                  ("Import RFQ", "import", "secondary", self.import_rfq, 1, 6)):
            pb = W.RoundButton(head, text, icon, kind=kind, compact=True, outer="surface", command=fn)
            pb.pack(side="right", padx=(0, px(gap)))
            self.product_buttons.append((pb, level))
        tw = tk.Frame(cc, bg=c["surface"])
        tw.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(tw, columns=[x[0] for x in ITEM_COLUMNS], show="headings", selectmode="browse", height=6)
        for key, label, width, stretch in ITEM_COLUMNS:
            self.tree.heading(key, text=label, anchor="w")
            self.tree.column(key, width=px(width), minwidth=px(40), stretch=stretch, anchor="w")
        ys = ttk.Scrollbar(tw, command=self.tree.yview)
        self.tree.configure(yscrollcommand=ys.set)
        ys.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        gui_theme.tag_rows(self.tree)
        self.tree.bind("<<TreeviewSelect>>", self.select)
        self.tree.bind("<Configure>", self.fit_item_columns, add="+")
        tb = tk.Frame(cc, bg=c["surface"])
        tb.pack(fill="x", pady=(px(8), px(8)))
        W.RoundButton(tb, "Add line", "add", kind="secondary", compact=True, outer="surface", command=self.add).pack(side="left")
        W.RoundButton(tb, "Remove line", "archive", kind="secondary", compact=True, outer="surface", command=self.remove).pack(side="left", padx=px(6))
        W.RoundButton(tb, "Original RFQ line", "paste", kind="ghost", compact=True, outer="surface", command=self.source).pack(side="left")
        tk.Label(tb, text="Green = verified in your stock or sales  ·  Amber = check  ·  Red = not found locally", bg=c["surface"], fg=c["muted"],
                 font=gui_theme.font("small")).pack(side="right")
        self.detail = ttk.Notebook(cc)
        self.detail.pack(fill="x")
        offer, req, ident, rev, note = [tk.Frame(self.detail, bg=c["surface"], padx=px(2), pady=px(10)) for _ in range(5)]
        for tab, label in ((offer, "Offer  (customer sees)"), (ident, "Identification and price evidence"), (req, "Requested in RFQ"),
                           (rev, "Internal technical review"), (note, "Quotation review notes")):
            self.detail.add(tab, text=label)
        self.tabs = self.detail
        self.fields = {}
        self.fields.update(self.inputs(offer, {k: FIELDS[k] for k in ("title", "make", "catalog", "qty", "uom", "price", "offer_material", "note")}, set(), 4))
        self.fields.update(self.inputs(offer, {"spec": FIELDS["spec"]}, {"spec"}, 1))
        self.fields.update(self.inputs(req, {k: FIELDS[k] for k in ("id", "rfq_qty", "rfq_uom", "rfq_material")}, set(), 4))
        self.fields.update(self.inputs(rev, {"review": FIELDS["review"]}, {"review"}, 1))
        ib = tk.Frame(ident, bg=c["surface"])
        ib.pack(fill="x", pady=(0, px(6)))
        W.RoundButton(ib, "Use suggested price for this line", "check", kind="secondary", compact=True, outer="surface", command=lambda: self.accept_prices(current_only=True)).pack(side="left")
        W.RoundButton(ib, "Check manufacturer website", "search", kind="ghost", compact=True, outer="surface", command=self.open_online).pack(side="left", padx=px(6))
        tk.Label(ib, text="Opens your browser; nothing is copied into the quotation automatically.", bg=c["surface"], fg=c["muted"], font=gui_theme.font("small")).pack(side="left", padx=px(6))
        self.ident_box = W.RoundText(ident, height=5)
        self.ident_box.pack(fill="both", expand=True)
        self.ident_text = self.ident_box.text
        self.ident_text.configure(state="disabled")
        self.internal_box = W.RoundText(note, height=5)
        self.internal_box.pack(fill="both", expand=True)
        self.internal = self.internal_box.text
        self.internal.bind("<KeyRelease>", self.changed)
        self.layout_sections(False)

    def regrid_quotation_fields(self, cols):
        """Section B: three columns on wide windows, two when space is tight."""
        first = self.meta[QUOTE_FIELDS[0][0]]
        for c in range(3):
            first.grid_frame.columnconfigure(c, weight=1 if c < cols else 0, uniform=("f%d" % id(first.grid_frame)) if c < cols else "")
        for i, (key, _) in enumerate(QUOTE_FIELDS):
            r, c = divmod(i, cols)
            self.meta[key].cell.grid_configure(row=r, column=c, padx=(0, px(10) if c < cols - 1 else 0))

    def layout_sections(self, narrow, avail=2000):
        a, b, c = self.card_a, self.card_b, self.card_c
        self.picker.set_wide(narrow or avail >= 1500)
        self.regrid_quotation_fields(3 if (avail >= 1150 or narrow) else 2)
        if getattr(self, "_narrow", None) == narrow:
            return
        self._narrow = narrow
        for w in (a, b, c):
            w.grid_forget()
        inner = self.scroll.inner
        pad = px(20)
        if narrow:
            inner.columnconfigure(0, weight=1, uniform="")
            inner.columnconfigure(1, weight=0, uniform="")
            a.grid(row=0, column=0, sticky="ew", padx=pad, pady=(px(14), px(10)))
            b.grid(row=1, column=0, sticky="ew", padx=pad, pady=(0, px(10)))
            c.grid(row=2, column=0, sticky="nsew", padx=pad, pady=(0, px(12)))
            inner.rowconfigure(1, weight=0)
            inner.rowconfigure(2, weight=1)
        else:
            inner.columnconfigure(0, weight=3, uniform="top")
            inner.columnconfigure(1, weight=4, uniform="top")
            a.grid(row=0, column=0, sticky="nsew", padx=(pad, px(8)), pady=(px(14), px(10)))
            b.grid(row=0, column=1, sticky="nsew", padx=(px(8), pad), pady=(px(14), px(10)))
            c.grid(row=1, column=0, columnspan=2, sticky="nsew", padx=pad, pady=(0, px(12)))
            inner.rowconfigure(1, weight=1)
            inner.rowconfigure(2, weight=0)

    def fit_item_columns(self, event=None):
        """Keep every shown column fully visible: the Description column takes the spare width, and when even that is not enough the least
        important columns (Unit, Make, Identification) are hidden until the window is wider."""
        width = self.tree.winfo_width()
        if width < 50:
            return
        base = {k: px(w) for k, _, w, _ in ITEM_COLUMNS}
        shown = [k for k, *_ in ITEM_COLUMNS]
        need = lambda cols: sum(base[k] for k in cols if k != "title") + px(110)
        for k in DROP_ORDER:
            if need(shown) <= width - px(6):
                break
            shown.remove(k)
        if tuple(self.tree["displaycolumns"]) != tuple(shown):
            self.tree["displaycolumns"] = shown
        others = sum(base[k] for k in shown if k != "title")
        self.tree.column("title", width=max(px(100), width - others - px(6)))

    def toggle_more(self):
        if self.more_open.get():
            self.more_frame.pack_forget()
            self.more_open.set(False)
            self.more_btn.configure_button(text="More quotation details")
        else:
            self.more_frame.pack(fill="x", pady=(px(8), 0), after=self.more_btn)
            self.more_open.set(True)
            self.more_btn.configure_button(text="Fewer quotation details")

    def customer_chosen(self, row):
        """A customer was picked: fill payment terms and the footer name from the customer record (still editable)."""
        if (row.get("payment_terms") or "").strip():
            self.put(self.meta["payment"], row["payment_terms"])
        self.put(self.meta["footer"], row["name"].upper()[:40])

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
        """Captioned rounded inputs in a grid. Returns {key: RoundEntry | RoundText}."""
        c = colors()
        frame = tk.Frame(parent, bg=c["surface"])
        frame.pack(fill="x")
        widgets = {}
        for i, (key, label) in enumerate(labels.items()):
            row, col = divmod(i, cols)
            frame.columnconfigure(col, weight=1, uniform="f%d" % id(frame))
            field = tk.Frame(frame, bg=c["surface"])
            field.grid(row=row, column=col, sticky="new", padx=(0, px(10) if col < cols - 1 else 0), pady=(0, px(6)))
            tk.Label(field, text=label.upper(), bg=c["surface"], fg=c["muted"], font=(gui_theme.FONT, 8, "bold"), anchor="w").pack(anchor="w", pady=(0, px(2)))
            if key in multi:
                w = W.RoundText(field, height=3)
                w.text.bind("<KeyRelease>", self.changed)
            else:
                w = W.RoundEntry(field)
                w.var.trace_add("write", self.changed)
            w.pack(fill="x")
            w.cell, w.grid_frame = field, frame
            widgets[key] = w
        return widgets

    def put(self, widget, value):
        if isinstance(widget, W.RoundEntry):
            widget.var.set(value)
        elif isinstance(widget, W.RoundText):
            widget.text.delete("1.0", "end")
            widget.text.insert("1.0", value)
        elif isinstance(widget, tk.Text):
            widget.delete("1.0", "end")
            widget.insert("1.0", value)
        else:
            widget.set(value)

    def get(self, widget):
        if isinstance(widget, W.RoundEntry):
            return widget.var.get().strip()
        if isinstance(widget, W.RoundText):
            return widget.text.get("1.0", "end-1c").strip()
        return (widget.get("1.0", "end-1c") if isinstance(widget, tk.Text) else widget.get()).strip()

    def commit_row(self):
        if self.current is not None:
            row = self.job["items"][self.current]
            row.update({k: self.get(w) for k, w in self.fields.items()})
            self.tree.item(str(self.current), values=self.row_values(row), tags=self.row_tags(row))

    def commit(self):
        self.commit_row()
        self.job["meta"].update({k: self.get(w) for k, w in self.meta.items()})
        self.job["meta"].update(self.picker.values())
        if not self.job["meta"].get("footer") and self.job["meta"].get("customer"):
            self.job["meta"]["footer"] = self.job["meta"]["customer"].upper()[:40]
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
            self.tree.insert("", "end", iid=str(i), values=self.row_values(row), tags=self.row_tags(row) or (("odd",) if i % 2 == 0 else ("even",)))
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
        self.picker.load(job["meta"])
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
            self.show_workspace()

    def import_rfq(self, path=None):
        path = path or filedialog.askopenfilename(filetypes=[
            ("RFQ files", ("*.docx", "*.doc", "*.docm", "*.rtf", "*.pdf", "*.xlsx", "*.xlsm", "*.eml", "*.txt", "*.csv", "*.tsv")),
            ("Word files", ("*.docx", "*.doc", "*.docm", "*.rtf")), ("PDF files", "*.pdf"), ("Excel files", ("*.xlsx", "*.xlsm")),
            ("E-mail files", "*.eml"), ("Text files", ("*.txt", "*.csv", "*.tsv")),
        ])
        if not path:
            return
        try:
            source, rows, skipped = W.run_with_progress(self.root, "Reading the enquiry…", lambda: read_file(path),
                                                        "Extracting manufacturer, catalogue number, description and quantity")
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

    def sales_history(self):
        from gui_history import SalesHistory
        SalesHistory(self.root)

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
        self.picker.touch_contact()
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
        popup.geometry("%dx%d" % (min(px(820), self.root.winfo_screenwidth() - px(40)), min(px(580), self.root.winfo_screenheight() - px(100))))
        popup.configure(bg=colors()["bg"])
        popup.transient(self.root)
        card = W.Card(popup, radius=12, pad=14)
        card.pack(fill="both", expand=True, padx=px(14), pady=px(14))
        tk.Label(card.body, text=title, bg=colors()["surface"], fg=colors()["text"], font=gui_theme.font("h3", True)).pack(anchor="w", pady=(0, px(8)))
        wrap = tk.Frame(card.body, bg=colors()["surface"])
        wrap.pack(fill="both", expand=True)
        text = tk.Text(wrap, wrap="word", undo=True, bd=0, highlightthickness=0, padx=px(6), pady=px(4))
        scroll = ttk.Scrollbar(wrap, command=text.yview)
        scroll.pack(side="right", fill="y")
        text.configure(yscrollcommand=scroll.set)
        gui_theme.restyle_text(text)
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
        self.picker.touch_contact()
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


def _dpi_aware():
    """Windows: draw at the real display scaling (125%, 150% ...) instead of letting Windows stretch a blurry bitmap."""
    if os.name != "nt":
        return
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def launch(smoke_out=None):
    maintenance.import_legacy_db(HERE / "data" / "quotemaster.db")   # one-time COPY of a V2.0 source-folder database; original left in place
    st = maintenance.startup()
    _dpi_aware()
    with desktop_root() as root:
        root.report_callback_exception = _report_exception
        gui_theme.detect_scale(root)
        gui_dialogs.install()
        ed = Editor(root)
        if not st["ok"]:
            messagebox.showwarning("Database problem", st["message"])
        if smoke_out:                       # CI: open the real window, let it draw, close it, record the result
            def done():
                try:
                    ed.status.set("smoke")
                    from gui_datacenter import DataCenter
                    from gui_history import SalesHistory
                    from gui_newquote import NewQuoteDialog
                    from gui_stockprice import StockPrices
                    from qm import newjob
                    import rfq_import
                    raw, rows, skipped = rfq_import.read_file(paths.app_root() / "assets" / "samples" / "Sample RFQ - Gilson and Thermo.pdf")
                    review = Review(root, "smoke", lambda r, p: False, raw, rows, skipped)
                    for win in (DataCenter(root).win, SalesHistory(root).win,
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
                    from qm import customers as cm
                    import gui_customers
                    with closing(gui_customers.open_db()) as sdb:
                        scid = cm.add(sdb, "SYNTHETIC GUI SMOKE CUSTOMER", city="Dubai")
                        cm.add_contact(sdb, scid, "Dr. Munazza")
                        srow = cm.get(sdb, scid)
                    ed.picker._selected(srow)
                    ed.picker.attn.set("Dr. Munazza")
                    ed.picker.combo.open("")
                    root.update()
                    ed.picker.combo.close()
                    pv = ed.picker.values()
                    if pv["customer"] != "SYNTHETIC GUI SMOKE CUSTOMER" or pv["attention"] != "Dr. Munazza" or not pv["customer_id"]:
                        raise RuntimeError("customer picker: %r" % (pv,))
                    for dlg in (gui_customers.CustomerDialog(root), gui_customers.ImportCustomersDialog(root)):
                        dlg.update()
                        dlg.destroy()
                    ed.show_customers()
                    root.update()
                    ed.toggle_theme()
                    root.update()
                    ed.toggle_theme()
                    ed.show_dashboard()
                    root.update()
                    if len(ed.tree.get_children()) != 2:
                        raise RuntimeError("workspace did not show the 2 extracted lines")
                    Path(smoke_out).write_text("GUI_SMOKE_OK\nextracted %d lines; identification: %s; customer picker, dialogs and Customers page opened\n%s\n" % (len(rows), ident, st), encoding="utf-8")
                except Exception as exc:
                    Path(smoke_out).write_text("GUI_SMOKE_FAILED %r\n" % (exc,), encoding="utf-8")
                finally:
                    root.destroy()
            root.after(1500, done)
        root.mainloop()
