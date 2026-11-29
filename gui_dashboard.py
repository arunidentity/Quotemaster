"""Dashboard page (V2.3): current quotation, identification results, local data status, quick actions, recent jobs.
Read-only summaries; every action opens the same tested screens as the sidebar."""
import json
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import ttk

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
        page.columnconfigure(0, weight=1)
        page.rowconfigure(2, weight=1)
        self.cards = ttk.Frame(page)
        self.cards.grid(row=0, column=0, sticky="ew")
        self.card_widgets = []
        self.vars = {k: tk.StringVar() for k in ("q_title", "q_body", "i_title", "i_body", "d_title", "d_body")}
        for key, head in (("q", "Current quotation"), ("i", "Product identification"), ("d", "Your local data")):
            card = ttk.Frame(self.cards, style="Card.TFrame", padding=16)
            ttk.Label(card, text=head.upper(), style="CardMuted.TLabel").pack(anchor="w")
            ttk.Label(card, textvariable=self.vars[key + "_title"], style="CardMetric.TLabel").pack(anchor="w", pady=(4, 2))
            ttk.Label(card, textvariable=self.vars[key + "_body"], style="Card.TLabel", wraplength=300, justify="left").pack(anchor="w")
            self.card_widgets.append(card)
        ttk.Label(page, text="Start", style="H2.TLabel").grid(row=1, column=0, sticky="w", pady=(18, 6))
        lower = ttk.Frame(page)
        lower.grid(row=2, column=0, sticky="nsew")
        lower.columnconfigure(0, weight=2)
        lower.columnconfigure(1, weight=3)
        lower.rowconfigure(0, weight=1)
        tiles = ttk.Frame(lower)
        tiles.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        tiles.columnconfigure(0, weight=1)
        for i, (title, sub, fn) in enumerate((
                ("Import an RFQ file", "Word, PDF, Excel, e-mail (.eml), CSV or text", editor.import_rfq),
                ("Paste an e-mail enquiry", "Copy the customer's message and paste it", editor.paste_rfq),
                ("Try the sample enquiry", "Gilson F171703 and Thermo Scientific 368632", editor.sample_rfq),
                ("Open a saved quotation", "Continue where you stopped", editor.open))):
            b = ttk.Button(tiles, text=f"{title}\n{sub}", style="Tile.TButton", command=fn)
            b.grid(row=i, column=0, sticky="ew", pady=(0, 8))
        right = ttk.Frame(lower, style="Card.TFrame", padding=14)
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(1, weight=1)
        ttk.Label(right, text="Recent quotations", style="CardH3.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 8))
        self.recent = ttk.Treeview(right, columns=("customer", "number", "lines", "state", "saved"), show="headings", height=7, selectmode="browse")
        for k, label, w in (("customer", "Customer", 200), ("number", "Quotation", 110), ("lines", "Lines", 50), ("state", "State", 90), ("saved", "Saved", 130)):
            self.recent.heading(k, text=label, anchor="w")
            self.recent.column(k, width=w, anchor="w", stretch=k == "customer")
        self.recent.grid(row=1, column=0, sticky="nsew")
        self.recent.bind("<Double-1>", self.open_recent)
        ttk.Label(right, text="Double-click to open. Saved jobs live in your data folder (kept on upgrade and uninstall).",
                  style="CardMuted.TLabel").grid(row=2, column=0, sticky="w", pady=(8, 0))
        self.recent_files = {}
        ttk.Label(page, text="How QuoteMaster works: 1 import the enquiry  ·  2 every line is extracted and checked against your stock and sales history  ·  "
                             "3 you review, accept or type prices  ·  4 release checks and approval  ·  5 export the MILAB quotation",
                  style="Muted.TLabel", wraplength=1000).grid(row=3, column=0, sticky="w", pady=(12, 0))
        self.cols = 0
        page.bind("<Configure>", self.reflow)

    def reflow(self, event=None):
        width = self.page.winfo_width()
        cols = 3 if width >= 900 else (2 if width >= 640 else 1)
        if cols == self.cols:
            return
        self.cols = cols
        for i in range(3):
            self.cards.columnconfigure(i, weight=1 if i < cols else 0, uniform="cards" if i < cols else "")
        for i, card in enumerate(self.card_widgets):
            card.grid(row=i // cols, column=i % cols, sticky="nsew", padx=(0 if i % cols == 0 else 12, 0), pady=(0, 12))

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
        self.recent.delete(*self.recent.get_children())
        self.recent_files = {}
        for i, r in enumerate(recent_jobs()):
            self.recent.insert("", "end", iid=str(i), values=(r["customer"], r["number"], r["lines"], r["state"], r["saved"]))
            self.recent_files[str(i)] = r["path"]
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
