"""Capture screenshots of the real QuoteMaster windows with SYNTHETIC data (QA tool, not shipped).

python tools/capture_screens.py OUTDIR MODE SCALE WxH     MODE = light | dark, SCALE = 1.0 / 1.25 / 1.5 / 2.0 (Windows display scaling)
Linux: run under Xvfb ('import' from ImageMagick is used). Windows: Pillow ImageGrab. The window is clamped to the screen size."""
import os, sys, subprocess, tempfile, csv
from datetime import date
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT)); os.chdir(ROOT)
OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True); mode = sys.argv[2]; scale = float(sys.argv[3]); W, H = map(int, sys.argv[4].split("x"))
if os.name == "nt":
    try:
        import ctypes; ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
os.environ["QUOTEMASTER_HOME"] = tempfile.mkdtemp()
from qm import db as qdb, importer, paths, customers as C, maintenance
maintenance.startup()
c = qdb.connect(paths.db_path()); qdb.migrate(c)
stock = Path(tempfile.mkdtemp()) / "stock.csv"
with open(stock, "w", newline="") as f:
    w = csv.writer(f); w.writerow(["SKU","Make","Description","UOM","Pack Size","On Hand","Reserved","Available","Warehouse","Batch","Expiry","Landed Cost","Cost Currency","Cost Date"])
    w.writerow(["F171703","Gilson","SYNTHETIC Diamond tips D1000, bulk","Nos","1","40","0","","WH1","B1","","30.00","AED","2026-11-01"])
inv = Path(tempfile.mkdtemp()) / "inv.csv"
with open(inv, "w", newline="") as f:
    w = csv.writer(f); w.writerow(["Invoice No","Invoice Date","Customer","Line","Code","Product","Qty","UOM","Unit Price","Currency","Tax","Credit Note","Void"])
    w.writerow(["SYNI-900", date.today().isoformat(), "SYNTHETIC CUSTOMER", "1", "F171703", "Diamond tips", "10", "Nos", "45.00", "AED", "5%", "", ""])
for kind, fl, asof in (("stock", stock, date.today().isoformat()), ("invoices", inv, None)):
    pv = importer.preview(kind, fl, db=c); importer.commit(c, pv, fl, asof)
for n, extra in (("Synthetic University Lab", dict(code="SYN-001", address="Synthetic Road 1", city="Abu Dhabi", emirate="Abu Dhabi", country="UAE", phone="+971 0 000 0000", email="lab@example.invalid", payment_terms="30 DAYS")),
                 ("Demo Water Testing LLC", dict(city="Al Ain", emirate="Abu Dhabi", country="UAE", code="SYN-002")), ("Example Hospital Pathology", dict(city="Dubai", emirate="Dubai", country="UAE")),
                 ("Sample Research Institute", dict(city="Sharjah", emirate="Sharjah")), ("Fictional Food Lab FZE", dict(city="Ras Al Khaimah", emirate="Ras Al Khaimah"))):
    cid = C.add(c, n, **extra)
    if n.startswith("Synthetic"):
        for who in ("Prof. Konstantin", "Dr. Munazza", "Mr. Aslam", "Purchasing Department"): C.add_contact(c, cid, who)
c.close()
import tkinter as tk
import gui_theme, gui_dialogs
s = maintenance.load_settings(); s["theme"] = mode; maintenance.save_settings(s)
import editor
root = tk.Tk()
W, H = min(W, root.winfo_screenwidth()), min(H, root.winfo_screenheight() - (40 if os.name == "nt" else 0))
tag = f"{mode}_{W}x{H}_{int(scale*100)}"
root.geometry(f"{W}x{H}+0+0")
gui_theme.set_scale(root, scale)
gui_dialogs.install()
ed = editor.Editor(root)
root.geometry(f"{W}x{H}+0+0")
def snap(name):
    root.update(); root.update_idletasks()
    if os.name == "nt":
        root.lift(); root.update()
    f = OUT / f"{tag}_{name}.png"
    if os.name == "nt" or not __import__("shutil").which("import"):
        from PIL import ImageGrab
        x, y = root.winfo_rootx(), root.winfo_rooty()
        ImageGrab.grab(bbox=(x, y, x + root.winfo_width(), y + root.winfo_height())).save(f)
    else:
        subprocess.run(["import", "-window", "root", "-crop", f"{W}x{H}+0+0", str(f)])
steps = []
def run(i=0):
    if i >= len(steps): root.destroy(); return
    steps[i](); root.after(600, lambda: run(i + 1))
def s_dash(): ed.show_dashboard(); root.update()
def s_dash_snap(): snap("1_dashboard")
def s_cust(): ed.show_customers(); ed.customers_page.tree.selection_set(ed.customers_page.tree.get_children()[0]); root.update()
def s_cust_snap(): snap("2_customers")
def s_ws():
    import rfq_import
    from qm import newjob
    raw, rows, sk = rfq_import.read_file(ROOT / "tests/rfq_corpus/R001.docx")
    job = newjob.fresh_job_from_rfq(rows, "", terms={"delivery": "2-3 weeks"})
    job["meta"].update({"number": "SYN-Q-001", "trn": "SYNTHETIC"})
    ed.identify_job(job); ed.load(job, "New quotation from RFQ"); ed.show_workspace(); root.update()
def s_ws_snap(): snap("3_workspace_empty")
def s_pick():
    ed.picker.combo._after_focus_out = lambda: None      # a bare display has no window manager, so focus events would close the popup
    ed.picker.attn._after_focus_out = lambda: None
    ed.picker.combo.focus(); ed.picker.combo.var.set("syn"); ed.picker.combo.open("syn"); root.update()
def s_pick_snap(): snap("4_customer_dropdown")
def s_choose():
    ed.picker.combo.close()
    with __import__("contextlib").closing(__import__("gui_customers").open_db()) as db: row = C.search(db, "synthetic univ")[0]
    ed.picker._selected(row); ed.picker.attn.focus(); ed.picker.attn.open(""); root.update()
def s_choose_snap(): snap("5_attention_suggestions")
def s_filled():
    ed.picker.attn.close(); ed.picker.attn.set("Dr. Jarvis"); ed.picker._attn_typed("Dr. Jarvis"); ed.tree.selection_set("0"); root.update()
def s_filled_snap(): snap("6_workspace_filled")
def s_review():
    import rfq_import, rfq_review
    raw, rows, sk = rfq_import.read_file(ROOT / "tests/rfq_corpus/R001.docx")
    ed.rv = rfq_review.Review(root, "Review RFQ", lambda r, p: False, raw, rows, sk); root.update()
def s_review_snap(): snap("7_rfq_review")
def s_newq():
    ed.rv.window.destroy()
    import gui_newquote
    ed.nq = gui_newquote.NewQuoteDialog(root, [{"id": "1", "title": "x", "uom": "Nos", "qty": "1"}], lambda j: None); root.update()
def s_newq_snap(): snap("8_new_quotation_dialog")
def s_dlg():
    ed.nq.win.destroy()
    gui_dialogs.showerror  # themed dialog created non-modally for the screenshot
    d = gui_dialogs._Dialog(root, "Customer needed", "Choose the customer (or add a new one) for this quotation.", "error", (("OK", "ok", "primary"),), 0, "ok"); ed.dlg = d
    root.update()
def s_dlg_snap():
    snap("9_error_dialog"); ed.dlg.destroy()
def s_dark_toggle():
    pass
steps = [s_dash, s_dash_snap, s_cust, s_cust_snap, s_ws, s_ws_snap, s_pick, s_pick_snap, s_choose, s_choose_snap, s_filled, s_filled_snap, s_review, s_review_snap, s_newq, s_newq_snap, s_dlg, s_dlg_snap]
root.after(800, run)
root.mainloop()
