"""Themed message and prompt dialogs (V2.3.1). Drop-in replacements for tkinter.messagebox / simpledialog.askstring with the same
function names and return values; install() swaps them in once at start-up so every screen gets consistent, readable dialogs."""
import tkinter as tk
from tkinter import messagebox as _mb, simpledialog as _sd, ttk

import gui_icons
import gui_theme
import gui_widgets as W
from gui_theme import colors, px

_KINDS = {"info": ("info", "accent"), "warning": ("warn", "warn"), "error": ("error", "bad"), "question": ("info", "accent")}


def _parent(parent):
    return parent or tk._default_root


class _Dialog(tk.Toplevel):
    def __init__(self, parent, title, message, kind="info", buttons=(("OK", True, "primary"),), default=0, cancel=None, entry=None, initial="", show=None):
        super().__init__(parent)
        self.withdraw()
        self.title(title)
        self.result = None
        self._cancel = cancel
        c = colors()
        self.configure(bg=c["bg"])
        self.resizable(False, False)
        if parent is not None:
            try:
                self.transient(parent.winfo_toplevel())
            except tk.TclError:
                pass
        card = W.Card(self, outer="bg", radius=12, pad=22)
        card.pack(padx=px(14), pady=px(14))
        body = card.body
        row = tk.Frame(body, bg=c["surface"])
        row.pack(fill="x")
        icon, tone = _KINDS.get(kind, _KINDS["info"])
        soft = {"accent": c["accent_soft"], "warn": c["warn_soft"], "bad": c["bad_soft"]}[tone]
        badge = tk.Canvas(row, width=px(44), height=px(44), bd=0, highlightthickness=0, bg=c["surface"])
        badge.pack(side="left", anchor="n", padx=(0, px(16)))
        W.draw_box(badge, 0, 0, px(44), px(44), px(22), soft, None, c["surface"])
        self._img = gui_icons.icon(icon, c[tone], px(24), soft)
        badge.create_image(px(22), px(22), image=self._img)
        col = tk.Frame(row, bg=c["surface"])
        col.pack(side="left", fill="both", expand=True)
        tk.Label(col, text=title, bg=c["surface"], fg=c["text"], font=gui_theme.font("h3", True), anchor="w", justify="left").pack(anchor="w")
        tk.Label(col, text=message, bg=c["surface"], fg=c["text"], font=gui_theme.font("body"), anchor="w", justify="left", wraplength=px(430)).pack(anchor="w", pady=(px(6), 0))
        self.entry = None
        if entry:
            self.entry = W.RoundEntry(col, outer="surface", show=show)
            self.entry.pack(fill="x", pady=(px(12), 0))
            self.entry.set(initial or "")
        bar = tk.Frame(body, bg=c["surface"])
        bar.pack(fill="x", pady=(px(20), 0))
        self.buttons = []
        for i, (label, value, bkind) in enumerate(reversed(buttons)):
            b = W.RoundButton(bar, label, kind=bkind, outer="surface", command=lambda v=value: self._finish(v))
            b.pack(side="right", padx=(px(8), 0))
            self.buttons.append((b, value))
        self._buttons = buttons
        self._default = default
        self.bind("<Return>", lambda e: self._on_return())
        self.bind("<Escape>", lambda e: self._finish(self._cancel))
        self.protocol("WM_DELETE_WINDOW", lambda: self._finish(self._cancel))
        self.update_idletasks()
        p = parent.winfo_toplevel() if parent is not None else None
        if p is not None and p.winfo_viewable():
            x = p.winfo_rootx() + (p.winfo_width() - self.winfo_reqwidth()) // 2
            y = p.winfo_rooty() + (p.winfo_height() - self.winfo_reqheight()) // 3
        else:
            x, y = (self.winfo_screenwidth() - self.winfo_reqwidth()) // 2, (self.winfo_screenheight() - self.winfo_reqheight()) // 3
        self.geometry(f"+{max(0, x)}+{max(0, y)}")
        self.deiconify()
        try:
            self.grab_set()
        except tk.TclError:
            pass
        (self.entry.entry if self.entry else self._default_button()).focus_set()

    def _default_button(self):
        label, value, _ = self._buttons[self._default]
        return next(b for b, v in self.buttons if v == value)

    def _on_return(self):
        if self.entry is not None or self._buttons:
            self._finish(self._buttons[self._default][1])

    def _finish(self, value):
        self.result = (self.entry.get() if self.entry is not None and value else None) if self.entry is not None else value
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()

    def wait(self):
        self.wait_window(self)
        return self.result


def _show(kind, title, message, buttons, default=0, cancel=None, parent=None, **kw):
    return _Dialog(_parent(parent), title, message, kind, buttons, default, cancel).wait()


def showinfo(title=None, message=None, **kw):
    return _show("info", title or "QuoteMaster", message or "", (("OK", "ok", "primary"),), 0, "ok", kw.get("parent"))


def showwarning(title=None, message=None, **kw):
    return _show("warning", title or "QuoteMaster", message or "", (("OK", "ok", "primary"),), 0, "ok", kw.get("parent"))


def showerror(title=None, message=None, **kw):
    return _show("error", title or "QuoteMaster", message or "", (("OK", "ok", "primary"),), 0, "ok", kw.get("parent"))


def askyesno(title=None, message=None, **kw):
    return bool(_show("question", title or "QuoteMaster", message or "", (("Yes", True, "primary"), ("No", False, "secondary")), 0, False, kw.get("parent")))


def askokcancel(title=None, message=None, **kw):
    return bool(_show("question", title or "QuoteMaster", message or "", (("OK", True, "primary"), ("Cancel", False, "secondary")), 0, False, kw.get("parent")))


def askyesnocancel(title=None, message=None, **kw):
    r = _show("question", title or "QuoteMaster", message or "", (("Yes", True, "primary"), ("No", False, "secondary"), ("Cancel", None, "secondary")), 0, None, kw.get("parent"))
    return r


def askretrycancel(title=None, message=None, **kw):
    return bool(_show("warning", title or "QuoteMaster", message or "", (("Retry", True, "primary"), ("Cancel", False, "secondary")), 0, False, kw.get("parent")))


def askstring(title, prompt, **kw):
    d = _Dialog(_parent(kw.get("parent")), title, prompt, "question", (("OK", True, "primary"), ("Cancel", False, "secondary")), 0, False,
                entry=True, initial=kw.get("initialvalue") or "", show=kw.get("show"))
    return d.wait()


_original = {}


def install():
    """Replace the standard Tk message boxes and string prompt with the themed ones (idempotent)."""
    if _original:
        return
    for name in ("showinfo", "showwarning", "showerror", "askyesno", "askokcancel", "askyesnocancel", "askretrycancel"):
        _original[("mb", name)] = getattr(_mb, name)
        setattr(_mb, name, globals()[name])
    _original[("sd", "askstring")] = _sd.askstring
    _sd.askstring = askstring


def uninstall():
    for (mod, name), fn in list(_original.items()):
        setattr(_mb if mod == "mb" else _sd, name, fn)
    _original.clear()
