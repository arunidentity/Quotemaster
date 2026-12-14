"""Manager approval dashboard (V2.5.0): waiting quotations, preview, approve several at once, return with comments, history."""
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

import gui_theme
import gui_widgets as W
from gui_theme import colors, px
from qm import accounts, approvals, exchange, library, maintenance

COLS = (("customer", "Customer", 230), ("prepared_by", "Prepared by", 140), ("submitted_at", "Submitted", 120), ("total", "Value AED", 100), ("margin", "Margin", 70), ("checks", "Checks", 190))


class ApprovalsPage(tk.Frame):
    def __init__(self, parent, ed):
        super().__init__(parent, bd=0, highlightthickness=0)
        self.ed = ed
        self.rows = []
        c = colors()
        self.columnconfigure(0, weight=3)
        self.columnconfigure(1, weight=2)
        self.rowconfigure(0, weight=1)
        left = W.Card(self, radius=12, pad=12)
        left.grid(row=0, column=0, sticky="nsew", padx=(px(22), px(8)), pady=(px(16), px(8)))
        self.title = tk.StringVar()
        tk.Label(left.body, textvariable=self.title, bg=c["surface"], fg=c["text"], font=gui_theme.font("h3", True)).pack(anchor="w", pady=(0, px(6)))
        wrap = tk.Frame(left.body, bg=c["surface"])
        wrap.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(wrap, columns=[x[0] for x in COLS], show="headings", selectmode="extended")
        for k, lab, w in COLS:
            self.tree.heading(k, text=lab, anchor="w")
            self.tree.column(k, width=px(w), stretch=(k in ("customer", "checks")), anchor="w")
        ys = ttk.Scrollbar(wrap, command=self.tree.yview)
        self.tree.configure(yscrollcommand=ys.set)
        ys.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.tag_configure("red", foreground=c["bad"])
        self.tree.tag_configure("amber", foreground=c["warn"])
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.show_preview())
        self.ack = tk.BooleanVar(value=False)
        W.CheckBox(left.body, "Also acknowledge the commercial exceptions (amber) of the selected quotations. Mandatory (red) checks can never be bypassed.", self.ack).pack(anchor="w", pady=(px(8), 0))
        right = W.Card(self, radius=12, pad=12)
        right.grid(row=0, column=1, sticky="nsew", padx=(px(8), px(22)), pady=(px(16), px(8)))
        tk.Label(right.body, text="Preview", bg=c["surface"], fg=c["text"], font=gui_theme.font("h3", True)).pack(anchor="w", pady=(0, px(6)))
        self.preview = tk.Text(right.body, wrap="word", height=10, bd=0, highlightthickness=0, bg=c["entry"], fg=c["text"], font=gui_theme.font("small"), state="disabled")
        self.preview.pack(fill="both", expand=True)
        bar = tk.Frame(self, bg=c["bg"])
        bar.grid(row=1, column=0, columnspan=2, sticky="ew", padx=px(22), pady=(0, px(14)))
        for text, icon, kind, fn in (("Approval history", "checks", "ghost", self.history), ("Import submissions", "import", "ghost", self.import_packages), ("Finish pending exports", "export", "ghost", self.finish_exports),
                                     ("Select all", "check", "ghost", self.select_all), ("Return with comments", "edit", "secondary", self.return_selected), ("Approve selected", "check", "success", self.approve)):
            W.RoundButton(bar, text, icon, kind=kind, command=fn).pack(side="right", padx=(px(8), 0))

    # ------------------------------------------------------------------ data
    def refresh(self):
        try:
            with self.ed.library_db() as db:
                self.rows = approvals.pending(db, self.ed.user)
        except accounts.PermissionDenied as exc:
            self.rows = []
            self.title.set(str(exc))
            return
        self.tree.delete(*self.tree.get_children())
        for i, r in enumerate(self.rows):
            checks = "BLOCKED: %d mandatory" % r["red"] if r["red"] else ("%d exception(s)" % r["amber"] if r["amber"] else "Clear")
            m = "n/a" if r["margin"] is None else "%.1f%%" % (r["margin"] * 100)
            self.tree.insert("", "end", iid=str(i), tags=("red",) if r["red"] else (("amber",) if r["amber"] else ()),
                             values=(r["customer"], r["prepared_by"], (r["submitted_at"] or "")[:16].replace("T", " "), r["total"], m, checks))
        self.title.set("%d quotation(s) waiting for approval" % len(self.rows))
        self.set_preview("Select a quotation to preview it. Hold Ctrl or Shift to select several.")

    def set_preview(self, text):
        self.preview.configure(state="normal")
        self.preview.delete("1.0", "end")
        self.preview.insert("1.0", text)
        self.preview.configure(state="disabled")

    def selected(self):
        return [self.rows[int(i)] for i in self.tree.selection()]

    def show_preview(self):
        s = self.selected()
        if len(s) == 1:
            try:
                with self.ed.library_db() as db:
                    self.set_preview(approvals.preview(db, self.ed.user, s[0]["key"]))
            except Exception as exc:
                self.set_preview(str(exc))
        elif len(s) > 1:
            self.set_preview("%d quotations selected.\nTotal value: AED %s" % (len(s), "{:,.2f}".format(sum(float((r["total"] or "0").replace(",", "")) for r in s))))

    def select_all(self):
        self.tree.selection_set(self.tree.get_children())

    # ------------------------------------------------------------------ actions
    def _folder(self):
        f = (maintenance.load_settings().get("save_folder") or "").strip()
        return f if f and Path(f).is_dir() else None

    def approve(self):
        s = self.selected()
        if not s:
            messagebox.showinfo("Choose quotations", "Select one or more quotations first.", parent=self.ed.root)
            return
        folder = self._folder()
        if not messagebox.askyesno("Approve", "Approve %d quotation(s)?\n\nEach one is checked again and receives its own quotation number.%s" % (len(s), ("\nThe files are saved in:\n" + folder) if folder else "\nChoose a save folder in Generate and Save to also write the files."), parent=self.ed.root):
            return
        try:
            with self.ed.library_db() as db:
                if library.next_number(db) is None:                 # first approval on this installation: the sequence needs its starting point (asked once)
                    last = simpledialog.askstring("Last quotation number", "QuoteMaster does not know your last quotation number yet.\nType the last number you used (for example MIQS62889):", parent=self.ed.root)
                    if not last:
                        return
                    library.set_baseline(db, last)
                res = approvals.approve_selected(db, self.ed.user, [r["key"] for r in s], folder=folder, ack_amber=self.ack.get())
        except (accounts.PermissionDenied, ValueError) as exc:
            messagebox.showerror("Not possible", str(exc), parent=self.ed.root)
            return
        ok = [r for r in res if r["ok"]]
        bad = [r for r in res if not r["ok"]]
        msg = "Approved %d of %d.\n" % (len(ok), len(res)) + "".join("\n  %s  %s" % (r["number"], r.get("customer", "")) for r in ok)
        if bad:
            msg += "\n\nNot approved:" + "".join("\n  %s: %s" % (r.get("customer", ""), r["reason"]) for r in bad)
        notes = [r["reason"] for r in ok if r["reason"]]
        if notes:
            msg += "\n\n" + "\n".join(notes)
        (messagebox.showinfo if not bad else messagebox.showwarning)("Approval finished", msg, parent=self.ed.root)
        self.refresh()

    def return_selected(self):
        s = self.selected()
        if len(s) != 1:
            messagebox.showinfo("Return a quotation", "Select exactly one quotation to return, and say what must be corrected.", parent=self.ed.root)
            return
        from gui_login import FormWindow

        def ok(v):
            with self.ed.library_db() as db:
                approvals.return_for_correction(db, self.ed.user, s[0]["key"], v["comment"])
            return True
        if FormWindow(self.ed.root, "Return to %s" % s[0]["prepared_by"], (("comment", "What needs to be corrected", "text", None),), ok, "Return", note="The preparer sees this comment, corrects the quotation and submits it again.").wait():
            self.refresh()

    def history(self):
        s = self.selected()
        try:
            with self.ed.library_db() as db:
                rows = approvals.audit_history(db, self.ed.user, s[0]["key"] if len(s) == 1 else None)
        except accounts.PermissionDenied as exc:
            messagebox.showerror("Not allowed", str(exc), parent=self.ed.root)
            return
        lines = ["%s  %-20s %-10s %s %s" % (r["at"][:16].replace("T", " "), r["event"], r["actor"], r["number"], ("- " + r["comment"]) if r["comment"] else "") for r in rows]
        self.ed.display("Approval history", "\n".join(lines) or "Nothing recorded yet.")

    def import_packages(self):
        f = filedialog.askdirectory(parent=self.ed.root, title="Folder that holds the submission files (.qmpkg) from other computers")
        if not f:
            return
        with self.ed.library_db() as db:
            res = exchange.import_folder(db, f)
        messagebox.showinfo("Submissions imported", "\n".join("%s: %s" % (r["file"], r["message"]) for r in res) or "No submission files found in that folder.", parent=self.ed.root)
        self.refresh()

    def finish_exports(self):
        folder = self._folder()
        if not folder:
            messagebox.showinfo("Choose a folder", "Choose the save folder in Generate and Save first.", parent=self.ed.root)
            return
        from qm import finish
        done = fail = 0
        with self.ed.library_db() as db:
            for p in library.pending_exports(db):
                try:
                    finish.resume_export(db, p["quote_key"], folder)
                    done += 1
                except Exception:
                    fail += 1
        messagebox.showinfo("Pending exports", "Finished %d; could not finish %d." % (done, fail), parent=self.ed.root)
