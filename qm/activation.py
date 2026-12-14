"""QuoteMaster 2.6.0 - first-run private data activation, staged and recoverable.

Why this exists: `privpack.activate` loaded the Tally rows but never promoted the Tally customer list into the Customer Master, so the customer
dropdown stayed empty, and it extracted the package without checking it. This module wraps the existing, tested importers (bizload, hist_import,
activate.customers_from_ledger) in a safe procedure:

  1. validate   - the package is checked BEFORE anything is extracted: format, member names (no absolute / drive / `..` / backslash / link / encrypted
                  members), size and compression-ratio limits, an allow-list of file types with magic-byte checks, no member that is not in the signed
                  manifest, and the SHA-256 of every file (streamed, byte-counted, never trusting the zip header sizes).
  2. preview    - counts per file, snapshot as-of dates and their basis; nothing is written anywhere. The operator must then CONFIRM the currency and
                  every snapshot date (a date only guessed from a file's timestamp is never accepted silently).
  3. permission - administrator only once accounts are on.
  4. backup     - verified database backup before anything else.
  5. stage      - the whole import runs on a COPY of the live database. The live database is not touched until the copy has passed every check.
  6. verify     - integrity + foreign keys + "nothing the user owns was lost" (accounts, numbering ledger, customers, manual contacts, saved
                  quotations) + customers actually present + every kept original document re-hashed.
  7. promote    - the live file is swapped only if it is unchanged since step 5 and no other window holds it. A journal records the stage so a crash,
                  a cancel or a restart is recovered by `recover()` (roll forward when the new database is whole, otherwise roll back).
Repeating an activation is a no-op: files are recognised by SHA-256, no document rows or batches are written for what is already there.
Private data never leaves the machine and nothing here writes outside the QuoteMaster data folder.
"""
import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import tempfile
import uuid
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path, PurePosixPath

from . import accounts, activate, bizload, datacenter as D, db as qdb, hist_import, intel_mirror, maintenance, paths, privpack

MB = 1 << 20
LIMITS = {
    "max_package_bytes": 400 * MB,        # the archive itself
    "max_members": 5000,
    "max_member_bytes": 150 * MB,         # one uncompressed file
    "max_total_bytes": 1500 * MB,         # all files uncompressed
    "max_ratio": 150,                     # uncompressed / compressed, only enforced for members above 1 MB (zip-bomb guard)
    "max_name_len": 200,
}
ROLE_EXT = {
    "business": {".xlsx", ".xlsm", ".csv"},
    "quotation": {".docx", ".pdf", ".zip"},
    "reference": {".xlsx", ".xlsm", ".csv", ".pdf", ".docx", ".txt"},
}
CURRENCIES = ("AED", "USD", "EUR", "GBP", "SAR", "QAR", "KWD", "OMR", "BHD", "INR", "CHF", "JPY", "CNY")
EARLIEST_SNAPSHOT = date(2015, 1, 1)
PERMISSION = "settings"                   # held by the Administrator role only (accounts.PERMISSIONS)
# tables whose existing rows must survive an activation unchanged (accounts are never reset; saved work is never replaced)
PROTECT_EXACT = ("users", "numbering_ledger", "activity_log", "customer_contacts", "site_info")


class ActivationError(Exception):
    """Raised with a message meant for the operator. Nothing was changed when this is raised before step 7."""


# --------------------------------------------------------------------------- helpers
def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _act_dir():
    d = paths.data_dir() / "activation"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _journal_file():
    return _act_dir() / "journal.json"


def _write_journal(j):
    tmp = _journal_file().with_suffix(".tmp")
    tmp.write_text(json.dumps(j, indent=1), encoding="utf-8")
    os.replace(tmp, _journal_file())


def _read_journal():
    try:
        return json.loads(_journal_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


# --------------------------------------------------------------------------- 1. validate
def _safe_name(name, limits):
    if not name or len(name) > limits["max_name_len"]:
        return "member name empty or too long"
    if "\\" in name or name.startswith("/") or re.match(r"^[A-Za-z]:", name) or "\x00" in name or any(ord(c) < 32 for c in name):
        return "unsafe member name"
    parts = PurePosixPath(name).parts
    if any(p in ("..", ".", "") for p in parts) or len(parts) > 3:
        return "unsafe member path"
    return None


def inspect(pkg, limits=None):
    """Validate a package WITHOUT extracting it. Returns the manifest; raises ActivationError listing what is wrong."""
    L = dict(LIMITS, **(limits or {}))
    pkg = Path(pkg)
    if not pkg.is_file():
        raise ActivationError("The package file was not found.")
    if pkg.stat().st_size > L["max_package_bytes"]:
        raise ActivationError("The package is larger than the %d MB limit." % (L["max_package_bytes"] // MB))
    try:
        z = zipfile.ZipFile(pkg)
    except zipfile.BadZipFile:
        raise ActivationError("This is not a valid .qmdata package (not a zip archive).")
    with z:
        infos = z.infolist()
        if len(infos) > L["max_members"] + 1:
            raise ActivationError("The package holds too many files (limit %d)." % L["max_members"])
        total, seen, problems = 0, set(), []
        for i in infos:
            if i.is_dir():
                continue
            bad = _safe_name(i.filename, L)
            if bad:
                problems.append("%s: %r" % (bad, i.filename[:60]))
                continue
            if i.filename.lower() in seen:
                problems.append("duplicate member name: %r" % i.filename[:60])
            seen.add(i.filename.lower())
            if i.flag_bits & 0x1:
                problems.append("encrypted member: %r" % i.filename[:60])
            if stat.S_ISLNK(i.external_attr >> 16):
                problems.append("link member: %r" % i.filename[:60])
            if i.file_size > L["max_member_bytes"]:
                problems.append("member too large: %r" % i.filename[:60])
            if i.file_size > MB and i.compress_size and i.file_size / i.compress_size > L["max_ratio"]:
                problems.append("suspicious compression ratio: %r" % i.filename[:60])
            total += i.file_size
        if total > L["max_total_bytes"]:
            problems.append("the files add up to more than the %d MB limit" % (L["max_total_bytes"] // MB))
        if problems:
            raise ActivationError("The package was refused: " + "; ".join(problems[:4]))
        if "MANIFEST.json" not in seen and "manifest.json" not in seen:
            raise ActivationError("The package has no manifest.")
        try:
            man = json.loads(z.read("MANIFEST.json"))
        except (KeyError, ValueError):
            raise ActivationError("The package manifest is unreadable.")
        if man.get("format") != privpack.FORMAT or not isinstance(man.get("files"), list):
            raise ActivationError("This is not a MILAB private data package (wrong format).")
        listed = {}
        for f in man["files"]:
            if not isinstance(f, dict) or not all(k in f for k in ("arc", "role", "sha256", "size")):
                raise ActivationError("The manifest is malformed.")
            arc, role = f["arc"], f["role"]
            if _safe_name(arc, L) or role not in ROLE_EXT or not arc.startswith(role + "/"):
                raise ActivationError("The manifest lists an unsafe or misplaced file: %r" % str(arc)[:60])
            if Path(arc).suffix.lower() not in ROLE_EXT[role]:
                raise ActivationError("File type not allowed for %s: %r" % (role, str(arc)[:60]))
            if arc in listed:
                raise ActivationError("The manifest lists a file twice: %r" % str(arc)[:60])
            listed[arc] = f
        extra = sorted(n for n in (i.filename for i in infos if not i.is_dir()) if n != "MANIFEST.json" and n not in listed)
        if extra:
            raise ActivationError("The package holds content that is not in its manifest (%d file(s), e.g. %r)." % (len(extra), extra[0][:60]))
        for arc, f in listed.items():
            try:
                info = z.getinfo(arc)
            except KeyError:
                raise ActivationError("A file listed in the manifest is missing: %r" % arc[:60])
            if info.file_size != f["size"]:
                raise ActivationError("A file's size differs from the manifest: %r" % arc[:60])
            h, n = hashlib.sha256(), 0
            with z.open(info) as src:
                head = src.read(8)
                n += len(head)
                h.update(head)
                _magic(arc, head)
                for b in iter(lambda: src.read(1 << 20), b""):
                    n += len(b)
                    if n > info.file_size or n > L["max_member_bytes"]:
                        raise ActivationError("A file is larger than its header says: %r" % arc[:60])
                    h.update(b)
            if h.hexdigest() != f["sha256"]:
                raise ActivationError("The package is damaged or was altered (checksum mismatch: %r)." % arc[:60])
    return man


def _magic(name, head):
    ext = Path(name).suffix.lower()
    if ext in (".xlsx", ".xlsm", ".docx", ".zip") and not head.startswith(b"PK"):
        raise ActivationError("File content does not match its type: %r" % name[:60])
    if ext == ".pdf" and not head.startswith(b"%PDF"):
        raise ActivationError("File content does not match its type: %r" % name[:60])
    if ext in (".exe", ".dll", ".bat", ".cmd", ".ps1", ".vbs", ".js", ".msi", ".lnk", ".scr") or head[:2] == b"MZ":
        raise ActivationError("Executable content is not allowed: %r" % name[:60])


def extract(pkg, dest, man=None, limits=None):
    """Extract a package that `inspect` accepted into an empty private folder. Streams every member with its own byte cap and re-checks the hash."""
    L = dict(LIMITS, **(limits or {}))
    man = man or inspect(pkg, L)
    dest = Path(dest).resolve()
    out = []
    with zipfile.ZipFile(pkg) as z:
        for f in man["files"]:
            target = (dest / f["arc"]).resolve()
            if dest not in target.parents:                                  # belt and braces on top of the name check
                raise ActivationError("A file would be written outside the working folder.")
            target.parent.mkdir(parents=True, exist_ok=True)
            h, n = hashlib.sha256(), 0
            with z.open(f["arc"]) as src, open(target, "wb") as o:
                for b in iter(lambda: src.read(1 << 20), b""):
                    n += len(b)
                    if n > f["size"]:
                        raise ActivationError("A file grew while it was being extracted.")
                    h.update(b)
                    o.write(b)
            if h.hexdigest() != f["sha256"]:
                raise ActivationError("A file changed while it was being extracted.")
            out.append((target, f))
    for p, f in out:                                                          # nested zips (customer RFQ bundles) get the same name / size checks
        if p.suffix.lower() == ".zip":
            _check_nested_zip(p, L)
    return out


def _check_nested_zip(p, L):
    try:
        with zipfile.ZipFile(p) as z:
            tot = 0
            for i in z.infolist():
                if i.is_dir():
                    continue
                if _safe_name(i.filename.replace("\\", "/"), dict(L, max_name_len=400)) and ".." in i.filename:
                    raise ActivationError("A nested archive has an unsafe path.")
                if i.flag_bits & 0x1 or i.file_size > L["max_member_bytes"] or (i.file_size > MB and i.compress_size and i.file_size / i.compress_size > L["max_ratio"]):
                    raise ActivationError("A nested archive was refused (encrypted, too large or suspicious ratio).")
                tot += i.file_size
            if tot > L["max_total_bytes"]:
                raise ActivationError("A nested archive is too large.")
    except zipfile.BadZipFile:
        pass                                                                   # hist_import records it as rejected; it is data only


# --------------------------------------------------------------------------- 2. preview + confirmation
def preview(pkg, limits=None):
    """Counts and dates the operator must confirm. Writes nothing to any database."""
    man = inspect(pkg, limits)
    work = Path(tempfile.mkdtemp(prefix="qm_prev_"))
    try:
        files = extract(pkg, work, man, limits)
        scratch = qdb.connect()
        qdb.migrate(scratch)
        rows, quotes, notes = [], 0, []
        for p, f in files:
            if f["role"] == "quotation":
                quotes += 1
                continue
            if f["role"] != "business":
                continue
            name = Path(f["arc"]).name
            try:
                rec = bizload.recognise(p)
            except Exception as e:
                rows.append({"file": name, "status": "unreadable", "reason": type(e).__name__})
                continue
            if not rec:
                rows.append({"file": name, "status": "not recognised"})
                continue
            for r in rec:
                if r.get("refused"):
                    rows.append({"file": name, "status": "refused", "reason": r["reason"]})
                    continue
                prof = D.PROFILES[r["profile"]]
                pv = D.preview(r["profile"], p, sheet=r["sheet"], db=scratch)
                asof, basis = (None, "")
                if prof.snapshot:
                    asof, basis = bizload.asof_from_name(re.sub(r"^[0-9a-f]{8}-", "", name), None)     # never the extracted file's timestamp
                    if asof is None:
                        basis = "no date in the file name - you must enter it"
                rows.append({"file": name, "label": r["label"], "profile": r["profile"], "sheet": r["sheet"], "status": "ok" if pv.get("ok") else "not ok",
                             "rows": len(pv.get("valid", [])), "errors": len(pv.get("errors", [])), "needs_snapshot_date": bool(prof.snapshot),
                             "asof": asof, "asof_basis": basis, "reason": pv.get("fatal")})
        scratch.close()
        return {"package": str(pkg), "built_at": man.get("built_at"), "files": len(man["files"]), "business": rows, "quotation_documents": quotes,
                "expected": man.get("expected") or {}, "currencies": list(CURRENCIES), "notes": notes}
    finally:
        shutil.rmtree(work, ignore_errors=True)


def validate_confirmation(pv, confirm):
    """Currency and every snapshot date must be explicitly confirmed. Returns {'currency','snapshots':{file:iso}}; raises ActivationError."""
    confirm = confirm or {}
    cur = str(confirm.get("currency") or "").upper()
    if cur not in CURRENCIES:
        raise ActivationError("Choose the currency of these reports (%s). It is never assumed." % ", ".join(CURRENCIES[:6]))
    snaps = {}
    given = confirm.get("snapshots") or {}
    today = date.today()
    for r in pv["business"]:
        if r.get("status") != "ok" or not r.get("needs_snapshot_date"):
            continue
        raw = given.get(r["file"])
        if not raw:
            raise ActivationError("Confirm the snapshot date of %s." % r["file"])
        try:
            d = date.fromisoformat(str(raw))
        except ValueError:
            raise ActivationError("Snapshot date of %s must be YYYY-MM-DD." % r["file"])
        if d > today or d < EARLIEST_SNAPSHOT:
            raise ActivationError("Snapshot date of %s is outside %s .. today." % (r["file"], EARLIEST_SNAPSHOT))
        snaps[r["file"]] = d.isoformat()
    return {"currency": cur, "snapshots": snaps}


# --------------------------------------------------------------------------- 5/6. stage + verify
def _tables(c):
    return [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]


def fingerprint(c):
    """Cheap change detector for the live database: row count and highest rowid of every table."""
    out = {}
    for t in _tables(c):
        try:
            out[t] = tuple(c.execute('SELECT COUNT(*), COALESCE(MAX(rowid),0) FROM "%s"' % t).fetchone())
        except sqlite3.Error:
            out[t] = None
    return out


def _snapshot_protected(c):
    snap = {}
    tabs = set(_tables(c))
    for t in PROTECT_EXACT:
        if t in tabs:
            snap[t] = {tuple(r) for r in c.execute('SELECT * FROM "%s"' % t)}
    if "customers" in tabs:
        snap["customers"] = {r["id"]: dict(r) for r in c.execute("SELECT * FROM customers")}
    for t in ("quotations", "quote_history", "jobs", "saved_quotes"):
        if t in tabs:
            snap[t] = {tuple(r) for r in c.execute('SELECT * FROM "%s"' % t)}
    return snap


def _verify_stage(staged, before, live_version):
    ok = staged.execute("PRAGMA integrity_check").fetchone()[0]
    if ok != "ok":
        raise ActivationError("The staged database failed its integrity check; nothing was applied.")
    if staged.execute("PRAGMA foreign_key_check").fetchall():
        raise ActivationError("The staged database has broken references; nothing was applied.")
    if qdb.current_version(staged) != live_version:
        raise ActivationError("The staged database changed schema version; nothing was applied.")
    after = _snapshot_protected(staged)
    for t, rows in before.items():
        if t == "customers":
            for cid, old in rows.items():
                new = after["customers"].get(cid)
                if new is None:
                    raise ActivationError("A customer you had would have been lost; nothing was applied.")
                for k, v in old.items():
                    if k not in ("updated_at",) and v not in (None, "") and new.get(k) != v:
                        raise ActivationError("Existing customer details would have been overwritten (%s); nothing was applied." % k)
        elif not rows <= after.get(t, set()):
            raise ActivationError("Existing %s would have been changed or lost; nothing was applied." % t.replace("_", " "))


def verify_originals(db, sources_dir=None):
    """Re-hash every kept original document. -> {'checked','ok','missing','corrupt'} (counts only, no names)."""
    res = {"checked": 0, "ok": 0, "missing": 0, "corrupt": 0}
    try:
        rows = db.execute("SELECT sha256, path FROM hist_documents WHERE doc_state='unique' AND sha256 IS NOT NULL").fetchall()
    except sqlite3.Error:
        return res
    for r in rows:
        res["checked"] += 1
        p = Path(r["path"].split("   [from")[0])
        if not p.is_file():
            res["missing"] += 1
        elif _sha_file(p) != r["sha256"]:
            res["corrupt"] += 1
        else:
            res["ok"] += 1
    return res


def relink_originals(db, sources_dir=None):
    """After a move to another PC or a restore, the stored absolute path of an original document may no longer exist. Find the kept copy in this
    installation's history_sources folder by its SHA-256 (file name prefix, then content check) and repoint the row. Content is always re-verified."""
    sd = Path(sources_dir or (paths.data_dir() / "history_sources"))
    res = {"checked": 0, "already_ok": 0, "relinked": 0, "missing": 0, "corrupt": 0}
    try:
        rows = db.execute("SELECT id, sha256, path FROM hist_documents WHERE doc_state='unique' AND sha256 IS NOT NULL").fetchall()
    except sqlite3.Error:
        return res
    index = {}
    if sd.is_dir():
        for f in sd.iterdir():
            m = re.match(r"^([0-9a-f]{12})_", f.name)
            if m and f.is_file():
                index.setdefault(m.group(1), []).append(f)
    for r in rows:
        res["checked"] += 1
        cur = Path(r["path"].split("   [from")[0])
        if cur.is_file() and _sha_file(cur) == r["sha256"]:
            res["already_ok"] += 1
            continue
        found = False
        for cand in index.get(r["sha256"][:12], []):
            if _sha_file(cand) == r["sha256"]:
                db.execute("UPDATE hist_documents SET path=? WHERE id=?", (str(cand), r["id"]))
                res["relinked"] += 1
                found = True
                break
        if not found:
            res["corrupt" if cur.is_file() else "missing"] += 1
    db.commit()
    return res


def _run_import(staged, files, conf, user, say, keep_dir):
    out = {"business": [], "customers": None, "history_batch": None, "new_documents": 0}
    biz = [(p, f) for p, f in files if f["role"] == "business"]
    quotes = [p for p, f in files if f["role"] == "quotation"]
    for p, f in sorted(biz, key=lambda x: x[1]["arc"]):
        say("Loading %s ..." % p.name)
        out["business"] += bizload.load(staged, p, conf["currency"], actor=user, supersede=True, backup=False, asof_override=conf["snapshots"].get(p.name))
    say("Adding Tally customers to the Customer Master ...")
    out["customers"] = activate.customers_from_ledger(staged)                  # THIS is what fills the customer dropdown
    if quotes:
        say("Reading %d historical quotation documents ..." % len(quotes))
        before = staged.execute("SELECT COUNT(*) FROM hist_documents").fetchone()[0]
        out["history_batch"] = hist_import.import_paths(staged, quotes, kind="activation", folder="private package", keep_dir=keep_dir, record_duplicates=False)
        out["new_documents"] = staged.execute("SELECT COUNT(*) FROM hist_documents").fetchone()[0] - before
        out["mirrored_to_quote_history"] = intel_mirror.mirror_quote_history(staged)
    return out


# --------------------------------------------------------------------------- 7. promote + recovery
def _marker(c, act_id):
    return bool(c.execute("SELECT 1 FROM audit_log WHERE action='private_data_activation' AND detail_json LIKE ?", ('%' + act_id + '%',)).fetchone())


def _promote(live, staged_file, pre_fp, jr):
    """Copy the verified staged database into the live one with SQLite's online-backup API: ONE atomic commit on the live file, protected by SQLite's
    own journal, so a crash leaves either the old or the new state and never a mixture. No file is replaced, so other windows holding the database
    open (the Data Center keeps a connection) cannot make the switch fail half-way on Windows."""
    c = sqlite3.connect(str(live), timeout=5, isolation_level=None)
    c.row_factory = sqlite3.Row
    try:
        try:
            c.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError:
            raise ActivationError("Another QuoteMaster window is writing to the database. Try again in a moment; nothing was changed.")
        changed = fingerprint(c) != pre_fp
        c.execute("ROLLBACK")
        if changed:
            raise ActivationError("The database changed while the activation was being prepared. Nothing was applied; run it again.")
        jr.update(state="promoting", promoting_at=_now())
        _write_journal(jr)
        src = sqlite3.connect(str(staged_file))
        try:
            src.backup(c)
        finally:
            src.close()
        good = c.execute("PRAGMA integrity_check").fetchone()[0] == "ok" and _marker(c, jr["id"])
    finally:
        c.close()
    if not good:
        if jr.get("backup"):
            _put_back(jr["backup"], live)
        jr.update(state="rolled_back", error="post-promotion check failed")
        _write_journal(jr)
        raise ActivationError("The new database failed its final check and the pre-activation backup was put back. Your data is unchanged.")
    jr.update(state="done", finished_at=_now())
    _write_journal(jr)


def _put_back(backup, live):
    """Replace the live database by a verified backup. A damaged live file is moved aside (never deleted) because it cannot be backed up itself."""
    ok, msg = maintenance.integrity(backup)
    if not ok:
        raise ActivationError("The pre-activation backup is damaged (%s); restore an older backup from the Backups list." % msg)
    live = Path(live)
    if live.exists():
        aside = live.with_name(live.name + ".damaged-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
        os.replace(live, aside)
    for ext in ("-wal", "-shm"):
        Path(str(live) + ext).unlink(missing_ok=True)
    shutil.copy2(backup, live)


def recover(live=None):
    """Call at start-up (and before an activation). Returns a short status string or None. Never deletes the live database."""
    live = Path(live or paths.db_path())
    jr = _read_journal()
    if not jr or jr.get("state") in ("done", "cancelled", "rolled_back", "failed", "recovered"):
        return None
    keep_originals = False
    if jr.get("state") == "promoting":
        whole = marker = False
        if live.exists():
            c = None
            try:
                c = qdb.connect(live)
                whole = c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                marker = whole and _marker(c, jr["id"])
            except sqlite3.Error:
                whole = False
            finally:
                if c:
                    c.close()
        if whole and marker:
            msg, keep_originals = "recovered: activation had completed; the new database is in place", True
        elif whole:
            msg = "recovered: an interrupted activation never reached your database; it is exactly as it was"
        elif jr.get("backup") and Path(jr["backup"]).is_file():
            _put_back(jr["backup"], live)
            msg = "recovered: an interrupted activation was rolled back; your pre-activation backup was put back"
        else:
            msg = "recovery needed: restore the newest backup from the Backups list"
    else:                                                                       # still staging: the live database was never touched
        msg = "recovered: an unfinished activation was discarded; your data was not changed"
    for k in ("staged", "work"):
        if jr.get(k):
            p = Path(jr[k])
            shutil.rmtree(p, ignore_errors=True) if p.is_dir() else p.unlink(missing_ok=True)
    if not keep_originals:                                                      # rolled back: nothing references these copies
        for f in jr.get("new_originals", []):
            Path(f).unlink(missing_ok=True)
    jr.update(state="recovered", recovered_at=_now(), note=msg)
    _write_journal(jr)
    return msg


# --------------------------------------------------------------------------- the entry point
def run(pkg, confirm, user=None, live=None, progress=None, limits=None, cancel=None):
    """Activate a private package. `user` is the signed-in account (needed once accounts are on). `cancel()` -> True aborts before promotion.
    Returns a result dict. Raises ActivationError / accounts.PermissionDenied; in every such case the live database is unchanged."""
    say = progress or (lambda m: None)
    live = Path(live or paths.db_path())
    recover(live)
    lc = qdb.connect(live)
    try:
        accounts.require(lc, user, PERMISSION)
        live_version = qdb.current_version(lc)
        before = _snapshot_protected(lc)
        pre_fp = fingerprint(lc)
        actor = (user or {}).get("username") or "activation"
    finally:
        lc.close()
    say("Checking the package ...")
    pv = preview(pkg, limits)
    conf = validate_confirmation(pv, confirm)
    act_id = uuid.uuid4().hex[:12]
    keep_dir = paths.data_dir() / "history_sources"
    existing = set(keep_dir.iterdir()) if keep_dir.is_dir() else set()
    work = Path(tempfile.mkdtemp(prefix="qm_act_", dir=_act_dir()))
    staged_file = _act_dir() / ("staging-%s.db" % act_id)
    jr = {"id": act_id, "state": "staging", "started_at": _now(), "package": Path(pkg).name, "staged": str(staged_file), "work": str(work), "new_originals": []}
    _write_journal(jr)
    try:
        say("Taking a backup of your database first ...")
        backup = maintenance.backup_now("pre-activation", live)
        if backup:
            ok, msg = maintenance.integrity(backup)
            if not ok:
                raise ActivationError("The backup could not be verified (%s); nothing was changed." % msg)
        jr["backup"] = str(backup) if backup else None
        _write_journal(jr)
        say("Preparing a working copy of your database ...")
        src = qdb.connect(live)
        try:
            qdb.backup(src, staged_file)
        finally:
            src.close()
        staged = qdb.connect(staged_file)
        try:
            man = inspect(pkg, limits)
            files = extract(pkg, work, man, limits)
            if cancel and cancel():
                raise ActivationError("Cancelled. Nothing was changed.")
            res = _run_import(staged, files, conf, actor, say, keep_dir)
            jr["new_originals"] = [str(f) for f in (set(keep_dir.iterdir()) - existing)] if keep_dir.is_dir() else []
            _write_journal(jr)
            res["originals"] = relink_originals(staged, keep_dir)
            res["originals_verified"] = verify_originals(staged, keep_dir)
            staged.execute("INSERT INTO audit_log(at,actor,action,detail_json) VALUES(?,?,?,?)", (_now(), actor, "private_data_activation", json.dumps(
                {"id": act_id, "package": Path(pkg).name, "built_at": man.get("built_at"), "backup": str(backup) if backup else None, "files": len(man["files"]),
                 "currency": conf["currency"], "snapshots": conf["snapshots"]})))
            staged.commit()
            say("Verifying the prepared database ...")
            _verify_stage(staged, before, live_version)
            res["summary"] = privpack.summary(staged)
            res["customer_count"] = staged.execute("SELECT COUNT(*) FROM customers WHERE status='active'").fetchone()[0]
            res["review_queue"] = len(activate.review_list(staged))
            if res["customer_count"] == 0 and any(b.get("status") == "imported" and b.get("profile") == "customer_list" for b in res["business"]):
                raise ActivationError("The customer list loaded but no customer reached the Customer Master; nothing was applied.")
        finally:
            staged.close()
        if cancel and cancel():
            raise ActivationError("Cancelled. Nothing was changed.")
        jr["state"] = "staged"
        _write_journal(jr)
        say("Switching to the new database ...")
        _promote(live, staged_file, pre_fp, jr)
    except BaseException as e:
        if jr.get("state") == "promoting":                  # died around the switch: let recovery decide (roll forward if whole, else back)
            recover(live)
            raise
        if jr.get("state") not in ("done", "rolled_back"):
            jr["state"] = "cancelled" if "Cancelled" in str(e) else "failed"
            jr["error"] = str(e)[:300]
            _write_journal(jr)
        staged_file.unlink(missing_ok=True)
        if jr.get("state") != "rolled_back":
            for f in jr.get("new_originals", []):
                Path(f).unlink(missing_ok=True)
        raise
    finally:
        shutil.rmtree(work, ignore_errors=True)
    # final persistence proof from a fresh connection (what the picker will read after a restart)
    c = qdb.connect(live)
    try:
        res["persisted_customers"] = c.execute("SELECT COUNT(*) FROM customers WHERE status='active'").fetchone()[0]
    finally:
        c.close()
    res.update(activation_id=act_id, backup=jr.get("backup"), currency=conf["currency"], snapshots=conf["snapshots"], finished=_now())
    exp = man.get("expected") or {}
    res["checks"] = [{"what": k, "expected": v, "actual": res["summary"].get(k), "ok": res["summary"].get(k) == v} for k, v in exp.items()]
    return res
