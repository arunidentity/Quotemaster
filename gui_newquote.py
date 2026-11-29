"""New quotation from a reviewed RFQ. Always builds a brand-new job: nothing is carried over from the open or any earlier quotation."""
import tkinter as tk
from tkinter import ttk, messagebox
from qm import newjob


class NewQuoteDialog:
    def __init__(self, parent, rows, on_create, rfq_text=""):
        self.rows, self.on_create, self.rfq_text = rows, on_create, rfq_text
        self.win = w = tk.Toplevel(parent)
        w.title("New quotation from this RFQ")
        w.transient(parent)
        w.grab_set()
        f = ttk.Frame(w, padding=14)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="%d RFQ lines will start a NEW quotation. Nothing from the previous quotation is kept." % len(rows),
                  font=("Segoe UI", 10, "bold")).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 10))
        t = newjob.standard_terms()
        self.v = {}
        for i, (key, label, default) in enumerate((("customer", "Customer (required)", ""), ("attention", "Attention", ""), ("address", "Address", ""), ("rfq_ref", "Customer RFQ reference", ""),
                                                   ("payment", "Payment terms", t["payment"]), ("validity", "Validity", t["validity"]), ("vat", "VAT %", t["vat"]), ("delivery", "Delivery (not defaulted)", t["delivery"])), 1):
            ttk.Label(f, text=label).grid(row=i, column=0, sticky="w", pady=3)
            self.v[key] = tk.StringVar(value=default)
            ttk.Entry(f, textvariable=self.v[key], width=52).grid(row=i, column=1, sticky="we", padx=8)
        self.confirm = tk.BooleanVar(value=False)
        ttk.Checkbutton(f, text="I confirm these commercial terms for THIS customer", variable=self.confirm).grid(row=9, column=0, columnspan=2, sticky="w", pady=8)
        b = ttk.Frame(f)
        b.grid(row=10, column=0, columnspan=2, sticky="e")
        ttk.Button(b, text="Create quotation", command=self.create).pack(side="left", padx=4)
        ttk.Button(b, text="Cancel", command=w.destroy).pack(side="left")

    def create(self):
        v = {k: x.get() for k, x in self.v.items()}
        if not v["customer"].strip():
            messagebox.showerror("Customer needed", "Enter the customer name for this quotation.", parent=self.win)
            return
        if not self.confirm.get():
            messagebox.showerror("Confirm terms", "Please confirm the commercial terms for this customer (tick the box).", parent=self.win)
            return
        try:
            job = newjob.fresh_job_from_rfq(self.rows, v["customer"], v["attention"], v["address"], v["rfq_ref"],
                                            {k: v[k] for k in ("payment", "validity", "vat", "delivery")}, self.rfq_text, operator_confirmed_terms=True)
        except ValueError as exc:
            messagebox.showerror("Cannot create quotation", str(exc), parent=self.win)
            return
        self.win.destroy()
        self.on_create(job)
