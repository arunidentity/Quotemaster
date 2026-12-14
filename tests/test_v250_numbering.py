"""V2.5.0 Phase 1: transactional release, unique MIQS issue, concurrency, recovery, revision preservation, substitution protection, audit."""
import multiprocessing as mp
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import uuid
from copy import deepcopy
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from qm import db as qdb, exports, finish, library, numbering, release  # noqa: E402
from qm import workflow as wf  # noqa: E402
from tests.test_v240 import synthetic_job  # noqa: E402


def fresh_job(number=""):
    j = deepcopy(synthetic_job())
    j["meta"]["number"] = number
    j["library_key"] = uuid.uuid4().hex
    j.pop("provenance", None)
    return j


def _issue_worker(args):
    path, n = args
    c = qdb.connect(path)
    out = []
    for _ in range(n):
        j = fresh_job()
        library.finalize(c, j, actor="w")
        out.append(j["meta"]["number"])
    c.close()
    return out


def _same_quote_worker(args):
    path, key = args
    c = qdb.connect(path)
    j = fresh_job()
    j["library_key"] = key
    library.finalize(c, j, actor="w")
    c.close()
    return j["meta"]["number"]


class Base(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="qm-v250-"))
        self.path = self.d / "t.db"
        self.c = qdb.connect(self.path)
        qdb.migrate(self.c)
        library.set_baseline(self.c, "MIQS00099")
        self.addCleanup(self.c.close)

    def run_finish(self, job, **kw):
        kw.setdefault("actor", "Tester")
        kw.setdefault("report_dir", self.d / "r")
        return finish.run(self.c, job, kw.pop("folder", self.d / "o"), **kw)

    def ledger_events(self, **kw):
        return [e["event"] for e in numbering.history(self.c, **kw)]


class FailedApproval(Base):
    def test_failed_approval_burns_no_number_and_leaves_job_untouched(self):
        job = fresh_job()
        before = deepcopy(job)
        with mock.patch.object(release, "release", side_effect=wf.GateError("blocked")):
            with self.assertRaises(wf.GateError):
                self.run_finish(job)
        self.assertEqual(job, before)                                   # caller's job exactly as it was
        self.assertEqual(library.count(self.c), {"draft": 0, "final": 0})
        self.assertNotIn("issued", self.ledger_events())
        r = self.run_finish(job)                                        # the very next release gets the number that failed attempt would have used
        self.assertEqual(r["number"], "MIQS100")
        self.assertEqual(self.ledger_events().count("issued"), 1)

    def test_failure_inside_second_store_rolls_everything_back(self):
        job = fresh_job()
        real = library._upsert
        calls = {"n": 0}

        def boom(*a, **k):
            calls["n"] += 1
            if calls["n"] == 2:
                raise RuntimeError("disk error")
            return real(*a, **k)
        with mock.patch.object(library, "_upsert", boom):
            with self.assertRaises(RuntimeError):
                self.run_finish(job)
        self.assertEqual(library.count(self.c), {"draft": 0, "final": 0})
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM numbering_ledger WHERE event='issued'").fetchone()[0], 0)


class Uniqueness(Base):
    def test_numbers_are_sequential_and_unique_across_processes(self):
        self.c.close()
        ctx = mp.get_context("spawn")
        with ctx.Pool(6) as pool:
            res = pool.map(_issue_worker, [(str(self.path), 8)] * 6)
        nums = [n for r in res for n in r]
        self.assertEqual(len(nums), 48)
        self.assertEqual(len(set(nums)), 48)
        self.assertEqual(sorted(int(n[4:]) for n in nums), list(range(100, 148)))
        self.c = qdb.connect(self.path)
        self.assertTrue(numbering.verify(self.c)["ok"])

    def test_same_quotation_finalised_by_many_processes_gets_one_number(self):
        self.c.close()
        key = uuid.uuid4().hex
        with mp.get_context("spawn").Pool(5) as pool:
            res = pool.map(_same_quote_worker, [(str(self.path), key)] * 10)
        self.assertEqual(len(set(res)), 1)
        self.c = qdb.connect(self.path)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM quote_library").fetchone()[0], 1)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM numbering_ledger WHERE event='issued'").fetchone()[0], 1)

    def test_database_enforces_one_number_one_quotation(self):
        a, b = fresh_job(), fresh_job()
        library.finalize(self.c, a)
        with self.assertRaises(sqlite3.IntegrityError):
            with numbering.txn(self.c):
                numbering.record(self.c, "issued", a["meta"]["number"], library.key_of(b), 1, "x", {})


class SubstitutionProtection(Base):
    def test_changed_number_is_refused_and_logged(self):
        job = fresh_job()
        library.finalize(self.c, job)
        issued = job["meta"]["number"]
        job["meta"]["number"] = "MIQS55555"
        with self.assertRaises(library.NumberNotIssued):
            library.finalize(self.c, job)
        self.assertEqual(self.c.execute("SELECT number FROM quote_library").fetchone()[0], issued)
        self.assertIn("rejected", self.ledger_events())

    def test_draft_save_restores_the_issued_number(self):
        job = fresh_job()
        library.finalize(self.c, job)
        issued = job["meta"]["number"]
        job["meta"]["number"] = "MIQS99999"
        library.save_draft(self.c, job)
        self.assertEqual(job["meta"]["number"], issued)
        self.assertIn("rejected", self.ledger_events())

    def test_typed_number_needs_explicit_adoption(self):
        job = fresh_job("MIQS70001")
        with self.assertRaises(library.NumberNotIssued):
            library.finalize(self.c, job)
        library.finalize(self.c, job, actor="Arun", adopt=True)
        ev = numbering.history(self.c, number="MIQS70001")
        self.assertEqual([e["event"] for e in ev if e["event"] in ("adopted", "rejected")], ["rejected", "adopted"])

    def test_number_of_another_quotation_is_refused_even_when_adopting(self):
        a = fresh_job()
        library.finalize(self.c, a)
        b = fresh_job(a["meta"]["number"])
        with self.assertRaises(library.NumberRefused):
            library.finalize(self.c, b, adopt=True)

    def test_finish_refuses_unissued_number_and_restores_job(self):
        job = fresh_job("MIQS71234")
        before = deepcopy(job)
        with self.assertRaises(library.NumberNotIssued):
            self.run_finish(job)
        self.assertEqual(job, before)
        self.assertEqual(library.count(self.c)["final"], 0)

    def test_ledger_is_append_only(self):
        library.finalize(self.c, fresh_job())
        for sql in ("UPDATE numbering_ledger SET number='X'", "DELETE FROM numbering_ledger"):
            with self.assertRaises(sqlite3.DatabaseError):
                self.c.execute(sql)
        self.c.rollback()

    def test_tampering_with_the_ledger_is_detected(self):
        library.finalize(self.c, fresh_job())
        library.finalize(self.c, fresh_job())
        self.assertTrue(numbering.verify(self.c)["ok"])
        self.c.execute("DROP TRIGGER nl_no_update")                        # an attacker with raw database access
        self.c.execute("UPDATE numbering_ledger SET number='MIQS1' WHERE event='issued' AND id=(SELECT MIN(id) FROM numbering_ledger WHERE event='issued')")
        self.c.commit()
        self.assertFalse(numbering.verify(self.c)["ok"])


class RevisionsAndReExport(Base):
    def test_reexport_keeps_number_and_revision_and_is_logged(self):
        job = fresh_job()
        r1 = self.run_finish(job)
        rev = job.get("revision", 1)
        r2 = self.run_finish(job, folder=self.d / "o2")
        self.assertEqual((r1["number"], r2["number"]), ("MIQS100", "MIQS100"))
        self.assertEqual(job.get("revision", 1), rev)
        self.assertEqual(library.count(self.c)["final"], 1)
        ev = self.ledger_events(number="MIQS100")
        self.assertEqual(ev.count("issued"), 1)
        self.assertEqual(ev.count("reexport"), 1)
        self.assertEqual(ev.count("export_done"), 2)

    def test_edit_after_release_creates_revision_two_with_same_number_and_archives_one(self):
        job = fresh_job()
        self.run_finish(job)
        job["meta"]["footer"] = "EDITED AFTER RELEASE"
        self.assertEqual(wf.effective_state(job), "DRAFT")              # approval no longer valid
        library.save_draft(self.c, job)
        self.assertEqual(job["revision"], 2)
        r = self.run_finish(job)
        self.assertEqual((r["number"], job["revision"]), ("MIQS100", 2))
        self.assertEqual([x["revision"] for x in library.revisions(self.c, library.key_of(job))], [1])

    def test_edit_then_release_without_autosave_still_archives_the_old_version(self):
        job = fresh_job()
        self.run_finish(job)
        job["meta"]["footer"] = "EDITED, NEVER AUTOSAVED"
        r = self.run_finish(job)
        self.assertEqual((r["number"], job["revision"]), ("MIQS100", 2))
        self.assertEqual([x["revision"] for x in library.revisions(self.c, library.key_of(job))], [1])
        self.assertEqual(self.ledger_events(number="MIQS100").count("issued"), 1)


class InterruptedExport(Base):
    def test_export_error_leaves_number_and_marks_failed_then_resume_completes_it(self):
        job = fresh_job()
        with mock.patch.object(exports, "save_formats", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.run_finish(job)
        self.assertEqual(job["meta"]["number"], "MIQS100")              # released: number is kept
        pend = library.pending_exports(self.c)
        self.assertEqual([(p["number"], p["export_state"]) for p in pend], [("MIQS100", "failed")])
        r = finish.resume_export(self.c, library.key_of(job), self.d / "o", report_dir=self.d / "r")
        self.assertEqual(r["number"], "MIQS100")
        self.assertEqual(len(r["files"]), 3)
        self.assertEqual(library.pending_exports(self.c), [])
        self.assertEqual(self.ledger_events(number="MIQS100").count("issued"), 1)

    def test_process_killed_mid_export_is_recovered_on_restart(self):
        script = (
            "import os,sys,json\nsys.path.insert(0,sys.argv[1])\n"
            "from pathlib import Path\nfrom unittest import mock\n"
            "from qm import db as qdb, exports, finish\nfrom tests.test_v250_numbering import fresh_job\n"
            "c=qdb.connect(sys.argv[2]); j=fresh_job()\n"
            "json.dump(j['library_key'], open(sys.argv[3],'w'))\n"
            "def die(*a,**k): os._exit(9)\n"
            "with mock.patch.object(exports,'save_formats',die):\n"
            "    finish.run(c,j,Path(sys.argv[4]),actor='T',report_dir=Path(sys.argv[5]))\n")
        keyfile = self.d / "key.json"
        self.c.close()
        p = subprocess.run([sys.executable, "-I", "-c", script, str(ROOT), str(self.path), str(keyfile), str(self.d / "o"), str(self.d / "r")],
                           capture_output=True, text=True, cwd=str(ROOT), env={**os.environ, "PYTHONPATH": str(ROOT)})
        self.assertEqual(p.returncode, 9, p.stderr)
        import json
        key = json.loads(keyfile.read_text())
        self.c = qdb.connect(self.path)                                  # "restart"
        rec = finish.recover(self.c)
        self.assertEqual([(x["number"], x["export_state"]) for x in rec["pending_exports"]], [("MIQS100", "pending")])
        self.assertTrue(rec["ledger"]["ok"])
        r = finish.resume_export(self.c, key, self.d / "o", report_dir=self.d / "r")
        self.assertEqual(r["number"], "MIQS100")
        self.assertEqual(finish.recover(self.c)["pending_exports"], [])
        nxt = fresh_job()
        library.finalize(self.c, nxt)
        self.assertEqual(nxt["meta"]["number"], "MIQS101")               # no number reused, none skipped

    def test_failed_build_never_leaves_partial_or_staging_files(self):
        job = fresh_job()
        out = self.d / "o"
        self.run_finish(job)
        good = {p.name: p.read_bytes() for p in out.iterdir()}
        from qm import pdfdoc
        with mock.patch.object(pdfdoc, "build", side_effect=RuntimeError("crash while writing PDF")):
            with self.assertRaises(RuntimeError):
                self.run_finish(job)
        after = {p.name: p.read_bytes() for p in out.iterdir()}
        self.assertEqual(good, after)                                     # earlier good files untouched, no .qm-stage-* left
        self.assertFalse([n for n in after if n.startswith(".qm-stage")])


class LegacyAndAudit(Base):
    def test_numbers_that_predate_the_ledger_are_registered_and_never_reissued(self):
        old = fresh_job("MIQS62000")
        library._upsert(self.c, old, "final", source="folder import")     # as an old database / folder import would have stored it
        self.c.commit()
        rec = finish.recover(self.c)
        self.assertEqual(rec["legacy_numbers_registered"], 1)
        self.assertEqual(numbering.number_for_key(self.c, library.key_of(old)), "MIQS62000")
        new = fresh_job()
        library.finalize(self.c, new)
        self.assertEqual(new["meta"]["number"], "MIQS62001")
        self.assertEqual(finish.recover(self.c)["legacy_numbers_registered"], 0)  # idempotent

    def test_full_audit_trail_for_one_quotation(self):
        job = fresh_job()
        self.run_finish(job)
        ev = self.ledger_events(key=library.key_of(job))
        self.assertEqual(ev, ["issued", "released", "export_pending", "export_done"])
        h = numbering.history(self.c, number="MIQS100")
        self.assertTrue(all(e["at"] for e in h))
        self.assertEqual(h[1]["actor"], "Tester")

    def test_migration_down_and_up_again(self):
        library.finalize(self.c, fresh_job())
        self.c.commit()
        qdb.rollback(self.c, 7)
        self.assertEqual(qdb.current_version(self.c), 7)
        self.assertEqual(qdb.migrate(self.c), 10)


class TkTimers(unittest.TestCase):
    def test_no_pending_callbacks_after_window_is_destroyed(self):
        from tests.test_v231_gui import GuiCase
        outer = self

        class Inner(GuiCase):
            def runTest(self):
                ed = self.editor()
                self.assertTrue(ed._autosave_id)
                ed.page = "quote"; ed.step = 3
                ed.changed()
                self.assertTrue(ed._recalc)
                self.root.destroy()                                      # window closed without going through close()
                self.assertTrue(ed._closing)
                self.assertIsNone(ed._autosave_id)
                self.assertIsNone(ed._recalc)
        r = unittest.TextTestRunner(stream=open(os.devnull, "w")).run(Inner())
        outer.assertTrue(r.wasSuccessful(), [str(x[1]) for x in r.errors + r.failures])


if __name__ == "__main__":
    unittest.main()


class HighestNumber(Base):
    def test_sql_fast_path_agrees_with_the_regex_parser_on_odd_formats(self):
        odd = ["MIQS62889", "MIQS 70001", "miqs-70002", "MIQS70003/26/AV", "MIQS12", "X-77", "MIQS00099", "MIQS100000", "MIQS9999x", ""]
        for i, n in enumerate(odd):
            self.c.execute("INSERT INTO quote_history(quote_no, customer, quote_date) VALUES(?,?,?)", (n or None, "c", "2026-01-01")) if False else None
        c = self.c
        c.execute("CREATE TABLE IF NOT EXISTS _t(number TEXT)")
        for n in odd:
            c.execute("INSERT INTO _t VALUES(?)", (n,))
        want = max((numbering.number_value(n) or 0) for n in odd)
        self.assertEqual(numbering._max_in(c, "_t", "number"), want)
        self.assertEqual(want, 100000)


class Archive(Base):
    def test_paging_and_matching_count_over_a_large_library(self):
        with numbering.txn(self.c):
            for i in range(1200):
                j = fresh_job()
                j["meta"]["customer"] = ("Hospital " if i % 3 == 0 else "Lab ") + str(i)
                library._upsert(self.c, j, "draft")
        self.assertEqual(library.matching_count(self.c), 1200)
        self.assertEqual(library.matching_count(self.c, "hospital"), 400)
        self.assertEqual(len(library.search(self.c, "hospital", limit=500)), 400)
        page1 = library.search(self.c, "", limit=500, offset=0)
        page3 = library.search(self.c, "", limit=500, offset=1000)
        self.assertEqual((len(page1), len(page3)), (500, 200))
        self.assertFalse({r["quote_key"] for r in page1} & {r["quote_key"] for r in page3})
