"""Users (V2.5.0, Administrator only): accounts, roles, password resets, pairing files for other computers."""
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import gui_theme
import gui_widgets as W
from gui_login import FormWindow
from gui_theme import colors, px
from qm import accounts, approvals, exchange


class UsersPage(tk.Frame):
    def __init__(self, parent, ed):
        super().__init__(parent, bd=0, highlightthickness=0)
        self.ed = ed
        self.rows = []
        c = colors()
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        body = W.Card(self, radius=12, pad=12)
        body.grid(row=0, column=0, sticky="nsew", padx=px(22), pady=(px(16), px(8)))
        wrap = tk.Frame(body.body, bg=c["surface"])
        wrap.pack(fill="both", expand=True)
        cols = (("username", "User name", 120), ("display_name", "Name", 220), ("role_label", "Role", 130), ("state", "State", 90), ("last_login", "Last sign-in", 160))
        self.tree = ttk.Treeview(wrap, columns=[x[0] for x in cols], show="headings", selectmode="browse")
        for k, lab, w in cols:
            self.tree.heading(k, text=lab, anchor="w")
            self.tree.column(k, width=px(w), stretch=(k == "display_name"), anchor="w")
        self.tree.pack(side="left", fill="both", expand=True)
        self.self_ok = tk.BooleanVar(value=False)
        W.CheckBox(body.body, "A Manager may approve a quotation that he or she submitted (off = a different Manager must approve)", self.self_ok, command=self.toggle_self).pack(anchor="w", pady=(px(8), 0))
        self.note = tk.StringVar()
        tk.Label(body.body, textvariable=self.note, bg=c["surface"], fg=c["muted"], font=gui_theme.font("small"), wraplength=px(700), justify="left").pack(anchor="w", pady=(px(4), 0))
        bar = tk.Frame(self, bg=c["bg"])
        bar.grid(row=1, column=0, sticky="ew", padx=px(22), pady=(0, px(14)))
        for text, icon, kind, fn in (("Pairing file for another computer", "export", "ghost", self.pairing), ("Enable / disable", "checks", "ghost", self.toggle_active), ("Change role", "settings", "secondary", self.change_role),
                                     ("Reset password", "settings", "secondary", self.reset_password), ("Add user", "add", "success", self.add_user)):
            W.RoundButton(bar, text, icon, kind=kind, command=fn).pack(side="right", padx=(px(8), 0))

    def refresh(self):
        with self.ed.library_db() as db:
            self.rows = accounts.list_users(db)
            self.self_ok.set(approvals.self_approval_allowed(db))
        self.tree.delete(*self.tree.get_children())
        for i, u in enumerate(self.rows):
            self.tree.insert("", "end", iid=str(i), values=(u["username"], u["display_name"], u["role_label"], "Active" if u["active"] else "Disabled", (u["last_login"] or "never")[:16].replace("T", " ")))
        self.note.set("Administrator: everything, including users.  Manager: approve, return, release.  Sales Engineer and Coordinator: prepare and submit quotations; they can not release or approve.")

    def _sel(self):
        s = self.tree.selection()
        if not s:
            messagebox.showinfo("Choose a user", "Click a user in the list first.", parent=self.ed.root)
            return None
        return self.rows[int(s[0])]

    def _roles(self):
        return [(r, accounts.ROLE_LABEL[r]) for r in accounts.ROLES]

    def add_user(self):
        def ok(v):
            if v["password"] != v["again"]:
                raise ValueError("The two passwords are not the same.")
            with self.ed.library_db() as db:
                return accounts.create_user(db, v["username"], v["name"], v["role"], v["password"], created_by=self.ed.user["username"], must_change=True, acting=self.ed.user)
        w = FormWindow(self.ed.root, "Add user", (("name", "Full name", "text", None), ("username", "User name (one word)", "text", None), ("role", "Role", "choice", [(r, accounts.ROLE_LABEL[r]) for r in ("coordinator", "sales_engineer", "manager", "administrator")]),
                                                  ("password", "First password (8+ characters)", "password", None), ("again", "First password again", "password", None)), ok, "Add user",
                       note="The person must choose their own password at the first sign-in.")
        if w.wait():
            self.refresh()

    def change_role(self):
        u = self._sel()
        if not u:
            return

        def ok(v):
            with self.ed.library_db() as db:
                accounts.update_user(db, self.ed.user, u["id"], role=v["role"])
            return True
        order = [u["role"]] + [r for r in accounts.ROLES if r != u["role"]]
        if FormWindow(self.ed.root, "Change role of %s" % u["display_name"], (("role", "New role", "choice", [(r, accounts.ROLE_LABEL[r]) for r in order]),), ok, "Change role").wait():
            self.refresh()

    def toggle_active(self):
        u = self._sel()
        if not u:
            return
        try:
            with self.ed.library_db() as db:
                accounts.update_user(db, self.ed.user, u["id"], active=not u["active"])
        except (ValueError, accounts.PermissionDenied) as exc:
            messagebox.showerror("Not possible", str(exc), parent=self.ed.root)
        self.refresh()

    def reset_password(self):
        u = self._sel()
        if not u:
            return

        def ok(v):
            with self.ed.library_db() as db:
                accounts.admin_set_password(db, self.ed.user, u["id"], v["password"])
            return True
        if FormWindow(self.ed.root, "Reset password of %s" % u["display_name"], (("password", "Temporary password (8+ characters)", "password", None),), ok, "Reset", note="The person must choose a new password at the next sign-in.").wait():
            messagebox.showinfo("Password reset", "The temporary password is set.", parent=self.ed.root)

    def toggle_self(self):
        try:
            with self.ed.library_db() as db:
                approvals.set_self_approval(db, self.ed.user, self.self_ok.get())
        except accounts.PermissionDenied as exc:
            messagebox.showerror("Not possible", str(exc), parent=self.ed.root)
            self.refresh()

    def pairing(self):
        u = self._sel()
        if not u:
            return
        f = filedialog.asksaveasfilename(parent=self.ed.root, title="Save the pairing file for %s" % u["display_name"], defaultextension=".json", initialfile="QuoteMaster pairing - %s.json" % u["username"])
        if not f:
            return
        try:
            with self.ed.library_db() as db:
                exchange.write_pairing(exchange.issue_pairing(db, self.ed.user, u["username"]), f)
        except (exchange.ExchangeError, accounts.PermissionDenied) as exc:
            messagebox.showerror("Not possible", str(exc), parent=self.ed.root)
            return
        messagebox.showinfo("Pairing file saved", "Give this file only to %s. It lets that person's computer send quotations for approval, like a password. It is loaded in Settings on that computer." % u["display_name"], parent=self.ed.root)
