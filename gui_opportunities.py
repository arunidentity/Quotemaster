"""Local, offline Opportunity Radar. All recommendations require human review."""
import csv
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import gui_theme
import gui_widgets as W
from gui_theme import colors, px
from qm import opportunities


KINDS = [("All opportunities", "all"), ("Recover customers", "customer_recovery"),
         ("Recover products", "dropped_product"), ("Sell held stock", "stock_selling"),
         ("Open PO follow-up", "pending_po")]
STATUSES = [("Not reviewed", "new"), ("Investigate", "investigate"),
            ("Approved to contact", "approved_to_contact"), ("Contacted", "contacted"),
            ("Completed", "completed"), ("Not relevant", "not_relevant")]
PAGE_SIZE = 100


def _money(value):
    try:
        return "AED {:,.2f}".format(value)
    except (TypeError, ValueError):
        return "Not available"


class OpportunitiesPage(tk.Frame):
    def __init__(self, parent, ed):
        super().__init__(parent, bd=0, highlightthickness=0)
        self.ed = ed
        self.report = {"opportunities": [], "sources": {}, "counts": {}}
        self.rows = []
        self.page = 0
        self.selected = None
        c = colors()
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        top = W.Card(self, radius=12, pad=12)
        top.grid(row=0, column=0, sticky="ew", padx=px(22), pady=(px(14), px(8)))
        bar = tk.Frame(top.body, bg=c["surface"])
        bar.pack(fill="x")
        self.kind = tk.StringVar(value="All opportunities")
        self.kind_box = ttk.Combobox(bar, textvariable=self.kind, state="readonly", width=23, values=[x[0] for x in KINDS])
        self.kind_box.pack(side="left")
        self.kind_box.bind("<<ComboboxSelected>>", lambda e: self.filter(reset=True))
        self.query = W.RoundEntry(bar, width=32, placeholder="Search customer, product, catalogue or owner", icon="search")
        self.query.pack(side="left", fill="x", expand=True, padx=px(8))
        self.query.var.trace_add("write", lambda *a: self.after(250, lambda: self.filter(reset=True)))
        W.RoundButton(bar, "Refresh", "checks", kind="secondary", compact=True, outer="surface", command=self.refresh).pack(side="left")
        self.source_text = tk.StringVar(value="")
        tk.Label(top.body, textvariable=self.source_text, bg=c["surface"], fg=c["muted"], font=gui_theme.font("small"),
                 justify="left", anchor="w", wraplength=px(1100)).pack(fill="x", pady=(px(7), 0))

        body = W.Card(self, radius=12, pad=10)
        body.grid(row=1, column=0, sticky="nsew", padx=px(22), pady=(0, px(8)))
        body.body.columnconfigure(0, weight=3)
        body.body.columnconfigure(1, weight=2)
        body.body.rowconfigure(0, weight=1)
        left = tk.Frame(body.body, bg=c["surface"])
        left.grid(row=0, column=0, sticky="nsew", padx=(0, px(8)))
        left.rowconfigure(0, weight=1)
        left.columnconfigure(0, weight=1)
        self.tree = ttk.Treeview(left, columns=("type", "customer", "product", "signal", "status"), show="headings", selectmode="browse")
        for k, title, width in (("type", "Opportunity", 145), ("customer", "Customer", 190), ("product", "Product / PO", 220),
                                ("signal", "Signal", 235), ("status", "Review", 120)):
            self.tree.heading(k, text=title, anchor="w")
            self.tree.column(k, width=px(width), minwidth=px(80), stretch=(k in ("customer", "product", "signal")), anchor="w")
        ys = ttk.Scrollbar(left, command=self.tree.yview)
        self.tree.configure(yscrollcommand=ys.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        self.tree.bind("<<TreeviewSelect>>", self.select)
        self.tree.bind("<Double-1>", lambda e: self.create_draft())
        nav = tk.Frame(left, bg=c["surface"])
        nav.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(px(6), 0))
        self.count_text = tk.StringVar(value="0 opportunities")
        tk.Label(nav, textvariable=self.count_text, bg=c["surface"], fg=c["muted"], font=gui_theme.font("small")).pack(side="left")
        self.page_text = tk.StringVar(value="Page 1")
        W.RoundButton(nav, "Next", kind="ghost", compact=True, outer="surface", command=lambda: self.change_page(1)).pack(side="right")
        tk.Label(nav, textvariable=self.page_text, bg=c["surface"], fg=c["muted"], font=gui_theme.font("small")).pack(side="right", padx=px(8))
        W.RoundButton(nav, "Previous", kind="ghost", compact=True, outer="surface", command=lambda: self.change_page(-1)).pack(side="right")

        right = tk.Frame(body.body, bg=c["surface"])
        right.grid(row=0, column=1, sticky="nsew")
        tk.Label(right, text="Opportunity details", bg=c["surface"], fg=c["text"], font=gui_theme.font("h3", True)).pack(anchor="w")
        self.detail = tk.Text(right, height=14, wrap="word", bd=0, padx=px(8), pady=px(8),
                              bg=c["surface2"], fg=c["text"], font=gui_theme.font("small"), state="disabled")
        self.detail.pack(fill="both", expand=True, pady=(px(6), px(8)))
        self.status_var = tk.StringVar(value="Not reviewed")
        self.status_box = ttk.Combobox(right, textvariable=self.status_var, state="readonly", values=[x[0] for x in STATUSES])
        self.status_box.pack(fill="x")
        self.owner = W.RoundEntry(right, placeholder="Owner (optional)")
        self.owner.pack(fill="x", pady=(px(6), 0))
        self.note = W.RoundEntry(right, placeholder="Follow-up note (stored on this computer)")
        self.note.pack(fill="x", pady=(px(6), 0))
        actions = tk.Frame(right, bg=c["surface"])
        actions.pack(fill="x", pady=(px(8), 0))
        W.RoundButton(actions, "Save review", "save", kind="secondary", compact=True, outer="surface", command=self.save_review).pack(side="left")
        self.draft_btn = W.RoundButton(actions, "Create quote draft", "add", kind="success", compact=True, outer="surface", command=self.create_draft)
        self.draft_btn.pack(side="right")

        bottom = tk.Frame(self, bg=c["bg"])
        bottom.grid(row=2, column=0, sticky="ew", padx=px(22), pady=(0, px(12)))
        W.RoundButton(bottom, "Export filtered CSV", "export", kind="ghost", compact=True, command=self.export_csv).pack(side="left")
        tk.Label(bottom, text="Private local analysis · no customer contact is sent · all prices and stock require operator confirmation",
                 bg=c["bg"], fg=c["muted"], font=gui_theme.font("small")).pack(side="right")

    def refresh(self):
        try:
            with self.ed.library_db() as db:
                self.report = opportunities.build(db)
        except Exception as exc:
            self.report = {"opportunities": [], "sources": {}, "counts": {}}
            messagebox.showerror("Opportunity Radar", "The local data could not be read:\n%s" % exc, parent=self.ed.root)
        self.page = 0
        self.filter(reset=True)
        parts = []
        for key, label in (("sales", "Sales"), ("stock", "Stock"), ("pending_po", "Pending POs"),
                           ("supplier_price", "Supplier prices"), ("manufacturer_price_list", "Manufacturer lists")):
            src = self.report.get("sources", {}).get(key)
            if src:
                parts.append("%s: %s (%s)" % (label, src.get("filename") or "imported", src.get("snapshot_asof") or src.get("imported_at", "")[:10]))
            else:
                parts.append("%s: not imported" % label)
        self.source_text.set("  ·  ".join(parts) + "\nHistorical AED invoicing is past evidence, not predicted revenue. Closing quantity is physical stock only; a stale snapshot or unknown reservations must be checked.")

    def filter(self, reset=False):
        if reset:
            self.page = 0
        keep_key = self.selected.get("key") if self.selected else None
        selected_kind = dict(KINDS).get(self.kind.get(), "all")
        term = self.query.get().strip().casefold()
        rows = self.report.get("opportunities", [])
        if selected_kind != "all":
            rows = [r for r in rows if r.get("kind") == selected_kind]
        if term:
            rows = [r for r in rows if term in " ".join(str(r.get(k) or "") for k in ("customer", "description", "code", "owner", "po", "signal", "confidence")).casefold()]
        self.rows = rows
        self.count_text.set("%s matching opportunities" % len(rows))
        max_page = max(0, (len(rows) - 1) // PAGE_SIZE)
        self.page = min(self.page, max_page)
        self.page_text.set("Page %d of %d" % (self.page + 1, max_page + 1))
        self.tree.delete(*self.tree.get_children())
        start = self.page * PAGE_SIZE
        for i, row in enumerate(rows[start:start + PAGE_SIZE], start):
            product = row.get("description") or ""
            if row.get("code"):
                product += " · " + row["code"]
            elif row.get("po"):
                product += " · " + row["po"]
            status = row.get("review", {}).get("status", "new").replace("_", " ").title()
            self.tree.insert("", "end", iid=str(i), values=(row.get("label", ""), row.get("customer", ""), product, row.get("signal", ""), status))
        if rows:
            selected_index = next((i for i, r in enumerate(rows) if r.get("key") == keep_key), start)
            if selected_index < start or selected_index >= start + PAGE_SIZE:
                selected_index = start
            self.tree.selection_set(str(selected_index))
            self.tree.see(str(selected_index))
        else:
            self.selected = None
            self._show_detail("No matching opportunities. Import customer, invoice, stock and supplier data in Data Center, then refresh.")

    def change_page(self, delta):
        max_page = max(0, (len(self.rows) - 1) // PAGE_SIZE)
        self.page = max(0, min(max_page, self.page + delta))
        self.filter()

    def select(self, _=None):
        choice = self.tree.selection()
        if not choice:
            return
        index = int(choice[0])
        if index >= len(self.rows):
            return
        self.selected = self.rows[index]
        self._show_detail(self._detail_text(self.selected))
        status = self.selected.get("review", {})
        label = dict((v, k) for k, v in STATUSES).get(status.get("status", "new"), "Not reviewed")
        self.status_var.set(label)
        self.owner.set(status.get("owner", ""))
        self.note.set(status.get("note", ""))
        self.draft_btn.configure_button(state="normal" if self.selected.get("quote_product") else "disabled")

    def _detail_text(self, row):
        bits = [row.get("label", "Opportunity"), "Customer: " + (row.get("customer") or "Not identified"),
                "Product: " + (row.get("description") or "Not available"),
                "Catalogue number: " + (row.get("code") or "Not supplied / not confirmed"),
                "Evidence: " + (row.get("confidence") or "Imported records"),
                "Signal: " + (row.get("signal") or ""),
                "Last invoice: %s (%s days ago)" % (row.get("last_date") or "not recorded", row.get("age_days") if row.get("age_days") is not None else "unknown")]
        if row.get("historical_aed") is not None:
            bits.append("Historical invoiced value: %s (not a forecast)" % _money(row["historical_aed"]))
        if row.get("historical_price"):
            h = row["historical_price"]
            bits.append("Last invoice rate: %s %s / %s on %s (historical only; not a suggested offer)" %
                        (h.get("currency") or "currency unknown", h.get("rate"), h.get("uom") or "unit unknown", h.get("date") or "date unknown"))
        if row.get("stock"):
            s = row["stock"]
            bits.append("Stock: physical closing quantity %s %s, report date %s%s" %
                        (s.get("closing_qty"), s.get("uom") or "", s.get("snapshot_asof") or "unknown",
                         " — STALE; confirm live" if s.get("stale") else ""))
            bits.append("Reservations: %s; available-to-promise: %s" %
                        (s.get("reserved_qty") if s.get("reserved_qty") is not None else "unknown",
                         s.get("atp") if s.get("atp") is not None else "not supplied"))
            bits.append("Inventory movement: opening %s, in %s, out %s" %
                        (s.get("opening_qty") if s.get("opening_qty") is not None else "not supplied",
                         s.get("qty_in") if s.get("qty_in") is not None else "not supplied",
                         s.get("qty_out") if s.get("qty_out") is not None else "not supplied"))
            if s.get("last_sale_rate") is not None:
                bits.append("Inventory report last-sale rate: %s (source unit/pack and currency must be confirmed; not an offer price)" % s["last_sale_rate"])
        if row.get("kind") == "pending_po":
            bits.append("Party: %s" % (row.get("customer") or "not stated in import"))
            bits.append("Pending PO quantity: %s %s. This is an open-order follow-up, not confirmed stock or a sales forecast." %
                        (row.get("pending_qty"), row.get("uom") or ""))
            if row.get("due_date"):
                bits.append("Due date in imported file: " + row["due_date"])
        if row.get("po_context"):
            bits.append("Open PO records with the exact catalogue number (verify current status; not stock availability):")
            for po in row["po_context"][:8]:
                bits.append("  • %s | %s | pending %s %s | due %s" %
                            (po.get("customer") or "party not named", po.get("po") or "PO not named",
                             po.get("pending_qty"), po.get("uom") or "unit unknown", po.get("due_date") or "not supplied"))
        signals = row.get("price_signals") or []
        bits.append("Supplier price evidence (never auto-quoted):")
        if signals:
            for p in signals[:8]:
                freshness = "valid through %s" % p.get("valid_until") if p.get("valid") and p.get("valid_until") else (
                    "effective date within past year" if p.get("valid") else
                    ("expired; verify" if p.get("valid_until") else "validity/date not confirmed; verify"))
                bits.append("  • %s | %s | %s %s | pack %s %s | %s | %s" %
                            (p.get("type"), p.get("supplier") or "source not named", p.get("currency") or "currency unknown",
                             p.get("price") if p.get("price") is not None else "price missing", p.get("pack") or "unknown",
                             p.get("uom") or "unit unknown", p.get("date") or "date unknown", freshness))
        else:
            bits.append("  No exact-code supplier/manufacturer price record imported.")
        bits.append("Source files: " + (", ".join(row.get("sources") or []) or row.get("source", "not recorded")))
        return "\n\n".join(bits)

    def _show_detail(self, text):
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        self.detail.insert("1.0", text)
        self.detail.configure(state="disabled")

    def save_review(self):
        if not self.selected:
            return
        status = dict(STATUSES).get(self.status_var.get(), "new")
        try:
            with self.ed.library_db() as db:
                opportunities.save_review(db, self.selected["key"], status, self.note.get(), self.owner.get(),
                                          "; ".join(self.selected.get("sources") or []))
            self.selected["review"] = {"status": status, "note": self.note.get(), "owner": self.owner.get()}
            self.filter()
            self.ed.status.set("Radar review saved locally; no message was sent.")
        except Exception as exc:
            messagebox.showerror("Could not save review", str(exc), parent=self.ed.root)

    def create_draft(self):
        if not self.selected or not self.selected.get("quote_product"):
            messagebox.showinfo("No quotation draft", "This follow-up item does not have a verified customer and product line for a draft.", parent=self.ed.root)
            return
        self.ed.create_opportunity_quote(self.selected)

    def export_csv(self):
        if not self.rows:
            messagebox.showinfo("Export", "There are no filtered rows to export.", parent=self.ed.root)
            return
        path = filedialog.asksaveasfilename(parent=self.ed.root, title="Export filtered opportunities", defaultextension=".csv",
                                            initialfile="QuoteMaster_Opportunity_Radar.csv", filetypes=[("CSV", "*.csv")])
        if not path:
            return
        fields = ("label", "customer", "description", "code", "uom", "signal", "last_date", "age_days", "historical_aed", "owner", "source")
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            writer.writerow((*fields, "review_status", "review_note", "review_owner"))
            for row in self.rows:
                values = [row.get(k, "") for k in fields]
                values[-1] = row.get("source") or "; ".join(row.get("sources") or [])
                writer.writerow(values + [row.get("review", {}).get(k, "") for k in ("status", "note", "owner")])
        self.ed.status.set("Filtered opportunity list exported.")
