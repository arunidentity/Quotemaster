"""Editable QuoteMaster desktop window."""
from pathlib import Path
from contextlib import contextmanager
import json
import os
import shutil
import sys
import tempfile
from subprocess import TimeoutExpired
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from qm import paths, maintenance, converters
from quotemaster import HERE, META, FIELDS, MULTI, blank, read_json, render, validation, export_pdf
from qm.schema import migrate_job, new_job
from qm.export import export_job, internal_report
from qm.gates import evaluate, traffic
from qm import workflow as wf
from tkinter import simpledialog
from rfq_import import read_file
from rfq_review import Review


class Editor:
    def __init__(self, root):
        self.root = root
        root.title("QuoteMaster v%s | MILAB" % paths.version())
        root.geometry("1080x770")
        root.minsize(920, 680)
        root.option_add("*Font", ("Segoe UI", 10))
        self.job = new_job()
        self.current = None
        self.dirty = False
        root.protocol("WM_DELETE_WINDOW", self.close)
        bar = ttk.Frame(root, padding=10)
        bar.pack(fill="x")
        for label, fn in [
            ("New", self.new), ("Open job", self.open), ("Load Technosys test", self.sample),
            ("Browse RFQ file", self.import_rfq), ("Paste from email", self.paste_rfq),
            ("Save job", self.save), ("Review checks", self.review), ("Release status", self.release), ("Stock and prices", self.stock_prices),
            ("Data Center", self.data_center), ("Finance check", self.finance_check),
            ("Export quotation", self.export), ("Backup / data", self.data_menu),
        ]:
            ttk.Button(bar, text=label, command=fn).pack(side="left", padx=3)
        self.status = tk.StringVar()
        ttk.Label(root, textvariable=self.status, padding=(12, 6)).pack(side="bottom", fill="x")
        self.tabs = ttk.Notebook(root)
        self.tabs.pack(fill="both", expand=True, padx=12, pady=(0, 8))
        meta_tab, self.item_tab, review_tab = [ttk.Frame(self.tabs, padding=12) for _ in range(3)]
        for tab, label in ((meta_tab, "Quotation details"), (self.item_tab, "Items and technical checks"),
                           (review_tab, "Quotation review notes")):
            self.tabs.add(tab, text=label)
        self.meta = self.inputs(meta_tab, META, set(), 2)
        ttk.Label(meta_tab, text="Prices are in AED. Enter VAT explicitly. Blank prices stay pending.").pack(anchor="w", pady=12)
        self.test_layout = tk.BooleanVar()
        ttk.Checkbutton(meta_tab, text="Use historical Technosys page flow", variable=self.test_layout,
                        command=self.changed).pack(anchor="w")
        self.internal = self.textbox(review_tab, height=13)
        self.internal.pack(fill="both", expand=True)
        layout = ttk.Panedwindow(self.item_tab, orient="horizontal")
        layout.pack(fill="both", expand=True)
        sidebar, edit = ttk.Frame(layout, padding=(0, 0, 6, 0)), ttk.Frame(layout, padding=(6, 0, 0, 0))
        layout.add(sidebar, weight=1)
        layout.add(edit, weight=4)
        self.tree = ttk.Treeview(sidebar, columns=("id", "qty", "title"), show="headings", selectmode="browse", height=15)
        for col, label, width in (("id", "RFQ", 48), ("qty", "Qty", 64), ("title", "Item", 154)):
            self.tree.heading(col, text=label)
            self.tree.column(col, width=width, stretch=col == "title")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.select)
        buttons = ttk.Frame(sidebar)
        buttons.pack(fill="x", pady=8)
        ttk.Button(buttons, text="Add item", command=self.add).pack(side="left")
        ttk.Button(buttons, text="Remove item", command=self.remove).pack(side="left", padx=4)
        self.fields = self.inputs(edit, FIELDS, MULTI, 2)
        ttk.Button(edit, text="Read original RFQ line", command=self.source).pack(anchor="w", pady=6)
        self.load(new_job(), "New quotation")

    def changed(self, *_):
        self.dirty = True

    def textbox(self, parent, height):
        widget = tk.Text(parent, height=height, width=25, wrap="word", undo=True)
        widget.bind("<KeyRelease>", self.changed)
        return widget

    def inputs(self, parent, labels, multi, cols):
        frame = ttk.Frame(parent)
        frame.pack(fill="x")
        widgets = {}
        for i, (key, label) in enumerate(labels.items()):
            row, col = divmod(i, cols)
            frame.columnconfigure(col, weight=1)
            field = ttk.Frame(frame, padding=(0, 0, 10, 5))
            field.grid(row=row, column=col, sticky="new")
            ttk.Label(field, text=label).pack(anchor="w")
            if key in multi:
                widgets[key] = self.textbox(field, 3)
                widgets[key].pack(fill="x")
            else:
                var = tk.StringVar()
                var.trace_add("write", self.changed)
                ttk.Entry(field, textvariable=var).pack(fill="x")
                widgets[key] = var
        return widgets

    def put(self, widget, value):
        if isinstance(widget, tk.Text):
            widget.delete("1.0", "end")
            widget.insert("1.0", value)
        else:
            widget.set(value)

    def get(self, widget):
        return (widget.get("1.0", "end-1c") if isinstance(widget, tk.Text) else widget.get()).strip()

    def commit_row(self):
        if self.current is not None:
            row = self.job["items"][self.current]
            row.update({k: self.get(w) for k, w in self.fields.items()})
            self.tree.item(str(self.current), values=(row["id"], row["qty"], row["title"]))

    def commit(self):
        self.commit_row()
        self.job["meta"].update({k: self.get(w) for k, w in self.meta.items()})
        self.job["reference_test"] = self.test_layout.get()
        self.job["review"] = self.get(self.internal)

    def fill_row(self, index):
        self.current = index
        row = self.job["items"][index] if index is not None else {}
        dirty = self.dirty
        for key, widget in self.fields.items():
            self.put(widget, row.get(key, ""))
        self.dirty = dirty

    def refill(self, index=0):
        self.tree.delete(*self.tree.get_children())
        for i, row in enumerate(self.job["items"]):
            self.tree.insert("", "end", iid=str(i), values=(row.get("id"), row.get("qty"), row.get("title")))
        if self.job["items"]:
            self.tree.selection_set(str(index))
            self.tree.see(str(index))
            self.fill_row(index)
        else:
            self.fill_row(None)

    def select(self, _):
        choice = self.tree.selection()
        if choice and int(choice[0]) != self.current:
            self.commit_row()
            self.fill_row(int(choice[0]))

    def load(self, job, status):
        if not isinstance(job.get("meta"), dict) or not isinstance(job.get("items"), list):
            raise ValueError("Choose a saved QuoteMaster job.")
        job = migrate_job(job)          # V1.1 jobs open unchanged (layout stays "v11"); new fields are added, none removed
        text_keys = set(META) | set(FIELDS)
        records = [job["meta"], *job["items"]]
        if not all(isinstance(row, dict) and all(isinstance(v, str) for k, v in row.items() if k in text_keys) for row in records):
            raise ValueError("QuoteMaster job fields must contain text.")
        self.job = job
        self.current = None
        for key, widget in self.meta.items():
            self.put(widget, job["meta"].get(key, ""))
        self.test_layout.set(bool(job.get("reference_test")))
        self.put(self.internal, job.get("review", ""))
        self.refill()
        self.status.set(status)
        self.dirty = False

    def replace_ok(self):
        return not self.dirty or messagebox.askyesno("Unsaved edits", "Discard changes to the current job?")

    def close(self):
        if self.replace_ok():
            self.root.destroy()

    def new(self):
        if self.replace_ok():
            self.load(new_job(), "New quotation")
            self.tabs.select(0)

    def open(self):
        path = filedialog.askopenfilename(filetypes=[("QuoteMaster job", "*.json")])
        if path and self.replace_ok():
            try:
                self.load(read_json(path), Path(path).name)
            except (ValueError, OSError, AttributeError) as exc:
                messagebox.showerror("Could not open job", str(exc))

    def sample(self):
        if self.replace_ok():
            f = HERE / "Technosys test.json"
            if f.exists():
                self.load(read_json(f), "Technosys historical reproduction")
            else:
                self.load(read_json(HERE / "fixtures" / "synthetic_previous.json"), "Synthetic example quotation (the private Technosys sample is not installed)")
            self.tabs.select(0)

    def import_rfq(self):
        path = filedialog.askopenfilename(filetypes=[
            ("RFQ files", ("*.docx", "*.doc", "*.docm", "*.rtf", "*.pdf", "*.txt", "*.csv", "*.tsv")),
            ("Word files", ("*.docx", "*.doc", "*.docm", "*.rtf")), ("PDF files", "*.pdf"),
            ("Text files", ("*.txt", "*.csv", "*.tsv")),
        ])
        if not path:
            return
        try:
            source, rows, skipped = read_file(path)
        except (OSError, ValueError, ParseError, KeyError, BadZipFile, TimeoutExpired) as exc:
            messagebox.showerror("Could not import RFQ", str(exc))
            return
        if not source.strip():
            messagebox.showerror("Could not import RFQ", "No readable text was found. For a scan, run OCR or enter the RFQ lines manually.")
            return
        Review(self.root, f"Review RFQ · {Path(path).name}", self.accept_rfq, source, rows, skipped)

    def paste_rfq(self):
        Review(self.root, "Paste an RFQ from email", self.accept_rfq, paste=True)

    def accept_rfq(self, rows, parent):
        """A reviewed RFQ ALWAYS starts a brand-new quotation (new customer details, no number, no old terms or item data)."""
        if not self.replace_ok():
            return False
        from gui_newquote import NewQuoteDialog
        rfq_text = "\n".join("%s|%s|%s|%s" % (r.get("id"), r.get("title"), r.get("uom"), r.get("qty")) for r in rows)

        def created(job):
            self.load(job, "New quotation from RFQ: %d lines. Choose stock, confirm prices, then export." % len(rows))
            self.dirty = True
            self.tabs.select(self.item_tab)
            try:
                parent.destroy()
            except Exception:
                pass
        NewQuoteDialog(parent, rows, created, rfq_text)
        return False

    def stock_prices(self):
        from gui_stockprice import StockPrices
        self.commit()
        if not self.job["items"]:
            messagebox.showinfo("Stock and prices", "Add or import RFQ lines first.")
            return
        self.job = migrate_job(self.job)

        def changed():
            self.refill(self.current or 0)
            self.changed()
        StockPrices(self.root, self.job, changed)

    def data_center(self):
        from gui_datacenter import DataCenter
        DataCenter(self.root)

    def finance_check(self):
        """INTERNAL reconciliation of the imported finance records (never part of a customer document)."""
        from qm import db as qdb, finance
        path = paths.db_path()
        if not path.exists():
            self.display("Finance check", "No data has been imported yet. Use Data Center first.")
            return
        conn = qdb.connect(path)
        qdb.migrate(conn)
        self.display("Finance reconciliation - INTERNAL", finance.render_markdown(finance.reconcile_all(conn)))

    def add(self):
        self.commit_row()
        self.job["items"].append({})
        self.refill(len(self.job["items"]) - 1)
        self.changed()

    def remove(self):
        if self.current is not None and messagebox.askyesno("Remove item", "Remove the selected quotation line?"):
            index = self.current
            del self.job["items"][index]
            self.refill(min(index, len(self.job["items"]) - 1))
            self.changed()

    def save(self):
        self.commit()
        path = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("QuoteMaster job", "*.json")], initialdir=str(paths.data_dir() / "jobs"))
        if path:
            try:
                Path(path).write_text(json.dumps(self.job, ensure_ascii=False, indent=2), encoding="utf-8")
            except OSError as exc:
                messagebox.showerror("Could not save job", str(exc))
                return
            self.dirty = False
            self.status.set("Saved " + Path(path).name)

    def display(self, title, contents):
        popup = tk.Toplevel(self.root)
        popup.title(title)
        popup.geometry("790x540")
        panel = ttk.Frame(popup, padding=12)
        panel.pack(fill="both", expand=True)
        text = self.textbox(panel, 20)
        scroll = ttk.Scrollbar(panel, command=text.yview)
        scroll.pack(side="right", fill="y")
        text.configure(yscrollcommand=scroll.set)
        text.pack(fill="both", expand=True)
        text.insert("1.0", contents)
        text.configure(state="disabled")

    def source(self):
        self.commit_row()
        row = self.job["items"][self.current] if self.current is not None else {}
        self.display("RFQ line", row.get("rfq_title", "") + "\n\n" + (row.get("rfq_spec") or "No original RFQ text on this line."))

    def review(self):
        self.commit()
        try:
            self.display("Internal validation", validation(self.job))
        except ValueError as exc:
            messagebox.showerror("Review quotation inputs", str(exc))

    def export(self):
        self.commit()
        path = filedialog.asksaveasfilename(defaultextension=".docx", filetypes=[("Editable Word quotation", "*.docx")])
        if not path:
            return
        file = Path(path)
        if file.resolve() == (HERE / "MILAB Layout.docx").resolve():
            messagebox.showerror("Choose another filename", "The MILAB layout file is used for future quotes.")
            return
        try:
            result = export_job(self.job, file, report_dir=paths.reports_dir())
        except (OSError, ValueError, RuntimeError) as exc:
            messagebox.showerror("Could not export quotation", str(exc))
            return
        if result["label"]:
            messagebox.showwarning("Exported as DRAFT",
                f"Release status is {result['traffic']} ({result['state']}). The Word file is marked DRAFT and is not an approved offer.\n"
                "Use Release status to see what blocks approval.")
        self.status.set("Saved Word quotation (%s). Internal validation (cost/margin) kept privately in %s" % (result["state"], paths.reports_dir()))
        if not result["label"]:                       # released quotation: remember it as QUOTED history (not a sale)
            try:
                from qm import db as qdb, crosswalk
                qc = qdb.connect(paths.db_path())
                qdb.migrate(qc)
                crosswalk.archive_quote(qc, self.job)
            except Exception:
                pass
        if messagebox.askyesno("Export PDF", "Also save a PDF?"):
            try:
                how = export_pdf(file)
                self.status.set("Saved Word and PDF (%s). Internal validation kept in the private reports folder." % how)
            except (OSError, RuntimeError) as exc:
                messagebox.showerror("PDF export", f"Word quotation and validation are saved.\n\n{exc}")

    def suggestions(self):
        """Read-only: stock-first candidates, quoted-vs-sold history and price proposals from the local database."""
        from qm import db as qdb, workbench
        self.commit()
        path = paths.db_path()
        if not path.exists():
            self.display("Stock and history", "No verified stock data and no verified sales history: no database has been imported yet.\n"
                         "Import a dated stock list with: QuoteMaster.exe --import stock FILE --asof YYYY-MM-DD --commit  (data folder: %s)" % paths.data_dir())
            return
        conn = qdb.connect(path)
        qdb.migrate(conn)
        self.display("Stock and history (proposals only - nothing is applied)", workbench.format_suggestions(workbench.suggest_for_job(migrate_job(self.job), conn)))

    def data_menu(self):
        """Backup / restore / open data folder. Restore always keeps a safety copy of the current database."""
        conv = converters.detect()["summary"]
        info = "Data folder:\n%s\n\n%s\n\nBackups kept: %d\n\nYes = back up the database now.\nNo = restore from a backup.\nCancel = close." % (
            paths.data_dir(), conv, len(maintenance.list_backups()))
        ans = messagebox.askyesnocancel("Backup and data", info)
        if ans is True:
            try:
                f = maintenance.backup_now("manual")
                messagebox.showinfo("Backup", ("Backup saved:\n%s" % f) if f else "There is no database yet, so there is nothing to back up.")
            except Exception as exc:
                messagebox.showerror("Backup failed", str(exc))
        elif ans is False:
            f = filedialog.askopenfilename(title="Choose a backup to restore", initialdir=str(paths.backups_dir()), filetypes=[("QuoteMaster backup", "*.db")])
            if f and messagebox.askyesno("Restore", "Replace the current database with this backup?\nThe current database is saved first as a pre-restore backup."):
                try:
                    safety = maintenance.restore(f)
                    messagebox.showinfo("Restored", "Database restored." + ("\nPrevious database saved as:\n%s" % safety if safety else ""))
                except Exception as exc:
                    messagebox.showerror("Restore failed", str(exc))

    def release(self):
        """Show findings; let a named approver waive/acknowledge and approve. All actions are logged in the job."""
        self.commit()
        job = self.job = migrate_job(self.job)
        findings = evaluate(job)
        w = job["workflow"]
        head = "State: %s   Light: %s\n\n" % (wf.effective_state(job), traffic(findings, w["waivers"], w["acks"]))
        self.display("Release status", head + internal_report(job, None, findings))
        red = [f for f in findings if f["severity"] == "RED"]
        if not messagebox.askyesno("Approve", "Record an approval for this quotation now?\n(RED items need a documented waiver by the right role.)"):
            return
        actor = simpledialog.askstring("Approver", "Your name (recorded in the audit log):", parent=self.root)
        role = simpledialog.askstring("Role", "Role: technical_approver or commercial_approver", parent=self.root)
        if not actor or not role:
            return
        waivers = []
        for f in red:
            if f["waivable"]:
                reason = simpledialog.askstring("Waiver", f["message"] + "\n\nReason for waiving (leave empty to refuse):", parent=self.root)
                if reason:
                    waivers.append({"key": f["key"], "reason": reason, "role": f["roles"][0]})
        try:
            wf.approve(job, actor.strip(), role.strip(), waivers=waivers, ack_all=messagebox.askyesno(
                "Acknowledge", "Acknowledge all AMBER items (unverified margin, open review notes, ...)?"))
            self.dirty = True
            self.status.set("APPROVED by %s. Save the job to keep the approval." % actor)
        except wf.GateError as exc:
            messagebox.showerror("Not approved", str(exc) + "\n\n" + "\n".join(f["message"] for f in exc.findings[:8]))


@contextmanager
def desktop_root():
    try:
        root = tk.Tk()
    except tk.TclError:
        # Tcl in the packaged Codex runtime may need its scripts outside WindowsApps.
        source = Path(sys.base_prefix) / "tcl"
        version = f"{tk.TclVersion:g}"
        libraries = {"TCL_LIBRARY": f"tcl{version}", "TK_LIBRARY": f"tk{version}"}
        if not all((source / folder).is_dir() for folder in libraries.values()):
            raise
        with tempfile.TemporaryDirectory(prefix="quotemaster-tk-", ignore_cleanup_errors=True) as local:
            previous = {key: os.environ.get(key) for key in libraries}
            try:
                for key, folder in libraries.items():
                    target = Path(local) / folder
                    shutil.copytree(source / folder, target)
                    os.environ[key] = target.as_posix()
                yield tk.Tk()
            finally:
                for key, value in previous.items():
                    if value is None:
                        os.environ.pop(key, None)
                    else:
                        os.environ[key] = value
    else:
        yield root


def _report_exception(exc_type, exc, tb):
    """Show an understandable error and write a traceback (no job content) to the logs folder."""
    try:
        exc.__traceback__ = tb
        f = maintenance.log_crash(exc)
        messagebox.showerror("QuoteMaster hit an unexpected problem",
                             "Your saved files are not affected.\n\n%s: %s\n\nA technical log was written to:\n%s" % (exc_type.__name__, exc, f))
    except Exception:
        pass


def launch(smoke_out=None):
    maintenance.import_legacy_db(HERE / "data" / "quotemaster.db")   # one-time COPY of a V2.0 source-folder database; original left in place
    st = maintenance.startup()
    with desktop_root() as root:
        root.report_callback_exception = _report_exception
        ed = Editor(root)
        if not st["ok"]:
            messagebox.showwarning("Database problem", st["message"])
        if smoke_out:                       # CI: open the real window, let it draw, close it, record the result
            def done():
                try:
                    ed.status.set("smoke")
                    from gui_datacenter import DataCenter
                    from gui_newquote import NewQuoteDialog
                    from gui_stockprice import StockPrices
                    from qm import newjob
                    for win in (DataCenter(root).win,
                                NewQuoteDialog(root, [{"id": "1", "title": "x", "uom": "pcs", "qty": "1"}], lambda j: None).win,
                                StockPrices(root, newjob.fresh_job_from_rfq([{"id": "1", "title": "x", "uom": "pcs", "qty": "1"}], "SMOKE"), lambda: None).win):
                        win.update()
                        win.destroy()
                    Path(smoke_out).write_text("GUI_SMOKE_OK\n%s\n" % st, encoding="utf-8")
                except Exception as exc:
                    Path(smoke_out).write_text("GUI_SMOKE_FAILED %r\n" % (exc,), encoding="utf-8")
                finally:
                    root.destroy()
            root.after(1500, done)
        root.mainloop()
