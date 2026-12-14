"""QuoteMaster desktop window (V2.4.0): five sidebar items (Home, New Quote, Saved Quotes, Customers, Settings) and the four-step quotation
wizard: 1 Enter RFQ, 2 Select Customer, 3 Review Quotation, 4 Generate and Save."""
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
from gui_customers import CustomerPicker, CustomersPage
from gui_home import HomePage
from gui_rfqinput import RfqInputPage
from gui_generate import GeneratePage
from gui_saved import SavedPage
from gui_settings import SettingsPage
from qm import library, newjob
from decimal import Decimal, InvalidOperation
from qm.money import fmt as fmt_money

NAV = [("", [("home", "Home", "home", "show_home"), ("quote", "New Quote", "workspace", "show_quote"), ("saved", "Saved Quotes", "open", "show_saved"), ("history", "History", "checks", "show_history"),
             ("opportunities", "Opportunity Radar", "search", "show_opportunities"),
             ("intel", "Business Intelligence", "search", "show_intel"),
             ("approvals", "Approvals", "checks", "show_approvals"), ("customers", "Customers", "customers", "show_customers"),
             ("users", "Users", "user", "show_users"), ("settings", "Settings", "settings", "show_settings")])]
NAV_PERMISSION = {"approvals": "view_dashboard", "users": "manage_users"}
STEPS = ("Enter RFQ", "Select Customer", "Review Quotation", "Generate and Save")
ITEM_COLUMNS = (("id", "No.", 44, False), ("make", "Make", 120, False), ("catalog", "Cat. No.", 110, False), ("qty", "Qty", 52, False),
                ("uom", "Unit", 52, False), ("title", "Description", 220, True), ("match", "Identification", 120, False), ("sugg", "Suggested AED", 104, False),
                ("price", "Unit price", 90, False), ("disc", "Disc %", 56, False), ("total", "Total AED", 100, False))
DROP_ORDER = ("match", "uom", "disc", "make", "sugg", "id")
FIELD_LABELS = {"title": "Description", "make": "Make", "catalog": "Catalogue number", "qty": "Quantity", "uom": "Unit", "price": "Unit price (AED)", "discount": "Discount %",
                "offer_material": "Material", "note": "Remarks (shown on the quotation)"}     # hidden first when the table is narrow (the same data is in the line details below)
STATUS_TAG = {"VERIFIED": "ok", "PROBABLE": "warn", "SUGGESTION": "warn", "NOT FOUND": "bad", "NO LOCAL DATA": "muted"}
QUOTE_FIELDS = (("number", "Quotation number (issued automatically)"), ("date", "Quotation date"), ("rfq_ref", "Customer enquiry reference"), ("validity", "Validity"),
                ("payment", "Payment terms"), ("delivery", "Delivery terms"), ("vat", "VAT %"))
MORE_FIELDS = (("trn", "MILAB TRN"), ("footer", "Short customer name for footer"), ("intro", "Opening line"), ("supplier", "Supplier / manufacturer"),
               ("freight", "Freight / shipping details"), ("warranty", "Warranty"), ("origin", "Country of origin"), ("rfq_header", "First column heading (RFQ NO. or ITEM)"), ("totals_mode", "Totals (summary or vat_note)"), ("sign_name", "MILAB contact name"),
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
        self.user = None                 # the signed-in account (None until sign-in, or in the earlier single-user mode)
        self.collapsed = False
        self._resize_job = None
        self._autosave_id = None
        self._closing = False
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
        self.page_title = tk.StringVar(value="Home")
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
        self.pages = {n: tk.Frame(content, bd=0, highlightthickness=0) for n in ("home", "quote", "saved", "opportunities", "intel", "customers", "settings", "approvals", "users")}
        for p in self.pages.values():
            p.grid(row=0, column=0, sticky="nsew")
        self.step = 1
        self.wizard_active = False
        self.build_wizard(self.pages["quote"])
        self.home = HomePage(self.pages["home"], self)
        self.home.pack(fill="both", expand=True)
        self.saved_page = SavedPage(self.pages["saved"], self)
        self.saved_page.pack(fill="both", expand=True)
        from gui_opportunities import OpportunitiesPage
        self.opportunities_page = OpportunitiesPage(self.pages["opportunities"], self)
        self.opportunities_page.pack(fill="both", expand=True)
        from gui_intel import IntelPage
        self.intel_page = IntelPage(self.pages["intel"], self)
        self.intel_page.pack(fill="both", expand=True)
        self.settings_page = SettingsPage(self.pages["settings"], self)
        self.settings_page.pack(fill="both", expand=True)
        self.customers_page = CustomersPage(self.pages["customers"], self)
        self.customers_page.pack(fill="both", expand=True, padx=px(22), pady=px(16))
        from gui_approvals import ApprovalsPage
        from gui_users import UsersPage
        self.approvals_page = ApprovalsPage(self.pages["approvals"], self)
        self.approvals_page.pack(fill="both", expand=True)
        self.users_page = UsersPage(self.pages["users"], self)
        self.users_page.pack(fill="both", expand=True)
        self.apply_permissions()
        self.load(new_job(), "")
        self.show_home()
        self.restyle_pages()
        root.bind("<Configure>", self._on_resize, add="+")
        root.bind("<Destroy>", self._on_root_destroy, add="+")
        self._autosave_id = root.after(30000, self._autosave_tick)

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
            for key, label, icon, fn in items:
                b = W.RoundButton(self.side, label, icon, kind="nav", command=lambda f=fn: getattr(self, f)(), anchor="w")
                b.pack(fill="x", padx=px(10), pady=px(4), ipady=px(6))
                self.nav[key] = b
        bottom = tk.Frame(self.side, bg=c["sidebar"])
        bottom.pack(side="bottom", fill="x", padx=px(10), pady=px(14))
        self.user_text = tk.StringVar()
        self.user_label = tk.Label(bottom, textvariable=self.user_text, bg=c["sidebar"], fg=c["sidebar_text"], font=gui_theme.font("small"), anchor="w", justify="left", wraplength=px(200))
        self.signout_btn = W.RoundButton(bottom, "Sign out", "user", kind="nav", command=self.sign_out, anchor="w")
        self.theme_btn = W.RoundButton(bottom, "Dark mode", "moon", kind="nav", command=self.toggle_theme, anchor="w")
        self.theme_btn.pack(fill="x")
        self._sync_theme_button()

    # ------------------------------------------------------------------ accounts
    def accounts_on(self):
        try:
            from qm import accounts as A
            with self.library_db() as db:
                return A.enabled(db)
        except Exception:
            return False

    def can(self, perm):
        """True when the signed-in user may do `perm`; True for everything while accounts are not enabled (earlier single-user mode)."""
        if self.user is None:
            return not self.accounts_on()
        from qm import accounts as A
        return A.can(self.user, perm)

    def apply_permissions(self):
        """Show only what the signed-in role may use. The engine enforces the same rules; hiding is convenience, not security."""
        on = self.user is not None
        for key, perm in NAV_PERMISSION.items():
            b = self.nav.get(key)
            if b is None:
                continue
            if on and self.can(perm):
                b.pack(fill="x", padx=px(10), pady=px(4), ipady=px(6), before=self.nav["settings"])
            else:
                b.pack_forget()
        if on:
            from qm import accounts as A
            self.user_text.set("%s\n%s" % (self.user["display_name"], A.ROLE_LABEL[self.user["role"]]))
            self.user_label.pack(fill="x", pady=(0, px(4)), before=self.theme_btn) if not self.user_label.winfo_ismapped() else None
            self.signout_btn.pack(fill="x", before=self.theme_btn) if not self.signout_btn.winfo_ismapped() else None
        else:
            self.user_label.pack_forget()
            self.signout_btn.pack_forget()

    def authenticate(self):
        """Start-up: sign in (or create the first Administrator). Returns False when the person quit."""
        import gui_login
        from qm import accounts as A, finish
        with self.library_db() as db:
            try:
                rec = finish.recover(db)                       # finish interrupted exports' bookkeeping, register pre-ledger numbers, verify the chain
            except Exception:
                rec = {"pending_exports": []}
            user = gui_login.sign_in(self.root, db) if A.enabled(db) else gui_login.first_run_admin(self.root, db)
        if user is None:
            self._cancel_timers()
            self.root.destroy()
            return False
        self.set_user(user)
        if rec["pending_exports"] and self.can("approve"):
            messagebox.showinfo("Unfinished files", "%d approved quotation(s) have no files yet (the program stopped while saving). Open Approvals > Finish pending exports." % len(rec["pending_exports"]), parent=self.root)
        return True

    def set_user(self, user):
        self.user = user
        self.apply_permissions()
        self.show_home()

    def sign_out(self):
        if self.page == "quote":
            self.autosave()
        if self.dirty and not self.replace_ok():
            return
        import gui_login
        self.user = None
        self.apply_permissions()
        with self.library_db() as db:
            u = gui_login.sign_in(self.root, db)
        if u is None:
            self._cancel_timers()
            self.root.destroy()
            return
        self.set_user(u)

    def show_approvals(self):
        self.show_page("approvals", "approvals", "Approvals", "Quotations waiting for a Manager. Preview, approve several at once, or return with comments.")
        self.approvals_page.refresh()

    def show_users(self):
        self.show_page("users", "users", "Users", "Who can sign in, and what each role may do.")
        self.users_page.refresh()

    def _sync_theme_button(self):
        light = gui_theme.mode() == "light"
        self.theme_btn.configure_button(text="Dark mode" if light else "Light mode", icon="moon" if light else "sun")

    def set_nav(self, key):
        for k, b in self.nav.items():
            b.set_active(k == key)

    def toggle_theme(self):
        m = "dark" if gui_theme.mode() == "light" else "light"
        old = dict(colors())
        gui_theme.apply(self.root, m)
        gui_theme.save_mode(m)
        new = colors()
        self._recolor(self.root, {old[k]: new[k] for k in old if old[k] != new[k]})
        self.restyle_pages()
        self._sync_theme_button()
        self.logo_img = gui_icons.icon("logo", colors()["mint"], px(30), colors()["sidebar"])
        self.logo_label.configure(image=self.logo_img)
        for t in (self.tree, self.rfq_page.tree, self.home.recent, self.home.drafts, self.saved_page.tree):
            gui_theme.tag_rows(t)
        self.refill(self.current or 0) if self.job.get("items") else None
        self.refresh_current()
        self.update_chip()

    def _recolor(self, widget, mapping):
        """Plain Tk labels and frames keep fixed colours; after a light/dark switch map every old palette colour to the new one."""
        for opt in ("bg", "fg", "selectcolor", "activebackground"):
            try:
                v = str(widget.cget(opt))
            except tk.TclError:
                continue
            if v in mapping and not isinstance(widget, (W.RoundButton, tk.Canvas)):
                try:
                    widget.configure(**{opt: mapping[v]})
                except tk.TclError:
                    pass
        for ch in widget.winfo_children():
            self._recolor(ch, mapping)

    def refresh_current(self):
        for name, page in (("home", self.home), ("saved", self.saved_page), ("settings", self.settings_page)):
            if self.page == name:
                page.refresh()

    def _on_resize(self, event):
        if event.widget is not self.root or self._closing:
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
            for b in self.nav.values():
                b.set_icon_only(collapse)
            self.theme_btn.set_icon_only(collapse)
        avail = (self.root.winfo_width() - (px(72) if collapse else px(240))) / gui_theme.scale()
        self.layout_sections(avail < 900, avail)
        for b, level in self.product_buttons:                  # labels disappear step by step on crowded bars (hover shows the name)
            b.set_icon_only(avail < (1260 if level == 1 else 800))

    def show_page(self, name, key, title, sub):
        if self.page == "quote" and name != "quote":
            self.autosave()
        self.pages[name].tkraise()
        self.page = name
        self.set_nav(key)
        self.page_title.set(title)
        self.page_sub.set(sub)
        if name != "quote":
            self.state_chip.grid_remove()

    def show_home(self):
        self.show_page("home", "home", "Home", "Start a new quotation or pick up where you left off.")
        self.home.refresh()

    def show_saved(self):
        self.show_page("saved", "saved", "Saved Quotes", "Every quotation you have made. Search, open, copy for a new enquiry or save again.")
        self.saved_page.refresh()

    def show_opportunities(self):
        self.show_page("opportunities", "opportunities", "Opportunity Radar", "Local sales signals from imported records. Check each lead before acting.")
        self.opportunities_page.refresh()

    def show_intel(self):
        self.show_page("intel", "intel", "Business Intelligence", "Product and customer history, stock snapshots, past quotations, amendments and data updates.")
        self.intel_page.refresh()

    def show_history(self):
        """Visible shortcut: Business Intelligence opened on the Quotation History tab (past quotations, archived documents)."""
        self.show_page("intel", "history", "History", "Every past quotation, including archived documents imported from your files. Search by customer, code, RFQ or number.")
        self.intel_page.refresh()
        self.intel_page.nb.select(self.intel_page.tabs["history"])

    def show_settings(self):
        self.show_page("settings", "settings", "Settings", "Company details, terms, data, backup and preferences.")
        self.settings_page.refresh()

    def show_customers(self):
        self.show_page("customers", "customers", "Customers", "Your permanent customer list and their concerned persons. Stored only on this computer.")
        self.customers_page.refresh()

    def show_quote(self):
        """Sidebar 'New Quote': carry on with the quotation in progress, or start a new one."""
        if self.wizard_active:
            self.goto_step(self.step, force=True)
        else:
            self.start_new_quote()

    # ------------------------------------------------------------------ wizard
    def library_db(self):
        from qm import db as qdb

        @contextmanager
        def cm():
            conn = qdb.connect(paths.db_path())
            try:
                qdb.migrate(conn)
                yield conn
            finally:
                conn.close()
        return cm()

    def start_new_quote(self):
        if self.wizard_active and not self.confirm_leave("Start a new quotation?"):
            return
        s = maintenance.load_settings()
        job = newjob.blank_quote(terms=s.get("standard_terms"))
        for k, v in (s.get("company") or {}).items():
            if k in ("sign_name", "sign_detail", "trn") and str(v).strip():
                job["meta"][k] = str(v).strip()
        self.load(job, "New quotation")
        self.dirty = False
        self.wizard_active = True
        self.rfq_page.found.clear()
        self.goto_step(1, force=True)

    def show_workspace(self, step=2):
        """Open the quotation in progress at the given wizard step (2 = customer and quotation details, 3 = review lines)."""
        self.wizard_active = True
        self.goto_step(step, force=True)

    def confirm_leave(self, question):
        self.autosave()
        return messagebox.askyesno("Quotation in progress", question + "\n\nWhat you have done so far is kept as a draft in Saved Quotes.", parent=self.root)

    def open_saved(self, key):
        if self.wizard_active and self.dirty and not self.replace_ok():
            return
        try:
            with self.library_db() as db:
                job = library.load_job(db, key)
            self.load(job, "")
        except (ValueError, OSError) as exc:
            messagebox.showerror("Could not open", str(exc), parent=self.root)
            return
        self.dirty = False
        self.wizard_active = True
        m = self.job["meta"]
        self.goto_step(1 if not self.job["items"] else (2 if not m.get("customer") else 3), force=True)

    def copy_saved(self, key):
        if self.wizard_active and self.dirty and not self.replace_ok():
            return
        with self.library_db() as db:
            job = library.duplicate_job(library.load_job(db, key))
        self.load(job, "")
        self.dirty = True
        self.wizard_active = True
        self.autosave()
        self.goto_step(3, force=True)
        self.status.set("Copy made for a new enquiry. Check the customer, quantities and prices; a new quotation number is issued when you save the finished offer.")

    def build_wizard(self, page):
        c = colors()
        page.columnconfigure(0, weight=1)
        page.rowconfigure(1, weight=1)
        strip = tk.Frame(page, bg=c["bg"])
        strip.grid(row=0, column=0, sticky="ew", padx=px(22), pady=(px(12), px(4)))
        self.step_labels = []
        for i, name in enumerate(STEPS, 1):
            strip.columnconfigure(i - 1, weight=1, uniform="steps")
            lab = tk.Label(strip, text="%d   %s" % (i, name), font=(gui_theme.FONT, 10, "bold"), pady=px(9), cursor="hand2")
            lab.grid(row=0, column=i - 1, sticky="ew", padx=px(3))
            lab.bind("<Button-1>", lambda e, n=i: self.goto_step(n) if n < self.step else None)
            self.step_labels.append(lab)
        stage = tk.Frame(page, bg=c["bg"], bd=0, highlightthickness=0)
        stage.grid(row=1, column=0, sticky="nsew")
        stage.columnconfigure(0, weight=1)
        stage.rowconfigure(0, weight=1)
        self.stage = stage
        self.rfq_page = RfqInputPage(stage, self)
        self.ws_page = tk.Frame(stage, bd=0, highlightthickness=0)
        self.gen_page = GeneratePage(stage, self)
        for f in (self.rfq_page, self.ws_page, self.gen_page):
            f.grid(row=0, column=0, sticky="nsew")
        self.build_workspace(self.ws_page)
        bar = W.Card(page, radius=12, pad=10, padx=14)
        bar.grid(row=2, column=0, sticky="ew", padx=px(20), pady=(px(4), px(12)))
        b = bar.body
        W.RoundButton(b, "Cancel", "close", kind="ghost", outer="surface", command=self.cancel_quote).pack(side="left")
        W.RoundButton(b, "Save Draft", "save", kind="secondary", outer="surface", command=self.save_draft_clicked).pack(side="left", padx=px(8))
        self.next_btn = W.RoundButton(b, "Next", "chevron", kind="success", outer="surface", command=self.next_step)
        self.next_btn.pack(side="right")
        self.back_btn = W.RoundButton(b, "Back", kind="secondary", outer="surface", command=self.back_step)
        self.back_btn.pack(side="right", padx=(0, px(8)))
        self.wizard_bar = bar

    def goto_step(self, n, force=False):
        n = max(1, min(4, n))
        if self.wizard_active:
            self.commit()
        if n >= 2 and not self.job["items"]:
            messagebox.showinfo("Enter the RFQ first", "Add at least one item to the quotation: paste the e-mail, upload the file or type the items.", parent=self.root)
            n = 1
        if n >= 3 and not (self.job["meta"].get("customer") or "").strip():
            messagebox.showinfo("Choose the customer", "Choose or type the customer for this quotation first.", parent=self.root)
            n = 2
        if n >= 2 and n > self.step and self.step == 1:
            self.identify_pending()
        self.step = n
        self.page = "quote"
        self.pages["quote"].tkraise()
        self.set_nav("quote")
        c = colors()
        for i, lab in enumerate(self.step_labels, 1):
            on = i == n
            lab.configure(bg=c["accent"] if on else (c["ok_soft"] if i < n else c["surface2"]), fg=c["accent_text"] if on else (c["ok"] if i < n else c["muted"]))
        self.page_title.set("New Quote")
        self.page_sub.set("Step %d of 4  -  %s" % (n, STEPS[n - 1]))
        self.next_btn.pack_forget()
        self.back_btn.pack_forget()
        if n < 4:
            self.next_btn.configure_button(text="Next" if n < 3 else "Next: Generate")
            self.next_btn.pack(side="right")
        if n > 1:
            self.back_btn.pack(side="right", padx=(0, px(8)))
        if n == 1:
            self.rfq_page.tkraise()
            self.rfq_page.refresh()
            self.state_chip.grid_remove()
        elif n in (2, 3):
            self.ws_page.tkraise()
            self.layout_sections(self._narrow if getattr(self, "_narrow", None) is not None else False)
            self.refill(self.current or 0) if self.job["items"] else None
            self.update_totals()
            self.responsive()
            self.state_chip.grid() if n == 3 else self.state_chip.grid_remove()
            self.update_chip()
        else:
            self.gen_page.tkraise()
            self.gen_page.refresh()
            self.state_chip.grid()
            self.update_chip()
        if self.wizard_active:
            self.autosave()

    def next_step(self):
        self.goto_step(self.step + 1)

    def back_step(self):
        self.goto_step(self.step - 1)

    def cancel_quote(self):
        if self.job["items"] or self.job["meta"].get("customer"):
            if not messagebox.askyesno("Leave this quotation?", "Leave without finishing?\n\nWhat you have done so far is kept as a draft in Saved Quotes, so you can continue later.", parent=self.root):
                return
        self.autosave()
        self.wizard_active = False
        self.show_home()

    def save_draft_clicked(self):
        self.autosave(force=True)
        self.status.set("Draft saved. Find it under Saved Quotes or on Home.")

    def autosave(self, force=False):
        """Quietly keep the quotation in progress as a draft in the library (never issues a number)."""
        if not self.wizard_active or not (self.dirty or force):
            return False
        try:
            self.commit()
            if not (self.job["items"] or self.job["meta"].get("customer")):
                return False
            with self.library_db() as db:
                library.save_draft(db, self.job)
            self.dirty = False
            return True
        except Exception:
            return False

    def _autosave_tick(self):
        self._autosave_id = None
        if self._closing:
            return
        try:
            if self.page == "quote" and self.autosave():
                self.status.set("Draft saved automatically")
        finally:
            if not self._closing:
                try:
                    self._autosave_id = self.root.after(30000, self._autosave_tick)
                except tk.TclError:
                    pass

    def _cancel_timers(self):
        """Cancel every pending after() callback so none fires into a destroyed window (Tcl 'invalid command name' errors)."""
        self._closing = True
        for attr in ("_autosave_id", "_recalc", "_resize_job"):
            ident = getattr(self, attr, None)
            setattr(self, attr, None)
            if ident:
                try:
                    self.root.after_cancel(ident)
                except tk.TclError:
                    pass

    def _on_root_destroy(self, event):
        if event.widget is self.root:
            self._cancel_timers()

    def identify_pending(self):
        """Check the lines against stock, sales and quotation history the first time they are needed (suggestions only; nothing is priced)."""
        if any(not it.get("identification") for it in self.job["items"]):
            try:
                self.job = migrate_job(self.job)
                msg = W.run_with_progress(self.root, "Checking stock and history…", lambda: self.identify_job(self.job), "Looking at stock, earlier prices and sales")
                self.status.set("Checked against your data: %s. Prices are suggestions until you accept them." % msg)
            except Exception:
                pass

    def apply_found(self, found):
        """The user pressed 'Use these details': details found in the enquiry fill the (still editable) quotation fields."""
        for k in ("rfq_ref", "delivery", "payment", "validity"):
            if found.get(k) and k in self.meta:
                self.put(self.meta[k], found[k])
                self.job["meta"][k] = found[k]
        if found.get("concerned"):
            try:
                self.picker.attn.set(found["concerned"])
            except Exception:
                pass
        if found.get("organisation"):
            try:
                self.picker.combo.var.set(found["organisation"])
            except Exception:
                pass
        self.changed()
        self.status.set("Details from the enquiry were copied into the quotation. Check them in step 2.")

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
        self.action_buttons = {}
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
        for text, icon, kind, fn, level, gap in (("Review checks", "checks", "ghost", self.review, 1, 0), ("Stock and prices", "stock", "ghost", self.stock_prices, 1, 6),
                                                  ("Accept suggested prices", "check", "secondary", self.accept_prices, 2, 6), ("Check items again", "search", "primary", self.identify_products, 2, 6)):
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
        for text, icon, fn in (("Add line", "add", self.add), ("Duplicate", "add", self.duplicate_line), ("Remove", "archive", self.remove), ("Move up", "chevron", lambda: self.move(-1)),
                               ("Move down", "chevron", lambda: self.move(1))):
            W.RoundButton(tb, text, icon, kind="secondary", compact=True, outer="surface", command=fn).pack(side="left", padx=(0, px(6)))
        W.RoundButton(tb, "Original RFQ text", "paste", kind="ghost", compact=True, outer="surface", command=self.source).pack(side="left")
        self.totals = tk.StringVar()
        tot = tk.Frame(cc, bg=c["surface"])
        tot.pack(fill="x", pady=(0, px(4)))
        tk.Label(tot, textvariable=self.totals, bg=c["surface"], fg=c["text"], font=(gui_theme.FONT, 11, "bold"), anchor="e", justify="right").pack(side="right")
        self.totals_note = tk.StringVar()
        tk.Label(tot, textvariable=self.totals_note, bg=c["surface"], fg=c["muted"], font=gui_theme.font("small"), anchor="w").pack(side="left")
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
        self.fields.update(self.inputs(offer, {k: FIELD_LABELS[k] for k in ("title", "make", "catalog", "qty", "uom", "price", "discount", "offer_material", "note")}, set(), 4))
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
        """Step 2 shows customer + quotation information; step 3 shows the product table with its totals."""
        a, b, c = self.card_a, self.card_b, self.card_c
        self.picker.set_wide(narrow or avail >= 1500)
        self.regrid_quotation_fields(3 if (avail >= 1150 or narrow) else 2)
        key = (narrow, self.step if self.step in (2, 3) else 3)
        if getattr(self, "_layout_key", None) == key:
            return
        self._layout_key = key
        self._narrow = narrow
        for w in (a, b, c):
            w.grid_forget()
        inner = self.scroll.inner
        pad = px(20)
        for r in range(4):
            inner.rowconfigure(r, weight=0)
        if key[1] == 2:
            if narrow:
                inner.columnconfigure(0, weight=1, uniform="")
                inner.columnconfigure(1, weight=0, uniform="")
                a.grid(row=0, column=0, sticky="ew", padx=pad, pady=(px(14), px(10)))
                b.grid(row=1, column=0, sticky="ew", padx=pad, pady=(0, px(10)))
            else:
                inner.columnconfigure(0, weight=3, uniform="top")
                inner.columnconfigure(1, weight=4, uniform="top")
                a.grid(row=0, column=0, sticky="nsew", padx=(pad, px(8)), pady=(px(14), px(10)))
                b.grid(row=0, column=1, sticky="nsew", padx=(px(8), pad), pady=(px(14), px(10)))
        else:
            inner.columnconfigure(0, weight=1, uniform="")
            inner.columnconfigure(1, weight=0, uniform="")
            c.grid(row=0, column=0, columnspan=2, sticky="nsew", padx=pad, pady=(px(14), px(12)))
            inner.rowconfigure(0, weight=1)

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
                idn.get("status", ""), sug, row.get("price", ""), row.get("discount", ""), self.amounts.get(row.get("row_id") or row.get("id"), ""))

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
        msg = W.run_with_progress(self.root, "Checking stock and history…", lambda: self.identify_job(self.job), "Looking at stock, earlier prices and sales")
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

    def changed(self, *_):
        self.dirty = True
        if self.page == "quote" and self.step == 3 and getattr(self, "_recalc", None) is None:
            self._recalc = self.root.after(500, self._recalc_now)

    def _recalc_now(self):
        self._recalc = None
        if self._closing:
            return
        try:
            self.commit_row()
            self.update_totals()
        except Exception:
            pass

    def update_totals(self):
        """Subtotal, VAT and total from the same calculation the exports use; the Total column follows."""
        from qm.calc import compute
        fm = lambda x: "-" if x is None else fmt_money(x)
        self.amounts = {}
        try:
            c = compute(migrate_job(self.job))
            for ln in c["lines"]:
                self.amounts[ln["row_id"]] = fm(ln["amount"]) if ln.get("amount") is not None else ""
            m = c["main"]
            if m["subtotal"] is None:
                part = sum((ln["amount"] for ln in c["lines"] if ln["role"] == "main" and ln.get("amount") is not None), Decimal("0.00"))
                self.totals.set("Priced lines so far AED %s     (totals appear when every line has a price)" % fmt_money(part))
            else:
                self.totals.set("Subtotal AED %s     VAT AED %s     Total AED %s" % (fm(m["subtotal"]), fm(m["vat"]), fm(m["total"])))
        except Exception as exc:
            self.totals.set("Totals will show when quantities and prices are valid")
        open_lines = [it for it in self.job["items"] if str(it.get("price", "")).strip() == ""]
        self.totals_note.set("%d line(s) still have no price." % len(open_lines) if open_lines else "")
        for i, row in enumerate(self.job["items"]):
            if self.tree.exists(str(i)):
                self.tree.item(str(i), values=self.row_values(row))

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

    amounts = {}

    def commit_row(self):
        if self.current is not None and self.step in (2, 3) and self.current < len(self.job["items"]):
            row = self.job["items"][self.current]
            row.update({k: self.get(w) for k, w in self.fields.items()})
            newjob.sync_price_status(row)      # a typed price makes the line a priced line (V2.3.1 left it out of the totals)
            if self.tree.exists(str(self.current)):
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
        self.autosave()
        if self.replace_ok():
            self._cancel_timers()
            self.root.destroy()

    def open_file(self):
        """Open a quotation file (.json) saved earlier or received from a colleague; it continues in the quotation steps."""
        path = filedialog.askopenfilename(parent=self.root, filetypes=[("QuoteMaster quotation file", "*.json")])
        if path and self.replace_ok():
            try:
                self.load(read_json(path), "")
            except (ValueError, OSError, AttributeError) as exc:
                messagebox.showerror("Could not open the file", str(exc), parent=self.root)
                return
            self.wizard_active = True
            self.dirty = True
            self.autosave()
            self.goto_step(3 if self.job["items"] else 1, force=True)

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

    def create_opportunity_quote(self, opportunity):
        """Start a no-price quotation draft from the selected local opportunity."""
        if self.wizard_active and self.dirty and not self.confirm_leave("Start a quotation draft from this opportunity?"):
            return
        from qm import opportunities, customers
        job = opportunities.quote_draft(opportunity, terms=maintenance.load_settings().get("standard_terms"))
        for k, v in (maintenance.load_settings().get("company") or {}).items():
            if k in ("sign_name", "sign_detail", "trn") and str(v).strip():
                job["meta"][k] = str(v).strip()
        cid = opportunity.get("customer_id")
        if cid:
            with self.library_db() as conn:
                customer = customers.get(conn, cid)
            if customer:
                customers.apply_to_meta(job["meta"], customer)
        self.load(job, "Opportunity draft")
        self.dirty = True
        self.wizard_active = True
        self.goto_step(2, force=True)
        self.status.set("Draft started with historical product details only. Confirm customer, product, quantity, availability and current price before sending.")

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
        newjob.append_rows(self.job, [{"title": "", "uom": "EA", "qty": "1"}], source="added")
        self.refill(len(self.job["items"]) - 1)
        self.update_totals()
        self.changed()

    def duplicate_line(self):
        if self.current is None:
            return
        import copy
        self.commit_row()
        new = copy.deepcopy(self.job["items"][self.current])
        new.pop("identification", None)
        new["row_id"] = "r%d" % (len(self.job["items"]) + 1)
        new["source"] = "copy"
        self.job["items"].insert(self.current + 1, new)
        self._renumber(self.current + 1)

    def remove(self):
        if self.current is not None and messagebox.askyesno("Remove item", "Remove the selected quotation line?"):
            index = self.current
            del self.job["items"][index]
            self._renumber(min(index, len(self.job["items"]) - 1))

    def move(self, step):
        if self.current is None:
            return
        self.commit_row()
        i, j = self.current, self.current + step
        items = self.job["items"]
        if 0 <= j < len(items):
            items[i], items[j] = items[j], items[i]
            self._renumber(j)

    def _renumber(self, select):
        for n, it in enumerate(self.job["items"], 1):
            it["id"] = str(n)
        newjob.sync_expected(self.job)
        self.refill(max(0, select))
        self.update_totals()
        self.changed()

    def save_file(self):
        """Save a copy of this quotation as a file (for e-mail to a colleague or a private backup)."""
        self.commit()
        self.picker.touch_contact()
        path = filedialog.asksaveasfilename(parent=self.root, defaultextension=".json", filetypes=[("QuoteMaster quotation file", "*.json")], initialdir=str(paths.data_dir() / "jobs"))
        if path:
            try:
                Path(path).write_text(json.dumps(self.job, ensure_ascii=False, indent=2), encoding="utf-8")
            except OSError as exc:
                messagebox.showerror("Could not save the file", str(exc), parent=self.root)
                return
            self.status.set("Saved a copy as " + Path(path).name)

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
        if not smoke_out and not ed.authenticate():
            return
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
                    ed.start_new_quote()
                    root.update()
                    newjob.append_rows(ed.job, rows, source="file")
                    ed.rfq_page.refresh()
                    ed.rfq_page.found_text.set("x")
                    root.update()
                    ident = ed.identify_job(ed.job)
                    ed.job["meta"]["customer"] = "SMOKE CUSTOMER"
                    ed.goto_step(2, force=True)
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
                    ed.goto_step(3, force=True)
                    root.update()
                    if len(ed.tree.get_children()) != len(rows):
                        raise RuntimeError("step 3 did not show the %d extracted lines" % len(rows))
                    for k in range(len(rows)):
                        ed.tree.selection_set(str(k))
                        ed.select(None)
                        ed.put(ed.fields["price"], "10.00")
                        ed.commit_row()
                    ed.update_totals()
                    if ed.job["items"][0].get("status") != "priced" or "Total AED" not in ed.totals.get():
                        raise RuntimeError("price entry was not counted: %s / %s" % (ed.job["items"][0].get("status"), ed.totals.get()))
                    ed.goto_step(4, force=True)
                    root.update()
                    from qm import finish
                    out_dir = Path(smoke_out).parent / "smoke_quotation"
                    with ed.library_db() as sdb2:
                        res = finish.run(sdb2, ed.job, out_dir, actor="CI", baseline="MIQS00001", draft_copy=bool(finish.problems(ed.job)[0]))
                    missing = [f for f in ("pdf", "docx", "xlsx") if not Path(res["files"].get(f, "")).exists()]
                    if missing:
                        raise RuntimeError("files not written: %s" % missing)
                    for show in (ed.show_saved, ed.show_history, ed.show_opportunities, ed.show_intel, ed.show_settings, ed.show_customers, ed.show_approvals, ed.show_users):
                        show()
                        root.update()
                    ed.toggle_theme()
                    root.update()
                    ed.toggle_theme()
                    ed.show_home()
                    root.update()
                    ed.wizard_active = False
                    Path(smoke_out).write_text("GUI_SMOKE_OK\nextracted %d lines; identification: %s; wizard steps 1-4, price entry, PDF/Word/Excel written (%s), Saved Quotes, Opportunity Radar, Settings, Customers and Home opened\n%s\n" % (len(rows), ident, res["number"] or "DRAFT copy", st), encoding="utf-8")
                except Exception as exc:
                    Path(smoke_out).write_text("GUI_SMOKE_FAILED %r\n" % (exc,), encoding="utf-8")
                finally:
                    root.destroy()
            root.after(1500, done)
        root.mainloop()
