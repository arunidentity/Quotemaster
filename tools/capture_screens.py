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
os.environ["QUOTEMASTER_HOME"] = tempfile.mkdtemp(); os.environ["QUOTEMASTER_NO_SEED"] = "1"   # screenshots use SYNTHETIC data only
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
def s_home(): ed.show_home(); root.update()
def s_home_snap(): snap("01_home")
def s_step1():
    import rfq_import
    from qm import newjob
    ed.wizard_active = False
    ed.start_new_quote(); root.update()
    ed.rfq_page.email_box.text.insert("1.0", "Dear Sir,\nPlease quote:\nGilson F171703 - 10 nos\nThermo 368632 - 20 nos\nDelivery 30 days\nPayment 60 days\nRegards\nDr. Sam\nSynthetic University Lab")
    raw, rows, sk = rfq_import.read_file(ROOT / "tests/rfq_corpus/R001.docx")
    newjob.append_rows(ed.job, rows, source="file")
    ed.rfq_page.offer_found({"delivery": "30 days", "payment": "60 days", "concerned": "Dr. Sam"}); ed.rfq_page.refresh(); root.update()
def s_step1_snap(): snap("02_step1_enter_rfq")
def s_step2():
    ed.identify_job(ed.job); ed.job["meta"].update({"trn": "SYNTHETIC"}); ed.goto_step(2, force=True); root.update()
def s_step2_snap(): snap("03_step2_select_customer")
def s_pick():
    ed.picker.combo._after_focus_out = lambda: None      # a bare display has no window manager, so focus events would close the popup
    ed.picker.attn._after_focus_out = lambda: None
    ed.picker.combo.focus(); ed.picker.combo.var.set("syn"); ed.picker.combo.open("syn"); root.update()
def s_pick_snap(): snap("04_customer_dropdown")
def s_choose():
    ed.picker.combo.close()
    with __import__("contextlib").closing(__import__("gui_customers").open_db()) as db: row = C.search(db, "synthetic univ")[0]
    ed.picker._selected(row); ed.picker.attn.focus(); ed.picker.attn.open(""); root.update()
def s_choose_snap(): snap("05_concerned_person_suggestions")
def s_step3():
    ed.picker.attn.close(); ed.picker.attn.set("Dr. Sam"); ed.picker._attn_typed("Dr. Sam")
    for it in ed.job["items"]:
        it["price"] = "25.00"; it["status"] = "priced"
    ed.goto_step(3, force=True); ed.tree.selection_set("0"); ed.update_totals(); root.update()
def s_step3_snap(): snap("06_step3_review_quotation")
def s_step4(): ed.goto_step(4, force=True); root.update()
def s_step4_snap(): snap("07_step4_generate_and_save")
def s_saved(): ed.show_saved(); root.update()
def s_saved_snap(): snap("08_saved_quotes")
def s_cust(): ed.show_customers(); ed.customers_page.tree.selection_set(ed.customers_page.tree.get_children()[0]); root.update()
def s_cust_snap(): snap("09_customers")
def s_settings(): ed.show_settings(); root.update()
def s_settings_snap(): snap("10_settings")
def s_review():
    import rfq_import, rfq_review
    raw, rows, sk = rfq_import.read_file(ROOT / "tests/rfq_corpus/R001.docx")
    ed.rv = rfq_review.Review(root, "Check the items found", lambda r, p: False, raw, rows, sk, accept_label="Add these lines to the quotation"); root.update()
def s_review_snap(): snap("11_items_found_review")
def s_dlg():
    ed.rv.window.destroy()
    d = gui_dialogs._Dialog(root, "Customer needed", "Choose the customer (or add a new one) for this quotation.", "error", (("OK", "ok", "primary"),), 0, "ok"); ed.dlg = d
    root.update()
def s_dlg_snap():
    snap("12_message_dialog"); ed.dlg.destroy()
steps = [s_home, s_home_snap, s_step1, s_step1_snap, s_step2, s_step2_snap, s_pick, s_pick_snap, s_choose, s_choose_snap, s_step3, s_step3_snap, s_step4, s_step4_snap,
         s_saved, s_saved_snap, s_cust, s_cust_snap, s_settings, s_settings_snap, s_review, s_review_snap, s_dlg, s_dlg_snap]
root.after(800, run)
root.mainloop()
