"""Dashboard page (V2.3): current quotation, identification results, local data status, quick actions, recent jobs.
Read-only summaries; every action opens the same tested screens as the sidebar."""
import json
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import ttk

import gui_icons
import gui_theme
import gui_widgets as W
from gui_theme import colors, px
from qm import paths


def data_status():
    """Counts from the local database (never raises)."""
    out = {"stock": 0, "asof": "", "invoices": 0, "quotes": 0}
    try:
        from qm import db as qdb
        p = paths.db_path()
        if not p.exists():
            return out
        c = qdb.connect(p)
        try:
            qdb.migrate(c)
            b = c.execute("SELECT id, snapshot_asof FROM import_batches WHERE kind='stock' AND status='committed' ORDER BY COALESCE(snapshot_asof,'') DESC, id DESC LIMIT 1").fetchone()
            if b:
                out["asof"] = b["snapshot_asof"] or ""
                out["stock"] = c.execute("SELECT COUNT(*) FROM stock_items WHERE batch_id=?", (b["id"],)).fetchone()[0]
            out["invoices"] = c.execute("SELECT COUNT(*) FROM invoice_history t JOIN import_batches b ON b.id=t.batch_id WHERE b.status='committed'").fetchone()[0]
            out["quotes"] = c.execute("SELECT COUNT(*) FROM quote_history t JOIN import_batches b ON b.id=t.batch_id WHERE b.status='committed'").fetchone()[0]
        finally:
            c.close()
    except Exception:
        pass
    return out


def customer_counts():
    out = {"active": 0, "archived": 0}
    try:
        from qm import customers as C, db as qdb
        p = paths.db_path()
        if p.exists():
            c = qdb.connect(p)
            try:
                qdb.migrate(c)
                out = C.counts(c)
            finally:
                c.close()
    except Exception:
        pass
    return out


def recent_jobs(limit=8):
    try:
        files = sorted((paths.data_dir() / "jobs").glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True)[:limit]
    except OSError:
        return []
    out = []
    for f in files:
        try:
            j = json.loads(f.read_text(encoding="utf-8-sig"))
            m = j.get("meta", {})
            out.append({"path": f, "customer": m.get("customer", ""), "number": m.get("number", ""), "lines": len(j.get("items", [])),
                        "state": (j.get("workflow") or {}).get("state", "DRAFT"), "saved": datetime.fromtimestamp(f.stat().st_mtime).strftime("%d %b %Y %H:%M")})
        except Exception:
            continue
    return out


class Dashboard:
    def __init__(self, editor, page):
        self.ed, self.page = editor, page
        c = colors()
        page.configure(bg=c["bg"])
        page.columnconfigure(0, weight=1)
        page.rowconfigure(1, weight=1)
        pad = px(22)
        self.cards = tk.Frame(page, bg=c["bg"])
        self.cards.grid(row=0, column=0, sticky="ew", padx=pad, pady=(px(16), 0))
        self.vars = {k: tk.StringVar() for k in ("q_title", "q_body", "i_title", "i_body", "d_title", "d_body", "c_title", "c_body")}
        self.card_widgets = []
        for key, head, icon in (("q", "CURRENT QUOTATION", "workspace"), ("i", "PRODUCT IDENTIFICATION", "search"), ("d", "YOUR LOCAL DATA", "data"), ("c", "CUSTOMERS", "customers")):
            card = W.Card(self.cards, radius=12, pad=14)
            b = card.body
            row = tk.Frame(b, bg=c["surface"])
            row.pack(fill="x")
            tk.Label(row, text=head, bg=c["surface"], fg=c["muted"], font=(gui_theme.FONT, 8, "bold")).pack(side="left")
            ttk.Label(b, textvariable=self.vars[key + "_title"], style="CardMetric.TLabel").pack(anchor="w", pady=(px(4), px(2)))
            ttk.Label(b, textvariable=self.vars[key + "_body"], style="Card.TLabel", wraplength=px(250), justify="left").pack(anchor="w")
            self.card_widgets.append(card)
        lower = tk.Frame(page, bg=c["bg"])
        lower.grid(row=1, column=0, sticky="nsew", padx=pad, pady=(px(14), px(8)))
        lower.columnconfigure(0, weight=2, uniform="d")
        lower.columnconfigure(1, weight=3, uniform="d")
        lower.rowconfigure(0, weight=1)
        left = tk.Frame(lower, bg=c["bg"])
        left.grid(row=0, column=0, sticky="nsew", padx=(0, px(12)))
        left.columnconfigure(0, weight=1)
        tk.Label(left, text="Start", bg=c["bg"], fg=c["text"], font=gui_theme.font("h2", True)).grid(row=0, column=0, sticky="w", pady=(0, px(8)))
        for i, (icon, title, sub, fn) in enumerate((
                ("import", "Import an RFQ file", "Word, PDF, Excel, e-mail, CSV, text or a scan", editor.import_rfq),
                ("paste", "Paste an e-mail enquiry", "Copy the customer's message and paste it", editor.paste_rfq),
                ("sample", "Try the sample enquiry", "Gilson F171703 and Thermo Scientific 368632", editor.sample_rfq),
                ("customers", "Manage customers", "Add, edit, search, archive or import a customer list", editor.show_customers),
                ("open", "Open a saved quotation", "Continue where you stopped", editor.open))):
            self.tile(left, i + 1, icon, title, sub, fn)
        right = W.Card(lower, radius=12, pad=14)
        right.grid(row=0, column=1, sticky="nsew")
        rb = right.body
        tk.Label(rb, text="Recent quotations", bg=c["surface"], fg=c["text"], font=gui_theme.font("h3", True)).pack(anchor="w", pady=(0, px(8)))
        self.recent = ttk.Treeview(rb, columns=("customer", "number", "lines", "state", "saved"), show="headings", height=6, selectmode="browse")
        for k, label, w in (("customer", "Customer", 200), ("number", "Quotation", 110), ("lines", "Lines", 50), ("state", "State", 90), ("saved", "Saved", 130)):
            self.recent.heading(k, text=label, anchor="w")
            self.recent.column(k, width=px(w), anchor="w", stretch=k == "customer")
        self.recent.pack(fill="both", expand=True)
        self.recent.bind("<Double-1>", self.open_recent)
        self.recent_empty = tk.Label(self.recent, text="No saved quotations yet.\nQuotations you save appear here.", bg=c["surface"], fg=c["muted"], font=gui_theme.font("body"), justify="center")
        tk.Label(rb, text="Double-click to open. Jobs live in your data folder (kept on upgrade and uninstall).", bg=c["surface"], fg=c["muted"],
                 font=gui_theme.font("small")).pack(anchor="w", pady=(px(8), 0))
        self.recent_files = {}
        steps = tk.Frame(page, bg=c["bg"])
        steps.grid(row=2, column=0, sticky="ew", padx=pad, pady=(0, px(12)))
        tk.Label(steps, text="1  Import the enquiry    ›    2  Lines are extracted and checked against your stock and sales    ›    3  Review, accept or type prices    ›    "
                             "4  Release checks and approval    ›    5  Export the MILAB quotation", bg=c["bg"], fg=c["muted"], font=gui_theme.font("small"), wraplength=px(1000),
                 justify="left").pack(anchor="w")
        self.cols = 0
        self.steps = steps
        page.bind("<Configure>", self.reflow)
        W._register(self)

    def winfo_exists(self):
        return self.page.winfo_exists()

    def restyle(self):
        c = colors()
        self.page.configure(bg=c["bg"])
        for f in (self.cards, self.steps):
            f.configure(bg=c["bg"])
        for w in self.page.winfo_children():
            if isinstance(w, tk.Frame) and not isinstance(w, W.Card):
                w.configure(bg=c["bg"])
        self._retint(self.page)

    def _retint(self, w):
        c = colors()
        for ch in w.winfo_children():
            if isinstance(ch, W.Card) or isinstance(ch, W.RoundButton):
                continue
            if isinstance(ch, tk.Label) and ch.cget("bg") not in (c["surface"], c["bg"]):
                pass
            self._retint(ch)

    def tile(self, parent, row, icon, title, sub, command):
        c = colors()
        card = W.Card(parent, radius=12, pad=11, padx=14, shadow=True)
        card.grid(row=row, column=0, sticky="ew", pady=(0, px(8)))
        b = card.body
        img = gui_icons.icon(icon, c["accent"] if gui_theme.mode() == "light" else c["mint"], px(22), c["surface"])
        lab = tk.Label(b, image=img, bg=c["surface"])
        lab.image = img
        lab.pack(side="left", padx=(0, px(12)))
        col = tk.Frame(b, bg=c["surface"])
        col.pack(side="left", fill="x", expand=True)
        t = tk.Label(col, text=title, bg=c["surface"], fg=c["text"], font=gui_theme.font("body", True), anchor="w")
        t.pack(anchor="w")
        u = tk.Label(col, text=sub, bg=c["surface"], fg=c["muted"], font=gui_theme.font("small"), anchor="w")
        u.pack(anchor="w")
        for w in (card, b, lab, col, t, u):
            w.bind("<Button-1>", lambda e: command(), add="+")
            w.configure(cursor="hand2")

    def reflow(self, event=None):
        width = self.page.winfo_width() / gui_theme.scale()
        cols = 4 if width >= 1000 else (2 if width >= 560 else 1)
        if cols == self.cols:
            return
        self.cols = cols
        for i in range(4):
            self.cards.columnconfigure(i, weight=1 if i < cols else 0, uniform="cards" if i < cols else "")
        for i, card in enumerate(self.card_widgets):
            card.grid(row=i // cols, column=i % cols, sticky="nsew", padx=(0 if i % cols == 0 else px(10), 0), pady=(0, px(10)))

    def refresh(self):
        job = self.ed.job
        m, items = job.get("meta", {}), job.get("items", [])
        self.vars["q_title"].set(f"{len(items)} line(s)")
        try:
            from qm.schema import migrate_job
            from qm import workflow as wf
            st = wf.effective_state(migrate_job(job))
        except Exception:
            st = "DRAFT"
        self.vars["q_body"].set(f"{m.get('customer') or 'No customer yet'}\nQuotation {m.get('number') or 'number not set'}  ·  {st}")
        counts = {}
        for it in items:
            s = (it.get("identification") or {}).get("status", "not checked")
            counts[s] = counts.get(s, 0) + 1
        ver = counts.get("VERIFIED", 0)
        self.vars["i_title"].set(f"{ver}/{len(items)} verified" if items else "-")
        self.vars["i_body"].set(" · ".join(f"{n} {k.lower()}" for k, n in sorted(counts.items())) if items else
                                "Import an enquiry: each line is checked against your stock, sales and quotation history.")
        d = data_status()
        self.vars["d_title"].set(f"{d['stock']:,} stock items" if d["stock"] else "No stock list yet")
        self.vars["d_body"].set((f"Stock snapshot as of {d['asof']}\n" if d["asof"] else "Import a stock list in Data Center to enable stock checks.\n")
                                + f"{d['invoices']:,} invoice lines · {d['quotes']:,} quotation lines")
        cust = customer_counts()
        self.vars["c_title"].set(f"{cust['active']:,} customer(s)" if cust["active"] else "No customers yet")
        self.vars["c_body"].set("Choose a customer once; QuoteMaster fills the address and suggests the concerned person." if cust["active"]
                                else "Add your first customer or import a list. Only the name is required.")
        self.recent.delete(*self.recent.get_children())
        self.recent_files = {}
        for i, r in enumerate(recent_jobs()):
            self.recent.insert("", "end", iid=str(i), values=(r["customer"], r["number"], r["lines"], r["state"], r["saved"]))
            self.recent_files[str(i)] = r["path"]
        if self.recent_files:
            self.recent_empty.place_forget()
        else:
            self.recent_empty.configure(bg=colors()["surface"], fg=colors()["muted"])
            self.recent_empty.place(relx=0.5, rely=0.42, anchor="center")
        self.reflow()

    def open_recent(self, _=None):
        sel = self.recent.selection()
        if not sel:
            return
        f = self.recent_files.get(sel[0])
        if f and self.ed.replace_ok():
            try:
                from quotemaster import read_json
                self.ed.load(read_json(f), Path(f).name)
                self.ed.show_workspace()
            except Exception as exc:
                from tkinter import messagebox
                messagebox.showerror("Could not open job", str(exc))
