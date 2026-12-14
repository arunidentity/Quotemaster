"""Settings (V2.4.0): everything that used to be a separate sidebar page lives here, in plain words."""
import os
import tkinter as tk
from tkinter import filedialog, messagebox

import gui_theme
import gui_widgets as W
from gui_theme import colors, px
from qm import maintenance, paths


class FormDialog(tk.Toplevel):
    def __init__(self, parent, title, fields, values, on_ok, note=""):
        super().__init__(parent)
        c = colors()
        self.on_ok = on_ok
        self.title(title)
        self.configure(bg=c["bg"])
        self.transient(parent.winfo_toplevel())
        self.grab_set()
        card = W.Card(self, radius=12, pad=18)
        card.pack(fill="both", expand=True, padx=px(14), pady=px(14))
        tk.Label(card.body, text=title, bg=c["surface"], fg=c["text"], font=gui_theme.font("h3", True)).pack(anchor="w")
        if note:
            tk.Label(card.body, text=note, bg=c["surface"], fg=c["muted"], font=gui_theme.font("small"), wraplength=px(440), justify="left").pack(anchor="w", pady=(0, px(6)))
        self.f = {}
        for key, label in fields:
            tk.Label(card.body, text=label.upper(), bg=c["surface"], fg=c["muted"], font=(gui_theme.FONT, 8, "bold")).pack(anchor="w", pady=(px(8), px(2)))
            e = W.RoundEntry(card.body, width=44)
            e.pack(fill="x")
            e.set(values.get(key, ""))
            self.f[key] = e
        bar = tk.Frame(card.body, bg=c["surface"])
        bar.pack(fill="x", pady=(px(16), 0))
        W.RoundButton(bar, "Save", "check", kind="success", outer="surface", command=self._ok).pack(side="right")
        W.RoundButton(bar, "Cancel", kind="secondary", outer="surface", command=self.destroy).pack(side="right", padx=(0, px(8)))

    def _ok(self):
        self.on_ok({k: w.get().strip() for k, w in self.f.items()})
        self.destroy()


class SettingsPage(tk.Frame):
    def __init__(self, parent, ed):
        super().__init__(parent, bd=0, highlightthickness=0)
        self.ed = ed
        c = colors()
        self.sf = W.ScrollFrame(self)
        self.sf.pack(fill="both", expand=True)
        inner = self.sf.inner
        inner.columnconfigure(0, weight=1)
        inner.columnconfigure(1, weight=1)
        tiles = (
            ("Company information", "Your name, role and phone as they appear at the end of the quotation, and the company TRN.", (("Change", self.company),)),
            ("Quotation template", "The approved MILAB quotation design is built in. You can look at the template files.", (("Show template folder", self.template_folder),)),
            ("Default terms", "Payment, validity, delivery and VAT that every new quotation starts with.", (("Change", self.terms),)),
            ("Stock and sales data", "Bring in your stock list, sales and quotation history from Tally or Excel. Used for prices and stock hints.", (("Import data", ed.data_center), ("Search sales history", ed.sales_history))),
            ("Finance check", "Compare imported finance records. For you only - never part of a customer document.", (("Open", ed.finance_check),)),
            ("Backup and restore", "Make a safe copy of all your data, or go back to an earlier copy.", (("Back up / restore", ed.data_menu),)),
            ("Database care", "Check that your data is healthy, tidy it up, or load the MILAB customer list again.", (("Check data", self.check_db), ("Tidy up", self.compact), ("Load customer list", self.reload_customers))),
            ("Approval on another computer", "Load the pairing file from your Administrator to send quotations for approval to the Manager's computer by file, and load the Manager's decisions back.", (("Load pairing file", self.load_pairing), ("Import decision file", self.import_decision))),
            ("Approval", "The name recorded when you release a quotation, and the approval role.", (("Change", self.approval),)),
            ("Preferences", "Folder for saved quotations, and dark or light screen.", (("Choose save folder", self.save_folder), ("Dark / light", ed.toggle_theme))),
            ("About QuoteMaster", "Version, where your data is kept, and how many customers and quotations are stored.", (("Show", self.about),)),
        )
        for i, (title, text, buttons) in enumerate(tiles):
            card = W.Card(inner, radius=12, pad=16)
            card.grid(row=i // 2, column=i % 2, sticky="nsew", padx=(px(22), px(8)) if i % 2 == 0 else (px(8), px(22)), pady=(px(14) if i < 2 else 0, px(10)))
            tk.Label(card.body, text=title, bg=c["surface"], fg=c["text"], font=gui_theme.font("h3", True)).pack(anchor="w")
            tk.Label(card.body, text=text, bg=c["surface"], fg=c["muted"], font=gui_theme.font("small"), wraplength=px(430), justify="left").pack(anchor="w", pady=(px(2), px(10)))
            row = tk.Frame(card.body, bg=c["surface"])
            row.pack(anchor="w")
            for label, fn in buttons:
                W.RoundButton(row, label, kind="secondary", compact=True, outer="surface", command=fn).pack(side="left", padx=(0, px(8)))

    def refresh(self):
        pass

    # ------------------------------------------------------------------
    def _settings(self, key, values):
        s = maintenance.load_settings()
        s[key] = values
        maintenance.save_settings(s)
        self.ed.status.set("Saved.")

    def company(self):
        cur = maintenance.load_settings().get("company", {})
        FormDialog(self.ed.root, "Company information", (("sign_name", "Your name on the quotation"), ("sign_detail", "Your role and phone"), ("trn", "MILAB TRN")), cur,
                   lambda v: self._settings("company", v), "Used for NEW quotations. Quotations already saved keep what they had.")

    def terms(self):
        from qm.newjob import standard_terms
        cur = standard_terms(maintenance.load_settings())
        FormDialog(self.ed.root, "Default terms", (("payment", "Payment"), ("validity", "Validity"), ("delivery", "Delivery"), ("vat", "VAT %")), cur,
                   lambda v: self._settings("standard_terms", v), "Used for NEW quotations. You can still change them on each quotation.")

    def load_pairing(self):
        from qm import exchange
        f = filedialog.askopenfilename(parent=self.ed.root, title="Pairing file from your Administrator", filetypes=[("Pairing file", "*.json")])
        if not f:
            return
        try:
            p = exchange.read_pairing(f)
        except (exchange.ExchangeError, ValueError, OSError) as exc:
            messagebox.showerror("Not a pairing file", str(exc), parent=self.ed.root)
            return
        s = maintenance.load_settings()
        s["pairing_file"] = f
        maintenance.save_settings(s)
        messagebox.showinfo("Pairing loaded", "This computer can now send quotations for approval as %s." % p.get("display_name", p["username"]), parent=self.ed.root)

    def import_decision(self):
        from qm import exchange
        s = maintenance.load_settings()
        if not s.get("pairing_file"):
            messagebox.showinfo("Pairing file needed", "Load your pairing file first.", parent=self.ed.root)
            return
        f = filedialog.askopenfilename(parent=self.ed.root, title="Decision file from the Manager", filetypes=[("QuoteMaster package", "*.qmpkg")])
        if not f:
            return
        try:
            with self.ed.library_db() as db:
                r = exchange.apply_decision(db, f, exchange.read_pairing(s["pairing_file"]))
        except (exchange.ExchangeError, ValueError, OSError) as exc:
            messagebox.showerror("Could not use the decision", str(exc), parent=self.ed.root)
            return
        messagebox.showinfo("Decision received", ("Approved as %s." % r["number"]) if r["decision"] == "approved" else "Returned with a comment:\n%s" % r["comment"], parent=self.ed.root)

    def approval(self):
        s = maintenance.load_settings()
        FormDialog(self.ed.root, "Approval", (("approval_name", "Your name"), ("approval_role", "Role (commercial_approver or technical_approver)")),
                   {"approval_name": s.get("approval_name", ""), "approval_role": s.get("approval_role", "commercial_approver")}, self._save_approval,
                   "Your name is written in the quotation's approval record when you save a finished offer.")

    def _save_approval(self, v):
        s = maintenance.load_settings()
        role = v["approval_role"] if v["approval_role"] in ("commercial_approver", "technical_approver") else "commercial_approver"
        s.update({"approval_name": v["approval_name"], "approval_role": role})
        maintenance.save_settings(s)
        self.ed.status.set("Saved.")

    def save_folder(self):
        f = filedialog.askdirectory(parent=self.ed.root, title="Folder where quotations are saved")
        if f:
            s = maintenance.load_settings()
            s["save_folder"] = f
            maintenance.save_settings(s)
            self.ed.status.set("Quotations will be saved in " + f)

    def template_folder(self):
        from gui_generate import open_folder
        open_folder(paths.app_root() / "assets")

    def check_db(self):
        ok, msg = maintenance.integrity(paths.db_path()) if paths.db_path().exists() else (True, "No data yet.")
        messagebox.showinfo("Data check", "Your data is healthy." if ok else "A problem was found: %s\nUse Backup and restore to go back to an earlier copy." % msg, parent=self.ed.root)

    def compact(self):
        try:
            maintenance.backup_now("pre-tidy")
            with self.ed.library_db() as db:
                db.execute("VACUUM")
            messagebox.showinfo("Tidy up", "Done. A backup was made first.", parent=self.ed.root)
        except Exception as exc:
            messagebox.showerror("Tidy up", str(exc), parent=self.ed.root)

    def reload_customers(self):
        from qm import seed
        try:
            with self.ed.library_db() as db:
                st = seed.status(db)
                if not st["available"]:
                    messagebox.showinfo("Customer list", "The MILAB customer list is not part of this installation.", parent=self.ed.root)
                    return
                maintenance.backup_now("pre-customer-load")
                res = seed.apply(db, force=True)
            messagebox.showinfo("Customer list", "Done. New customers added: %s. Customers you already had were kept, not duplicated." % res.get("added", 0), parent=self.ed.root)
        except Exception as exc:
            messagebox.showerror("Customer list", str(exc), parent=self.ed.root)

    def about(self):
        from qm import customers as C, library
        try:
            with self.ed.library_db() as db:
                cn = C.counts(db)
                q = library.count(db)
        except Exception:
            cn, q = {"active": 0}, {"draft": 0, "final": 0}
        self.ed.display("About QuoteMaster", "QuoteMaster %s\nMILAB Scientific\n\nCustomers stored: %s\nFinished quotations: %s   Drafts: %s\n\nYour data is kept only on this computer:\n%s" %
                        (paths.version(), cn.get("active", 0), q["final"], q["draft"], paths.data_dir()))
