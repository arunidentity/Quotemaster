"""Stock and prices: for each RFQ line, technically checked MILAB stock, historical price evidence and an editable price.
INTERNAL screen: nothing shown here goes into the customer quotation except what you explicitly apply (code, make, price)."""
import tkinter as tk
from datetime import date
from tkinter import messagebox, simpledialog, ttk
from qm import db as qdb, paths, recommend, priceintel, crosswalk, learning
from qm import workflow as wf


class StockPrices:
    def __init__(self, parent, job, on_change, actor="operator"):
        self.job, self.on_change, self.actor = job, on_change, actor
        self.conn = qdb.connect(paths.db_path())
        qdb.migrate(self.conn)
        self.win = w = tk.Toplevel(parent)
        w.title("Stock and prices - internal (proposals only; you decide)")
        w.geometry("1180x760")
        ttk.Label(w, text="INTERNAL - cost, history and margin never appear in the customer quotation.", foreground="#9a1f1f").pack(anchor="w", padx=10, pady=(8, 0))
        top = ttk.Panedwindow(w, orient="horizontal")
        top.pack(fill="both", expand=True, padx=10, pady=6)
        left, right = ttk.Frame(top), ttk.Frame(top)
        top.add(left, weight=1)
        top.add(right, weight=4)
        self.lines = ttk.Treeview(left, columns=("n", "q", "t"), show="headings", height=12, selectmode="browse")
        for c, t, wd in (("n", "RFQ", 40), ("q", "Qty", 50), ("t", "Requirement", 200)):
            self.lines.heading(c, text=t)
            self.lines.column(c, width=wd)
        self.lines.pack(fill="both", expand=True)
        self.lines.bind("<<TreeviewSelect>>", lambda e: self.load_line())
        self.cands = ttk.Treeview(right, columns=("tier", "code", "desc", "qty"), show="headings", height=7, selectmode="browse")
        for c, t, wd in (("tier", "Result", 170), ("code", "Code", 120), ("desc", "Description", 330), ("qty", "Stock position", 330)):
            self.cands.heading(c, text=t)
            self.cands.column(c, width=wd)
        self.cands.pack(fill="x")
        self.cands.bind("<<TreeviewSelect>>", lambda e: self.load_evidence())
        self.text = tk.Text(right, height=18, wrap="word")
        self.text.pack(fill="both", expand=True, pady=6)
        bar = ttk.Frame(right)
        bar.pack(fill="x")
        ttk.Button(bar, text="Use this stock item for the quotation line", command=self.use).pack(side="left")
        ttk.Button(bar, text="Link invoice descriptions to this product...", command=self.link).pack(side="left", padx=6)
        ttk.Button(bar, text="Not suitable for this requirement", command=self.block).pack(side="left")
        pr = ttk.Frame(right)
        pr.pack(fill="x", pady=6)
        ttk.Label(pr, text="Unit price AED (your decision):").pack(side="left")
        self.price = tk.StringVar()
        ttk.Entry(pr, textvariable=self.price, width=14).pack(side="left", padx=6)
        ttk.Button(pr, text="Apply price to quotation line", command=self.apply_price).pack(side="left")
        self.state = []
        self.cur = None
        for it in job["items"]:
            self.lines.insert("", "end", iid=it["row_id"], values=(it.get("id", ""), it.get("qty", ""), it.get("title", "")))
        if job["items"]:
            self.lines.selection_set(job["items"][0]["row_id"])

    def item(self):
        s = self.lines.selection()
        return next((i for i in self.job["items"] if i["row_id"] == s[0]), None) if s else None

    def load_line(self):
        it = self.item()
        self.cands.delete(*self.cands.get_children())
        self.state = []
        if not it:
            return
        r = recommend.recommend(self.conn, it)
        self.res = r
        self.text.delete("1.0", "end")
        self.text.insert("end", r["message"] + "\n")
        self.state = r["candidates"] + r["noncompliant"]
        for i, c in enumerate(self.state):
            self.cands.insert("", "end", iid=str(i), values=(c["label"], c["code"], c["description"][:70], c["qty_text"]))
        if self.state:
            self.cands.selection_set("0")

    def cand(self):
        s = self.cands.selection()
        return self.state[int(s[0])] if s else None

    def load_evidence(self):
        c, it = self.cand(), self.item()
        if not (c and it):
            return
        ev = priceintel.collect(self.conn, it, c, customer=self.job["meta"].get("customer"), today=date.today())
        cost = priceintel.verified_cost_from(ev)
        prop = priceintel.propose_price(ev, cost)
        self.text.delete("1.0", "end")
        t = [c["label"], "Technical check: " + (", ".join("%s: requested %s but item is %s" % (k["attr"], k["requested"], k["offered"]) for k in c["technical"]["conflicts"]) or "no conflicts found; verified: " + ", ".join(str(v) for v in c["technical"]["verified"]))]
        t[-1] = ("CONFLICT - " if c["technical"]["conflicts"] else "") + t[-1]
        for u in c["technical"]["unverified"]:
            t.append("  not verifiable from the stock description: %s (requested %s)" % (u["attr"], u["requested"]))
        t += ["", priceintel.format_evidence(ev, prop)]
        self.text.insert("end", "\n".join(t))
        if prop["suggested_unit_price"] is not None:
            self.price.set("%.2f" % prop["suggested_unit_price"])
        else:
            self.price.set("")

    def use(self):
        c, it = self.cand(), self.item()
        if not (c and it):
            return
        if c["tier"] == 3 and not messagebox.askyesno("Non-compliant alternative", "This item does NOT meet the requested specification (%s).\nUse it only if the customer has agreed to an alternative. Continue?" %
                                                      ", ".join(k["attr"] for k in c["technical"]["conflicts"]), parent=self.win):
            return
        recommend.apply_candidate(self.job, it["row_id"], c, self.actor, it)
        self.on_change()
        messagebox.showinfo("Applied", "Code, make and stock reference copied to the line. The price was not touched.", parent=self.win)

    def link(self):
        c = self.cand()
        if not c:
            return
        sug = crosswalk.suggest(self.conn, c["code"], c["description"])
        if not sug:
            messagebox.showinfo("No match", "No invoice description matches this product's technical specification.", parent=self.win)
            return
        for s in sug:
            if messagebox.askyesno("Same product?", "Invoice text:\n%s\n(%d invoice lines)\n\nIs this exactly the same product, unit and pack as %s?\nYes = invoice prices become evidence for %s." % (s["text"], s["lines"], c["code"], c["code"]), parent=self.win):
                crosswalk.approve(self.conn, s["norm_key"], c["code"], self.actor, "confirmed in Stock and prices screen (self-declared)")
        self.load_evidence()

    def block(self):
        c, it = self.cand(), self.item()
        if c and it:
            why = simpledialog.askstring("Reason", "Why is %s not suitable? (kept as a suggestion for future recommendations; it only takes effect after testing and your approval)" % c["code"], parent=self.win)
            if why:
                learning.propose_candidate_block(self.conn, recommend.requirement_text(it), c["code"], why, "Stock and prices screen", self.actor)
                messagebox.showinfo("Noted", "Saved as a quarantined suggestion. It does not change recommendations until it passes the regression tests and you promote it.", parent=self.win)

    def apply_price(self):
        it = self.item()
        if not it:
            return
        v = self.price.get().strip()
        try:
            from decimal import Decimal
            if Decimal(v) <= 0:
                raise ValueError
        except Exception:
            messagebox.showerror("Price", "Enter a positive unit price in AED.", parent=self.win)
            return
        it["price"], it["status"] = v, "priced"
        wf.audit(self.job, self.actor, "price_entered", {"row": it["row_id"], "price": v, "source": "operator decision in Stock and prices screen (self-declared)"})
        self.on_change()
