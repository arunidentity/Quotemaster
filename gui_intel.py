"""Business Intelligence (V2.6.0): Product Intelligence, Customer 360, Quotation History, plain-English amendments,
Knowledge Inbox, Update Business Database and Private Data activation.

Plain ttk widgets only. Every action that would put a commercial value into a quotation asks for confirmation first, and
nothing here ever shows cost, margin or supplier data in a customer document."""
import csv
import os
import sys
import tkinter as tk
import traceback
from tkinter import filedialog, messagebox, ttk

from qm import amend, bizload, hist_import, inbox, intel, maintenance, paths, privpack


def _tree(parent, cols, widths=None, height=12):
    f = ttk.Frame(parent)
    t = ttk.Treeview(f, columns=[c[0] for c in cols], show="headings", height=height, selectmode="extended")
    for i, (k, label) in enumerate(cols):
        t.heading(k, text=label)
        t.column(k, width=(widths or {}).get(k, 110), anchor="w")
    sb = ttk.Scrollbar(f, orient="vertical", command=t.yview)
    t.configure(yscrollcommand=sb.set)
    t.pack(side="left", fill="both", expand=True)
    sb.pack(side="right", fill="y")
    return f, t


def _text(parent, height=14):
    f = ttk.Frame(parent)
    t = tk.Text(f, height=height, wrap="word", font=("Consolas", 10), state="disabled")
    sb = ttk.Scrollbar(f, orient="vertical", command=t.yview)
    t.configure(yscrollcommand=sb.set)
    t.pack(side="left", fill="both", expand=True)
    sb.pack(side="right", fill="y")
    return f, t


def _put(t, s):
    t.configure(state="normal")
    t.delete("1.0", "end")
    t.insert("1.0", s)
    t.configure(state="disabled")


def _open_file(path):
    p = str(path).split("   [from")[0]
    if not os.path.exists(p):
        messagebox.showinfo("Source document", "The original file is not on this computer any more:\n%s" % p)
        return
    try:
        if sys.platform.startswith("win"):
            os.startfile(p)  # noqa: S606 (user's own document)
        else:
            import subprocess
            subprocess.Popen(["xdg-open", p])
    except Exception as e:
        messagebox.showinfo("Source document", "Could not open it (%s).\n%s" % (e, p))


class IntelPage(tk.Frame):
    def __init__(self, parent, ed):
        super().__init__(parent, bd=0, highlightthickness=0)
        self.ed = ed
        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=14, pady=10)
        self.banner = tk.StringVar()
        ttk.Label(self, textvariable=self.banner, wraplength=1100, justify="left").pack(fill="x", padx=16, pady=(0, 8))
        self.tabs = {}
        for key, label, build in (("product", "Product Intelligence", self._product), ("customer", "Customer 360", self._customer), ("history", "Quotation History", self._history),
                                  ("amend", "Amend by instruction", self._amend), ("inbox", "Knowledge Inbox", self._inbox), ("update", "Update Business Database", self._update),
                                  ("private", "Private data and backup", self._private)):
            f = ttk.Frame(self.nb, padding=10)
            self.nb.add(f, text=label)
            self.tabs[key] = f
            build(f)

    # -------------------------------------------------------------- shared
    def db(self):
        return self.ed.library_db()

    def fail(self, where):
        messagebox.showerror(where, "Something went wrong and nothing was changed.\n\n" + traceback.format_exc(limit=2))

    def refresh(self):
        try:
            with self.db() as c:
                s = privpack.summary(c)
            if not s.get("invoice_lines") and not s.get("historical_quotations"):
                self.banner.set("No MILAB business data is loaded yet. Open 'Private data and backup' and press ACTIVATE with your .qmdata package.")
            else:
                self.banner.set("Loaded: %s invoice lines | %s stock records | %s quotations (%s lines) | %s products. Stock and balances are dated report snapshots, not live figures." %
                                (s["invoice_lines"], s["stock_records"], s["historical_quotations"], s["quotation_lines"], s["product_master_entries"]))
        except Exception:
            self.banner.set("Business data summary is not available.")

    # -------------------------------------------------------------- Product Intelligence
    def _product(self, f):
        bar = ttk.Frame(f)
        bar.pack(fill="x")
        self.p_q, self.p_c = tk.StringVar(), tk.StringVar()
        ttk.Label(bar, text="Catalogue no., code, maker or description").pack(side="left")
        e = ttk.Entry(bar, textvariable=self.p_q, width=34)
        e.pack(side="left", padx=6)
        e.bind("<Return>", lambda ev: self.p_search())
        ttk.Label(bar, text="Customer (optional)").pack(side="left", padx=(12, 0))
        ttk.Entry(bar, textvariable=self.p_c, width=30).pack(side="left", padx=6)
        ttk.Button(bar, text="Search", command=self.p_search).pack(side="left")
        body = ttk.Panedwindow(f, orient="horizontal")
        body.pack(fill="both", expand=True, pady=8)
        left = ttk.Frame(body)
        right = ttk.LabelFrame(body, text="PRODUCT INTELLIGENCE", padding=8)
        body.add(left, weight=3)
        body.add(right, weight=2)
        tf, self.p_tree = _tree(left, [("kind", "Type"), ("date", "Date"), ("who", "Customer"), ("qty", "Qty"), ("price", "Price"), ("status", "Status / basis")],
                                {"kind": 80, "date": 90, "who": 220, "qty": 60, "price": 90, "status": 220})
        tf.pack(fill="both", expand=True)
        self.p_rows = {}
        xf, self.p_sum = _text(right, 22)
        xf.pack(fill="both", expand=True)
        row = ttk.Frame(right)
        row.pack(fill="x", pady=(6, 0))
        for i, (lab, cmd) in enumerate((("Use previous description", self.p_use_desc), ("Apply previous selling price", self.p_use_price), ("Calculate price from target margin", self.p_calc),
                                        ("View complete sales history", self.p_sales), ("View previous quotations", self.p_quotes), ("Check stock movement", self.p_stock),
                                        ("Open original source record", self.p_source))):
            ttk.Button(row, text=lab, command=cmd).grid(row=i // 2, column=i % 2, sticky="ew", padx=2, pady=2)
        row.columnconfigure(0, weight=1)
        row.columnconfigure(1, weight=1)
        self.p_res = None

    def p_search(self):
        try:
            with self.db() as c:
                r = intel.product_intel(c, self.p_q.get(), self.p_c.get().strip() or None)
            self.p_res = r
            self.p_tree.delete(*self.p_tree.get_children())
            self.p_rows = {}
            for x in r["quoted"]:
                iid = self.p_tree.insert("", "end", values=("Quoted", x["date"], x["customer"], x["qty"], x["price"] + " " + (x["currency"] or ""), "%s %s" % (x["quote"], x["status"])))
                self.p_rows[iid] = ("quoted", x)
            for x in r["invoiced"]:
                iid = self.p_tree.insert("", "end", values=("Invoiced", x["date"], x["customer"], x["qty"], "%s %s" % (x["unit_price"], x["currency"] or "AED"), x["invoice"]))
                self.p_rows[iid] = ("invoiced", x)
            st = r["stock"]
            lines = ["STOCK - %s" % st["report"]]
            for s in st["items"][:6]:
                lines.append("  %s | physical %s | reserved %s | available %s | last sale %s @ %s" % (s["internal_item_code"], s["physical_qty"], s["reserved_qty"] or "not reported", s["available_qty"] or "not reported", s["last_sale_date"], s["last_sale_rate"]))
                if s.get("note"):
                    lines.append("    (%s)" % s["note"])
            if not st["items"]:
                lines.append("  no matching stock record")
            lines.append("")
            lines.append("DESCRIPTIONS USED BEFORE")
            lines += ["  " + d for d in r["descriptions"][:5]] or ["  none"]
            lines.append("")
            lines.append("DELIVERY PERIODS QUOTED BEFORE")
            lines += ["  %s (%s, %s)" % (d["delivery"], d["quote"], d["date"]) for d in r["delivery_periods"][:5]] or ["  none"]
            lines.append("")
            g = r["gp"]
            lines.append("HISTORICAL GROSS PROFIT (INTERNAL)")
            lines.append("  %s%% on %s MI lines %s to %s (currency %s, snapshot %s) - %s" % (g["gp_pct"], g["lines"], g["from"] or "date not recorded", g["to"] or "", g["currency"], g["snapshot_asof"] or "not recorded", g["basis"])
                         if g else "  not available: " + (r.get("gp_note") or "missing or incomplete MI data, or zero sales"))
            lines.append("")
            lines.append("PENDING CUSTOMER ORDERS")
            lines += ["  %s: %s pending (%s)" % (p["party"], p["pending_qty"], p["po_no"]) for p in r["pending_customer_orders"][:5]] or ["  none"]
            lines.append("")
            lines.append("PREVIOUSLY OFFERED ALTERNATIVES")
            lines += ["  %s %s %s (%s) - %s" % (a["brand"] or "", a["catalogue"] or "", a["price"] or "", a["quote"], a["basis"]) for a in r["alternatives"][:5]] or ["  none"]
            lines.append("")
            lines += ["WARNING: " + w for w in r["warnings"]]
            _put(self.p_sum, "\n".join(lines))
        except Exception:
            self.fail("Product Intelligence")

    def _sel(self):
        s = self.p_tree.selection()
        return self.p_rows.get(s[0]) if s else None

    def _clip(self, text):
        self.clipboard_clear()
        self.clipboard_append(text)

    def p_use_desc(self):
        r = self.p_res
        if not r or not r["descriptions"]:
            return messagebox.showinfo("Previous description", "No earlier description found.")
        if messagebox.askyesno("Use previous description", "Copy this earlier description to the clipboard?\n\n%s" % r["descriptions"][0]):
            self._clip(r["descriptions"][0])

    def p_use_price(self):
        s = self._sel()
        if not s:
            return messagebox.showinfo("Previous price", "Select a quoted or invoiced row first.")
        kind, x = s
        price = x["price"] if kind == "quoted" else x["unit_price"]
        if messagebox.askyesno("Apply previous selling price", "%s price %s on %s to %s.\n\nThis is HISTORY, not today's price. Copy %s to the clipboard to paste into the quotation?" % (kind.title(), price, x["date"], x["customer"], price)):
            self._clip(str(price))

    def p_calc(self):
        d = tk.Toplevel(self)
        d.title("Calculate price (INTERNAL)")
        vals = {k: tk.StringVar(value=v) for k, v in (("cost", ""), ("currency", "AED"), ("fx", ""), ("freight", "0"), ("customs", "0"), ("margin", "25"))}
        out = tk.StringVar()
        for i, (k, lab) in enumerate((("cost", "Cost per unit"), ("currency", "Cost currency"), ("fx", "Rate to AED (if not AED)"), ("freight", "Freight per unit"), ("customs", "Customs %"), ("margin", "Target gross margin %"))):
            ttk.Label(d, text=lab).grid(row=i, column=0, sticky="w", padx=8, pady=3)
            ttk.Entry(d, textvariable=vals[k], width=16).grid(row=i, column=1, padx=8)

        def go():
            try:
                r = intel.price_calc(cost=vals["cost"].get(), currency=vals["currency"].get(), fx_rate=vals["fx"].get() or None, freight=vals["freight"].get() or 0,
                                     customs_pct=vals["customs"].get() or 0, target_margin_pct=vals["margin"].get() or None, cost_verified=False)
                out.set("Landed cost: %s\nProposed price: %s\nGP: %s%%\n\n%s" % (r["landed_cost"], r["proposal"], r["gp_pct"], "\n".join(r["warnings"])))
            except Exception:
                out.set("Check the numbers entered.")
        ttk.Button(d, text="Calculate", command=go).grid(row=6, column=0, columnspan=2, pady=6)
        ttk.Label(d, textvariable=out, wraplength=360, justify="left").grid(row=7, column=0, columnspan=2, padx=8, pady=6)
        ttk.Label(d, text="Internal only: never shown to the customer.").grid(row=8, column=0, columnspan=2)

    def p_sales(self):
        r = self.p_res
        if r:
            self._pop("Sales history", "\n".join("%s  %s  %s  qty %s @ %s  %s" % (x["date"], x["invoice"], x["customer"], x["qty"], x["unit_price"], x["product"]) for x in r["invoiced"]) or "No invoice lines matched.")

    def p_quotes(self):
        r = self.p_res
        if r:
            self._pop("Previous quotations", "\n".join("%s  %s  %s  %s %s  (%s)" % (x["quote"], x["date"], x["customer"], x["price"], x["currency"], x["status"]) for x in r["quoted"]) or "No earlier quotation.")

    def p_stock(self):
        r = self.p_res
        if r:
            self._pop("Stock movement", r["stock"]["report"] + "\n\n" + "\n".join("%s: opening/in/out are in the movement report; last purchase %s, last sale %s" % (s["internal_item_code"], s["last_purchase_date"], s["last_sale_date"]) for s in r["stock"]["items"]))

    def p_source(self):
        s = self._sel()
        if s:
            self._pop("Source record", str(s[1].get("src") or s[1]))

    def _pop(self, title, text):
        d = tk.Toplevel(self)
        d.title(title)
        f, t = _text(d, 24)
        f.pack(fill="both", expand=True)
        _put(t, text)

    # -------------------------------------------------------------- Customer 360
    def _customer(self, f):
        bar = ttk.Frame(f)
        bar.pack(fill="x")
        self.c_q = tk.StringVar()
        ttk.Label(bar, text="Customer").pack(side="left")
        e = ttk.Entry(bar, textvariable=self.c_q, width=44)
        e.pack(side="left", padx=6)
        e.bind("<Return>", lambda ev: self.c_load())
        ttk.Button(bar, text="Open 360 view", command=self.c_load).pack(side="left")
        ttk.Button(bar, text="New quotation from previous purchases", command=self.c_new).pack(side="left", padx=8)
        xf, self.c_sum = _text(f, 20)
        xf.pack(fill="both", expand=True, pady=6)
        tf, self.c_tree = _tree(f, [("no", "Quotation"), ("date", "Date"), ("status", "Status"), ("rfq", "RFQ"), ("contact", "Contact / department"), ("total", "Total AED")], {"no": 110, "date": 90, "status": 70, "rfq": 160, "contact": 240, "total": 100}, 7)
        tf.pack(fill="x")
        self.c_res = None

    def c_load(self):
        try:
            with self.db() as c:
                r = intel.customer_360(c, self.c_q.get())
            self.c_res = r
            m = r["master"] or {}
            L = ["%s   (code %s, TRN %s)" % (m.get("name") or r["customer"], m.get("code") or "-", m.get("trn") or "-"), "%s %s" % (m.get("address") or "", m.get("city") or ""), "",
                 "TOTAL INVOICED SINCE 2023: AED %s   |  last order %s" % (r["total_revenue"], r["last_order"] or "none found"), "YEAR-WISE: " + ", ".join("%s AED %s" % kv for kv in r["years"].items()), ""]
            o = r["outstanding"]
            L.append("OUTSTANDING: net %s, due %s, not due %s - %s" % (o["net_balance"], o["due"], o["not_due"], o["report"]) if o else "OUTSTANDING: no balance found in the loaded receivables report")
            L += ["", "FREQUENTLY PURCHASED:"] + ["  %s x%s  AED %s  last %s @ %s" % (p["product"], p["times"], p["value"], p["last_date"], p["last_price"]) for p in r["products"][:10]]
            L += ["", "REORDER CYCLES (median gap):"] + ["  %s every ~%sd, next ~%s%s" % (p["product"], int(p["median_days"]), p["expected_next"], "  OVERDUE" if p["overdue"] else "") for p in r["reorder_cycles"][:6]]
            L += ["", "PREVIOUSLY BOUGHT, NOT BOUGHT FOR 12+ MONTHS:"] + ["  %s (last %s)" % (p["product"], p["last"]) for p in r["stopped_buying"][:6]]
            L += ["", "PENDING ORDERS: %d line(s)" % len(r["pending_orders"])] + ["  %s  %s pending" % (p["item"], p["pending_qty"]) for p in r["pending_orders"][:5]]
            L += ["", "QUOTATION FOLLOW-UPS:"] + ["  %s (%s days ago): %s" % (p["quote"], p["days_ago"], p["basis"]) for p in r["follow_ups"]] or ["  none"]
            L += ["", "IN STOCK NOW (snapshot), bought before:"] + ["  %s [%s] qty %s" % (p["product"], p["item_code"], p["physical_qty"]) for p in r["stock_opportunities"]]
            L += [""] + ["WARNING: " + w for w in r["warnings"]]
            _put(self.c_sum, "\n".join(L))
            self.c_tree.delete(*self.c_tree.get_children())
            for q in r["quotations"]:
                self.c_tree.insert("", "end", values=(q["quote_no"] or "(unnumbered)", q["quote_date"], q["status"], q["rfq_ref"], q["contact_name"] or q["department"], q["total"]))
        except Exception:
            self.fail("Customer 360")

    def c_new(self):
        r = self.c_res
        if not r or not r["products"]:
            return messagebox.showinfo("New quotation", "Open a customer with purchase history first.")
        if not messagebox.askyesno("New quotation", "Start a quotation draft for this customer with their most-bought products?\n\nNo price, quantity or catalogue number is filled in: those must be confirmed."):
            return
        try:
            from qm import newjob
            rows = [{"title": p["product"], "uom": "EA", "qty": ""} for p in r["products"][:15]]
            job = newjob.blank_quote()
            newjob.append_rows(job, rows, source="customer history")
            job["meta"]["customer"] = (r["master"] or {}).get("name") or r["customer"]
            self.ed.load(job, "Customer history draft")
            self.ed.dirty = True
            self.ed.wizard_active = True
            self.ed.goto_step(2, force=True)
        except Exception:
            self.fail("New quotation")

    # -------------------------------------------------------------- Quotation History
    def _history(self, f):
        g = ttk.Frame(f)
        g.pack(fill="x")
        self.h = {k: tk.StringVar() for k in ("number", "customer", "contact", "catalogue", "manufacturer", "text", "rfq", "d1", "d2", "p1", "p2", "status")}
        for i, (k, lab) in enumerate((("number", "MIQS no."), ("customer", "Customer"), ("contact", "Contact"), ("catalogue", "Catalogue"), ("manufacturer", "Manufacturer"), ("text", "Description"),
                                      ("rfq", "RFQ ref"), ("d1", "From (YYYY-MM-DD)"), ("d2", "To"), ("p1", "Total from"), ("p2", "Total to"), ("status", "Status"))):
            ttk.Label(g, text=lab).grid(row=(i // 6) * 2, column=i % 6, sticky="w", padx=4)
            ttk.Entry(g, textvariable=self.h[k], width=18).grid(row=(i // 6) * 2 + 1, column=i % 6, padx=4, pady=(0, 4))
        bar = ttk.Frame(f)
        bar.pack(fill="x", pady=4)
        for lab, cmd in (("Search", self.h_search), ("View original quotation", self.h_view), ("Open source document", self.h_open), ("Duplicate for a new enquiry", lambda: self.h_job("duplicate")),
                         ("Create revision", lambda: self.h_job("revision")), ("Reuse selected items", self.h_reuse), ("Compare two", self.h_compare), ("Export results", self.h_export)):
            ttk.Button(bar, text=lab, command=cmd).pack(side="left", padx=2)
        tf, self.h_tree = _tree(f, [("no", "MIQS"), ("date", "Date"), ("cust", "Customer"), ("st", "Status"), ("lines", "Lines"), ("tot", "Total AED"), ("del", "Delivery"), ("pay", "Payment"), ("val", "Validity")],
                                {"no": 100, "date": 90, "cust": 280, "st": 70, "lines": 50, "tot": 100, "del": 90, "pay": 90, "val": 80}, 16)
        tf.pack(fill="both", expand=True)
        self.h_rows = {}

    def h_search(self):
        try:
            v = {k: x.get().strip() for k, x in self.h.items()}
            with self.db() as c:
                rows = intel.history_search(c, text=v["text"], number=v["number"], customer=v["customer"], contact=v["contact"], catalogue=v["catalogue"], manufacturer=v["manufacturer"], rfq=v["rfq"],
                                            date_from=v["d1"] or None, date_to=v["d2"] or None, price_min=v["p1"] or None, price_max=v["p2"] or None, status=v["status"] or None)
            self.h_tree.delete(*self.h_tree.get_children())
            self.h_rows = {}
            for r in rows:
                iid = self.h_tree.insert("", "end", values=(r["quote_no"] or "(unnumbered)", r["quote_date"], r["customer_name"], r["status"], r["line_count"], intel.fm(r["total_fils"]) or "", r["delivery"], r["payment"], r["validity"]))
                self.h_rows[iid] = r
            self.banner.set("%d quotation(s) found." % len(rows))
        except Exception:
            self.fail("Quotation History")

    def _hsel(self):
        return [self.h_rows[i] for i in self.h_tree.selection() if i in self.h_rows]

    def h_view(self):
        s = self._hsel()
        if not s:
            return
        with self.db() as c:
            d = intel.quote_detail(c, s[0]["id"])
        q = d["quote"]
        L = ["%s  %s  [%s]  %s" % (q["quote_no"] or "(unnumbered)", q["quote_date"], q["status"], q["customer_name"]), "RFQ %s | delivery %s | payment %s | validity %s" % (q["rfq_ref"], q["delivery"], q["payment"], q["validity"]), "Source: %s" % q["docname"], ""]
        for l in d["lines"]:
            L.append("%s%s  %s %s  %s | %s | %s | %s" % ("ALT " if l["is_alt"] else "", l["rfq_no"], l["qty_text"], l["uom"], l["title"], l["catalogue"], l["unit_price_text"] or "-", ("UNVERIFIED" if not l["trusted"] else "")))
        self._pop("Original quotation", "\n".join(L))

    def h_open(self):
        s = self._hsel()
        if s:
            _open_file(s[0]["docpath"])

    def h_job(self, mode):
        s = self._hsel()
        if not s:
            return
        if not messagebox.askyesno("Create from history", "Create an editable %s from %s?\n\nPrices are copied from the old quotation as a starting point and must be confirmed. No MIQS number is issued until you finalise." % ("revision" if mode == "revision" else "copy", s[0]["quote_no"] or "this quotation")):
            return
        try:
            with self.db() as c:
                job = intel.job_from_hist(c, s[0]["id"], mode)
            self.ed.load(job, "From history")
            self.ed.dirty = True
            self.ed.wizard_active = True
            self.ed.goto_step(3, force=True)
        except Exception:
            self.fail("Quotation History")

    def h_reuse(self):
        s = self._hsel()
        if s:
            self.h_job("items_only")

    def h_compare(self):
        s = self._hsel()
        if len(s) != 2:
            return messagebox.showinfo("Compare", "Select exactly two quotations.")
        with self.db() as c:
            cmp = intel.compare_quotes(c, s[0]["id"], s[1]["id"])
        L = ["%s  vs  %s" % (cmp["a"], cmp["b"]), ""] + ["%s  A:%s  B:%s  %s" % ((x["title"] or x["item"])[:50], x["price_a"] or "-", x["price_b"] or "-", ("%+.1f%%" % x["change_pct"]) if x["change_pct"] is not None else "") for x in cmp["lines"]]
        L += ["", "TERM DIFFERENCES: %s" % cmp["term_differences"]]
        self._pop("Compare quotations", "\n".join(L))

    def h_export(self):
        fn = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV", "*.csv")])
        if not fn:
            return
        with open(fn, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh)
            w.writerow(["MIQS", "Date", "Customer", "Status", "Lines", "Total AED", "Delivery", "Payment", "Validity", "RFQ"])
            for r in self.h_rows.values():
                w.writerow([r["quote_no"], r["quote_date"], r["customer_name"], r["status"], r["line_count"], intel.fm(r["total_fils"]), r["delivery"], r["payment"], r["validity"], r["rfq_ref"]])

    # -------------------------------------------------------------- Amend
    def _amend(self, f):
        ttk.Label(f, text="Type what to change, one instruction per line. Examples: Change item 3 price to AED 450 | Make delivery 75 days | Change payment to 30 days | Remove the origin column | "
                          "Replace the attention person with Ms Alia Saleh | Increase all selling prices by 5 percent | Duplicate the previous Dubai Police quotation", wraplength=1100, justify="left").pack(fill="x")
        self.a_in = tk.Text(f, height=5, font=("Segoe UI", 10))
        self.a_in.pack(fill="x", pady=6)
        bar = ttk.Frame(f)
        bar.pack(fill="x")
        for lab, cmd in (("Preview changes", self.a_preview), ("Apply (after confirming)", self.a_apply), ("Undo", self.a_undo), ("Redo", self.a_redo), ("Show history", self.a_hist)):
            ttk.Button(bar, text=lab, command=cmd).pack(side="left", padx=2)
        xf, self.a_out = _text(f, 16)
        xf.pack(fill="both", expand=True, pady=6)

    def _session(self, c):
        from qm import library
        return amend.Session(c, library.key_of(self.ed.job))

    def a_preview(self):
        try:
            with self.db() as c:
                p = self._session(c).preview(self.ed.job, self.a_in.get("1.0", "end"))
            _put(self.a_out, "PROPOSED CHANGES (nothing has been changed yet):\n" + "\n".join("  " + x for x in p["preview"]) + ("\n\nNOT UNDERSTOOD:\n" + "\n".join("  %s -> %s" % u for u in p["unrecognised"]) if p["unrecognised"] else "") +
                                  ("\n\nThese change prices, quantities, terms or parties: you will be asked to confirm. Any approval already given becomes invalid." if p["material"] else ""))
        except Exception:
            self.fail("Amend")

    def a_apply(self):
        try:
            txt = self.a_in.get("1.0", "end")
            with self.db() as c:
                s = self._session(c)
                p = amend.plan(self.ed.job, txt, c)
                if not p["ops"]:
                    return messagebox.showinfo("Amend", "Nothing understood: no change made.")
                if not messagebox.askyesno("Confirm changes", "Apply these changes?\n\n" + "\n".join(p["preview"][:25]) + ("\n\nAn existing approval will be withdrawn." if p["material"] else "")):
                    return
                new, p, inv = s.apply(self.ed.job, txt, confirmed=True, actor="operator")
            self.ed.load(new, "Amended")
            self.ed.dirty = True
            self.status_note("Changes applied%s." % (" - approval withdrawn, submit again" if inv else ""))
        except amend.NeedsRevision as e:
            messagebox.showwarning("Final quotation", str(e))
        except Exception:
            self.fail("Amend")

    def status_note(self, s):
        try:
            self.ed.status.set(s)
        except Exception:
            pass

    def a_undo(self):
        with self.db() as c:
            j = self._session(c).undo()
        if j:
            self.ed.load(j, "Undo")
            self.ed.dirty = True

    def a_redo(self):
        with self.db() as c:
            j = self._session(c).redo()
        if j:
            self.ed.load(j, "Redo")
            self.ed.dirty = True

    def a_hist(self):
        with self.db() as c:
            h = self._session(c).history()
        _put(self.a_out, "\n".join("%s. [%s]%s %s" % (x["seq"], x["state"], " MATERIAL" if x["material"] else "", x["instruction"].strip()[:120]) for x in h) or "No amendments yet.")

    # -------------------------------------------------------------- Knowledge Inbox
    def _inbox(self, f):
        bar = ttk.Frame(f)
        bar.pack(fill="x")
        self.i_dir = tk.StringVar(value=maintenance.load_settings().get("knowledge_inbox", str(paths.data_dir() / "KNOWLEDGE INBOX")))
        ttk.Label(bar, text="QUOTEMASTER KNOWLEDGE INBOX folder").pack(side="left")
        ttk.Entry(bar, textvariable=self.i_dir, width=60).pack(side="left", padx=6)
        ttk.Button(bar, text="Choose...", command=self.i_choose).pack(side="left")
        bar2 = ttk.Frame(f)
        bar2.pack(fill="x", pady=6)
        for lab, cmd in (("1. Scan new documents (nothing is changed)", self.i_scan), ("2. Import (backup first)", self.i_import), ("Review uncertain / conflicting records", self.i_review), ("Roll back last import", self.i_rollback)):
            ttk.Button(bar2, text=lab, command=cmd).pack(side="left", padx=2)
        xf, self.i_out = _text(f, 22)
        xf.pack(fill="both", expand=True)

    def i_choose(self):
        d = filedialog.askdirectory()
        if d:
            self.i_dir.set(d)

    def _inbox_dir(self):
        p = self.i_dir.get()
        os.makedirs(p, exist_ok=True)
        s = maintenance.load_settings()
        s["knowledge_inbox"] = p
        maintenance.save_settings(s)
        return p

    def i_scan(self):
        try:
            with self.db() as c:
                plan = inbox.scan(c, self._inbox_dir())
            _put(self.i_out, "\n".join("%-16s %s\n      %s" % (x["action"].upper(), x["file"], x["why"]) for x in plan) or "The inbox is empty. Put quotations, RFQs, supplier prices or Tally reports in the folder, then scan.")
        except Exception:
            self.fail("Knowledge Inbox")

    def i_import(self):
        if not messagebox.askyesno("Import", "Import the new documents from the inbox now? A backup is taken first and the import can be rolled back."):
            return
        try:
            with self.db() as c:
                r = inbox.import_inbox(c, self._inbox_dir(), backup_fn=lambda: maintenance.backup_now("auto-pre-inbox"))
            _put(self.i_out, "Import finished. Backup: %s\nBusiness reports: %s\nQuotation batch: %s\nSkipped: %d" % (r["backup"], [(x["file"], x["status"]) for x in r["business"]], r["quotation_batch"], len(r["skipped"])))
            self.refresh()
        except Exception:
            self.fail("Knowledge Inbox")

    def i_review(self):
        with self.db() as c:
            q = inbox.review_queue(c)
        _put(self.i_out, "UNCERTAIN DOCUMENTS: %d\nUNTRUSTED LINES (kept out of price history until verified): %d\nOPEN CONFLICTS (e.g. several versions of one MIQS number): %d\nTOTALS THAT DO NOT RECONCILE: %d\n\n" %
             (len(q["uncertain_documents"]), len(q["untrusted_lines"]), len(q["conflicts"]), len(q["unreconciled_totals"])) + "\n".join("%s line %s: %s" % (l["quote_no"], l["line_no"], l["title"]) for l in q["untrusted_lines"][:60]))

    def i_rollback(self):
        with self.db() as c:
            b = c.execute("SELECT id, kind, started_at FROM hist_batches WHERE status='done' ORDER BY id DESC LIMIT 1").fetchone()
            if not b or not messagebox.askyesno("Roll back", "Remove everything imported in batch %s (%s, %s)?" % (b["id"], b["kind"], b["started_at"])):
                return
            hist_import.rollback_batch(c, b["id"])
        self.refresh()

    # -------------------------------------------------------------- Update Business Database
    def _update(self, f):
        ttk.Label(f, text="Choose the updated Tally / Excel reports (several at once). QuoteMaster recognises the report type, checks duplicates, backs up the database, imports, and refreshes everything. "
                          "Already imported files are skipped; older snapshots are kept.", wraplength=1100, justify="left").pack(fill="x")
        bar = ttk.Frame(f)
        bar.pack(fill="x", pady=6)
        ttk.Button(bar, text="Choose Excel files...", command=self.u_choose).pack(side="left", padx=2)
        ttk.Button(bar, text="UPDATE BUSINESS DATABASE", command=self.u_run).pack(side="left", padx=2)
        ttk.Button(bar, text="Roll back an import...", command=self.u_rollback).pack(side="left", padx=2)
        xf, self.u_out = _text(f, 22)
        xf.pack(fill="both", expand=True)
        self.u_files = []

    def u_choose(self):
        fs = filedialog.askopenfilenames(filetypes=[("Excel / CSV", "*.xlsx *.xlsm *.csv")])
        if not fs:
            return
        self.u_files = list(fs)
        lines = []
        for p in fs:
            rec = bizload.recognise(p)
            if rec and rec[0].get("refused"):
                lines.append("REFUSED   %s: %s" % (os.path.basename(p), rec[0]["reason"]))
            elif rec:
                lines.append("RECOGNISED %s -> %s" % (os.path.basename(p), "; ".join("%s (sheet %s)" % (r["label"], r["sheet"]) for r in rec)))
            else:
                lines.append("NOT RECOGNISED %s: use Data Center once to map this report" % os.path.basename(p))
        _put(self.u_out, "\n".join(lines))

    def u_run(self):
        if not self.u_files:
            return messagebox.showinfo("Update", "Choose the files first.")
        if not messagebox.askyesno("Update business database", "Import %d file(s)? A backup is taken first." % len(self.u_files)):
            return
        try:
            maintenance.backup_now("auto-pre-update")
            out = []
            with self.db() as c:
                for p in self.u_files:
                    for r in bizload.load(c, p, "AED"):
                        out.append("%-16s %s  %s rows  %s" % (r["status"].upper(), r["file"], r.get("valid", ""), r.get("reason") or ("as-of %s (%s)" % (r.get("asof"), r.get("asof_basis")) if r.get("asof") else "")))
            _put(self.u_out, "\n".join(out))
            self.refresh()
        except Exception:
            self.fail("Update business database")

    def u_rollback(self):
        from qm import datacenter
        with self.db() as c:
            bl = datacenter.batch_list(c)
        _put(self.u_out, "Recent imports (use Data Center > Imports to roll one back):\n" + "\n".join("batch %s  %s  %s  %s rows  %s" % (b["id"], b.get("source_type"), b.get("filename"), b.get("rows_ok"), b.get("status")) for b in bl[:40]))

    # -------------------------------------------------------------- Private data and backup
    def _private(self, f):
        ttk.Label(f, text="Your MILAB private data package (.qmdata) holds your own Tally reports and past quotations. It is never part of the public software. "
                          "ACTIVATE loads it into this computer after taking a backup; running it again is safe.", wraplength=1100, justify="left").pack(fill="x")
        bar = ttk.Frame(f)
        bar.pack(fill="x", pady=8)
        ttk.Button(bar, text="ACTIVATE MILAB PRIVATE DATA...", command=lambda: activate_dialog(self, self.refresh, self.pr_log, user=getattr(self.ed, "user", None))).pack(side="left", padx=2)
        ttk.Button(bar, text="Back up now", command=self.pr_backup).pack(side="left", padx=2)
        ttk.Button(bar, text="Restore a backup...", command=self.pr_restore).pack(side="left", padx=2)
        ttk.Button(bar, text="Show what is loaded", command=self.pr_status).pack(side="left", padx=2)
        xf, self.pr_out = _text(f, 22)
        xf.pack(fill="both", expand=True)

    def pr_log(self, msg):
        self.pr_out.configure(state="normal")
        self.pr_out.insert("end", msg + "\n")
        self.pr_out.configure(state="disabled")
        self.update_idletasks()

    def pr_backup(self):
        b = maintenance.backup_now("manual")
        _put(self.pr_out, "Backup saved:\n%s" % b)

    def pr_restore(self):
        fn = filedialog.askopenfilename(initialdir=str(paths.backups_dir()), filetypes=[("QuoteMaster backup", "*.db")])
        if fn and messagebox.askyesno("Restore", "Replace the current database with this backup?\nThe current one is saved first. Close and reopen QuoteMaster afterwards."):
            try:
                s = maintenance.restore(fn)
                _put(self.pr_out, "Restored. The previous database was saved as:\n%s\n\nPlease close and reopen QuoteMaster." % s)
            except Exception as e:
                messagebox.showerror("Restore", str(e))

    def pr_status(self):
        with self.db() as c:
            s = privpack.summary(c)
        _put(self.pr_out, "\n".join("%-28s %s" % (k.replace("_", " "), v) for k, v in s.items()))


def activate_dialog(parent, done=None, log=None, user=None):
    """Private data activation: choose the package -> PREVIEW (counts, snapshot dates) -> the operator confirms currency and dates -> staged run.
    Nothing is written until the operator presses ACTIVATE; the live database is only switched after the staged copy passed every check."""
    from qm import accounts, activation, db as qdb
    fn = filedialog.askopenfilename(parent=parent, title="Choose your MILAB private data package", filetypes=[("MILAB private data", "*.qmdata")])
    if not fn:
        return
    try:
        st = maintenance.startup()
        if not st["ok"]:
            raise RuntimeError(st["message"])
        c = qdb.connect(paths.db_path())
        try:
            if accounts.enabled(c):
                if user is None:
                    user = _sign_in_admin(parent, c)
                accounts.require(c, user, activation.PERMISSION)       # administrator only; checked again inside activation.run
        finally:
            c.close()
        pv = activation.preview(fn)
    except Exception as e:
        messagebox.showerror("Activation", "Nothing was changed.\n\n%s" % e, parent=parent)
        return
    win = tk.Toplevel(parent)
    win.title("Activate MILAB private data - preview")
    win.geometry("900x620")
    win.transient(parent.winfo_toplevel() if hasattr(parent, "winfo_toplevel") else parent)
    ttk.Label(win, text="Nothing has been loaded yet. Check this preview, then confirm.", font=("Segoe UI", 12, "bold")).pack(anchor="w", padx=12, pady=(10, 2))
    ttk.Label(win, wraplength=860, justify="left", text="%d files in the package; %d historical quotation documents (kept as ARCHIVED documents, no MIQS number is issued). "
              "QuoteMaster backs up first, prepares everything on a working copy and switches only if every check passes." % (pv["files"], pv["quotation_documents"])).pack(anchor="w", padx=12)
    frm = ttk.Frame(win)
    frm.pack(fill="both", expand=True, padx=12, pady=8)
    for j, h in enumerate(("Report", "Rows", "Snapshot as-of date (YYYY-MM-DD)", "Basis")):
        ttk.Label(frm, text=h, font=("Segoe UI", 9, "bold")).grid(row=0, column=j, sticky="w", padx=4)
    dates = {}
    for i, r in enumerate(pv["business"], 1):
        ttk.Label(frm, text="%s%s" % (r.get("label") or r["file"], "" if r["status"] == "ok" else "  [%s: %s]" % (r["status"], r.get("reason") or "")), wraplength=330).grid(row=i, column=0, sticky="w", padx=4, pady=2)
        ttk.Label(frm, text=str(r.get("rows", ""))).grid(row=i, column=1, sticky="w", padx=4)
        if r.get("needs_snapshot_date") and r["status"] == "ok":
            v = tk.StringVar(value=r.get("asof") or "")
            ttk.Entry(frm, textvariable=v, width=14).grid(row=i, column=2, sticky="w", padx=4)
            dates[r["file"]] = v
        ttk.Label(frm, text=r.get("asof_basis") or "", wraplength=280).grid(row=i, column=3, sticky="w", padx=4)
    cur = tk.StringVar()
    row = ttk.Frame(win)
    row.pack(fill="x", padx=12)
    ttk.Label(row, text="Currency of these reports (never assumed):").pack(side="left")
    ttk.Combobox(row, textvariable=cur, values=pv["currencies"], width=6, state="readonly").pack(side="left", padx=6)
    ok = tk.BooleanVar(value=False)
    ttk.Checkbutton(win, variable=ok, text="I have checked the currency and every snapshot date above.").pack(anchor="w", padx=12, pady=6)
    log_w = tk.Text(win, height=7, state="disabled")
    log_w.pack(fill="x", padx=12, pady=4)
    state = {"cancel": False, "running": False}

    def say(m):
        log_w.configure(state="normal")
        log_w.insert("end", m + "\n")
        log_w.see("end")
        log_w.configure(state="disabled")
        win.update_idletasks()
        if log:
            log(m)

    def go():
        if not ok.get():
            messagebox.showinfo("Confirm", "Tick the confirmation box first.", parent=win)
            return
        state["running"] = True
        btn.configure(state="disabled")
        try:
            res = activation.run(fn, {"currency": cur.get(), "snapshots": {k: v.get().strip() for k, v in dates.items()}}, user=user, progress=say, cancel=lambda: state["cancel"])
        except Exception as e:
            state["running"] = False
            btn.configure(state="normal")
            messagebox.showerror("Activation", "Your data was not changed.\n\n%s" % e, parent=win)
            return
        s = res["summary"]
        bad = [x for x in res["checks"] if not x["ok"]]
        messagebox.showinfo("MILAB data activated", "Customers now in the Customer Master: %s  (possible duplicates awaiting your review: %s)\n"
                            "Invoice lines: %s\nStock records: %s\nHistorical quotations (archived documents): %s / %s lines\nProducts: %s\n\nBackup taken first: %s%s" %
                            (res["persisted_customers"], res["review_queue"], s["invoice_lines"], s["stock_records"], s["historical_quotations"], s["quotation_lines"],
                             s["product_master_entries"], res["backup"] or "none needed", ("\n\nCHECKS NOT MET: %s" % bad) if bad else ""), parent=win)
        win.destroy()
        if done:
            done()
    bar = ttk.Frame(win)
    bar.pack(fill="x", padx=12, pady=8)
    btn = ttk.Button(bar, text="ACTIVATE", command=go)
    btn.pack(side="left", ipadx=14)
    ttk.Button(bar, text="Cancel", command=lambda: (state.update(cancel=True), None) if state["running"] else win.destroy()).pack(side="left", padx=8)
    win.grab_set()
    win.qm = {"go": go, "currency": cur, "confirmed": ok, "dates": dates, "log": log_w}      # handles for the GUI test
    return win


def _sign_in_admin(parent, c):
    from tkinter import simpledialog
    from qm import accounts
    u = simpledialog.askstring("Administrator", "Administrator user name:", parent=parent)
    pw = simpledialog.askstring("Administrator", "Password:", show="*", parent=parent) if u else None
    if not u or pw is None:
        raise RuntimeError("An administrator must sign in to activate private data.")
    return accounts.authenticate(c, u, pw)


def activation_wizard():
    root = tk.Tk()
    root.title("Activate MILAB private data - QuoteMaster 2.6.0")
    root.geometry("640x360")
    ttk.Label(root, text="Activate your MILAB private data", font=("Segoe UI", 16, "bold")).pack(pady=(18, 4))
    ttk.Label(root, text="Choose the .qmdata file you were given. QuoteMaster backs up first, then loads your sales, stock, customers and past quotations.\nYou can run this again at any time.",
              wraplength=580, justify="center").pack(pady=6)
    log = tk.Text(root, height=9, state="disabled")

    def say(m):
        log.configure(state="normal")
        log.insert("end", m + "\n")
        log.configure(state="disabled")
        root.update_idletasks()
    ttk.Button(root, text="CHOOSE PACKAGE AND ACTIVATE", command=lambda: activate_dialog(root, None, say)).pack(pady=8, ipadx=16, ipady=6)
    log.pack(fill="both", expand=True, padx=14, pady=8)
    root.mainloop()
