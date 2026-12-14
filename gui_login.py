"""Sign-in, first-run Administrator set-up and password change (V2.5.0)."""
import tkinter as tk
from tkinter import ttk

import gui_theme
import gui_widgets as W
from gui_theme import colors, px
from qm import accounts


class FormWindow(tk.Toplevel):
    """Small modal form. fields = ((key, label, kind, options), ...) with kind 'text' | 'password' | 'choice'. on_ok(values) may raise
    ValueError / AuthError - the message is shown inside the form and the window stays open. `.result` is the on_ok return value or None."""

    def __init__(self, parent, title, fields, on_ok, ok_text="OK", note="", cancel_text="Cancel"):
        super().__init__(parent)
        c = colors()
        self.on_ok, self.result, self.f = on_ok, None, {}
        self.title(title)
        self.configure(bg=c["bg"])
        self.resizable(False, False)
        try:
            self.transient(parent.winfo_toplevel())
        except tk.TclError:
            pass
        card = W.Card(self, radius=12, pad=18)
        card.pack(fill="both", expand=True, padx=px(14), pady=px(14))
        tk.Label(card.body, text=title, bg=c["surface"], fg=c["text"], font=gui_theme.font("h3", True)).pack(anchor="w")
        if note:
            tk.Label(card.body, text=note, bg=c["surface"], fg=c["muted"], font=gui_theme.font("small"), wraplength=px(420), justify="left").pack(anchor="w", pady=(px(2), px(4)))
        first = None
        for key, label, kind, opts in fields:
            tk.Label(card.body, text=label.upper(), bg=c["surface"], fg=c["muted"], font=(gui_theme.FONT, 8, "bold")).pack(anchor="w", pady=(px(8), px(2)))
            if kind == "choice":
                var = tk.StringVar(value=opts[0][0])
                labels = [o[1] for o in opts]
                cb = ttk.Combobox(card.body, state="readonly", values=labels, width=40)
                cb.set(labels[0])
                cb.pack(fill="x")
                self.f[key] = ("choice", cb, opts)
            else:
                e = W.RoundEntry(card.body, width=44, show="*" if kind == "password" else None)
                e.pack(fill="x")
                self.f[key] = (kind, e, None)
                first = first or e
        self.err = tk.StringVar()
        tk.Label(card.body, textvariable=self.err, bg=c["surface"], fg=c["bad"], font=gui_theme.font("small"), wraplength=px(420), justify="left").pack(anchor="w", pady=(px(8), 0))
        bar = tk.Frame(card.body, bg=c["surface"])
        bar.pack(fill="x", pady=(px(12), 0))
        self.ok_btn = W.RoundButton(bar, ok_text, "check", kind="success", outer="surface", command=self._ok)
        self.ok_btn.pack(side="right")
        if cancel_text:
            W.RoundButton(bar, cancel_text, kind="secondary", outer="surface", command=self.destroy).pack(side="right", padx=(0, px(8)))
        self.bind("<Return>", lambda e: self._ok())
        self.bind("<Escape>", lambda e: self.destroy())
        self.first = first
        self.update_idletasks()
        try:
            p = parent.winfo_toplevel()
            self.geometry("+%d+%d" % (p.winfo_rootx() + max(20, (p.winfo_width() - self.winfo_reqwidth()) // 2), p.winfo_rooty() + max(20, (p.winfo_height() - self.winfo_reqheight()) // 3)))
        except tk.TclError:
            pass
        try:
            self.grab_set()
        except tk.TclError:
            pass
        if first:
            first.entry.focus_set()

    def values(self):
        out = {}
        for key, (kind, w, opts) in self.f.items():
            if kind == "choice":
                lab = w.get()
                out[key] = next((v for v, l in opts if l == lab), opts[0][0])
            else:
                out[key] = w.get() if kind == "password" else w.get().strip()
        return out

    def _ok(self):
        try:
            self.result = self.on_ok(self.values())
        except (ValueError, accounts.AuthError, accounts.PermissionDenied) as exc:
            self.err.set(str(exc))
            return
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()

    def wait(self):
        self.wait_window(self)
        return self.result


def sign_in(root, db):
    """Modal sign-in. Returns the user dict, or None when the window was closed."""
    def ok(v):
        return accounts.authenticate(db, v["username"], v["password"])
    w = FormWindow(root, "Sign in to QuoteMaster", (("username", "User name", "text", None), ("password", "Password", "password", None)), ok, "Sign in", cancel_text="Quit")
    w.protocol("WM_DELETE_WINDOW", w.destroy)
    user = w.wait()
    if user and user.get("must_change"):
        user = force_password_change(root, db, user, w)
    return user


def force_password_change(root, db, user, _w=None):
    def ok(v):
        if v["new"] != v["again"]:
            raise ValueError("The two new passwords are not the same.")
        accounts.change_password(db, user, v["old"], v["new"])
        return True
    w = FormWindow(root, "Choose a new password", (("old", "Current password", "password", None), ("new", "New password", "password", None), ("again", "New password again", "password", None)), ok, "Change password",
                   note="An Administrator reset your password. Please choose your own.", cancel_text="Quit")
    return user if w.wait() else None


def first_run_admin(root, db):
    """Create the first Administrator (required once, when the application has no accounts). Returns the new user or None."""
    def ok(v):
        if v["password"] != v["again"]:
            raise ValueError("The two passwords are not the same.")
        accounts.create_user(db, v["username"], v["name"], "administrator", v["password"])
        return accounts.authenticate(db, v["username"], v["password"])
    w = FormWindow(root, "Set up QuoteMaster accounts", (("name", "Your full name", "text", None), ("username", "User name (one word)", "text", None), ("password", "Password (8+ characters)", "password", None), ("again", "Password again", "password", None)),
                   ok, "Create Administrator", note="QuoteMaster now asks everyone to sign in. Create the Administrator account first; you can add Managers, Sales Engineers and Coordinators afterwards in Users.",
                   cancel_text="Quit")
    return w.wait()


def change_own_password(root, db, user):
    def ok(v):
        if v["new"] != v["again"]:
            raise ValueError("The two new passwords are not the same.")
        accounts.change_password(db, user, v["old"], v["new"])
        return True
    return FormWindow(root, "Change my password", (("old", "Current password", "password", None), ("new", "New password", "password", None), ("again", "New password again", "password", None)), ok, "Change password").wait()
