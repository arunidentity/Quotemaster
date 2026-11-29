"""Customer screens (V2.3.1): add / edit dialog with contacts, the searchable customer + Attention picker used in the quotation
workspace, the Customers page and the bulk-import preview. All data lives in the local database (qm.customers)."""
import tkinter as tk
from contextlib import closing
from tkinter import filedialog, messagebox, ttk

import gui_icons
import gui_theme
import gui_widgets as W
from gui_theme import colors, px
from qm import customers as C, db as qdb, maintenance, paths


def open_db():
    c = qdb.connect(paths.db_path())
    qdb.migrate(c)
    return c


def _modal(win):
    try:
        win.grab_set()
    except tk.TclError:
        pass


def _center(win, parent, w=None, h=None):
    win.update_idletasks()
    ww, hh = w or win.winfo_reqwidth(), h or win.winfo_reqheight()
    sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
    ww, hh = min(ww, sw - px(40)), min(hh, sh - px(90))
    p = parent.winfo_toplevel() if parent is not None else None
    if p is not None and p.winfo_viewable():
        x = p.winfo_rootx() + (p.winfo_width() - ww) // 2
        y = p.winfo_rooty() + (p.winfo_height() - hh) // 4
    else:
        x, y = (sw - ww) // 2, (sh - hh) // 3
    win.geometry(f"{ww}x{hh}+{max(0, min(x, sw - ww))}+{max(0, min(y, sh - hh - px(40)))}")


def _caption(parent, text, bg="surface"):
    return tk.Label(parent, text=text, bg=colors()[bg], fg=colors()["muted"], font=(gui_theme.FONT, 9, "bold"), anchor="w")


class ContactDialog(tk.Toplevel):
    """Add / edit one concerned person. result = dict(name, role, phone, email) or None."""

    def __init__(self, parent, title="Add contact", values=None, customer_name=""):
        super().__init__(parent)
        self.withdraw()
        self.title(title)
        self.result = None
        c = colors()
        self.configure(bg=c["bg"])
        self.resizable(False, False)
        self.transient(parent.winfo_toplevel())
        card = W.Card(self, radius=12, pad=20)
        card.pack(padx=px(14), pady=px(14))
        b = card.body
        tk.Label(b, text=title, bg=c["surface"], fg=c["text"], font=gui_theme.font("h3", True)).pack(anchor="w")
        if customer_name:
            tk.Label(b, text=f"Customer: {customer_name}", bg=c["surface"], fg=c["muted"], font=gui_theme.font("small")).pack(anchor="w", pady=(0, px(8)))
        v = values or {}
        self.f = {}
        for key, label, hint in (("name", "Name / title (as it should appear after “Attn:”)", "Prof. Konstantin"), ("role", "Role (optional)", "Laboratory Manager"),
                                 ("phone", "Phone (optional)", ""), ("email", "E-mail (optional)", "")):
            _caption(b, label).pack(anchor="w", pady=(px(8), px(2)))
            e = W.RoundEntry(b, width=44)
            e.pack(fill="x")
            e.set(v.get(key, "") or "")
            self.f[key] = e
        bar = tk.Frame(b, bg=c["surface"])
        bar.pack(fill="x", pady=(px(18), 0))
        W.RoundButton(bar, "Save contact", "check", kind="success", outer="surface", command=self._save).pack(side="right")
        W.RoundButton(bar, "Cancel", kind="secondary", outer="surface", command=self.destroy).pack(side="right", padx=(0, px(8)))
        self.bind("<Return>", lambda e: self._save())
        self.bind("<Escape>", lambda e: self.destroy())
        _center(self, parent)
        self.deiconify()
        _modal(self)
        self.f["name"].focus_set()

    def _save(self):
        name = self.f["name"].get().strip()
        if not name:
            messagebox.showerror("Contact name needed", "Enter the contact's name (for example “Dr. Munazza” or “Purchasing Department”).", parent=self)
            return
        self.result = {k: self.f[k].get().strip() for k in self.f}
        self.destroy()

    def wait(self):
        self.wait_window(self)
        return self.result


class CustomerDialog(tk.Toplevel):
    """Add or edit a customer and its contacts. Only the name is mandatory. on_saved(customer_id) is called after saving."""

    def __init__(self, parent, customer=None, name_hint="", prefill=None, on_saved=None, first_contact=""):
        super().__init__(parent)
        self.withdraw()
        self.customer = customer
        self.on_saved = on_saved
        self.saved_id = None
        c = colors()
        self.title("Edit customer" if customer else "Add new customer")
        self.configure(bg=c["bg"])
        self.transient(parent.winfo_toplevel())
        self.minsize(px(560), px(420))
        bottom = tk.Frame(self, bg=c["bg"])
        bottom.pack(side="bottom", fill="x", padx=px(16), pady=px(12))
        W.RoundButton(bottom, "Save customer", "check", kind="success", command=self._save).pack(side="right")
        W.RoundButton(bottom, "Cancel", kind="secondary", command=self.destroy).pack(side="right", padx=(0, px(8)))
        self.msg = tk.Label(bottom, text="Only the name is required. You can complete the rest later.", bg=c["bg"], fg=c["muted"], font=gui_theme.font("small"))
        self.msg.pack(side="left")
        sf = W.ScrollFrame(self)
        sf.pack(fill="both", expand=True)
        wrap = sf.inner
        card = W.Card(wrap, radius=12, pad=18)
        card.pack(fill="x", padx=px(16), pady=(px(14), px(8)))
        b = card.body
        b.columnconfigure(0, weight=1, uniform="c")
        b.columnconfigure(1, weight=1, uniform="c")
        cur = dict(customer or {})
        cur.update(prefill or {})
        if name_hint and not cur.get("name"):
            cur["name"] = name_hint
        self.f = {}

        def add(key, label, row, col=0, span=1, text=False):
            fr = tk.Frame(b, bg=c["surface"])
            fr.grid(row=row, column=col, columnspan=span, sticky="ew", padx=(0 if col == 0 else px(8), px(8) if col == 0 and span == 1 else 0), pady=(0, px(8)))
            _caption(fr, label).pack(anchor="w", pady=(0, px(2)))
            w = W.RoundText(fr, height=3) if text else W.RoundEntry(fr)
            w.pack(fill="x")
            if text:
                w.text.insert("1.0", cur.get(key, "") or "")
            else:
                w.set(cur.get(key, "") or "")
            self.f[key] = w
        add("name", "CUSTOMER / COMPANY NAME  (required)", 0, span=2)
        add("code", "CUSTOMER CODE", 1, 0)
        add("payment_terms", "PAYMENT TERMS", 1, 1)
        add("phone", "CONTACT NUMBER", 2, 0)
        add("email", "E-MAIL", 2, 1)
        add("trn", "TRN", 3, 0)
        add("country", "COUNTRY", 3, 1)
        add("address", "ADDRESS", 4, span=2)
        add("city", "CITY", 5, 0)
        add("emirate", "EMIRATE", 5, 1)
        if customer:
            from qm import activate
            with closing(open_db()) as db:
                cur["aliases"] = "; ".join(activate.aliases(db, customer["id"]))
        add("branch", "BRANCH", 6, 0)
        add("aliases", "ALSO KNOWN AS  (other names it appears under, separate with ;)", 6, 1)
        add("notes", "ADDITIONAL NOTES", 7, span=2, text=True)
        # contacts
        card2 = W.Card(wrap, radius=12, pad=18)
        card2.pack(fill="x", padx=px(16), pady=(0, px(14)))
        cb = card2.body
        head = tk.Frame(cb, bg=c["surface"])
        head.pack(fill="x")
        tk.Label(head, text="CONCERNED PERSONS / CONTACTS", bg=c["surface"], fg=c["accent"], font=(gui_theme.FONT, 9, "bold")).pack(side="left")
        W.RoundButton(head, "Add contact", "add", kind="secondary", compact=True, outer="surface", command=self._add_contact).pack(side="right")
        self.tree = ttk.Treeview(cb, columns=("name", "role", "phone", "email"), show="headings", height=4, selectmode="browse")
        for k, lab, w in (("name", "Name", 200), ("role", "Role", 140), ("phone", "Phone", 120), ("email", "E-mail", 180)):
            self.tree.heading(k, text=lab, anchor="w")
            self.tree.column(k, width=px(w), anchor="w", stretch=k == "name")
        self.tree.pack(fill="x", pady=(px(8), px(6)))
        self.tree.bind("<Double-1>", lambda e: self._edit_contact())
        row = tk.Frame(cb, bg=c["surface"])
        row.pack(fill="x")
        W.RoundButton(row, "Edit contact", "edit", kind="ghost", compact=True, outer="surface", command=self._edit_contact).pack(side="left")
        W.RoundButton(row, "Remove contact", "archive", kind="ghost", compact=True, outer="surface", command=self._remove_contact).pack(side="left", padx=px(6))
        self.contacts = []                           # {"id": int|None, "name", "role", "phone", "email", "removed": bool}
        if customer:
            with closing(open_db()) as db:
                self.contacts = [dict(id=x["id"], name=x["name"], role=x["role"] or "", phone=x["phone"] or "", email=x["email"] or "", removed=False, dirty=False)
                                 for x in C.contacts(db, customer["id"])]
        if first_contact:
            self.contacts.append(dict(id=None, name=first_contact, role="", phone="", email="", removed=False, dirty=True))
        self._refresh()
        self.bind("<Escape>", lambda e: self.destroy())
        _center(self, parent, px(760), px(720))
        self.deiconify()
        _modal(self)
        self.f["name"].focus_set()

    # ---- contacts
    def _visible(self):
        return [x for x in self.contacts if not x["removed"]]

    def _refresh(self):
        self.tree.delete(*self.tree.get_children())
        for i, x in enumerate(self.contacts):
            if not x["removed"]:
                self.tree.insert("", "end", iid=str(i), values=(x["name"], x["role"], x["phone"], x["email"]))

    def _sel(self):
        s = self.tree.selection()
        return int(s[0]) if s else None

    def _add_contact(self):
        r = ContactDialog(self, "Add contact", customer_name=self.f["name"].get().strip()).wait()
        if r:
            if any(x["name"].casefold() == r["name"].casefold() for x in self._visible()):
                messagebox.showerror("Already a contact", f"“{r['name']}” is already a contact of this customer.", parent=self)
                return
            self.contacts.append(dict(id=None, removed=False, dirty=True, **r))
            self._refresh()

    def _edit_contact(self):
        i = self._sel()
        if i is None:
            return
        x = self.contacts[i]
        r = ContactDialog(self, "Edit contact", values=x).wait()
        if r:
            x.update(r, dirty=True)
            self._refresh()

    def _remove_contact(self):
        i = self._sel()
        if i is not None and messagebox.askyesno("Remove contact", f"Remove “{self.contacts[i]['name']}” from this customer's contacts?\n(Saved quotations are not changed.)", parent=self):
            self.contacts[i]["removed"] = True
            self._refresh()

    # ---- save
    def _values(self):
        out = {}
        for k, w in self.f.items():
            out[k] = w.text.get("1.0", "end-1c").strip() if isinstance(w, W.RoundText) else w.get().strip()
        return out

    def _save(self):
        v = self._values()
        if not v["name"]:
            messagebox.showerror("Customer name needed", "Enter the customer's name. It is the only required field.", parent=self)
            self.f["name"].focus_set()
            return
        try:
            with closing(open_db()) as db:
                cid = self.customer["id"] if self.customer else None
                dup = C.find_duplicates(db, v["name"], v["code"], v["trn"], exclude_id=cid)
                if dup["exact"]:
                    d = dup["exact"][0]
                    messagebox.showerror("Customer already exists", f"“{d['name']}” is already in your customer list ({d['why']}).\nSelect it instead of adding it again.", parent=self)
                    return
                if dup["possible"] and not messagebox.askyesno("Possible duplicate", f"“{dup['possible'][0]['name']}” looks like the same customer.\nSave “{v['name']}” as a separate customer anyway?", parent=self):
                    return
                if cid:
                    C.update(db, cid, **v)
                else:
                    cid = C.add(db, **v)
                from qm import activate
                db.execute("UPDATE customers SET branch=? WHERE id=?", (v.get("branch", ""), cid))
                for al in [a.strip() for a in v.get("aliases", "").split(";") if a.strip()]:
                    hit = activate.resolve(db, al)
                    if hit and hit["id"] != cid:
                        messagebox.showwarning("Alias not added", f"“{al}” is already the name of another customer (“{hit['name']}”). It was not added as an alias.", parent=self)
                    else:
                        activate.add_alias(db, cid, al, "manual", _commit=False)
                db.commit()
                for x in self.contacts:
                    if x["removed"]:
                        if x["id"]:
                            C.archive_contact(db, x["id"])
                    elif x["id"] is None:
                        try:
                            C.add_contact(db, cid, x["name"], x["role"], x["phone"], x["email"])
                        except C.DuplicateCustomer:
                            pass
                    elif x.get("dirty"):
                        C.update_contact(db, x["id"], name=x["name"], role=x["role"], phone=x["phone"], email=x["email"])
        except (ValueError, C.DuplicateCustomer) as exc:
            messagebox.showerror("Could not save the customer", str(exc), parent=self)
            return
        self.saved_id = cid
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()
        if self.on_saved:
            self.on_saved(cid)


class CustomerPicker(tk.Frame):
    """Customer (searchable dropdown) + Attention / Concerned Person + address + relevant contact information.

    values() -> {customer, customer_id, attention, address}; load(meta) restores them from a quotation. on_change() fires on any edit;
    on_customer(row) fires when a customer is chosen (the workspace uses it to fill payment terms)."""

    def __init__(self, parent, on_change=None, on_customer=None, outer="surface"):
        super().__init__(parent, bd=0, highlightthickness=0)
        self.outer = outer
        self.on_change, self.on_customer = on_change, on_customer
        self.row = None                     # selected customer record (or None for a quotation-only name)
        self._offer_dismissed = ""
        c = colors()
        self.configure(bg=c[outer])
        self.columnconfigure(0, weight=1)
        self.columnconfigure(1, weight=0)              # no 'uniform' group here: a zero-weight column in one made hint texts feed back into the width
        self.cust_block = tk.Frame(self, bg=c[outer])
        self.attn_block = tk.Frame(self, bg=c[outer])
        self.cust_block.grid(row=0, column=0, sticky="new")
        self.attn_block.grid(row=1, column=0, sticky="new", pady=(px(6), 0))
        self.wide = False
        tk.Label(self.cust_block, text="CUSTOMER", bg=c[outer], fg=c["muted"], font=(gui_theme.FONT, 9, "bold"), anchor="w").pack(anchor="w", pady=(0, px(2)))
        self.combo = W.SearchCombo(self.cust_block, self._customers, lambda r: r["name"], self._selected, on_add=self._add_customer, add_label="+ Add New Customer",
                                   secondary=lambda r: " · ".join(x for x in ("PROSPECT" if r.get("customer_type") == "prospect" else "", r.get("branch"), r.get("city"), r.get("code")) if x), free_text=True, on_change=self._name_typed,
                                   outer=outer, empty_text="No customer matches — add it below", hint_when_empty="No matching customer. Press Enter to add it.")
        self.combo.pack(fill="x")
        self.hint = tk.Frame(self.cust_block, bg=c[outer])           # "not in Customer Master" notice
        self.hint_label = tk.Label(self.hint, bg=c[outer], font=gui_theme.font("small"), anchor="w")
        self.hint_label.pack(side="left")
        self.hint_btn = W.RoundButton(self.hint, "Save to customers", "add", kind="ghost", compact=True, outer=outer, command=self._save_current)
        self.hint_btn.pack(side="left", padx=px(6))
        tk.Label(self.attn_block, text="ATTENTION / CONCERNED PERSON", bg=c[outer], fg=c["muted"], font=(gui_theme.FONT, 9, "bold"), anchor="w").pack(anchor="w", pady=(0, px(2)))
        self.attn = W.SearchCombo(self.attn_block, self._contacts, lambda r: r["name"], self._attn_selected, on_add=self._add_contact, add_label="+ Add Contact",
                                  secondary=lambda r: r.get("role") or "", free_text=True, on_change=self._attn_typed, outer=outer,
                                  empty_text="No saved contacts for this customer", hint_when_empty="Type any name (e.g. Dr. Munazza) or leave empty.")
        self.attn.pack(fill="x")
        self.offer = tk.Frame(self.attn_block, bg=c[outer])           # "remember this contact?"
        self.offer_label = tk.Label(self.offer, bg=c[outer], font=gui_theme.font("small"), anchor="w", justify="left", wraplength=px(380))
        self.offer_label.pack(anchor="w")
        orow = tk.Frame(self.offer, bg=c[outer])
        orow.pack(anchor="w", pady=(px(2), 0))
        W.RoundButton(orow, "Remember this contact", "check", kind="secondary", compact=True, outer=outer, command=self._remember).pack(side="left")
        W.RoundButton(orow, "Not now", kind="ghost", compact=True, outer=outer, command=self._dismiss_offer).pack(side="left", padx=px(6))
        self.addr_block = tk.Frame(self, bg=c[outer])
        self.addr_block.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(px(6), 0))
        tk.Label(self.addr_block, text="ADDRESS", bg=c[outer], fg=c["muted"], font=(gui_theme.FONT, 9, "bold"), anchor="w").pack(anchor="w", pady=(0, px(2)))
        self.address = W.RoundEntry(self.addr_block, outer=outer)
        self.address.pack(fill="x")
        self.address.var.trace_add("write", lambda *a: self._changed())
        self.info = tk.Label(self.addr_block, bg=c[outer], fg=c["muted"], font=gui_theme.font("small"), anchor="w", justify="left", wraplength=px(420))
        self.info.pack(anchor="w", pady=(px(6), 0), fill="x")
        self.attn_block.bind("<Configure>", lambda e: self._wrap(self.offer_label, e.width))
        self.addr_block.bind("<Configure>", lambda e: self._wrap(self.info, e.width))
        W._register(self)
        self.restyle()

    # ---- layout / theme
    @staticmethod
    def _wrap(label, width):
        """Wrap a hint text inside its box; ignore tiny changes so a resize can never feed back into itself."""
        new = max(px(140), width - px(12))
        if abs(new - int(float(str(label.cget("wraplength")) or 0))) > px(3):
            label.configure(wraplength=new)

    def set_wide(self, wide):
        """Wide: Customer and Attention side by side (full-width card). Narrow: stacked."""
        if wide == self.wide:
            return
        self.wide = wide
        self.columnconfigure(0, weight=1, uniform="pk" if wide else "")
        self.columnconfigure(1, weight=1 if wide else 0, uniform="pk" if wide else "")
        if wide:
            self.cust_block.grid_configure(row=0, column=0, padx=(0, px(8)))
            self.attn_block.grid_configure(row=0, column=1, pady=0, padx=(px(8), 0))
        else:
            self.cust_block.grid_configure(row=0, column=0, padx=0)
            self.attn_block.grid_configure(row=1, column=0, pady=(px(6), 0), padx=0)

    def restyle(self):
        c = colors()
        for w in (self, self.hint, self.offer, self.cust_block, self.attn_block, self.addr_block):
            w.configure(bg=c[self.outer])
        for blk in (self.cust_block, self.attn_block, self.addr_block, self.offer):
            for w in blk.winfo_children():
                if isinstance(w, tk.Label):
                    w.configure(bg=c[self.outer])
        self.hint_label.configure(bg=c[self.outer], fg=c["warn"])
        self.offer_label.configure(bg=c[self.outer], fg=c["muted"])
        self.info.configure(bg=c[self.outer], fg=c["muted"])

    # ---- data access
    def _customers(self, q):
        with closing(open_db()) as db:
            return C.search(db, q, limit=300)

    def _contacts(self, q):
        if not self.row:
            return []
        with closing(open_db()) as db:
            rows = C.contacts(db, self.row["id"])
        q = [t for t in q.casefold().split() if t]
        return [r for r in rows if all(t in (r["name"] + " " + (r["role"] or "")).casefold() for t in q)]

    def _changed(self):
        if self.on_change:
            self.on_change()

    # ---- customer
    def _selected(self, row):
        prev = self.row["id"] if self.row else None
        self.row = row
        self.combo.set(row["name"], row)
        self.address.var.set(C.address_block(row))
        if prev != row["id"]:
            self.attn.set("")                               # a contact never follows you to another customer
            self._offer_dismissed = ""
        if self.on_customer:
            self.on_customer(row)
        self._refresh_hints()
        self._changed()

    def _name_typed(self, text):
        text = text.strip()
        if self.row and text != self.row["name"]:
            self.row = None
        if not self.row and text:
            with closing(open_db()) as db:
                hit = next((r for r in C.search(db, text) if r["name"].casefold() == text.casefold()), None)
            if hit:
                self._selected(hit)
                return
        self._refresh_hints()
        self._changed()

    def _add_customer(self, typed):
        def done(cid):
            with closing(open_db()) as db:
                row = C.get(db, cid)
            self._selected(row)
        CustomerDialog(self, name_hint=typed, on_saved=done, first_contact=self.attn.get() if self.attn.get() else "")

    def _save_current(self):
        v = self.values()
        CustomerDialog(self, prefill={"name": v["customer"], "address": v["address"]},
                       on_saved=lambda cid: self._selected(self._row(cid)), first_contact=v["attention"])

    def _row(self, cid):
        with closing(open_db()) as db:
            return C.get(db, cid)

    # ---- attention
    def _attn_selected(self, row):
        self.attn.set(row["name"], row)
        self._refresh_hints()
        self._changed()

    def _attn_typed(self, text):
        self._refresh_hints()
        self._changed()

    def _add_contact(self, typed):
        if not self.row:
            messagebox.showinfo("Select a customer first", "Choose the customer first, then add a contact for it.\nYou can also simply type the name in the Attention field.", parent=self)
            return
        r = ContactDialog(self, "Add contact", values={"name": typed or ""}, customer_name=self.row["name"]).wait()
        if r:
            try:
                with closing(open_db()) as db:
                    C.add_contact(db, self.row["id"], **r)
            except C.DuplicateCustomer as exc:
                messagebox.showerror("Already a contact", str(exc), parent=self)
                return
            self.attn.set(r["name"])
            self._offer_dismissed = ""
            self._refresh_hints()
            self._changed()

    def _remember(self):
        name = self.attn.get()
        if self.row and name:
            try:
                with closing(open_db()) as db:
                    C.add_contact(db, self.row["id"], name)
            except (C.DuplicateCustomer, ValueError):
                pass
        self._refresh_hints()

    def _dismiss_offer(self):
        self._offer_dismissed = self.attn.get().casefold()
        self._refresh_hints()

    # ---- hints
    def _refresh_hints(self):
        c = colors()
        name = self.combo.get()
        if name and not self.row:
            self.hint_label.configure(text="Not in your customer list — used for this quotation only.", fg=c["warn"], bg=c[self.outer])
            self.hint.pack(anchor="w", pady=(px(4), 0), after=self.combo)
        else:
            self.hint.pack_forget()
        att = self.attn.get()
        offer = False
        known = None
        if self.row and att:
            with closing(open_db()) as db:
                known = C.find_contact(db, self.row["id"], att)
            offer = known is None and att.casefold() != self._offer_dismissed
        if offer:
            self.offer_label.configure(text=f"New contact: save “{att}” for {self.row['name']} so it is suggested next time?", fg=c["muted"], bg=c[self.outer])
            self.offer.pack(anchor="w", pady=(px(4), 0), after=self.attn)
        else:
            self.offer.pack_forget()
        bits = []
        if self.row:
            for k, label in (("phone", "Tel"), ("email", "E-mail"), ("trn", "TRN")):
                if (self.row.get(k) or "").strip():
                    bits.append(f"{label}: {self.row[k]}")
        if known:
            for k, label in (("phone", "Contact tel"), ("email", "Contact e-mail")):
                if (known.get(k) or "").strip():
                    bits.append(f"{label}: {known[k]}")
        self.info.configure(text="   ·   ".join(bits))

    # ---- public
    def values(self):
        return {"customer": self.combo.get(), "customer_id": str(self.row["id"]) if self.row else "", "attention": self.attn.get(),
                "address": self.address.get().strip()}

    def load(self, meta):
        self.row = None
        cid = str(meta.get("customer_id") or "").strip()
        if cid.isdigit():
            r = self._row(int(cid))
            if r and r["name"] == (meta.get("customer") or "").strip():
                self.row = r
        self.combo.set(meta.get("customer", "") or "", self.row)
        self.attn.set(meta.get("attention", "") or "")
        self.address.var.set(meta.get("address", "") or "")
        self._offer_dismissed = ""
        self._refresh_hints()

    def touch_contact(self):
        """Remember that the typed contact was used (suggestion order). Only an existing contact of THIS customer is touched."""
        if self.row and self.attn.get():
            with closing(open_db()) as db:
                C.touch_contact(db, self.row["id"], self.attn.get())


class ImportCustomersDialog(tk.Toplevel):
    """Choose a CSV / Excel customer list, review the preview (duplicates flagged), then import. Nothing is written before 'Import'."""

    STATUS = {"NEW": ("New", "ok"), "DUPLICATE": ("Duplicate - exists", "bad"), "POSSIBLE": ("Possible duplicate", "warn"),
              "FILE_DUPLICATE": ("Repeated in file (merged)", "muted"), "INVALID": ("No name", "bad")}

    def __init__(self, parent, on_done=None, path=None):
        super().__init__(parent)
        self.withdraw()
        self.on_done, self.pv, self.path = on_done, None, None
        c = colors()
        self.title("Import customers")
        self.configure(bg=c["bg"])
        self.transient(parent.winfo_toplevel())
        self.minsize(px(860), px(560))
        bottom = tk.Frame(self, bg=c["bg"])
        bottom.pack(side="bottom", fill="x", padx=px(16), pady=px(12))
        self.go = W.RoundButton(bottom, "Import", "import", kind="success", command=self._import)
        self.go.pack(side="right")
        self.go.configure_button(state="disabled")
        W.RoundButton(bottom, "Close", kind="secondary", command=self.destroy).pack(side="right", padx=(0, px(8)))
        self.status = tk.Label(bottom, text="", bg=c["bg"], fg=c["muted"], font=gui_theme.font("small"))
        self.status.pack(side="left")
        card = W.Card(self, radius=12, pad=16)
        card.pack(fill="both", expand=True, padx=px(16), pady=(px(14), px(4)))
        b = card.body
        top = tk.Frame(b, bg=c["surface"])
        top.pack(fill="x")
        W.RoundButton(top, "Choose Excel or CSV file…", "open", kind="primary", outer="surface", command=self._choose).pack(side="left")
        self.file_label = tk.Label(top, text="No file chosen. Column names such as Customer, Code, City, TRN, Attention are recognised automatically.", bg=c["surface"],
                                   fg=c["muted"], font=gui_theme.font("small"))
        self.file_label.pack(side="left", padx=px(12))
        self.summary = tk.Frame(b, bg=c["surface"])
        self.summary.pack(fill="x", pady=(px(10), px(6)))
        self.tree = ttk.Treeview(b, columns=("row", "name", "contact", "status", "note"), show="headings", selectmode="browse")
        for k, lab, w in (("row", "Row", 50), ("name", "Customer", 260), ("contact", "Contact", 160), ("status", "Status", 160), ("note", "Note", 280)):
            self.tree.heading(k, text=lab, anchor="w")
            self.tree.column(k, width=px(w), anchor="w", stretch=k in ("name", "note"))
        gui_theme.tag_rows(self.tree)
        ys = ttk.Scrollbar(b, command=self.tree.yview)
        self.tree.configure(yscrollcommand=ys.set)
        ys.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)
        opts = tk.Frame(self, bg=c["bg"])
        opts.pack(fill="x", padx=px(18))
        self.fill = tk.BooleanVar(value=False)
        self.possible = tk.BooleanVar(value=False)
        W.CheckBox(opts, "Existing customers: fill only their empty fields (otherwise they are left untouched)", self.fill, outer="bg").pack(side="left")
        W.CheckBox(opts, "Also import “possible duplicates” as new customers", self.possible, outer="bg").pack(side="left", padx=px(18))
        _center(self, parent, px(980), px(680))
        self.deiconify()
        _modal(self)
        if path:
            self.load(path)

    def _choose(self):
        f = filedialog.askopenfilename(parent=self, title="Choose a customer list", filetypes=[("Excel or CSV", ("*.xlsx", "*.xlsm", "*.csv", "*.tsv")), ("All files", "*.*")])
        if f:
            self.load(f)

    def load(self, path):
        self.path = path
        with closing(open_db()) as db:
            self.pv = C.preview(db, path)
        c = colors()
        for w in self.summary.winfo_children():
            w.destroy()
        self.tree.delete(*self.tree.get_children())
        self.file_label.configure(text=str(path))
        if not self.pv["ok"]:
            self.status.configure(text=self.pv["error"], fg=c["bad"])
            self.go.configure_button(state="disabled")
            messagebox.showerror("Could not read the file", self.pv["error"], parent=self)
            return
        for st, n in self.pv["counts"].items():
            label, tone = self.STATUS[st]
            style = {"ok": "ChipOk.TLabel", "warn": "ChipWarn.TLabel", "bad": "ChipBad.TLabel", "muted": "ChipInfo.TLabel"}[tone]
            ttk.Label(self.summary, text=f"{n} {label.lower()}", style=style).pack(side="left", padx=(0, px(6)))
        for i, r in enumerate(self.pv["rows"]):
            label, tone = self.STATUS[r["status"]]
            self.tree.insert("", "end", iid=str(i), values=(r["row"], r["customer"].get("name", ""), (r["contact"] or {}).get("name", ""), label, r["message"]), tags=(tone,))
        n_new = self.pv["counts"].get("NEW", 0)
        self.status.configure(text=f"{len(self.pv['rows'])} rows read. Nothing has been imported yet.", fg=c["muted"])
        self.go.configure_button(text=f"Import {n_new} new customer{'s' if n_new != 1 else ''}", state="normal")

    def _import(self):
        if not self.pv or not self.pv["ok"]:
            return
        try:
            maintenance.backup_now("pre-customer-import")
            with closing(open_db()) as db:
                res = C.commit(db, self.pv, duplicates="fill" if self.fill.get() else "skip", import_possible=self.possible.get())
        except Exception as exc:
            messagebox.showerror("Import failed", f"Nothing was imported.\n\n{exc}", parent=self)
            return
        msg = (f"{res['added']} customer(s) added, {res['contacts']} contact(s) added, {res['skipped']} existing skipped"
               + (f", {res['filled']} existing filled" if res["filled"] else "") + (f", {res['possible_skipped']} possible duplicate(s) not imported" if res["possible_skipped"] else "")
               + (f", {res['invalid']} row(s) without a name ignored" if res["invalid"] else "") + ".\nA backup of your database was taken first.")
        messagebox.showinfo("Customers imported", msg, parent=self)
        self.go.configure_button(state="disabled")
        if self.on_done:
            self.on_done()
        self.destroy()


class CustomersPage(tk.Frame):
    """The Customers screen: search, table, details with contacts, add / edit / archive / import."""

    def __init__(self, parent, editor=None):
        super().__init__(parent, bd=0, highlightthickness=0)
        self.editor = editor
        c = colors()
        self.configure(bg=c["bg"])
        self.columnconfigure(0, weight=3)
        self.columnconfigure(1, weight=2)
        self.rowconfigure(1, weight=1)
        self.tools = tools = tk.Frame(self, bg=c["bg"])
        tools.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, px(10)))
        tools.columnconfigure(0, weight=1)
        self.tools_left = tk.Frame(tools, bg=c["bg"])
        self.tools_right = tk.Frame(tools, bg=c["bg"])
        self.tools_left.grid(row=0, column=0, sticky="w")
        self.tools_right.grid(row=0, column=1, sticky="e")
        self.q = W.RoundEntry(self.tools_left, outer="bg", width=34, placeholder="Search by name, code, city or contact", icon="search")
        self.q.pack(side="left")
        self.q.var.trace_add("write", lambda *a: self.refresh())
        self.show_archived = tk.BooleanVar(value=False)
        W.CheckBox(self.tools_left, "Show archived", self.show_archived, command=self.refresh, outer="bg").pack(side="left", padx=px(14))
        W.RoundButton(self.tools_right, "Add customer", "add", kind="success", command=self.add).pack(side="right")
        W.RoundButton(self.tools_right, "Import customers", "import", kind="primary", command=self.import_).pack(side="right", padx=(0, px(8)))
        self.btn_archive = W.RoundButton(self.tools_right, "Archive", "archive", kind="secondary", command=self.archive)
        self.btn_archive.pack(side="right", padx=(0, px(8)))
        self.btn_edit = W.RoundButton(self.tools_right, "Edit", "edit", kind="secondary", command=self.edit)
        self.btn_edit.pack(side="right", padx=(0, px(8)))
        left = W.Card(self, radius=12, pad=8)
        left.grid(row=1, column=0, sticky="nsew", padx=(0, px(10)))
        self.tree = ttk.Treeview(left.body, columns=("name", "code", "city", "phone", "contacts"), show="headings", selectmode="browse")
        for k, lab, w in (("name", "Customer", 260), ("code", "Code", 80), ("city", "City", 110), ("phone", "Phone", 120), ("contacts", "Contacts", 70)):
            self.tree.heading(k, text=lab, anchor="w")
            self.tree.column(k, width=px(w), anchor="w", stretch=k == "name")
        gui_theme.tag_rows(self.tree)
        ys = ttk.Scrollbar(left.body, command=self.tree.yview)
        self.tree.configure(yscrollcommand=ys.set)
        ys.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.show())
        self.tree.bind("<Double-1>", lambda e: self.edit())
        right = W.Card(self, radius=12, pad=16)
        right.grid(row=1, column=1, sticky="nsew")
        self.detail_title = tk.Label(right.body, text="", bg=c["surface"], fg=c["text"], font=gui_theme.font("h3", True), justify="left", anchor="nw", wraplength=px(340))
        self.detail_title.pack(fill="x", anchor="nw", pady=(0, px(8)))
        self.detail = tk.Label(right.body, text="", bg=c["surface"], fg=c["text"], font=gui_theme.font("body"), justify="left", anchor="nw", wraplength=px(340))
        self.detail.pack(fill="both", expand=True, anchor="nw")
        self.count = tk.Label(self, text="", bg=c["bg"], fg=c["muted"], font=gui_theme.font("small"))
        self.count.grid(row=2, column=0, columnspan=2, sticky="w", pady=(px(8), 0))
        self.ids = {}
        self._compact = None
        self.bind("<Configure>", self._reflow)
        W._register(self)
        self.refresh()

    def _reflow(self, event=None):
        """Narrow pages: Edit / Archive show only their icons (the name appears on hover)."""
        logical = self.winfo_width() / gui_theme.scale()
        compact, two_rows = logical < 1000, logical < 900
        if (compact, two_rows) != self._compact:
            self._compact = (compact, two_rows)
            self.btn_edit.set_icon_only(compact)
            self.btn_archive.set_icon_only(compact)
            self.q.entry.configure(width=22 if compact else 34)
            if two_rows:                      # search on the first row, buttons on the second
                self.tools_left.grid_configure(row=0, column=0, columnspan=2, sticky="w")
                self.tools_right.grid_configure(row=1, column=0, columnspan=2, sticky="e", pady=(px(8), 0))
            else:
                self.tools_left.grid_configure(row=0, column=0, columnspan=1, sticky="w")
                self.tools_right.grid_configure(row=0, column=1, columnspan=1, sticky="e", pady=0)

    def restyle(self):
        c = colors()
        for w in (self, self.tools, self.tools_left, self.tools_right):
            w.configure(bg=c["bg"])
        self.detail.configure(bg=c["surface"], fg=c["text"])
        self.detail_title.configure(bg=c["surface"], fg=c["text"])
        self.count.configure(bg=c["bg"], fg=c["muted"])
        gui_theme.tag_rows(self.tree)

    def refresh(self, select=None):
        with closing(open_db()) as db:
            rows = C.search(db, self.q.get(), include_archived=self.show_archived.get())
            ncontacts = {r["customer_id"]: r["n"] for r in db.execute("SELECT customer_id, COUNT(*) n FROM customer_contacts WHERE status='active' GROUP BY customer_id")}
            cnt = C.counts(db)
        self.tree.delete(*self.tree.get_children())
        self.ids = {}
        for i, r in enumerate(rows):
            iid = str(r["id"])
            self.ids[iid] = r
            tag = ("muted",) if r["status"] == "archived" else (("odd",) if i % 2 == 0 else ("even",))
            self.tree.insert("", "end", iid=iid, values=(r["name"] + ("  (archived)" if r["status"] == "archived" else "") + ("  (prospect)" if r.get("customer_type") == "prospect" else ""), r["code"] or "", r["city"] or "", r["phone"] or "",
                                                         ncontacts.get(r["id"], 0)), tags=tag)
        self.count.configure(text=f"{cnt['active']} active customer(s)" + (f", {cnt['archived']} archived" if cnt["archived"] else "") + (f" · {len(rows)} shown" if self.q.get().strip() else ""))
        if select and str(select) in self.ids:
            self.tree.selection_set(str(select))
            self.tree.see(str(select))
        self.show()

    def current(self):
        s = self.tree.selection()
        return self.ids.get(s[0]) if s else None

    def show(self):
        r = self.current()
        archived = bool(r and r["status"] == "archived")
        self.btn_edit.configure_button(state="normal" if r else "disabled")
        self.btn_archive.configure_button(text="Restore" if archived else "Archive", icon="restore" if archived else "archive", state="normal" if r else "disabled")
        if not r:
            self.detail_title.configure(text="No customer selected")
            self.detail.configure(text="Select a customer to see its details and contacts.\n\nUse “Add customer” to register a new one. Only the name is required.")
            return
        with closing(open_db()) as db:
            contacts = C.contacts(db, r["id"])
        self.detail_title.configure(text=r["name"])
        lines = []
        if r.get("customer_type") in ("existing", "prospect"):
            lines.append("Type: " + ("Existing customer (Tally)" if r["customer_type"] == "existing" else "PROSPECT (2027 lead list, not a customer)"))
        from qm import activate
        with closing(open_db()) as db:
            al = activate.aliases(db, r["id"])
        if al:
            lines.append("Also known as: " + "; ".join(al[:6]) + (" ..." if len(al) > 6 else ""))
        for k, lab in (("branch", "Branch"), ("ledger_group", "Group"), ("website", "Website"), ("code", "Code"), ("address", "Address"), ("city", "City"), ("emirate", "Emirate"), ("country", "Country"), ("phone", "Phone"), ("email", "E-mail"),
                       ("trn", "TRN"), ("payment_terms", "Payment terms"), ("notes", "Notes")):
            if (r.get(k) or "").strip():
                lines.append(f"{lab}: {r[k]}")
        lines += ["", "Contacts / concerned persons:"] + ([f"  •  {x['name']}" + (f"  ({x['role']})" if x["role"] else "") for x in contacts] or ["  none saved yet"])
        self.detail.configure(text="\n".join(lines))

    def add(self):
        CustomerDialog(self, on_saved=lambda cid: self.refresh(cid))

    def edit(self):
        r = self.current()
        if r:
            CustomerDialog(self, customer=r, on_saved=lambda cid: self.refresh(cid))

    def archive(self):
        r = self.current()
        if not r:
            return
        with closing(open_db()) as db:
            try:
                if r["status"] == "archived":
                    C.restore(db, r["id"])
                else:
                    if not messagebox.askyesno("Archive customer", f"Archive “{r['name']}”?\nIt will no longer appear in the customer list for new quotations. "
                                                                   "Saved quotations are not changed and you can restore it at any time.", parent=self):
                        return
                    C.archive(db, r["id"])
            except C.DuplicateCustomer as exc:
                messagebox.showerror("Cannot restore", str(exc), parent=self)
                return
        self.refresh()

    def import_(self):
        ImportCustomersDialog(self, on_done=self.refresh)
