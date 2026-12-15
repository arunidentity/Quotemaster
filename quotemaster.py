"""QuoteMaster V2 launcher. Keeps the V1.1 entry point (`python quotemaster.py` opens the desktop editor) and the
V1.1 CLI (`--generate JOB --out DOCX [--pdf]`); adds gate-aware export and data/maintenance commands."""
import argparse
import json
import os
import sys
from pathlib import Path

from qm import paths
from qm.legacy_v11 import HERE, number, parse_rfq, read_json, blank, META, FIELDS, MULTI, render, validation, export_pdf, calculate  # noqa: F401  (V1.1 API kept for editor/rfq_import)


def smoke(out):
    """Packaging smoke test (works from source and from the frozen exe). Uses a private temp data folder."""
    import tempfile, traceback
    lines, ok = [], True
    def step(name, fn):
        nonlocal ok
        try:
            lines.append(f"PASS {name}: {fn()}")
        except Exception:
            ok = False
            lines.append(f"FAIL {name}\n{traceback.format_exc()}")
    root = paths.app_root()
    tmp = tempfile.mkdtemp(prefix="qm-smoke-")
    import os
    os.environ["QUOTEMASTER_HOME"] = tmp
    def resources():
        need = ["MILAB Layout.docx", "assets/milab_family_b_base.docx", "migrations/001_core.sql", "migrations/002_learning.sql", "migrations/003_datahub.sql",
                "migrations/006_library.sql", "migrations/007_opportunities.sql", "Export PDF.ps1", "Read RFQ in Word.ps1", "VERSION", "fixtures/synthetic_previous.json"]
        miss = [n for n in need if not (root / n).exists()]
        if miss:
            raise RuntimeError("missing bundled resources: %s" % miss)
        return f"{len(need)} resources under {root}"
    def database():
        from qm import maintenance
        st = maintenance.startup()
        if not st["ok"] or st["version"] != 10:
            raise RuntimeError(str(st))
        b = maintenance.backup_now("smoke")
        if not b or not maintenance.integrity(b)[0]:
            raise RuntimeError("backup failed")
        return f"schema v{st['version']}, backup verified"
    def document():
        import zipfile, re
        from qm.export import export_job
        from qm.calc import compute
        job = read_json(root / "fixtures" / "synthetic_previous.json")
        out_docx = Path(tmp) / "synthetic.docx"
        res = export_job(job, out_docx, report_dir=paths.reports_dir())
        from qm.schema import migrate_job
        tot = str(compute(migrate_job(job))["main"]["total"])
        xml = zipfile.ZipFile(out_docx).read("word/document.xml").decode("utf-8")
        if "719.25" not in xml:
            raise RuntimeError("expected total 719.25 not found in generated DOCX")
        return f"DOCX built ({res['state']}), total {tot}"
    def converters_():
        from qm import converters
        return converters.detect()["summary"]
    def datahub():
        from datetime import date
        from qm import datacenter, finance, recommend, priceintel, crosswalk, specs, newjob, db as qdb
        c = qdb.connect(paths.db_path())
        qdb.migrate(c)
        r = recommend.recommend(c, {"title": "LDPE wash bottles, 500 mL", "rfq_title": "LDPE wash bottles, 500 mL", "rfq_uom": "pcs", "rfq_qty": "30"})
        if r["candidates"]:
            raise RuntimeError("an empty database must not produce stock candidates")
        if "LDPE" not in specs.extract("LDPE wash bottles, 500 mL")["materials"]:
            raise RuntimeError("spec parser failed")
        j = newjob.fresh_job_from_rfq([{"id": "1", "title": "x", "uom": "pcs", "qty": "1"}], "SMOKE", today=date(2026, 1, 1))
        if j["meta"]["number"] or len(datacenter.PROFILES) < 10:
            raise RuntimeError("fresh job / profiles")
        return f"{len(datacenter.PROFILES)} import profiles, spec-first recommender, fresh-job builder"
    def rfq_engine():
        import rfq_import
        want = [("1", "Gilson", "F171703", "10", "Nos"), ("2", "Thermo Scientific", "368632", "10", "Nos")]
        got = []
        for ext in ("docx", "pdf"):
            _, rows, _ = rfq_import.read_file(root / "assets" / "samples" / f"Sample RFQ - Gilson and Thermo.{ext}")
            g = [(r["id"], r["rfq_make"], r["rfq_catalog"], r["rfq_qty"], r["rfq_uom"]) for r in rows]
            if g != want:
                raise RuntimeError(f"{ext}: extracted {g}")
            got.append(ext)
        return "owner enquiry extracted from " + " and ".join(got) + " (2/2 lines, all fields)"
    def ocr_():
        import rfq_import
        from qm import ocr
        exe = ocr.find_tesseract()
        if not exe:
            raise RuntimeError("OCR component (Tesseract) not found")
        _, rows, _ = rfq_import.read_file(root / "assets" / "samples" / "Sample RFQ - Gilson and Thermo (scanned).pdf")
        g = [(r["id"], r["rfq_make"], r["rfq_catalog"], r["rfq_qty"], r["rfq_uom"]) for r in rows]
        if g != [("1", "Gilson", "F171703", "10", "Nos"), ("2", "Thermo Scientific", "368632", "10", "Nos")]:
            raise RuntimeError(f"scanned sample read as {g}")
        return "scanned owner enquiry read by OCR (2/2 lines, all fields) using " + exe
    def customers_():
        import re, zipfile
        from qm import customers as cm, db as qdb
        from qm.export import export_job
        c = qdb.connect(paths.db_path())
        qdb.migrate(c)
        cid = cm.add(c, "SYNTHETIC SMOKE CUSTOMER", city="Abu Dhabi", country="UAE", address="Synthetic Road 1")
        cm.add_contact(c, cid, "Prof. Konstantin")
        cm.add_contact(c, cid, "Dr. Munazza")
        try:
            cm.add(c, "synthetic smoke customer.")
            raise RuntimeError("duplicate customer was not detected")
        except cm.DuplicateCustomer:
            pass
        if [r["id"] for r in cm.search(c, "smoke")] != [cid] or sorted(x["name"] for x in cm.contacts(c, cid)) != ["Dr. Munazza", "Prof. Konstantin"]:
            raise RuntimeError("customer search / contacts failed")
        job = read_json(root / "fixtures" / "synthetic_previous.json")
        cm.apply_to_meta(job["meta"], cm.get(c, cid))
        job["meta"]["attention"] = "Prof. Konstantin"
        out_docx = Path(tmp) / "customer.docx"
        export_job(job, out_docx, report_dir=paths.reports_dir())
        xml = re.sub(r"<[^>]+>", " ", zipfile.ZipFile(out_docx).read("word/document.xml").decode("utf-8"))
        if "SYNTHETIC SMOKE CUSTOMER" not in xml or "Attn: Prof. Konstantin" not in re.sub(r"\s+", " ", xml):
            raise RuntimeError("customer / concerned person missing from the quotation")
        return "customer master (add, duplicate check, search, 2 contacts) and Attn line in the quotation"
    def three_formats():
        import zipfile
        from qm import exports
        from qm.schema import migrate_job
        job = migrate_job(read_json(root / "fixtures" / "synthetic_previous.json"))
        job["meta"]["number"] = "MIQS00001"
        res = exports.save_formats(job, Path(tmp) / "three", report_dir=paths.reports_dir())
        if sorted(res["files"]) != ["docx", "pdf", "xlsx"]:
            raise RuntimeError("formats written: %s" % sorted(res["files"]))
        from pypdf import PdfReader
        text = " ".join(pg.extract_text() or "" for pg in PdfReader(res["files"]["pdf"]).pages)
        import openpyxl
        wb = openpyxl.load_workbook(res["files"]["xlsx"])
        formulas = [c.value for row in wb.active.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("=")]
        xml = zipfile.ZipFile(res["files"]["docx"]).read("word/document.xml").decode("utf-8")
        if "719.25" not in text or "719.25" not in xml or len(formulas) < 6 or "MIQS00001" not in text:
            raise RuntimeError("PDF/Word/Excel disagree or are incomplete (formulas=%d)" % len(formulas))
        return "PDF, Word and Excel written from one record; total 719.25 in PDF and Word; %d working Excel formulas" % len(formulas)
    def library_():
        from qm import db as qdb, library
        from qm.schema import migrate_job
        c = qdb.connect(paths.db_path())
        qdb.migrate(c)
        job = migrate_job(read_json(root / "fixtures" / "synthetic_previous.json"))
        job["meta"]["number"] = ""
        library.save_draft(c, job)
        library.set_baseline(c, "MIQS00099")
        library.finalize(c, job)
        if job["meta"]["number"] != "MIQS100" or not library.search(c, "zeta"):
            raise RuntimeError("library: %s" % job["meta"].get("number"))
        return "saved-quotation library: draft, MIQS number issued once, search"
    def approvals_():
        from qm import accounts, activity, approvals, db as qdb, finish, library, numbering
        from qm.schema import migrate_job
        c = qdb.connect()
        qdb.migrate(c)
        library.set_baseline(c, "MIQS00099")
        accounts.create_user(c, "admin", "Smoke Admin", "administrator", "SmokeAdmin1")
        adm = accounts.authenticate(c, "admin", "SmokeAdmin1")
        mgr = accounts.create_user(c, "mgr", "Smoke Manager", "manager", "SmokeManager1", acting=adm)
        co = accounts.create_user(c, "coord", "Smoke Coordinator", "coordinator", "SmokeCoord1", acting=adm)
        job = migrate_job(read_json(root / "fixtures" / "synthetic_previous.json"))
        job["meta"].update({"number": "", "customer": "SMOKE CUSTOMER"})
        approvals.submit(c, co, job)
        try:
            finish.run(c, job, Path(tmp) / "denied", actor="x", user=co)
            raise RuntimeError("a Coordinator was allowed to release")
        except accounts.PermissionDenied:
            pass
        keys = [p["key"] for p in approvals.pending(c, mgr)]
        res = approvals.approve_selected(c, mgr, keys, ack_amber=True, report_dir=paths.reports_dir())
        if not res or not res[0]["ok"] or res[0]["number"] != "MIQS100" or not numbering.verify(c)["ok"] or not activity.verify(c)["ok"]:
            raise RuntimeError("approval flow: %r" % (res,))
        return "accounts and roles, coordinator submit, manager approval, MIQS %s, audit chains verified" % res[0]["number"]
    def seed_():
        from qm import db as qdb, seed
        c = qdb.connect(paths.db_path())
        qdb.migrate(c)
        st = seed.status(c)
        if os.environ.get("QM_REQUIRE_SEED") and not st["available"]:
            raise RuntimeError("customer master is not part of this build: " + st["missing"])
        return "customer master bundled: %s (%s customers on file)" % (st["available"], st["customers"])
    for n, f in (("resources", resources), ("database", database), ("datahub", datahub), ("document", document), ("three_formats", three_formats), ("library", library_), ("approvals", approvals_),
                 ("seed", seed_), ("converters", converters_), ("rfq_engine", rfq_engine), ("ocr", ocr_), ("customers", customers_)):
        step(n, f)
    text = f"QuoteMaster {paths.version()} smoke test: {'OK' if ok else 'FAILED'}\n" + "\n".join(lines) + "\n"
    if out:
        Path(out).write_text(text, encoding="utf-8")
    else:
        print(text)
    return 0 if ok else 1


def main(argv=None):
    for stream in ("stdout", "stderr"):          # windowed (no-console) builds have no stdout/stderr
        if getattr(sys, stream) is None:
            setattr(sys, stream, open(os.devnull, "w", encoding="utf-8"))
        else:
            try:
                getattr(sys, stream).reconfigure(errors="replace")   # Windows consoles (cp1252) must not crash on non-ASCII text
            except (AttributeError, ValueError):
                pass
    ap = argparse.ArgumentParser(description="QuoteMaster V2")
    ap.add_argument("--generate", type=Path, metavar="JOB_JSON", help="generate DOCX from a job (V1.1 or V2 JSON)")
    ap.add_argument("--out", type=Path, metavar="DOCX")
    ap.add_argument("--pdf", action="store_true", help="also export PDF (Word on Windows, else LibreOffice)")
    ap.add_argument("--check", type=Path, metavar="JOB_JSON", help="print release findings and exit code 0 (GREEN/AMBER) or 2 (RED)")
    ap.add_argument("--import", dest="imp", nargs=2, metavar=("KIND", "FILE"), help="preview an import: KIND is stock|quotes|invoices (needs --db)")
    ap.add_argument("--asof", help="stock snapshot as-of date YYYY-MM-DD (required with --commit for stock)")
    ap.add_argument("--commit", action="store_true", help="write the previewed import to --db")
    ap.add_argument("--suggest", type=Path, metavar="JOB_JSON", help="print stock-first / history / price proposals for a job (needs --db)")
    ap.add_argument("--selftest", action="store_true", help="run the regression suite")
    ap.add_argument("--db", type=Path, default=None, help="SQLite database path (default: %%LOCALAPPDATA%%\\MILAB\\QuoteMaster\\quotemaster.db)")
    ap.add_argument("--version", action="store_true", help="print version and data folder")
    ap.add_argument("--smoke", type=Path, metavar="OUT_TXT", help="packaging smoke test: resources, DB migration, DOCX build; writes a result file")
    ap.add_argument("--gui-smoke", type=Path, metavar="OUT_TXT", help="open the real window briefly, then close (CI); writes a result file")
    ap.add_argument("--customer-add", metavar="NAME", help="add a customer to the Customer Master (optionally with --contact)")
    ap.add_argument("--contact", metavar="NAME", help="with --customer-add: also add this concerned person")
    ap.add_argument("--customer-list", action="store_true", help="list active customers and their contacts")
    ap.add_argument("--customer-import", type=Path, metavar="FILE", help="preview a CSV/Excel customer list (add --commit to write)")
    ap.add_argument("--install-milab-pack", type=Path, metavar="PACK", help="install the private MILAB customer and stock pack locally")
    ap.add_argument("--activate-private", type=Path, metavar="PACKAGE", help="load a MILAB private data package (.qmdata) into the local database (backup first; safe to repeat)")
    ap.add_argument("--currency", help="with --activate-private: confirm the currency of the package's reports (without it only a preview is shown)")
    ap.add_argument("--snapshot-date", action="append", metavar="FILE=YYYY-MM-DD", help="with --activate-private: confirm a snapshot report's as-of date (repeat per file)")
    ap.add_argument("--activate-wizard", action="store_true", help="open the one-click private data activation window")
    ap.add_argument("--build-private-package", type=Path, metavar="OUT", help="owner machine only: build a .qmdata package from --from-dir folders")
    ap.add_argument("--from-dir", type=Path, action="append", help="source folder for --build-private-package (repeatable)")
    ap.add_argument("--init-data", action="store_true", help="create the data folder, migrate the database and load the bundled customer master (the installer runs this)")
    ap.add_argument("--generate-all", type=Path, metavar="JOB_JSON", help="write PDF, Word and Excel quotations from a job into --out-dir")
    ap.add_argument("--out-dir", type=Path, metavar="FOLDER", help="with --generate-all")
    ap.add_argument("--backup", action="store_true", help="back up the database now")
    ap.add_argument("--restore", type=Path, metavar="BACKUP_DB", help="restore a backup (current DB saved first)")
    ap.add_argument("--migrate", action="store_true", help="apply DB migrations (takes a backup first when the DB exists)")
    ap.add_argument("--rollback-db", type=int, metavar="VERSION", help="roll the DB schema back to VERSION (backup first)")
    a = ap.parse_args(argv)
    if a.db is None:
        a.db = paths.db_path()
    if a.version:
        print(f"QuoteMaster {paths.version()}  data folder: {paths.data_dir()}")
        return 0
    if a.smoke:
        return smoke(a.smoke)
    if a.gui_smoke:
        from editor import launch
        launch(smoke_out=a.gui_smoke)
        return 0
    if a.install_milab_pack:
        from qm import maintenance, starter
        st = maintenance.startup(a.db)
        try:
            if not st["ok"]:
                raise ValueError(st["message"])
            print(json.dumps(starter.install(a.install_milab_pack, a.db)))
            return 0
        except Exception as exc:
            print(f"Could not load the MILAB data pack: {exc}", file=sys.stderr)
            return 2
    if a.activate_wizard:
        import gui_intel
        gui_intel.activation_wizard()
        return 0
    if a.activate_private or a.build_private_package:
        from qm import maintenance, privpack
        if a.build_private_package:
            files, skipped = privpack.collect_sources(a.from_dir or [])
            out = privpack.build_package(files, a.build_private_package)
            print(f"package {out} ({out.stat().st_size // 1024} KB): {len(files)} files, {len(skipped)} left out")
            return 0
        from qm import accounts, activation, db as qdb
        st = maintenance.startup(a.db)
        if not st["ok"]:
            print("FATAL:", st["message"]); return 2
        try:
            pv = activation.preview(a.activate_private)
            print(json.dumps({k: pv[k] for k in ("files", "quotation_documents", "business")}, indent=1))
            if not a.currency:
                print("PREVIEW ONLY: nothing was loaded. Re-run with --currency AED (or USD ...) and --snapshot-date FILE=YYYY-MM-DD for every snapshot above to confirm.")
                return 0
            snaps = dict(x.split("=", 1) for x in (a.snapshot_date or []))
            user = None
            c = qdb.connect(a.db or paths.db_path())
            try:
                if accounts.enabled(c):
                    import getpass
                    user = accounts.authenticate(c, input("Administrator user name: "), getpass.getpass("Password: "))
            finally:
                c.close()
            res = activation.run(a.activate_private, {"currency": a.currency, "snapshots": snaps}, user=user, live=a.db, progress=print)
        except (activation.ActivationError, accounts.PermissionDenied, accounts.AuthError) as e:
            print("NOT ACTIVATED (nothing was changed):", e, file=sys.stderr)
            return 3
        print(json.dumps(dict(res["summary"], customers_in_master=res["persisted_customers"], review_queue=res["review_queue"]), indent=1))
        bad = [x for x in res["checks"] if not x["ok"]]
        print("package checks:", "all passed" if not bad else bad)
        return 0 if not bad else 3
    if a.init_data:
        from qm import db as qdb, maintenance, seed
        st = maintenance.startup(a.db)
        if not st["ok"]:
            print("FATAL:", st["message"]); return 2
        c = qdb.connect(a.db)
        print("database schema", st["version"], "| seed:", st.get("seed"), "| customers:", seed.status(c)["customers"])
        return 0
    if a.generate_all:
        from qm import exports
        from qm.schema import migrate_job
        if not a.out_dir:
            ap.error("--out-dir is required")
        print(json.dumps(exports.save_formats(migrate_job(read_json(a.generate_all)), a.out_dir), indent=1))
        return 0
    if a.backup or a.restore:
        from qm import maintenance
        if a.backup:
            print("backup:", maintenance.backup_now("manual", a.db))
        else:
            print("previous database saved as:", maintenance.restore(a.restore, a.db))
        return 0
    if a.customer_add or a.customer_list or a.customer_import:
        from qm import customers as cm, db as qdb, maintenance
        st = maintenance.startup(a.db)
        if not st["ok"]:
            print("FATAL:", st["message"]); return 2
        c = qdb.connect(a.db)
        if a.customer_add:
            cid = cm.add(c, a.customer_add)
            if a.contact:
                cm.add_contact(c, cid, a.contact)
            print(f"added customer #{cid}: {a.customer_add}")
        elif a.customer_import:
            pv = cm.preview(c, a.customer_import)
            if not pv["ok"]:
                print("FATAL:", pv["error"]); return 2
            print(f"{pv['source']}: {pv['counts']}")
            if a.commit:
                maintenance.backup_now("pre-customer-import", a.db)
                print("imported:", cm.commit(c, pv))
            else:
                print("PREVIEW ONLY - nothing written. Re-run with --commit.")
        else:
            for r in cm.search(c):
                print(f"{r['name']}\t" + "; ".join(x["name"] for x in cm.contacts(c, r["id"])))
        return 0
    if a.selftest and paths.frozen():
        return smoke(None)
    if a.selftest:
        import unittest
        suite = unittest.defaultTestLoader.discover(str(HERE / "tests"), top_level_dir=str(HERE))
        return 0 if unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful() else 1
    if a.migrate or a.rollback_db is not None:
        from qm import db as qdb
        if not a.db:
            ap.error("--db is required")
        if a.db.exists():
            qdb.backup(qdb.connect(a.db), a.db.with_suffix(a.db.suffix + ".bak"))
        c = qdb.connect(a.db)
        v = qdb.rollback(c, a.rollback_db) if a.rollback_db is not None else qdb.migrate(c)
        print(f"database schema version: {v}")
        return 0
    if a.imp or a.suggest:
        from qm import db as qdb
        if not a.db:
            ap.error("--db is required")
        c = qdb.connect(a.db)
        qdb.migrate(c)
        if a.imp:
            from qm import importer
            kind, f = a.imp
            pv = importer.preview(kind, f, db=c)
            print(f"{pv['source']}: mapping={pv['mapping']}")
            if not pv["ok"]:
                print("FATAL:", pv["fatal"]); return 2
            print(f"rows={pv['rows_total']} valid={len(pv['valid'])} errors={len(pv['errors'])} duplicates in file={len(pv['dup_in_file'])} already in database={len(pv['dup_in_db'])}")
            for e in pv["errors"][:20]:
                print(f"  row {e['row']}: {e['reason']}")
            if a.commit:
                print("committed as batch", importer.commit(c, pv, f, a.asof))
            else:
                print("PREVIEW ONLY - nothing written. Re-run with --commit.")
            return 0
        from qm import workbench
        from qm.schema import migrate_job
        print(workbench.format_suggestions(workbench.suggest_for_job(migrate_job(read_json(a.suggest)), c)))
        return 0
    if a.check:
        from qm.gates import evaluate, traffic
        from qm.schema import migrate_job
        job = migrate_job(read_json(a.check))
        fs = evaluate(job)
        for f in fs:
            print(f"{f['severity']:5} {f['code']}: {f['message']}")
        t = traffic(fs)
        print("TRAFFIC LIGHT:", t)
        return 2 if t == "RED" else 0
    if a.generate:
        if not a.out or a.out.suffix.lower() != ".docx":
            ap.error("--out must be a .docx path")
        from qm.export import export_job
        res = export_job(read_json(a.generate), a.out, pdf=a.pdf)
        print(json.dumps(res, indent=1))
        return 0
    from editor import launch
    launch()
    return 0


if __name__ == "__main__":
    sys.exit(main())
