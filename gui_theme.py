"""QuoteMaster 2.3 visual theme: light / dark palettes, typography and ttk component styles (Tk 'clam' base).
Applied once to the root; every Toplevel inherits it. The choice is stored in settings.json ('theme')."""
import tkinter as tk
from tkinter import ttk

PALETTES = {
    "light": {
        "bg": "#F4F6F9", "surface": "#FFFFFF", "surface2": "#EEF1F5", "border": "#D9DEE6", "text": "#1B2430", "muted": "#5D6B7E",
        "accent": "#1F5FAE", "accent_hover": "#174C8D", "accent_text": "#FFFFFF", "accent_soft": "#E3EDFA",
        "sidebar": "#14233A", "sidebar_text": "#C9D4E3", "sidebar_active": "#244066", "sidebar_title": "#FFFFFF",
        "ok": "#1E7F4F", "ok_soft": "#E2F4EA", "warn": "#9A6200", "warn_soft": "#FFF3D6", "bad": "#B3261E", "bad_soft": "#FCE4E2",
        "select": "#CFE0F7", "entry": "#FFFFFF",
    },
    "dark": {
        "bg": "#11151B", "surface": "#1A2029", "surface2": "#222A35", "border": "#2F3946", "text": "#E6EAF0", "muted": "#9AA6B6",
        "accent": "#4C8DDB", "accent_hover": "#6AA2E6", "accent_text": "#0B1320", "accent_soft": "#1E3150",
        "sidebar": "#0B0F14", "sidebar_text": "#A9B5C6", "sidebar_active": "#1E2A3A", "sidebar_title": "#FFFFFF",
        "ok": "#5CC08A", "ok_soft": "#173325", "warn": "#E0B04A", "warn_soft": "#3A2E12", "bad": "#F08279", "bad_soft": "#3D1D1B",
        "select": "#2B4366", "entry": "#141A22",
    },
}
FONT = "Segoe UI"
SIZES = {"body": 10, "small": 9, "h1": 18, "h2": 13, "h3": 11, "metric": 22}
_state = {"mode": "light"}


def colors():
    return PALETTES[_state["mode"]]


def mode():
    return _state["mode"]


def font(kind="body", bold=False):
    return (FONT, SIZES[kind], "bold") if bold else (FONT, SIZES[kind])


def apply(root, mode_name=None):
    """Configure every ttk style and the classic Tk widget defaults for the chosen mode."""
    if mode_name in PALETTES:
        _state["mode"] = mode_name
    c = colors()
    s = ttk.Style(root)
    try:
        s.theme_use("clam")
    except tk.TclError:
        pass
    root.configure(bg=c["bg"])
    s.configure(".", background=c["bg"], foreground=c["text"], fieldbackground=c["entry"], bordercolor=c["border"], lightcolor=c["border"],
                darkcolor=c["border"], troughcolor=c["surface2"], focuscolor=c["accent"], selectbackground=c["select"], selectforeground=c["text"],
                font=font("body"), insertcolor=c["text"])
    s.configure("TFrame", background=c["bg"])
    s.configure("Surface.TFrame", background=c["surface"])
    s.configure("Card.TFrame", background=c["surface"], relief="solid", borderwidth=1, bordercolor=c["border"])
    s.configure("Sidebar.TFrame", background=c["sidebar"])
    s.configure("Header.TFrame", background=c["surface"])
    s.configure("TLabel", background=c["bg"], foreground=c["text"])
    for name, bg in (("Surface", c["surface"]), ("Card", c["surface"]), ("Header", c["surface"])):
        s.configure(f"{name}.TLabel", background=bg, foreground=c["text"])
        s.configure(f"{name}Muted.TLabel", background=bg, foreground=c["muted"], font=font("small"))
        s.configure(f"{name}H2.TLabel", background=bg, foreground=c["text"], font=font("h2", True))
        s.configure(f"{name}H3.TLabel", background=bg, foreground=c["text"], font=font("h3", True))
        s.configure(f"{name}Metric.TLabel", background=bg, foreground=c["accent"], font=font("metric", True))
    s.configure("H1.TLabel", background=c["surface"], foreground=c["text"], font=font("h1", True))
    s.configure("Muted.TLabel", background=c["bg"], foreground=c["muted"], font=font("small"))
    s.configure("H2.TLabel", background=c["bg"], foreground=c["text"], font=font("h2", True))
    s.configure("SidebarTitle.TLabel", background=c["sidebar"], foreground=c["sidebar_title"], font=font("h2", True))
    s.configure("SidebarMuted.TLabel", background=c["sidebar"], foreground=c["sidebar_text"], font=font("small"))
    s.configure("SidebarSection.TLabel", background=c["sidebar"], foreground="#6F819A", font=(FONT, 8, "bold"))
    for kind in ("ok", "warn", "bad"):
        s.configure(f"Chip{kind.title()}.TLabel", background=c[f"{kind}_soft"], foreground=c[kind], font=font("small", True), padding=(8, 2))
    s.configure("ChipInfo.TLabel", background=c["accent_soft"], foreground=c["accent"], font=font("small", True), padding=(8, 2))
    s.configure("Internal.TLabel", background=c["bad_soft"], foreground=c["bad"], font=font("small", True), padding=(8, 4))
    # buttons
    s.configure("TButton", background=c["surface"], foreground=c["text"], bordercolor=c["border"], lightcolor=c["surface"], darkcolor=c["surface"],
                padding=(12, 6), relief="solid", borderwidth=1)
    s.map("TButton", background=[("active", c["surface2"]), ("pressed", c["surface2"])])
    s.configure("Accent.TButton", background=c["accent"], foreground=c["accent_text"], bordercolor=c["accent"], padding=(14, 7), font=font("body", True))
    s.map("Accent.TButton", background=[("active", c["accent_hover"]), ("pressed", c["accent_hover"])], foreground=[("active", c["accent_text"])])
    s.configure("Quiet.TButton", background=c["bg"], foreground=c["accent"], borderwidth=0, padding=(6, 4))
    s.map("Quiet.TButton", background=[("active", c["surface2"])])
    s.configure("Nav.TButton", background=c["sidebar"], foreground=c["sidebar_text"], borderwidth=0, anchor="w", padding=(18, 9), font=font("body"))
    s.map("Nav.TButton", background=[("active", c["sidebar_active"])], foreground=[("active", "#FFFFFF")])
    s.configure("NavActive.TButton", background=c["sidebar_active"], foreground="#FFFFFF", borderwidth=0, anchor="w", padding=(18, 9), font=font("body", True))
    s.map("NavActive.TButton", background=[("active", c["sidebar_active"])])
    s.configure("Tile.TButton", background=c["surface"], foreground=c["text"], bordercolor=c["border"], padding=(16, 12), anchor="w", justify="left",
                font=font("body"), relief="solid", borderwidth=1)
    s.map("Tile.TButton", background=[("active", c["accent_soft"])])
    # inputs
    s.configure("TEntry", fieldbackground=c["entry"], foreground=c["text"], bordercolor=c["border"], padding=5)
    s.map("TEntry", bordercolor=[("focus", c["accent"])])
    s.configure("TCombobox", fieldbackground=c["entry"], foreground=c["text"], background=c["surface"], arrowcolor=c["muted"])
    s.configure("TCheckbutton", background=c["bg"], foreground=c["text"])
    s.configure("Surface.TCheckbutton", background=c["surface"], foreground=c["text"])
    s.map("TCheckbutton", background=[("active", c["bg"])])
    # notebook
    s.configure("TNotebook", background=c["bg"], borderwidth=0, tabmargins=(0, 4, 0, 0))
    s.configure("TNotebook.Tab", background=c["bg"], foreground=c["muted"], padding=(16, 8), borderwidth=0, font=font("body"))
    s.map("TNotebook.Tab", background=[("selected", c["surface"])], foreground=[("selected", c["accent"])], font=[("selected", font("body", True))])
    # tables
    s.configure("Treeview", background=c["surface"], fieldbackground=c["surface"], foreground=c["text"], rowheight=28, bordercolor=c["border"], borderwidth=0)
    s.map("Treeview", background=[("selected", c["select"])], foreground=[("selected", c["text"])])
    s.configure("Treeview.Heading", background=c["surface2"], foreground=c["muted"], font=font("small", True), relief="flat", padding=(8, 6))
    s.map("Treeview.Heading", background=[("active", c["border"])])
    s.configure("TPanedwindow", background=c["bg"])
    s.configure("TScrollbar", background=c["surface2"], troughcolor=c["bg"], bordercolor=c["bg"], arrowcolor=c["muted"])
    s.configure("TSeparator", background=c["border"])
    s.configure("Horizontal.TProgressbar", background=c["accent"], troughcolor=c["surface2"])
    # classic Tk widgets (Text, Listbox, Menu, Toplevel)
    for key, val in (("*Text.background", c["entry"]), ("*Text.foreground", c["text"]), ("*Text.insertBackground", c["text"]),
                     ("*Text.selectBackground", c["select"]), ("*Text.relief", "flat"), ("*Text.highlightThickness", 1),
                     ("*Text.highlightColor", c["accent"]), ("*Text.highlightBackground", c["border"]), ("*Text.font", font("body")),
                     ("*Listbox.background", c["entry"]), ("*Listbox.foreground", c["text"]), ("*Menu.background", c["surface"]),
                     ("*Menu.foreground", c["text"]), ("*Toplevel.background", c["bg"]), ("*Font", font("body"))):
        root.option_add(key, val)
    root.event_generate("<<ThemeChanged>>")
    return s


def tag_rows(tree):
    """Row colours for review/identification states."""
    c = colors()
    tree.tag_configure("ok", background=c["ok_soft"])
    tree.tag_configure("warn", background=c["warn_soft"])
    tree.tag_configure("bad", background=c["bad_soft"])
    tree.tag_configure("muted", foreground=c["muted"])


def restyle_text(widget):
    c = colors()
    try:
        widget.configure(background=c["entry"], foreground=c["text"], insertbackground=c["text"], highlightbackground=c["border"], highlightcolor=c["accent"])
    except tk.TclError:
        pass


def load_mode():
    try:
        from qm import maintenance
        m = maintenance.load_settings().get("theme")
        return m if m in PALETTES else "light"
    except Exception:
        return "light"


def save_mode(m):
    try:
        from qm import maintenance
        s = maintenance.load_settings()
        s["theme"] = m
        maintenance.save_settings(s)
    except Exception:
        pass
