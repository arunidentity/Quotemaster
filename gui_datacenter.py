"""Data Center: import Tally and other business records into the permanent local database.
Steps on screen: choose file -> source type -> sheet -> header row -> map columns -> preview -> currency/date -> import. Every import can be rolled back."""
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from qm import datacenter as dc, db as qdb, paths, maintenance

CURRENCIES = ("", "AED", "USD", "EUR", "GBP", "INR")


class DataCenter:
    def __init__(self, parent):
        self.conn = qdb.connect(paths.db_path())
        qdb.migrate(self.conn)
        self.win = w = tk.Toplevel(parent)
        w.title("Data Center - import business records")
        w.geometry("1020x720")
        nb = ttk.Notebook(w)
        nb.pack(fill="both", expand=True, padx=10, pady=10)
        self.imp, self.hist = ttk.Frame(nb, padding=10), ttk.Frame(nb, padding=10)
        nb.add(self.imp, text="1. Import a file")
        nb.add(self.hist, text="Imported batches / rollback")
        self.path, self.rows, self.pv = None, None, None
        self.vars = {k: tk.StringVar() for k in ("file", "source", "sheet", "header", "currency", "asof", "note", "maker", "version", "effective")}
        top = ttk.Frame(self.imp)
        top.pack(fill="x")
        ttk.Button(top, text="Choose Excel / CSV file...", command=self.choose).grid(row=0, column=0, sticky="w")
        ttk.Label(top, textvariable=self.vars["file"]).grid(row=0, column=1, sticky="w", padx=8)
        ttk.Label(top, text="What is this file?").grid(row=1, column=0, sticky="w", pady=4)
        self.src = ttk.Combobox(top, textvariable=self.vars["source"], width=60, state="readonly",
                                values=["%s  [%s]" % (p.label, k) for k, p in dc.PROFILES.items()])
        self.src.grid(row=1, column=1, sticky="w", padx=8)
        self.src.bind("<<ComboboxSelected>>", lambda e: self.reload())
        ttk.Label(top, text="Worksheet").grid(row=2, column=0, sticky="w")
        self.sheet = ttk.Combobox(top, textvariable=self.vars["sheet"], width=40, state="readonly")
        self.sheet.grid(row=2, column=1, sticky="w", padx=8)
        self.sheet.bind("<<ComboboxSelected>>", lambda e: self.reload())
        ttk.Label(top, text="Heading row").grid(row=3, column=0, sticky="w", pady=4)
        hr = ttk.Frame(top)
        hr.grid(row=3, column=1, sticky="w", padx=8)
        ttk.Spinbox(hr, from_=1, to=200, width=5, textvariable=self.vars["header"], command=self.remap).pack(side="left")
        ttk.Button(hr, text="Re-detect", command=lambda: self.reload(True)).pack(side="left", padx=6)
        self.maprows = ttk.LabelFrame(self.imp, text="Which column holds what? (suggested automatically - change if wrong)", padding=6)
        self.maprows.pack(fill="x", pady=8)
        self.mapvars = {}
        bt = ttk.Frame(self.imp)
        bt.pack(fill="x")
        ttk.Button(bt, text="Preview (nothing is saved)", command=self.preview).pack(side="left")
        ttk.Button(bt, text="Remember this mapping", command=self.save_map).pack(side="left", padx=6)
        self.out = tk.Text(self.imp, height=11, wrap="word")
        self.out.pack(fill="both", expand=True, pady=6)
        fin = ttk.Frame(self.imp)
        fin.pack(fill="x")
        ttk.Label(fin, text="Currency of amounts (required)").grid(row=0, column=0, sticky="w")
        ttk.Combobox(fin, textvariable=self.vars["currency"], values=CURRENCIES, width=8, state="readonly").grid(row=0, column=1, sticky="w", padx=6)
        ttk.Label(fin, text="Report 'as of' date YYYY-MM-DD (stock/AR/PO snapshots)").grid(row=0, column=2, sticky="w", padx=10)
        ttk.Entry(fin, textvariable=self.vars["asof"], width=12).grid(row=0, column=3, sticky="w")
        ttk.Button(fin, text="Import into database", command=self.commit).grid(row=0, column=4, padx=14)
        ttk.Label(fin, text="Price list only: manufacturer / version / effective date (used when the sheet has no such column)").grid(row=1, column=0, columnspan=4, sticky="w", pady=(6, 0))
        pl = ttk.Frame(fin)
        pl.grid(row=2, column=0, columnspan=5, sticky="w")
        for key, lab, wd in (("maker", "Manufacturer", 22), ("version", "List version", 14), ("effective", "Effective date YYYY-MM-DD", 12)):
            ttk.Label(pl, text=lab).pack(side="left", padx=(0, 4))
            ttk.Entry(pl, textvariable=self.vars[key], width=wd).pack(side="left", padx=(0, 12))
        ttk.Label(self.imp, text="A backup of your database is taken automatically before every import. Rejected rows are never silently dropped.").pack(anchor="w")
        self.tree = ttk.Treeview(self.hist, columns=("id", "type", "file", "when", "asof", "ok", "rej", "status"), show="headings", height=14)
        for c, t, wd in (("id", "Batch", 50), ("type", "Type", 130), ("file", "File", 260), ("when", "Imported", 150), ("asof", "As of", 90), ("ok", "Rows", 60), ("rej", "Rejected", 70), ("status", "Status", 90)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=wd)
        self.tree.pack(fill="both", expand=True)
        hb = ttk.Frame(self.hist)
        hb.pack(fill="x", pady=6)
        ttk.Button(hb, text="Refresh", command=self.refresh).pack(side="left")
        ttk.Button(hb, text="Roll back selected batch", command=self.rollback).pack(side="left", padx=6)
        ttk.Button(hb, text="Save rejected rows of selected batch...", command=self.rejects).pack(side="left")
        self.refresh()
        import gui_activation
        gui_activation.install(self, nb)

    # ---- helpers
    def key(self):
        s = self.vars["source"].get()
        return s[s.rfind("[") + 1:-1] if "[" in s else None

    def say(self, text):
        self.out.delete("1.0", "end")
        self.out.insert("end", text)

    def choose(self):
        f = filedialog.askopenfilename(parent=self.win, filetypes=[("Excel / CSV", ("*.xlsx", "*.xlsm", "*.csv", "*.tsv")), ("All files", "*.*")])
        if not f:
            return
        self.path = Path(f)
        self.vars["file"].set(self.path.name)
        try:
            sheets = dc.list_sheets(self.path)
            names = [x["name"] for x in sheets]
        except Exception as exc:
            messagebox.showerror("Cannot read file", str(exc), parent=self.win)
            return
        self.sheet["values"] = names
        best = max(sheets, key=lambda x: x["rows"] * max(1, x["cols"]))["name"] if sheets else ""   # the data sheet, not a cover/summary sheet
        self.vars["sheet"].set(best)
        self.reload(True)

    def reload(self, redetect=False):
        if not self.path:
            return
        try:
            self.rows = dc.read_rows(self.path, self.vars["sheet"].get() or None)
        except Exception as exc:
            messagebox.showerror("Cannot read worksheet", str(exc), parent=self.win)
            return
        k = self.key()
        if not k:
            guess = dc.guess_profile(self.rows)
            if guess:
                k = guess[0]
                self.vars["source"].set("%s  [%s]" % (dc.PROFILES[k].label, k))
        if k and (redetect or not self.vars["header"].get()):
            self.vars["header"].set(str(dc.detect_header_row(self.rows, dc.PROFILES[k])))
        self.remap()

    def remap(self):
        k = self.key()
        for w in self.maprows.winfo_children():
            w.destroy()
        self.mapvars = {}
        if not (k and self.rows):
            return
        p = dc.PROFILES[k]
        if p.derived:
            self.say("This is a DERIVED report (churned / dropped customers or similar). It is not a transaction record and cannot be imported.\n" + p.notes)
            return
        hr = int(self.vars["header"].get() or 1)
        headers = [dc.as_text(c) or "" for c in (self.rows[hr - 1] if hr <= len(self.rows) else [])]
        saved = dc.load_mapping(self.conn, k, headers) or {}
        sug = saved if saved else dc.suggest_mapping(p, headers)
        opts = ["(not in this file)"] + ["%s: %s" % (dc.col_letter(i), h) for i, h in enumerate(headers) if h]
        for r, f in enumerate(p.fields):
            ttk.Label(self.maprows, text=(f.label or f.name) + (" *" if f.required else "")).grid(row=r // 3, column=(r % 3) * 2, sticky="w", padx=4, pady=1)
            var = tk.StringVar(value=opts[0])
            idx = sug.get(f.name)
            if isinstance(idx, int) and idx < len(headers) and headers[idx]:
                var.set("%s: %s" % (dc.col_letter(idx), headers[idx]))
            cb = ttk.Combobox(self.maprows, textvariable=var, values=opts, width=26, state="readonly")
            cb.grid(row=r // 3, column=(r % 3) * 2 + 1, padx=4, pady=1)
            self.mapvars[f.name] = (var, headers)

    def mapping(self):
        m = {}
        for name, (var, headers) in self.mapvars.items():
            v = var.get()
            if ":" in v and v != "(not in this file)":
                letter = v.split(":")[0]
                m[name] = _letter_index(letter)
        return m

    def preview(self):
        if not (self.path and self.key()):
            messagebox.showinfo("Choose a file", "Choose a file and say what it is first.", parent=self.win)
            return None
        k = self.key()
        self.pv = dc.preview(k, self.path, self.vars["sheet"].get() or None, int(self.vars["header"].get() or 0) or None, self.mapping() or None, self.conn, self.rows)
        self.say(dc.describe(self.pv) + self._samples())
        return self.pv

    def _samples(self):
        pv = self.pv
        if not pv or not pv.get("ok"):
            return ""
        s = "\n\nFirst rows that will be imported:\n"
        for r in pv["valid"][:6]:
            s += "  " + " | ".join("%s=%s" % (k, v) for k, v in list(r.items())[:6] if not str(k).startswith("_")) + "\n"
        if pv["errors"]:
            s += "\nFirst rejected rows (reason):\n" + "\n".join("  row %s: %s" % (e.get("row"), e.get("reason") or e.get("error")) for e in pv["errors"][:6])
        return s

    def save_map(self):
        pv = self.pv or self.preview()
        if pv and pv.get("ok"):
            dc.save_mapping(self.conn, self.key(), self.vars["sheet"].get(), pv["header_row"], self.mapping(), pv["headers"])
            messagebox.showinfo("Saved", "This mapping will be suggested next time for this type of file.", parent=self.win)

    def commit(self):
        pv = self.pv or self.preview()
        if not pv or not pv.get("ok"):
            return
        cur = self.vars["currency"].get()
        if not cur:
            messagebox.showerror("Currency needed", "Choose the currency of the amounts in this file. QuoteMaster will not assume one.", parent=self.win)
            return
        p = dc.PROFILES[self.key()]
        asof = self.vars["asof"].get().strip() or None
        if p.snapshot and not asof:
            messagebox.showerror("Date needed", "This report is a point-in-time snapshot. Enter the date it was taken (YYYY-MM-DD).", parent=self.win)
            return
        if pv["same_file_batches"] and not messagebox.askyesno("Already imported", "This file was already imported. Import it again as a new batch?", parent=self.win):
            return
        msg = "Import %d rows (%d rejected, %d Total rows excluded)?\nA backup is taken first and the import can be rolled back." % (len(pv["valid"]), len(pv["errors"]), len(pv["total_rows"]))
        if not messagebox.askyesno("Import", msg, parent=self.win):
            return
        try:
            res = dc.commit(self.conn, pv, snapshot_asof=asof, currency=cur, actor="operator", allow_reimport=bool(pv["same_file_batches"]),
                            defaults={"manufacturer": self.vars["maker"].get().strip(), "list_version": self.vars["version"].get().strip(),
                                      "effective_date": self.vars["effective"].get().strip()} if self.key() == "price_list" else None)
        except Exception as exc:
            messagebox.showerror("Import stopped - nothing was changed", str(exc), parent=self.win)
            return
        self.say("IMPORTED batch %s.\n%s" % (res, dc.describe(pv)))
        self.refresh()
        if getattr(self, "overview", None):
            self.overview.refresh()

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        for b in dc.batch_list(self.conn):
            self.tree.insert("", "end", iid=str(b["id"]), values=(b["id"], b["source_type"], b["file"], (b["imported_at"] or "")[:16], b["snapshot"] or "", b["rows_ok"], b["rows_error"], b["status"]))

    def sel(self):
        s = self.tree.selection()
        if not s:
            messagebox.showinfo("Select a batch", "Select a batch first.", parent=self.win)
            return None
        return int(s[0])

    def rollback(self):
        b = self.sel()
        if b and messagebox.askyesno("Roll back", "Remove all rows of batch %d from use? (It stays on record as rolled back.)" % b, parent=self.win):
            try:
                dc.rollback_batch(self.conn, b)
            except Exception as exc:
                messagebox.showerror("Roll back", str(exc), parent=self.win)
            self.refresh()

    def rejects(self):
        b = self.sel()
        if b:
            dest = filedialog.asksaveasfilename(parent=self.win, defaultextension=".csv", initialfile="rejected_rows_batch_%d.csv" % b)
            if dest:
                dc.export_rejects(self.conn, b, dest)


def _letter_index(letter):
    n = 0
    for ch in letter.strip().upper():
        n = n * 26 + ord(ch) - 64
    return n - 1
