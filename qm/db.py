"""Local-first SQLite store with versioned migrations and rollback."""
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .paths import app_root
MIGRATIONS = app_root() / "migrations"


def connect(path=":memory:"):
    db = sqlite3.connect(str(path), timeout=30)       # wait for another window's write lock instead of failing at once
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def _scripts():
    out = []
    for p in sorted(MIGRATIONS.glob("[0-9][0-9][0-9]_*.sql")):
        text = p.read_text(encoding="utf-8")
        up, _, down = text.partition("-- down")
        out.append((int(p.name[:3]), p.name, up.replace("-- up", "", 1), down))
    return out


def current_version(db):
    db.execute("CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY, name TEXT, applied_at TEXT)")
    r = db.execute("SELECT MAX(version) v FROM schema_migrations").fetchone()
    return r["v"] or 0


def migrate(db, target=None):
    """Apply pending migrations up to `target` (default latest). Each runs in a transaction.
    Foreign keys are switched off while a migration runs (required by SQLite's create-copy-drop-rename table
    rebuild used by 003) and a foreign_key_check must come back clean afterwards. Callers take a backup first."""
    cur = current_version(db)
    pending = [s for s in _scripts() if s[0] > cur and (target is None or s[0] <= target)]
    if not pending:
        return cur
    db.commit()
    db.execute("PRAGMA foreign_keys=OFF")
    try:
        for ver, name, up, _ in pending:
            try:
                db.executescript("BEGIN;" + up + f"INSERT INTO schema_migrations VALUES({ver},'{name}','{_now()}');COMMIT;")
            except Exception:
                if db.in_transaction:
                    db.execute("ROLLBACK")
                raise
        bad = db.execute("PRAGMA foreign_key_check").fetchall()
        if bad:
            raise RuntimeError(f"Migration left {len(bad)} foreign-key violation(s); restore the automatic pre-migration backup.")
    finally:
        db.execute("PRAGMA foreign_keys=ON")
    return current_version(db)


def rollback(db, target):
    """Run down-scripts in reverse until schema version == target. Data in dropped tables is lost:
    callers must take a backup() first (the CLI does)."""
    cur = current_version(db)
    for ver, name, _, down in reversed(_scripts()):
        if target < ver <= cur:
            db.executescript("BEGIN;" + down + f"DELETE FROM schema_migrations WHERE version={ver};COMMIT;")
    return current_version(db)


def backup(db, dest):
    """Consistent online backup (sqlite3 backup API)."""
    out = sqlite3.connect(str(dest))
    with out:
        db.backup(out)
    out.close()
    return Path(dest)


def restore(src, dest):
    s = sqlite3.connect(str(src))
    d = sqlite3.connect(str(dest))
    with d:
        s.backup(d)
    s.close(); d.close()


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def log(db, actor, action, detail=None):
    db.execute("INSERT INTO audit_log(at,actor,action,detail_json) VALUES(?,?,?,?)",
               (_now(), actor, action, json.dumps(detail or {}, ensure_ascii=False)))
    db.commit()
