"""QuoteMaster 2.3.1 visual theme: the brand palette (light / dark), typography, display scaling and ttk component styles.

Brand palette
    Deep Navy  #0C304A   Ocean Blue #12668A   Emerald #098A76   Mint #5EE0AC   Soft White #F0F5F7
Applied once to the root; every Toplevel inherits it. The choice is stored in settings.json ('theme').
All pixel sizes go through px() so the interface follows Windows display scaling (100% .. 200%)."""
import tkinter as tk
from tkinter import ttk

NAVY, OCEAN, EMERALD, MINT, SOFT = "#0C304A", "#12668A", "#098A76", "#5EE0AC", "#F0F5F7"

PALETTES = {
    "light": {
        "bg": SOFT, "surface": "#FFFFFF", "surface2": "#E5EDF1", "border": "#CCDAE2", "text": NAVY, "muted": "#587184",
        "accent": OCEAN, "accent_hover": "#0E5473", "accent_press": "#0B4660", "accent_text": "#FFFFFF", "accent_soft": "#DCEBF2",
        "emerald": EMERALD, "emerald_hover": "#07745F", "emerald_soft": "#DAF3EC", "mint": MINT,
        "sidebar": NAVY, "sidebar_text": "#B7CCD9", "sidebar_hover": "#164A6B", "sidebar_active": "#12587C", "sidebar_title": "#FFFFFF", "sidebar_muted": "#7F9BAE",
        "ok": "#07775F", "ok_soft": "#DAF3EC", "warn": "#8A5A00", "warn_soft": "#FFF0CC", "bad": "#B3261E", "bad_soft": "#FBE3E0",
        "select": "#CFE5EE", "entry": "#FFFFFF", "shadow": "#D3DFE6", "focus": OCEAN, "header": "#FFFFFF",
    },
    "dark": {
        "bg": "#071B28", "surface": "#0E2D42", "surface2": "#15405A", "border": "#1F5069", "text": "#E7F1F6", "muted": "#8FAEC0",
        "accent": "#2B93BE", "accent_hover": "#46AAD2", "accent_press": "#1F7FA5", "accent_text": "#04202E", "accent_soft": "#14415A",
        "emerald": "#14B598", "emerald_hover": "#2BCBAE", "emerald_soft": "#0F3D3A", "mint": MINT,
        "sidebar": "#05141E", "sidebar_text": "#9DB8C8", "sidebar_hover": "#0E2D42", "sidebar_active": "#12425D", "sidebar_title": "#FFFFFF", "sidebar_muted": "#6E8EA2",
        "ok": "#5EE0AC", "ok_soft": "#0F3D3A", "warn": "#E6B450", "warn_soft": "#3B2F10", "bad": "#F28B82", "bad_soft": "#40201F",
        "select": "#1B4D69", "entry": "#0A2436", "shadow": "#041019", "focus": "#46AAD2", "header": "#0E2D42",
    },
}
FONT = "Segoe UI"
SIZES = {"body": 10, "small": 9, "h1": 17, "h2": 13, "h3": 11, "metric": 21}
_state = {"mode": "light", "scale": 1.0, "root": None}


def colors():
    return PALETTES[_state["mode"]]


def mode():
    return _state["mode"]


def scale():
    return _state["scale"]


def px(n):
    return max(1, int(round(n * _state["scale"])))


def font(kind="body", bold=False):
    return (FONT, SIZES[kind], "bold") if bold else (FONT, SIZES[kind])


def detect_scale(root):
    try:
        _state["scale"] = max(1.0, min(3.0, root.winfo_fpixels("1i") / 96.0))
    except tk.TclError:
        _state["scale"] = 1.0
    return _state["scale"]


def set_scale(root, factor):
    """Force a display scaling factor (1.0 = 100%). Used by tests and for the screenshot set."""
    root.tk.call("tk", "scaling", 96.0 * factor / 72.0)
    _state["scale"] = factor


def apply(root, mode_name=None):
    """Configure every ttk style and the classic Tk widget defaults for the chosen mode."""
    if mode_name in PALETTES:
        _state["mode"] = mode_name
    _state["root"] = root
    if _state["scale"] == 1.0:
        detect_scale(root)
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
    s.configure("Card.TFrame", background=c["surface"])
    s.configure("Sidebar.TFrame", background=c["sidebar"])
    s.configure("Header.TFrame", background=c["header"])
    s.configure("Soft.TFrame", background=c["surface2"])
    s.configure("TLabel", background=c["bg"], foreground=c["text"])
    for name, bg in (("Surface", c["surface"]), ("Card", c["surface"]), ("Header", c["header"]), ("Soft", c["surface2"])):
        s.configure(f"{name}.TLabel", background=bg, foreground=c["text"])
        s.configure(f"{name}Muted.TLabel", background=bg, foreground=c["muted"], font=font("small"))
        s.configure(f"{name}Label.TLabel", background=bg, foreground=c["muted"], font=(FONT, 9, "bold"))
        s.configure(f"{name}H2.TLabel", background=bg, foreground=c["text"], font=font("h2", True))
        s.configure(f"{name}H3.TLabel", background=bg, foreground=c["text"], font=font("h3", True))
        s.configure(f"{name}Metric.TLabel", background=bg, foreground=c["accent"], font=font("metric", True))
        s.configure(f"{name}Ok.TLabel", background=bg, foreground=c["ok"], font=font("small", True))
        s.configure(f"{name}Bad.TLabel", background=bg, foreground=c["bad"], font=font("small", True))
    s.configure("H1.TLabel", background=c["header"], foreground=c["text"], font=font("h1", True))
    s.configure("Muted.TLabel", background=c["bg"], foreground=c["muted"], font=font("small"))
    s.configure("H2.TLabel", background=c["bg"], foreground=c["text"], font=font("h2", True))
    s.configure("SectionTitle.TLabel", background=c["surface"], foreground=c["accent"], font=(FONT, 9, "bold"))
    s.configure("SidebarTitle.TLabel", background=c["sidebar"], foreground=c["sidebar_title"], font=(FONT, 14, "bold"))
    s.configure("SidebarMuted.TLabel", background=c["sidebar"], foreground=c["sidebar_muted"], font=font("small"))
    s.configure("SidebarSection.TLabel", background=c["sidebar"], foreground=c["sidebar_muted"], font=(FONT, 8, "bold"))
    for kind in ("ok", "warn", "bad"):
        s.configure(f"Chip{kind.title()}.TLabel", background=c[f"{kind}_soft"], foreground=c[kind], font=font("small", True), padding=(px(10), px(3)))
    s.configure("ChipInfo.TLabel", background=c["accent_soft"], foreground=c["accent"], font=font("small", True), padding=(px(10), px(3)))
    s.configure("Internal.TLabel", background=c["bad_soft"], foreground=c["bad"], font=font("small", True), padding=(px(8), px(4)))
    # classic ttk buttons (used by the older Data Center / Stock screens; new screens use gui_widgets.RoundButton)
    s.configure("TButton", background=c["surface"], foreground=c["text"], bordercolor=c["border"], lightcolor=c["surface"], darkcolor=c["surface"],
                padding=(px(12), px(6)), relief="solid", borderwidth=1, focusthickness=1, focuscolor=c["accent"])
    s.map("TButton", background=[("active", c["surface2"]), ("pressed", c["surface2"])])
    s.configure("Accent.TButton", background=c["accent"], foreground=c["accent_text"], bordercolor=c["accent"], lightcolor=c["accent"], darkcolor=c["accent"],
                padding=(px(14), px(7)), font=font("body", True))
    s.map("Accent.TButton", background=[("active", c["accent_hover"]), ("pressed", c["accent_hover"])], foreground=[("active", c["accent_text"])])
    s.configure("Quiet.TButton", background=c["bg"], foreground=c["accent"], borderwidth=0, padding=(px(6), px(4)))
    s.map("Quiet.TButton", background=[("active", c["surface2"])])
    s.configure("Nav.TButton", background=c["sidebar"], foreground=c["sidebar_text"], borderwidth=0, anchor="w", padding=(px(18), px(9)))
    s.configure("NavActive.TButton", background=c["sidebar_active"], foreground="#FFFFFF", borderwidth=0, anchor="w", padding=(px(18), px(9)))
    s.configure("Tile.TButton", background=c["surface"], foreground=c["text"], bordercolor=c["border"], padding=(px(16), px(12)), anchor="w")
    # inputs
    s.configure("TEntry", fieldbackground=c["entry"], foreground=c["text"], bordercolor=c["border"], lightcolor=c["border"], darkcolor=c["border"], padding=px(5))
    s.map("TEntry", bordercolor=[("focus", c["accent"])], lightcolor=[("focus", c["accent"])], darkcolor=[("focus", c["accent"])])
    s.configure("TCombobox", fieldbackground=c["entry"], foreground=c["text"], background=c["surface"], arrowcolor=c["muted"], bordercolor=c["border"],
                lightcolor=c["border"], darkcolor=c["border"], padding=px(4))
    s.map("TCombobox", fieldbackground=[("readonly", c["entry"])], bordercolor=[("focus", c["accent"])])
    root.option_add("*TCombobox*Listbox.background", c["entry"])
    root.option_add("*TCombobox*Listbox.foreground", c["text"])
    root.option_add("*TCombobox*Listbox.selectBackground", c["select"])
    root.option_add("*TCombobox*Listbox.selectForeground", c["text"])
    s.configure("TCheckbutton", background=c["bg"], foreground=c["text"], indicatorbackground=c["entry"], indicatorforeground=c["accent"])
    s.configure("Surface.TCheckbutton", background=c["surface"], foreground=c["text"], indicatorbackground=c["entry"], indicatorforeground=c["accent"])
    s.map("TCheckbutton", background=[("active", c["bg"])], indicatorbackground=[("selected", c["accent"])])
    s.map("Surface.TCheckbutton", background=[("active", c["surface"])], indicatorbackground=[("selected", c["accent"])])
    s.configure("TRadiobutton", background=c["surface"], foreground=c["text"])
    # notebook = quiet underlined tabs
    s.configure("TNotebook", background=c["surface"], borderwidth=0, tabmargins=(0, 0, 0, 0))
    s.configure("TNotebook.Tab", background=c["surface"], foreground=c["muted"], padding=(px(16), px(8)), borderwidth=0, font=font("body"))
    s.map("TNotebook.Tab", background=[("selected", c["surface"]), ("active", c["surface2"])], foreground=[("selected", c["accent"])],
          font=[("selected", font("body", True))])
    s.layout("TNotebook.Tab", [("Notebook.tab", {"sticky": "nswe", "children": [("Notebook.padding", {"side": "top", "sticky": "nswe",
                                                                                                       "children": [("Notebook.label", {"side": "top", "sticky": ""})]})]})])
    # tables
    s.configure("Treeview", background=c["surface"], fieldbackground=c["surface"], foreground=c["text"], rowheight=px(30), bordercolor=c["surface"],
                borderwidth=0, lightcolor=c["surface"], darkcolor=c["surface"], font=font("body"))
    s.map("Treeview", background=[("selected", c["select"])], foreground=[("selected", c["text"])])
    s.configure("Treeview.Heading", background=c["surface2"], foreground=c["muted"], font=font("small", True), relief="flat", padding=(px(8), px(7)),
                borderwidth=0, bordercolor=c["surface2"], lightcolor=c["surface2"], darkcolor=c["surface2"])
    s.map("Treeview.Heading", background=[("active", c["border"])])
    s.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
    s.configure("TPanedwindow", background=c["bg"])
    s.configure("Sash", sashthickness=px(6), background=c["bg"])
    s.configure("TScrollbar", background=c["surface2"], troughcolor=c["surface"], bordercolor=c["surface"], lightcolor=c["surface2"], darkcolor=c["surface2"],
                arrowcolor=c["muted"], gripcount=0, relief="flat")
    s.map("TScrollbar", background=[("active", c["border"])])
    s.configure("TSeparator", background=c["border"])
    s.configure("Horizontal.TProgressbar", background=c["emerald"], troughcolor=c["surface2"], bordercolor=c["surface2"], lightcolor=c["emerald"], darkcolor=c["emerald"],
                thickness=px(8))
    # classic Tk widgets (Text, Listbox, Menu, Toplevel)
    for key, val in (("*Text.background", c["entry"]), ("*Text.foreground", c["text"]), ("*Text.insertBackground", c["text"]),
                     ("*Text.selectBackground", c["select"]), ("*Text.selectForeground", c["text"]), ("*Text.relief", "flat"), ("*Text.highlightThickness", 0),
                     ("*Text.font", font("body")), ("*Listbox.background", c["entry"]), ("*Listbox.foreground", c["text"]),
                     ("*Menu.background", c["surface"]), ("*Menu.foreground", c["text"]), ("*Toplevel.background", c["bg"]), ("*Font", font("body"))):
        root.option_add(key, val)
    try:
        import gui_widgets
        gui_widgets.restyle_all()
    except ImportError:
        pass
    return s


def tag_rows(tree):
    """Row colours for review/identification states."""
    c = colors()
    tree.tag_configure("ok", background=c["ok_soft"])
    tree.tag_configure("warn", background=c["warn_soft"])
    tree.tag_configure("bad", background=c["bad_soft"])
    tree.tag_configure("muted", foreground=c["muted"])
    tree.tag_configure("odd", background=c["surface"])
    tree.tag_configure("even", background=c["bg"])


def restyle_text(widget):
    c = colors()
    try:
        widget.configure(background=c["entry"], foreground=c["text"], insertbackground=c["text"], selectbackground=c["select"])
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
