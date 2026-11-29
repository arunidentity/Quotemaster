"""New quotation from a reviewed RFQ (V2.3.1). Always builds a brand-new job: nothing is carried over from the open or any earlier
quotation. The customer is chosen once from the Customer Master (or added on the spot); the concerned person is a separate field."""
import tkinter as tk
from tkinter import ttk, messagebox

import gui_theme
import gui_widgets as W
from gui_customers import CustomerPicker
from gui_theme import colors, px
from qm import newjob


class NewQuoteDialog:
    def __init__(self, parent, rows, on_create, rfq_text=""):
        self.rows, self.on_create, self.rfq_text = rows, on_create, rfq_text
        self.win = w = tk.Toplevel(parent)
        w.withdraw()
        w.title("New quotation from this RFQ")
        w.transient(parent.winfo_toplevel())
        c = colors()
        w.configure(bg=c["bg"])
        w.minsize(px(640), px(480))
        bottom = tk.Frame(w, bg=c["bg"])
        bottom.pack(side="bottom", fill="x", padx=px(18), pady=px(12))
        W.RoundButton(bottom, "Create quotation", "check", kind="success", command=self.create).pack(side="right")
        W.RoundButton(bottom, "Cancel", kind="secondary", command=w.destroy).pack(side="right", padx=(0, px(8)))
        sf = W.ScrollFrame(w)
        sf.pack(fill="both", expand=True)
        inner = sf.inner
        head = tk.Frame(inner, bg=c["bg"])
        head.pack(fill="x", padx=px(20), pady=(px(16), px(4)))
        tk.Label(head, text="%d RFQ line%s will start a NEW quotation" % (len(rows), "" if len(rows) == 1 else "s"), bg=c["bg"], fg=c["text"],
                 font=gui_theme.font("h2", True)).pack(anchor="w")
        tk.Label(head, text="Nothing from the previous quotation is kept. Choose the customer once; address and contacts are filled in for you.",
                 bg=c["bg"], fg=c["muted"], font=gui_theme.font("small")).pack(anchor="w")
        card = W.Card(inner, radius=12, pad=16)
        card.pack(fill="x", padx=px(20), pady=(px(10), px(8)))
        self.picker = CustomerPicker(card.body, on_customer=self.customer_chosen)
        self.picker.pack(fill="x")
        card2 = W.Card(inner, radius=12, pad=16)
        card2.pack(fill="x", padx=px(20), pady=(0, px(12)))
        b = card2.body
        t = newjob.standard_terms()
        self.v = {}
        grid = tk.Frame(b, bg=c["surface"])
        grid.pack(fill="x")
        grid.columnconfigure(0, weight=1, uniform="n")
        grid.columnconfigure(1, weight=1, uniform="n")
        for i, (key, label, default) in enumerate((("rfq_ref", "CUSTOMER ENQUIRY REFERENCE", ""), ("payment", "PAYMENT TERMS", t["payment"]), ("validity", "VALIDITY", t["validity"]),
                                                   ("vat", "VAT %", t["vat"]), ("delivery", "DELIVERY (NOT DEFAULTED)", t["delivery"]))):
            fr = tk.Frame(grid, bg=c["surface"])
            fr.grid(row=i // 2, column=i % 2, sticky="ew", padx=(0, px(10) if i % 2 == 0 else 0), pady=(0, px(8)))
            tk.Label(fr, text=label, bg=c["surface"], fg=c["muted"], font=(gui_theme.FONT, 8, "bold")).pack(anchor="w", pady=(0, px(2)))
            self.v[key] = tk.StringVar(value=default)
            W.RoundEntry(fr, textvariable=self.v[key]).pack(fill="x")
        self.confirm = tk.BooleanVar(value=False)
        W.CheckBox(b, "I confirm these commercial terms for THIS customer", self.confirm).pack(anchor="w", pady=(px(4), 0))
        self.cust_terms = ""
        from gui_theme import font
        w.bind("<Escape>", lambda e: w.destroy())
        w.update_idletasks()
        sw, sh = w.winfo_screenwidth(), w.winfo_screenheight()
        ww, hh = min(px(720), sw - px(40)), min(px(760), sh - px(100))
        p = parent.winfo_toplevel()
        x = p.winfo_rootx() + max(0, (p.winfo_width() - ww) // 2) if p.winfo_viewable() else (sw - ww) // 2
        y = p.winfo_rooty() + px(20) if p.winfo_viewable() else (sh - hh) // 3
        w.geometry("%dx%d+%d+%d" % (ww, hh, max(0, min(x, sw - ww)), max(0, min(y, sh - hh - px(40)))))
        w.deiconify()
        try:
            w.grab_set()
        except tk.TclError:
            pass

    def customer_chosen(self, row):
        if (row.get("payment_terms") or "").strip():
            self.v["payment"].set(row["payment_terms"])

    def create(self):
        v = {k: x.get() for k, x in self.v.items()}
        cv = self.picker.values()
        if not cv["customer"].strip():
            messagebox.showerror("Customer needed", "Choose the customer (or add a new one) for this quotation.", parent=self.win)
            return
        if not self.confirm.get():
            messagebox.showerror("Confirm terms", "Please confirm the commercial terms for this customer (tick the box).", parent=self.win)
            return
        try:
            job = newjob.fresh_job_from_rfq(self.rows, cv["customer"], cv["attention"], cv["address"], v["rfq_ref"],
                                            {k: v[k] for k in ("payment", "validity", "vat", "delivery")}, self.rfq_text, operator_confirmed_terms=True)
        except ValueError as exc:
            messagebox.showerror("Cannot create quotation", str(exc), parent=self.win)
            return
        job["meta"]["customer_id"] = cv["customer_id"]
        self.picker.touch_contact()
        try:
            self.win.grab_release()
        except tk.TclError:
            pass
        self.win.destroy()
        self.on_create(job)
