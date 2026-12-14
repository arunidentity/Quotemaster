"""Step 4 of New Quote - Generate and Save (V2.4.0). One screen, four big buttons: PDF, Word, Excel or all three."""
import os
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog

import gui_theme
import gui_widgets as W
from gui_theme import colors, px
from qm import finish, library, maintenance, paths
from qm.calc import compute
from qm.money import fmt


def open_folder(folder):
    try:
        if os.name == "nt":
            os.startfile(str(folder))                        # noqa: S606 - the user's own folder
        elif sys.platform == "darwin":
            import subprocess
            subprocess.Popen(["open", str(folder)])
        else:
            import subprocess
            subprocess.Popen(["xdg-open", str(folder)])
    except Exception:
        pass


def default_folder():
    s = maintenance.load_settings()
    f = s.get("save_folder")
    if f and Path(f).is_dir():
        return Path(f)
    docs = Path.home() / "Documents"
    return (docs if docs.is_dir() else Path.home()) / "MILAB Quotations"


class GeneratePage(tk.Frame):
    def __init__(self, parent, ed):
        super().__init__(parent, bd=0, highlightthickness=0)
        self.ed = ed
        c = colors()
        self.columnconfigure(0, weight=1)
        card = W.Card(self, radius=14, pad=22)
        card.grid(row=0, column=0, sticky="new", padx=px(24), pady=px(18))
        b = card.body
        tk.Label(b, text="Your quotation is ready to save", bg=c["surface"], fg=c["text"], font=gui_theme.font("h2", True)).pack(anchor="w")
        self.summary = tk.StringVar()
        tk.Label(b, textvariable=self.summary, bg=c["surface"], fg=c["text"], font=gui_theme.font("body"), justify="left", anchor="w").pack(anchor="w", pady=(px(8), px(4)))
        self.check = tk.StringVar()
        self.check_lbl = tk.Label(b, textvariable=self.check, bg=c["surface"], fg=c["muted"], font=gui_theme.font("body"), justify="left", anchor="w", wraplength=px(820))
        self.check_lbl.pack(anchor="w", pady=(0, px(10)))
        tk.Label(b, text="SAVE INTO THIS FOLDER", bg=c["surface"], fg=c["muted"], font=(gui_theme.FONT, 8, "bold")).pack(anchor="w")
        row = tk.Frame(b, bg=c["surface"])
        row.pack(fill="x", pady=(px(2), px(14)))
        self.folder = tk.StringVar(value=str(default_folder()))
        e = W.RoundEntry(row, textvariable=self.folder)
        e.pack(side="left", fill="x", expand=True)
        W.RoundButton(row, "Choose folder", "open", kind="secondary", outer="surface", command=self.pick).pack(side="left", padx=(px(8), 0))
        grid = tk.Frame(b, bg=c["surface"])
        grid.pack(fill="x")
        for i, (text, icon, fmts, kind) in enumerate((("Save as PDF", "export", ("pdf",), "primary"), ("Save as Word", "export", ("docx",), "primary"),
                                                      ("Save as Excel", "export", ("xlsx",), "primary"), ("Save All Three", "check", ("pdf", "docx", "xlsx"), "success"))):
            grid.columnconfigure(i, weight=1, uniform="g")
            W.RoundButton(grid, text, icon, kind=kind, outer="surface", expand_x=True, command=lambda f=fmts: self.save(f)).grid(row=0, column=i, sticky="ew", padx=px(4), ipady=px(8))
        more = tk.Frame(b, bg=c["surface"])
        more.pack(fill="x", pady=(px(16), 0))
        extra = ((("Submit for approval", "release", self.submit), ("Save file for the Manager", "export", self.send_file)) if ed.user is not None and not ed.can("release") else ())
        for text, icon, fn in extra + (("Review checks", "checks", ed.review), ("Approval and waivers", "release", ed.release), ("Save a copy as a file", "save", ed.save_file)):
            W.RoundButton(more, text, icon, kind="ghost", compact=True, outer="surface", command=fn).pack(side="left", padx=(0, px(8)))
        tk.Label(b, text="The quotation number is issued only when the quotation is saved as a finished offer. Saving again keeps the same number.",
                 bg=c["surface"], fg=c["muted"], font=gui_theme.font("small")).pack(anchor="w", pady=(px(14), 0))

    def refresh(self):
        ed = self.ed
        ed.commit()
        m = ed.job["meta"]
        try:
            tot = compute(ed.job)["main"]
            money = "Total (incl. VAT): AED %s" % fmt(tot["total"])
        except Exception as exc:
            money = "Total cannot be worked out yet: %s" % exc
        self.summary.set("Customer: %s%s\nItems: %d\n%s" % (m.get("customer") or "(not chosen)", ("   Attn: " + m["attention"]) if m.get("attention") else "", len(ed.job["items"]), money))
        red, chk = finish.problems(ed.job)
        if red:
            self.check.set("Please fix before saving the finished offer:\n- " + "\n- ".join(red[:8]))
            self.check_lbl.configure(fg=colors()["bad"])
        else:
            self.check.set("Everything needed for the offer is complete.")
            self.check_lbl.configure(fg=colors()["ok"])

    def pick(self):
        f = filedialog.askdirectory(parent=self.ed.root, title="Choose the folder for the quotation files", initialdir=self.folder.get() if Path(self.folder.get()).is_dir() else str(Path.home()))
        if f:
            self.folder.set(f)

    def _actor(self):
        if self.ed.user is not None:
            return self.ed.user["display_name"], "commercial_approver"
        s = maintenance.load_settings()
        name = (s.get("approval_name") or "").strip()
        if not name:
            name = (simpledialog.askstring("Your name", "Type your name. It is recorded when the quotation is released.", parent=self.ed.root) or "").strip()
            if name:
                s["approval_name"] = name
                maintenance.save_settings(s)
        return name, s.get("approval_role") or "commercial_approver"

    def submit(self):
        """Coordinators and Sales Engineers: put the quotation in the Manager's queue. No number is used until it is approved."""
        from qm import accounts, approvals
        ed = self.ed
        ed.commit()
        ed.picker.touch_contact()
        try:
            with ed.library_db() as db:
                approvals.submit(db, ed.user, ed.job)
        except approvals.ApprovalError as exc:
            messagebox.showwarning("Not ready to submit", str(exc), parent=ed.root)
            return False
        except accounts.PermissionDenied as exc:
            messagebox.showerror("Not allowed", str(exc), parent=ed.root)
            return False
        ed.dirty = False
        ed.status.set("Submitted for approval")
        messagebox.showinfo("Submitted for approval", "The quotation is waiting for a Manager.\n\nNo quotation number is used until it is approved. If the Manager works on another computer, use \"Save file for the Manager\".", parent=ed.root)
        return True

    def send_file(self):
        """Offline / another computer: write a signed submission file for the Manager's computer (needs the pairing file from Settings)."""
        from qm import exchange
        ed = self.ed
        s = maintenance.load_settings()
        pf = s.get("pairing_file")
        if not pf or not Path(pf).is_file():
            messagebox.showinfo("Pairing file needed", "Load the pairing file your Administrator gave you: Settings > Approval on another computer.", parent=ed.root)
            return
        if not self.submit():
            return
        try:
            f = filedialog.askdirectory(parent=ed.root, title="Folder for the file (shared folder or USB drive that reaches the Manager's computer)")
            if f:
                p = exchange.export_submission(ed.job, exchange.read_pairing(pf), f)
                messagebox.showinfo("File saved", "Saved %s\nGive this file to the Manager's computer (Approvals > Import submissions)." % p.name, parent=ed.root)
        except (exchange.ExchangeError, OSError) as exc:
            messagebox.showerror("Could not save the file", str(exc), parent=ed.root)

    def save(self, formats):
        ed = self.ed
        ed.commit()
        ed.picker.touch_contact()
        draft_only = False
        if ed.user is not None and not ed.can("release"):
            ans = messagebox.askyesnocancel("Submit for approval", "You are signed in as %s. Finished quotations are released by a Manager.\n\nYes: submit for approval.\nNo: save a DRAFT copy only (no quotation number)." % ed.user["role"].replace("_", " ").title(), parent=ed.root)
            if ans is None:
                return
            if ans:
                self.submit()
                return
            draft_only = True
        folder = Path(self.folder.get().strip() or default_folder())
        actor, role = self._actor()
        if not actor:
            return
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            messagebox.showerror("Folder", "QuoteMaster cannot use that folder. Please choose another folder.", parent=ed.root)
            return
        s = maintenance.load_settings()
        s["save_folder"] = str(folder)
        maintenance.save_settings(s)
        baseline, draft = None, draft_only
        for _ in range(3):
            try:
                with ed.library_db() as db:
                    res = finish.run(db, ed.job, folder, formats, actor, role, baseline=baseline, draft_copy=draft, user=ed.user)
                break
            except finish.Blocked as exc:
                if messagebox.askyesno("Not ready yet", "This quotation is not ready to be issued:\n\n- " + "\n- ".join(exc.problems[:8]) + "\n\nNo quotation number has been used.\nSave a DRAFT copy anyway?", parent=ed.root):
                    draft = True
                    continue
                return
            except library.NeedBaseline:
                baseline = simpledialog.askstring("Last quotation number", "QuoteMaster does not know your last quotation number yet.\nType the last number you used (for example MIQS62889):", parent=ed.root)
                if not baseline:
                    return
            except (ValueError, OSError, RuntimeError) as exc:
                messagebox.showerror("Could not save", "%s" % exc, parent=ed.root)
                return
            except Exception as exc:
                messagebox.showerror("Could not save", "The quotation could not be completed.\n\n%s" % exc, parent=ed.root)
                return
        else:
            return
        ed.dirty = False
        ed.status.set("Saved %s" % (res["number"] or "DRAFT copy"))
        names = "\n".join("   " + Path(p).name for p in res["files"].values())
        msg = "%s\n\nSaved in:\n%s\n\n%s" % ("DRAFT copy saved (no quotation number used)." if res["draft"] else "Quotation %s saved." % res["number"], folder, names)
        if res["notes"]:
            msg += "\n\n" + "\n".join(res["notes"])
        if messagebox.askyesno("Saved", msg + "\n\nOpen the folder now?", parent=ed.root):
            open_folder(folder)
        self.refresh()
