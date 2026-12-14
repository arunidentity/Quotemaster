"""Startup, backup and recovery of the local business database (V2.1). Never deletes business data:
restore always keeps a safety copy of what it replaces; retention only prunes automatic backups older than the newest N."""
import json
import shutil
import sqlite3
import traceback
from datetime import datetime
from pathlib import Path

from . import db as qdb, paths

KEEP_AUTO = 20


def _stamp():
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def integrity(path):
    """-> (ok, message). Opens read-only; never modifies the file."""
    try:
        c = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)   # escaped URI: safe for spaces, #, % and drive letters
        try:
            r = c.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            c.close()
        return r == "ok", r
    except sqlite3.Error as e:
        return False, str(e)


def backup_now(reason="manual", db_file=None):
    db_file = Path(db_file or paths.db_path())
    if not db_file.exists():
        return None
    dest = paths.backups_dir() / f"quotemaster-{_stamp()}-{reason}.db"
    src = qdb.connect(db_file)
    try:
        qdb.backup(src, dest)
    finally:
        src.close()
    _prune()
    return dest


def _prune():
    autos = sorted(paths.backups_dir().glob("quotemaster-*-auto*.db"))
    for old in autos[:-KEEP_AUTO]:          # only automatic backups are ever pruned
        old.unlink(missing_ok=True)


def list_backups():
    return sorted(paths.backups_dir().glob("quotemaster-*.db"), reverse=True)


def startup(db_file=None):
    """Create folders, take an automatic backup BEFORE any migration, then migrate. Returns a status dict.
    A damaged database is left untouched and reported (never overwritten or recreated silently)."""
    db_file = Path(db_file or paths.db_path())
    paths.data_dir()
    status = {"db": str(db_file), "created": not db_file.exists(), "backup": None, "version": None, "ok": True, "message": ""}
    if db_file.exists():
        ok, msg = integrity(db_file)
        if not ok:
            status.update(ok=False, message=f"Database integrity check failed: {msg}. The file was NOT modified. Restore a backup (Backups folder) or contact support.")
            return status
        c = qdb.connect(db_file)
        try:
            pending = qdb.current_version(c) < max(v for v, *_ in qdb._scripts())
        finally:
            c.close()
        if pending:
            status["backup"] = str(backup_now("auto-premigrate", db_file))
    c = qdb.connect(db_file)
    try:
        status["version"] = qdb.migrate(c)
    except Exception as e:                                    # migration is transactional: the old data is intact
        status.update(ok=False, message=f"Database migration failed and was rolled back: {e}")
    finally:
        c.close()
    if status["ok"]:
        status["seed"] = _apply_customer_seed(db_file, existed=not status["created"])
        status["activation_recovery"], status["originals"] = _after_start(db_file)
    return status


def _after_start(db_file):
    """Finish or roll back an interrupted private-data activation, then re-point original-document links that moved with the data (another PC, a restore)."""
    from . import activation
    rec = rel = None
    try:
        rec = activation.recover(db_file)
        c = qdb.connect(db_file)
        try:
            rel = activation.relink_originals(c)
        finally:
            c.close()
    except Exception as e:                                    # start-up must never be blocked by this housekeeping
        log_crash(e)
    return rec, rel


def _apply_customer_seed(db_file, existed):
    """V2.4: load the bundled MILAB customer master once per seed version (fresh install AND upgrade). Existing customers are never
    overwritten; the database is backed up first when it already holds data. A failure never prevents the application from starting."""
    import os
    from . import seed
    if os.environ.get("QUOTEMASTER_NO_SEED"):                 # test isolation only
        return {"applied": False, "disabled": True}
    c = qdb.connect(db_file)
    try:
        st = seed.status(c)
        if not st["available"] or st["applied"]:
            return {"applied": False, **st}
        if existed:
            c.close()
            backup_now("auto-preseed", db_file)
            c = qdb.connect(db_file)
        res = seed.apply(c)
        return {"applied": True, **res}
    except Exception as e:
        return {"applied": False, "error": str(e)}
    finally:
        try:
            c.close()
        except Exception:
            pass


def restore(backup_file, db_file=None):
    """Replace the live DB with a verified backup. The current DB is first saved as a 'pre-restore' backup."""
    backup_file = Path(backup_file)
    db_file = Path(db_file or paths.db_path())
    ok, msg = integrity(backup_file)
    if not ok:
        raise ValueError(f"That backup is damaged ({msg}); nothing was changed.")
    safety = backup_now("pre-restore", db_file) if db_file.exists() else None
    qdb.restore(backup_file, db_file)
    try:                                                      # original-document links must still open after a restore / move
        from . import activation
        c = qdb.connect(db_file)
        try:
            activation.relink_originals(c)
        finally:
            c.close()
    except Exception as e:
        log_crash(e)
    return safety


def import_legacy_db(legacy_file, db_file=None):
    """One-time COPY (never move/delete) of a V2.0 data\\quotemaster.db into the AppData location if none exists yet."""
    legacy_file = Path(legacy_file)
    db_file = Path(db_file or paths.db_path())
    if legacy_file.is_file() and not db_file.exists():
        db_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(legacy_file, db_file)
        return True
    return False


def log_crash(exc):
    """Write a traceback (no job/customer content) to logs\\. Returns the file."""
    f = paths.logs_dir() / f"error-{_stamp()}.log"
    f.write_text("".join(traceback.format_exception(type(exc), exc, exc.__traceback__)), encoding="utf-8")
    return f


def load_settings():
    p = paths.settings_path()
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"pdf_converter": "auto"}


def save_settings(s):
    paths.settings_path().write_text(json.dumps(s, indent=2), encoding="utf-8")
