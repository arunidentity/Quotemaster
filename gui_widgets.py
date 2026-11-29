"""QuoteMaster 2.3.1 interface toolkit: rounded cards, buttons and input boxes (anti-aliased corners drawn from tiny generated
images, no image libraries), a scrollable frame, a progress helper and the searchable dropdown used for customers and contacts.

All colours come from gui_theme (light / dark) and all sizes from gui_theme.px() so everything follows Windows display scaling.
Widgets register themselves so a theme switch repaints them in place."""
import tkinter as tk
import weakref
from tkinter import font as tkfont, ttk

import gui_icons
import gui_theme
from gui_theme import colors, px

_registry = []
_corner_cache = {}


def restyle_all():
    _corner_cache.clear()
    gui_icons.clear_cache()
    alive = []
    for ref in _registry:
        w = ref()
        if w is None:
            continue
        try:
            if w.winfo_exists():
                w.restyle()
                alive.append(ref)
        except tk.TclError:
            pass                                  # the widget (or its whole window) is gone: drop it
    _registry[:] = alive


def _register(widget):
    _registry.append(weakref.ref(widget))


def _rgb(c):
    c = c.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def _mix(c1, c2, t):
    a, b = _rgb(c1), _rgb(c2)
    return "#%02x%02x%02x" % tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def _cov(r, rad, i, j, ss=4):
    """Coverage of pixel (i, j) by the disc of radius `rad` centred at (r, r)."""
    n = 0
    for sy in range(ss):
        for sx in range(ss):
            x, y = i + (sx + 0.5) / ss - r, j + (sy + 0.5) / ss - r
            if x * x + y * y <= rad * rad:
                n += 1
    return n / (ss * ss)


def _corner(r, fill, border, bg, bw, q):
    """r x r anti-aliased corner image: bg -> border (outer disc) -> fill (inner disc). q: 0 TL, 1 TR, 2 BL, 3 BR."""
    key = (r, fill, border, bg, bw, q)
    img = _corner_cache.get(key)
    if img is not None:
        return img
    img = tk.PhotoImage(width=r, height=r)
    rows = []
    for j in range(r):
        row = []
        for i in range(r):
            ii = i if q in (0, 2) else r - 1 - i
            jj = j if q in (0, 1) else r - 1 - j
            c = _mix(bg, border, _cov(r, r, ii, jj))
            if bw and border != fill:
                c = _mix(c, fill, _cov(r, max(0.5, r - bw), ii, jj))
            elif border == fill:
                pass
            row.append(c)
        rows.append("{" + " ".join(row) + "}")
    img.put(" ".join(rows))
    _corner_cache[key] = img
    return img


def draw_box(canvas, x0, y0, x1, y1, r, fill, border=None, bg=None, bw=1, tag="box", keep=None):
    """Rounded rectangle with a 1px border and anti-aliased corners. (x1, y1) exclusive."""
    border = border or fill
    bg = bg or colors()["bg"]
    w, h = x1 - x0, y1 - y0
    r = max(0, min(r, w // 2, h // 2))
    if r < 2:
        canvas.create_rectangle(x0, y0, x1 - 1, y1 - 1, fill=border, outline=border, tags=tag)
        if border != fill:
            canvas.create_rectangle(x0 + bw, y0 + bw, x1 - 1 - bw, y1 - 1 - bw, fill=fill, outline=fill, tags=tag)
        return
    pieces = [(x0, y0 + r, x1 - 1, y1 - r - 1), (x0 + r, y0, x1 - r - 1, y0 + r - 1), (x0 + r, y1 - r, x1 - r - 1, y1 - 1)]
    for a, b, c, d in pieces:
        if c >= a and d >= b:
            canvas.create_rectangle(a, b, c, d, fill=border, outline=border, tags=tag)
    if border != fill:
        for a, b, c, d in pieces:
            a2, b2, c2, d2 = (a + bw if a == x0 else a), (b + bw if b == y0 else b), (c - bw if c == x1 - 1 else c), (d - bw if d == y1 - 1 else d)
            if c2 >= a2 and d2 >= b2:
                canvas.create_rectangle(a2, b2, c2, d2, fill=fill, outline=fill, tags=tag)
    for q, (cx, cy) in enumerate(((x0, y0), (x1 - r, y0), (x0, y1 - r), (x1 - r, y1 - r))):
        canvas.create_image(cx, cy, image=_corner(r, fill, border, bg, bw if border != fill else 0, q), anchor="nw", tags=tag)


# ---------------------------------------------------------------------------------------------- Card / input boxes
class Card(tk.Frame):
    """A rounded panel with a subtle shadow. Put content in `.body` (a tk.Frame in the card colour)."""

    def __init__(self, parent, outer="bg", fill="surface", border="border", radius=10, pad=14, shadow=True, padx=None, pady=None):
        super().__init__(parent, bd=0, highlightthickness=0)
        self.outer, self.fill_key, self.border_key, self.radius, self.shadow = outer, fill, border, radius, shadow
        self.pad = (px(padx if padx is not None else pad), px(pady if pady is not None else pad))
        self.canvas = tk.Canvas(self, bd=0, highlightthickness=0)
        self.canvas.place(x=0, y=0, relwidth=1, relheight=1)
        self.body = tk.Frame(self, bd=0, highlightthickness=0)
        extra = px(2) if shadow else 0
        self.body.pack(fill="both", expand=True, padx=self.pad[0], pady=(self.pad[1], self.pad[1] + extra))
        self.bind("<Configure>", self._draw)
        self.restyle()
        _register(self)

    def _colors(self):
        c = colors()
        return c[self.fill_key], c[self.border_key], c[self.outer]

    def restyle(self):
        fill, border, outer = self._colors()
        self.configure(bg=outer)
        self.canvas.configure(bg=outer)
        self.body.configure(bg=fill)
        self._draw()

    def _draw(self, _=None):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 4 or h < 4:
            return
        fill, border, outer = self._colors()
        self.canvas.delete("all")
        r = px(self.radius)
        if self.shadow:
            draw_box(self.canvas, 0, px(2), w, h, r, colors()["shadow"], None, outer, tag="shadow")
            draw_box(self.canvas, 0, 0, w, h - px(2), r, fill, border, outer, tag="box")
        else:
            draw_box(self.canvas, 0, 0, w, h, r, fill, border, outer, tag="box")


class RoundEntry(Card):
    """Single-line input with rounded border and accent focus ring."""

    def __init__(self, parent, textvariable=None, outer="surface", show=None, width=None, readonly=False, justify="left", placeholder="", icon=None):
        super().__init__(parent, outer=outer, fill="entry", radius=7, shadow=False, padx=9, pady=4)
        self.var = textvariable or tk.StringVar()
        self._icon_lab = None
        if icon:
            self._icon_name = icon
            self._icon_lab = tk.Label(self.body, bd=0)
            self._icon_lab.pack(side="left", padx=(0, px(6)))
        self.entry = tk.Entry(self.body, textvariable=self.var, bd=0, highlightthickness=0, relief="flat", show=show or "", width=width or 10, justify=justify)
        self.entry.pack(side="left", fill="x", expand=True)
        self.entry.bind("<FocusIn>", lambda e: self._focus(True), add="+")
        self.entry.bind("<FocusOut>", lambda e: self._focus(False), add="+")
        self.body.bind("<Button-1>", lambda e: self.entry.focus_set())
        self._ro = readonly
        self._placeholder = placeholder
        self._ph = tk.Label(self.body, text=placeholder, bd=0, anchor="w") if placeholder else None
        if self._ph is not None:
            self._ph.bind("<Button-1>", lambda e: self.entry.focus_set())
            self.var.trace_add("write", lambda *a: self._ph_sync())
        self._style_entry()

    def _style_entry(self):
        c = colors()
        self.entry.configure(bg=c["entry"] if not self._ro else c["entry"], fg=c["text"] if not self._ro else c["muted"], insertbackground=c["text"],
                             disabledbackground=c["entry"], readonlybackground=c["entry"], selectbackground=c["select"], selectforeground=c["text"],
                             font=gui_theme.font("body"), state="readonly" if self._ro else "normal")
        if self._icon_lab is not None:
            self._icon_img = gui_icons.icon(self._icon_name, c["muted"], px(16), c["entry"])
            self._icon_lab.configure(bg=c["entry"], image=self._icon_img)
        if self._ph is not None:
            self._ph.configure(bg=c["entry"], fg=c["muted"], font=gui_theme.font("body"))
            self._ph_sync()

    def _ph_sync(self):
        if self._ph is None:
            return
        if self.var.get():
            self._ph.place_forget()
        else:
            self._ph.place(in_=self.entry, x=0, y=0, relheight=1, relwidth=1)
            self._ph.lift()

    def _focus(self, on):
        self.border_key = "focus" if on else "border"
        self._draw()

    def restyle(self):
        super().restyle()
        if hasattr(self, "entry"):
            self._style_entry()

    def get(self):
        return self.var.get()

    def set(self, v):
        self.var.set(v)

    def focus_set(self):
        self.entry.focus_set()


class RoundText(Card):
    """Multi-line input with rounded border."""

    def __init__(self, parent, height=3, outer="surface", **kw):
        super().__init__(parent, outer=outer, fill="entry", radius=7, shadow=False, padx=9, pady=6)
        self.text = tk.Text(self.body, height=height, width=10, wrap="word", undo=True, bd=0, highlightthickness=0, relief="flat", **kw)
        self.text.pack(fill="both", expand=True)
        self.text.bind("<FocusIn>", lambda e: self._focus(True), add="+")
        self.text.bind("<FocusOut>", lambda e: self._focus(False), add="+")
        self._style()

    def _style(self):
        c = colors()
        self.text.configure(bg=c["entry"], fg=c["text"], insertbackground=c["text"], selectbackground=c["select"], selectforeground=c["text"], font=gui_theme.font("body"))

    def _focus(self, on):
        self.border_key = "focus" if on else "border"
        self._draw()

    def restyle(self):
        super().restyle()
        if hasattr(self, "text"):
            self._style()


# ---------------------------------------------------------------------------------------------- buttons
class RoundButton(tk.Canvas):
    """Rounded button with optional vector icon. kind: primary | success | secondary | ghost | nav | danger."""

    def __init__(self, parent, text="", icon=None, command=None, kind="secondary", outer="bg", compact=False, anchor="center", width=None, expand_x=False):
        super().__init__(parent, bd=0, highlightthickness=0, takefocus=1)
        self.text, self.icon_name, self.command, self.kind, self.outer = text, icon, command, kind, outer
        self.compact, self._anchor, self._wreq, self.expand_x = compact, anchor, width, expand_x
        self._st, self._active, self._enabled, self._has_focus, self._icon_only = "normal", False, True, False, False
        self._measure()
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Enter>", lambda e: self._set("hover"))
        self.bind("<Leave>", lambda e: self._set("normal"))
        self.bind("<ButtonPress-1>", lambda e: self._set("press") or self.focus_set())
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<FocusIn>", lambda e: self._focus_to(True))
        self.bind("<FocusOut>", lambda e: self._focus_to(False))
        for k in ("<Return>", "<space>"):
            self.bind(k, lambda e: self.invoke())
        self._tip, self._tip_job = None, None
        self.bind("<Enter>", lambda e: self._tip_later(), add="+")
        self.bind("<Leave>", lambda e: self._tip_hide(), add="+")
        self.bind("<ButtonPress-1>", lambda e: self._tip_hide(), add="+")
        _register(self)
        self.restyle()

    # -- tooltip (shown only when the label is hidden, i.e. icon-only buttons)
    def _tip_later(self):
        if self._icon_only and self.text and self._tip_job is None:
            self._tip_job = self.after(450, self._tip_show)

    def _tip_show(self):
        self._tip_job = None
        if self._tip is not None or not self._icon_only:
            return
        c = colors()
        t = tk.Toplevel(self)
        t.withdraw()
        t.overrideredirect(True)
        t.configure(bg=c["border"])
        tk.Label(t, text=self.text, bg=c["surface"], fg=c["text"], font=gui_theme.font("small"), padx=px(10), pady=px(5)).pack(padx=1, pady=1)
        t.update_idletasks()
        x = self.winfo_rootx() + (self.winfo_width() + px(6) if self.kind == "nav" else 0)
        y = self.winfo_rooty() + (px(4) if self.kind == "nav" else self.winfo_height() + px(4))
        t.geometry(f"+{x}+{y}")
        t.deiconify()
        self._tip = t

    def _tip_hide(self):
        if self._tip_job is not None:
            self.after_cancel(self._tip_job)
            self._tip_job = None
        if self._tip is not None:
            try:
                self._tip.destroy()
            except tk.TclError:
                pass
            self._tip = None

    # -- sizing
    def _font(self):
        return tkfont.Font(font=gui_theme.font("body", bold=self.kind in ("primary", "success", "nav_active")))

    def _measure(self):
        f = self._font()
        self._tw = 0 if self._icon_only else f.measure(self.text)
        self._isz = px(16 if self.compact else 18)
        padx = px(10 if self.compact else 14)
        h = px(30 if self.compact else 36)
        iw = (self._isz + (px(8) if self.text and not self._icon_only else 0)) if self.icon_name else 0
        w = self._wreq or (2 * padx + iw + self._tw + px(2))
        if self.kind == "nav":
            h = px(40)
        self.configure(width=w, height=h)
        self._padx = padx

    def set_icon_only(self, on):
        self._icon_only = on
        self._measure()
        self._draw()

    # -- colours
    def _palette(self):
        c, k = colors(), self.kind
        if k == "primary":
            return dict(fill=c["accent"], hover=c["accent_hover"], press=c["accent_press"], fg=c["accent_text"], border=c["accent"], icon=c["accent_text"])
        if k == "success":
            return dict(fill=c["emerald"], hover=c["emerald_hover"], press=c["emerald_hover"], fg="#FFFFFF" if gui_theme.mode() == "light" else "#04201A",
                        border=c["emerald"], icon="#FFFFFF" if gui_theme.mode() == "light" else "#04201A")
        if k == "danger":
            return dict(fill=c["surface"], hover=c["bad_soft"], press=c["bad_soft"], fg=c["bad"], border=c["border"], icon=c["bad"])
        if k == "ghost":
            return dict(fill=c[self.outer], hover=c["surface2"], press=c["surface2"], fg=c["accent"] if gui_theme.mode() == "light" else c["text"],
                        border=c[self.outer], icon=c["accent"] if gui_theme.mode() == "light" else c["text"])
        if k == "nav":
            return dict(fill=c["sidebar"], hover=c["sidebar_hover"], press=c["sidebar_active"], fg=c["sidebar_text"], border=c["sidebar"], icon=c["sidebar_text"])
        return dict(fill=c["surface"], hover=c["surface2"], press=c["surface2"], fg=c["text"], border=c["border"], icon=c["accent"] if gui_theme.mode() == "light" else c["text"])

    def restyle(self):
        self.configure(bg=colors()["sidebar"] if self.kind == "nav" else colors()[self.outer])
        self._measure()
        self._draw()

    # -- drawing
    def _draw(self):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 8 or h < 8:
            return
        p = self._palette()
        c = colors()
        fill = p["fill"]
        if not self._enabled:
            fill, fg, ic = c["surface2"], c["muted"], c["muted"]
        else:
            fg, ic = p["fg"], p["icon"]
            if self._st == "hover":
                fill = p["hover"]
            elif self._st == "press":
                fill = p["press"]
            if self.kind == "nav" and self._active:
                fill, fg, ic = c["sidebar_active"], "#FFFFFF", c["mint"]
        border = c["focus"] if (self._has_focus and self._enabled) else p["border"]
        if self.kind == "nav" and self._active:
            border = fill
        bg = c["sidebar"] if self.kind == "nav" else c[self.outer]
        self.delete("all")
        draw_box(self, 0, 0, w, h, px(8) if self.kind != "nav" else px(6), fill, border, bg, tag="b")
        if self.kind == "nav" and self._active:
            self.create_rectangle(0, px(9), px(3), h - px(9), fill=c["mint"], outline=c["mint"])
        f = self._font()
        iw = (self._isz + (px(8) if self.text and not self._icon_only else 0)) if self.icon_name else 0
        content = iw + self._tw
        x = self._padx if (self._anchor in ("w", "left") or self.kind == "nav") else max(self._padx, (w - content) // 2)
        if self.icon_name:
            img = gui_icons.icon(self.icon_name, ic, self._isz, fill)
            self._img = img
            self.create_image(x, h // 2, image=img, anchor="w")
            x += iw
        if self.text and not self._icon_only:
            self.create_text(x, h // 2, text=self.text, anchor="w", fill=fg, font=f)

    def _set(self, st):
        if self._enabled:
            self._st = st
            self._draw()

    def _focus_to(self, on):
        self._has_focus = on
        self._draw()

    def _release(self, e):
        was = self._st == "press"
        self._set("hover" if 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height() else "normal")
        if was and self._enabled and 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height():
            self.invoke()

    # -- api
    def invoke(self):
        if self._enabled and self.command:
            self.command()

    def configure_button(self, text=None, icon=None, state=None, kind=None):
        if text is not None:
            self.text = text
        if icon is not None:
            self.icon_name = icon
        if kind is not None:
            self.kind = kind
        if state is not None:
            self._enabled = state != "disabled"
        self._measure()
        self._draw()

    def set_active(self, on):
        self._active = on
        self._draw()


class CheckBox(tk.Frame):
    """Rounded check box with a label; bound to a tk.BooleanVar. Click, or Space when focused."""

    def __init__(self, parent, text, variable, command=None, outer="surface"):
        super().__init__(parent, bd=0, highlightthickness=0, takefocus=1)
        self.var, self.command, self.outer, self.text = variable, command, outer, text
        self.box = tk.Canvas(self, width=px(20), height=px(20), bd=0, highlightthickness=0)
        self.box.pack(side="left")
        self.lab = tk.Label(self, text=text, bd=0, anchor="w", padx=px(8))
        self.lab.pack(side="left")
        for w in (self, self.box, self.lab):
            w.bind("<Button-1>", self.toggle)
        self.bind("<space>", self.toggle)
        self.bind("<FocusIn>", lambda e: self._draw(True))
        self.bind("<FocusOut>", lambda e: self._draw(False))
        self.var.trace_add("write", lambda *a: self._draw())
        self._focus = False
        _register(self)
        self.restyle()

    def toggle(self, e=None):
        self.var.set(not self.var.get())
        self.focus_set()
        if self.command:
            self.command()

    def restyle(self):
        c = colors()
        self.configure(bg=c[self.outer])
        self.lab.configure(bg=c[self.outer], fg=c["text"], font=gui_theme.font("body"), cursor="hand2")
        self.box.configure(bg=c[self.outer], cursor="hand2")
        self._draw()

    def _draw(self, focus=None):
        if focus is not None:
            self._focus = focus
        c = colors()
        on = bool(self.var.get())
        s = px(20)
        self.box.delete("all")
        border = c["focus"] if self._focus else (c["accent"] if on else c["border"])
        draw_box(self.box, 0, 0, s, s, px(5), c["accent"] if on else c["entry"], border, c[self.outer], tag="cb")
        if on:
            self._img = gui_icons.icon("check", "#FFFFFF" if gui_theme.mode() == "light" else c["accent_text"], px(14), c["accent"])
            self.box.create_image(s // 2, s // 2, image=self._img)


# ---------------------------------------------------------------------------------------------- scrolling
class ScrollFrame(tk.Frame):
    """Vertical scroll area. Content goes in `.inner`. When the window is taller than the content the inner frame stretches, so
    grid weights (expanding tables) still work; when it is shorter, a scroll bar appears."""

    def __init__(self, parent, bg_key="bg"):
        super().__init__(parent, bd=0, highlightthickness=0)
        self.bg_key = bg_key
        self.canvas = tk.Canvas(self, bd=0, highlightthickness=0)
        self.bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self._set_bar)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.canvas, bd=0, highlightthickness=0)
        self._win = self.canvas.create_window(0, 0, window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", self._fit)
        self.canvas.bind("<Configure>", self._fit)
        self.canvas.bind("<Enter>", lambda e: self._bind_wheel(True))
        self.canvas.bind("<Leave>", lambda e: self._bind_wheel(False))
        self.inner.bind("<Enter>", lambda e: self._bind_wheel(True))
        self._need_bar = False
        self.restyle()
        _register(self)

    def restyle(self):
        c = colors()[self.bg_key]
        for w in (self, self.canvas, self.inner):
            w.configure(bg=c)

    def _set_bar(self, lo, hi):
        self.bar.set(lo, hi)

    def _fit(self, _=None):
        ch = self.canvas.winfo_height()
        cw = self.canvas.winfo_width()
        need = self.inner.winfo_reqheight()
        self.canvas.itemconfigure(self._win, width=cw, height=max(need, ch))
        self.canvas.configure(scrollregion=(0, 0, cw, max(need, ch)))
        if need > ch + 1 and not self._need_bar:
            self.bar.pack(side="right", fill="y")
            self._need_bar = True
        elif need <= ch + 1 and self._need_bar:
            self.bar.pack_forget()
            self._need_bar = False
            self.canvas.yview_moveto(0)

    def _bind_wheel(self, on):
        top = self.winfo_toplevel()
        if on:
            top.bind_all("<MouseWheel>", self._wheel)
            top.bind_all("<Button-4>", self._wheel)
            top.bind_all("<Button-5>", self._wheel)
        else:
            try:
                x, y = self.winfo_pointerxy()
                if self.winfo_containing(x, y) is not None and str(self.winfo_containing(x, y)).startswith(str(self)):
                    return
            except (tk.TclError, KeyError):
                pass
            for ev in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                top.unbind_all(ev)

    def _wheel(self, e):
        if not self._need_bar:
            return
        w = self.winfo_containing(e.x_root, e.y_root)
        if w is not None and w.winfo_class() in ("Treeview", "Listbox", "Text", "TCombobox"):
            return
        step = -1 if (getattr(e, "num", 0) == 4 or getattr(e, "delta", 0) > 0) else 1
        self.canvas.yview_scroll(step * 3, "units")


# ---------------------------------------------------------------------------------------------- searchable dropdown
class _List(tk.Canvas):
    """Virtual list for the dropdown: fixed row height, name + grey secondary text, rounded selection, wheel scrolling."""

    def __init__(self, parent, rows_visible=8):
        super().__init__(parent, bd=0, highlightthickness=0, takefocus=0)
        self.rows, self.sel, self.top, self.rows_visible = [], -1, 0, rows_visible
        self.rh = px(32)
        self.bind("<MouseWheel>", self._wheel)
        self.bind("<Button-4>", self._wheel)
        self.bind("<Button-5>", self._wheel)
        self.bind("<Configure>", lambda e: self.redraw())

    def set_rows(self, rows, rows_visible=None):
        self.rows, self.top = rows, 0
        if rows_visible:
            self.rows_visible = rows_visible
        self.configure(height=self.rh * max(1, min(len(rows), self.rows_visible)))
        self.redraw()

    def nearest(self, y):
        i = self.top + int(y // self.rh)
        return i if 0 <= i < len(self.rows) else -1

    def select(self, i):
        self.sel = i
        if 0 <= i < len(self.rows):
            if i < self.top:
                self.top = i
            elif i >= self.top + self.rows_visible:
                self.top = i - self.rows_visible + 1
        self.redraw()

    def _wheel(self, e):
        step = -1 if (getattr(e, "num", 0) == 4 or getattr(e, "delta", 0) > 0) else 1
        self.top = max(0, min(max(0, len(self.rows) - self.rows_visible), self.top + step * 2))
        self.redraw()

    def redraw(self):
        w = self.winfo_width()
        if w < 10:
            return
        c = colors()
        self.configure(bg=c["surface"])
        self.delete("all")
        pad = px(4)
        for k in range(self.rows_visible):
            i = self.top + k
            if i >= len(self.rows):
                break
            y0 = k * self.rh
            main, extra = self.rows[i]
            if i == self.sel:
                draw_box(self, pad, y0 + px(1), w - pad, y0 + self.rh - px(1), px(6), c["select"], None, c["surface"], tag="sel")
            self.create_text(px(12), y0 + self.rh // 2, text=main, anchor="w", fill=c["text"], font=gui_theme.font("body"))
            if extra:
                tw = tkfont.Font(font=gui_theme.font("body")).measure(main)
                self.create_text(px(12) + tw + px(10), y0 + self.rh // 2, text=extra, anchor="w", fill=c["muted"], font=gui_theme.font("small"))
        if len(self.rows) > self.rows_visible:
            h = self.rows_visible * self.rh
            th = max(px(18), int(h * self.rows_visible / len(self.rows)))
            ty = int((h - th) * self.top / max(1, len(self.rows) - self.rows_visible))
            draw_box(self, w - px(6), ty + px(2), w - px(2), ty + th - px(2), px(2), c["border"], None, c["surface"], tag="bar")


class SearchCombo(tk.Frame):
    """Searchable dropdown: filters as you type (partial words), keyboard navigation, a pinned '+ Add New ...' row.

    get_items(query) -> list of objects (alphabetical order is the caller's job); display(item) -> text shown in the field;
    secondary(item) -> grey text after the name in the list; on_select(item); on_add(typed_text) for the pinned row;
    free_text=True keeps whatever is typed (used for 'Attention / Concerned Person' and quotation-only customer names)."""

    def __init__(self, parent, get_items, display, on_select, on_add=None, add_label="+ Add New Customer", secondary=None, free_text=False,
                 on_change=None, outer="surface", empty_text="No matching customers", hint_when_empty="", max_rows=8):
        super().__init__(parent, bd=0, highlightthickness=0)
        self.get_items, self.display, self.on_select, self.on_add = get_items, display, on_select, on_add
        self.add_label, self.secondary, self.free_text, self.on_change = add_label, secondary, free_text, on_change
        self.empty_text, self.hint_when_empty, self.max_rows, self.outer = empty_text, hint_when_empty, max_rows, outer
        self.box = Card(self, outer=outer, fill="entry", radius=7, shadow=False, padx=9, pady=4)
        self.box.pack(fill="x")
        self.var = tk.StringVar()
        self.entry = tk.Entry(self.box.body, textvariable=self.var, bd=0, highlightthickness=0, relief="flat")
        self.chev = tk.Label(self.box.body, bd=0, cursor="hand2")
        self.chev.pack(side="right", padx=(px(6), 0))
        self.entry.pack(side="left", fill="x", expand=True)
        self.selected_text = ""
        self.selected = None
        self.popup = None
        self._rows, self._index, self._suppress = [], -1, False
        self.entry.bind("<KeyRelease>", self._key_release)
        self.entry.bind("<Down>", lambda e: self._move(1) or "break")
        self.entry.bind("<Up>", lambda e: self._move(-1) or "break")
        self.entry.bind("<Return>", self._return)
        self.entry.bind("<Escape>", self._escape)
        self.entry.bind("<Tab>", self._tab)
        self.entry.bind("<FocusIn>", lambda e: self._focus(True))
        self.entry.bind("<FocusOut>", lambda e: self._focus_out())
        self.entry.bind("<Button-1>", lambda e: self.after(10, self._open_all))
        self.chev.bind("<Button-1>", lambda e: self.toggle())
        _register(self)
        self.restyle()

    def restyle(self):
        c = colors()
        self.configure(bg=c[self.outer])
        self.entry.configure(bg=c["entry"], fg=c["text"], insertbackground=c["text"], selectbackground=c["select"], selectforeground=c["text"], font=gui_theme.font("body"))
        self.chev.configure(bg=c["entry"], image=gui_icons.icon("chevron", c["muted"], px(14), c["entry"]))
        self._chev_img = gui_icons.icon("chevron", c["muted"], px(14), c["entry"])
        self.chev.configure(image=self._chev_img)

    # -- public
    def set(self, text, item=None):
        self._suppress = True
        self.var.set(text or "")
        self._suppress = False
        self.selected_text, self.selected = text or "", item

    def get(self):
        return self.var.get().strip()

    def focus(self):
        self.entry.focus_set()

    # -- focus ring
    def _focus(self, on):
        self.box.border_key = "focus" if on else "border"
        self.box._draw()

    def _focus_out(self):
        self._focus(False)
        self.after(140, self._after_focus_out)

    def _after_focus_out(self):
        try:
            if self.popup is not None and self.focus_get() is not None and str(self.focus_get()).startswith(str(self.popup)):
                return
        except (KeyError, tk.TclError):
            pass
        self.close()
        self._commit()

    def _commit(self):
        text = self.get()
        if self.free_text:
            if self.on_change:
                self.on_change(text)
            return
        if text == self.selected_text:
            return
        match = next((i for i in self.get_items("") if self.display(i).casefold() == text.casefold()), None) if text else None
        if match is not None:
            self._pick(match, close=False)
        elif self.selected_text:
            self.set(self.selected_text, self.selected)

    # -- popup
    def toggle(self):
        if self.popup is not None:
            self.close()
        else:
            self.entry.focus_set()
            self._open_all()

    def _query(self):
        t = self.get()
        return "" if (not self.free_text and t == self.selected_text) else t

    def _open_all(self):
        self.open(self._query())

    def open(self, query=""):
        items = self.get_items(query)
        self._items = items
        if self.popup is None:
            self.popup = tk.Toplevel(self)
            self.popup.withdraw()
            self.popup.overrideredirect(True)
            self.popup.transient(self.winfo_toplevel())
            c = colors()
            self.popup.configure(bg=c["border"])
            body = tk.Frame(self.popup, bg=c["surface"])
            body.pack(fill="both", expand=True, padx=1, pady=1)
            self.lb = _List(body, self.max_rows)
            self.lb.pack(fill="both", expand=True, padx=px(4), pady=(px(4), 0))
            self.lb.bind("<ButtonPress-1>", self._click)
            self.lb.bind("<Motion>", self._hover)
            self.note = tk.Label(body, bd=0, anchor="w", padx=px(10), pady=px(6), font=gui_theme.font("small"), bg=c["surface"], fg=c["muted"])
            self.footer = tk.Label(body, bd=0, anchor="w", padx=px(12), pady=px(9), cursor="hand2", font=gui_theme.font("body", True))
            self.footer.bind("<ButtonPress-1>", lambda e: self._add())
            self.footer.bind("<Enter>", lambda e: self._set_index(len(self._items)))
        self._fill(query)
        self._place()
        self.popup.deiconify()
        self.popup.lift()

    def _fill(self, query):
        c = colors()
        self._items = self.get_items(query)
        rows = [(self.display(it), (self.secondary(it) if self.secondary else "")) for it in self._items[:300]]
        self.lb.set_rows(rows, self.max_rows)
        self.note.pack_forget()
        self.footer.pack_forget()
        if not self._items:
            self.lb.pack_forget()
            self.note.configure(text=(self.hint_when_empty or self.empty_text), bg=c["surface"], fg=c["muted"])
            self.note.pack(fill="x")
        else:
            self.lb.pack(fill="both", expand=True, padx=px(4), pady=(px(4), 0))
        if self.on_add:
            self.footer.configure(text=self.add_label, bg=c["emerald_soft"], fg=c["emerald"], image="", compound="left")
            self.footer.pack(fill="x", padx=px(4), pady=px(4))
        self._index = 0 if self._items else (0 if self.on_add else -1)
        self._paint()

    def _place(self):
        self.update_idletasks()
        x, y = self.box.winfo_rootx(), self.box.winfo_rooty() + self.box.winfo_height() + px(3)
        self.popup.update_idletasks()
        w = max(self.box.winfo_width(), px(260))
        h = self.popup.winfo_reqheight()
        sh = self.winfo_screenheight()
        if y + h > sh - px(40) and self.box.winfo_rooty() - h - px(3) > 0:
            y = self.box.winfo_rooty() - h - px(3)
        self.popup.geometry(f"{w}x{h}+{x}+{y}")

    def close(self):
        if self.popup is not None:
            try:
                self.popup.destroy()
            except tk.TclError:
                pass
            self.popup = None

    # -- selection state
    def _paint(self):
        if self.popup is None:
            return
        c = colors()
        self.lb.select(self._index if 0 <= self._index < len(self._items) else -1)
        if self.on_add:
            on = self._index == len(self._items)
            self.footer.configure(bg=c["emerald"] if on else c["emerald_soft"], fg="#FFFFFF" if on else c["emerald"])

    def _set_index(self, i):
        self._index = i
        self._paint()

    def _hover(self, e):
        i = self.lb.nearest(e.y)
        if 0 <= i < len(self._items) and i != self._index:
            self._index = i
            self._paint()

    def _click(self, e):
        i = self.lb.nearest(e.y)
        if 0 <= i < len(self._items):
            self._pick(self._items[i])
        return "break"

    def _move(self, d):
        if self.popup is None:
            self.entry.focus_set()
            self._open_all()
            return
        top = len(self._items) + (1 if self.on_add else 0) - 1
        if top < 0:
            return
        self._set_index(max(0, min(top, self._index + d)))

    def _return(self, e):
        if self.popup is not None and self._index >= 0:
            if self._index < len(self._items):
                self._pick(self._items[self._index])
            elif self.on_add and self._index == len(self._items):
                self._add()
            return "break"
        if self.free_text and self.on_change:
            self.on_change(self.get())
        return None

    def _escape(self, e):
        if self.popup is not None:
            self.close()
            if not self.free_text:
                self.set(self.selected_text, self.selected)
            return "break"
        return None

    def _tab(self, e):
        self.close()
        self._commit()
        return None

    def _key_release(self, e):
        if e.keysym in ("Up", "Down", "Return", "Escape", "Tab", "Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R", "Left", "Right", "Home", "End"):
            return
        if self.free_text and self.on_change:
            self.on_change(self.get())
        if self._suppress:
            return
        if self.popup is None:
            self.open(self.get())
        else:
            self._fill(self.get())
            self._place()

    def _pick(self, item, close=True):
        text = self.display(item)
        self.set(text, item)
        if close:
            self.close()
        self.on_select(item)
        if close:
            self.entry.focus_set()
            self.entry.icursor("end")

    def _add(self):
        typed = self.get() if self.get() != self.selected_text else ""
        self.close()
        if self.on_add:
            self.on_add(typed)


# ---------------------------------------------------------------------------------------------- small helpers
def labelled(parent, text, widget_factory, style="Surface", pady=(0, 8), sticky="ew"):
    """A caption above a widget; returns (frame, widget)."""
    f = tk.Frame(parent, bd=0, highlightthickness=0)
    f.configure(bg=colors()["surface"] if style == "Surface" else colors()["bg"])
    ttk.Label(f, text=text, style=f"{style}Label.TLabel").pack(anchor="w", pady=(0, px(3)))
    w = widget_factory(f)
    w.pack(fill="x")
    return f, w


def run_with_progress(root, message, fn, detail=""):
    """Run fn() in a worker thread while a small themed progress window keeps the interface alive. Returns fn's result or re-raises.
    fn must not touch Tk widgets."""
    import threading
    box = {}

    def work():
        try:
            box["result"] = fn()
        except BaseException as exc:             # re-raised in the UI thread
            box["error"] = exc
    c = colors()
    win = tk.Toplevel(root)
    win.withdraw()
    win.overrideredirect(True)
    win.configure(bg=c["border"])
    card = tk.Frame(win, bg=c["surface"])
    card.pack(padx=1, pady=1)
    inner = tk.Frame(card, bg=c["surface"])
    inner.pack(padx=px(26), pady=px(20))
    tk.Label(inner, text=message, bg=c["surface"], fg=c["text"], font=gui_theme.font("h3", True)).pack(anchor="w")
    if detail:
        tk.Label(inner, text=detail, bg=c["surface"], fg=c["muted"], font=gui_theme.font("small")).pack(anchor="w", pady=(2, 0))
    bar = ttk.Progressbar(inner, mode="indeterminate", length=px(320))
    bar.pack(pady=(px(14), 0))
    bar.start(14)
    win.update_idletasks()
    x = root.winfo_rootx() + (root.winfo_width() - win.winfo_reqwidth()) // 2
    y = root.winfo_rooty() + (root.winfo_height() - win.winfo_reqheight()) // 3
    win.geometry(f"+{max(0, x)}+{max(0, y)}")
    win.deiconify()
    win.lift()
    t = threading.Thread(target=work, daemon=True)
    t.start()
    while t.is_alive():
        try:
            win.update()
        except tk.TclError:
            break
        t.join(0.03)
    try:
        bar.stop()
        win.destroy()
    except tk.TclError:
        pass
    if "error" in box:
        raise box["error"]
    return box.get("result")
