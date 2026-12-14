"""User accounts, roles and permissions (V2.5.0).

* Passwords are never stored: PBKDF2-HMAC-SHA256 with a random salt per user (iteration count kept per user so it can be raised later).
* Five failed sign-ins lock the account for ten minutes; every sign-in, failure, user change and password change is written to the activity log.
* Until the first Administrator exists the application runs in its earlier single-user mode (`enabled(db)` is False), so an upgraded
  installation keeps working and the first start offers to create the Administrator.
* Permissions are the single source of truth: GUI and engine both call `require()`; hiding a button is never the only protection."""
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from . import activity, numbering

ROLES = ("administrator", "manager", "sales_engineer", "coordinator")
ROLE_LABEL = {"administrator": "Administrator", "manager": "Manager", "sales_engineer": "Sales Engineer", "coordinator": "Coordinator"}
PERMISSIONS = {
    "administrator": {"prepare", "submit", "approve", "return", "release", "view_dashboard", "manage_users", "settings", "view_audit", "exchange"},
    "manager": {"prepare", "submit", "approve", "return", "release", "view_dashboard", "view_audit", "exchange"},
    "sales_engineer": {"prepare", "submit"},
    "coordinator": {"prepare", "submit"},
}
PBKDF2_ITER = 240_000
MIN_PASSWORD = 8
MAX_FAILED = 5
LOCK_MINUTES = 10


class AuthError(Exception):
    """Sign-in failed. The message never says whether the user name or the password was wrong."""


class PermissionDenied(Exception):
    pass


def _now_dt():
    return datetime.now(timezone.utc)


def _iso(dt):
    return dt.isoformat(timespec="seconds")


def _hash(password, salt_hex, iters):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), iters).hex()


def _check_password(pw):
    if len(pw or "") < MIN_PASSWORD:
        raise ValueError(f"The password must have at least {MIN_PASSWORD} characters.")
    if pw.strip() != pw or pw.lower() in ("password", "12345678", "qwertyui"):
        raise ValueError("Choose a password that is not a common word and has no spaces at the ends.")


def enabled(db):
    """True once at least one user exists (login is then mandatory)."""
    return db.execute("SELECT 1 FROM users LIMIT 1").fetchone() is not None


def public(row):
    if row is None:
        return None
    d = {k: row[k] for k in ("id", "username", "display_name", "role", "active", "must_change", "last_login", "created_at")}
    d["role_label"] = ROLE_LABEL[d["role"]]
    return d


def can(user, perm):
    return bool(user) and perm in PERMISSIONS.get(user["role"], ())


def require(db, user, perm):
    """Raise PermissionDenied unless allowed. With accounts not yet enabled the earlier single-user behaviour applies."""
    if not enabled(db):
        return
    if not user or not can(user, perm):
        who = user["display_name"] if user else "nobody signed in"
        raise PermissionDenied(f"{who} is not allowed to do this ({perm.replace('_', ' ')}).")
    cur = db.execute("SELECT active, role FROM users WHERE id=?", (user["id"],)).fetchone()        # rights are re-read: a demoted or disabled user loses them at once
    if cur is None or not cur["active"] or cur["role"] != user["role"]:
        raise PermissionDenied("This account was changed or disabled. Please sign in again.")


def create_user(db, username, display_name, role, password, created_by="", must_change=False, acting=None):
    username = (username or "").strip()
    if not username or " " in username:
        raise ValueError("The user name must be one word (letters, digits, dot or dash).")
    if role not in ROLES:
        raise ValueError("Unknown role.")
    if not (display_name or "").strip():
        raise ValueError("Enter the person's full name.")
    _check_password(password)
    if enabled(db):
        require(db, acting, "manage_users")
    elif role != "administrator":
        raise ValueError("The first account must be an Administrator.")
    salt = secrets.token_hex(16)
    with numbering.txn(db):
        if db.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
            raise ValueError("That user name is already used.")
        db.execute("INSERT INTO users(username,display_name,role,pw_salt,pw_hash,pw_iter,must_change,exchange_key,created_at,created_by) VALUES(?,?,?,?,?,?,?,?,?,?)",
                   (username, display_name.strip(), role, salt, _hash(password, salt, PBKDF2_ITER), PBKDF2_ITER, int(must_change), secrets.token_hex(32), _iso(_now_dt()), created_by))
        activity.record(db, "user_created", created_by or username, "", detail={"username": username, "role": role})
    return public(db.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone())


def authenticate(db, username, password):
    row = db.execute("SELECT * FROM users WHERE username=?", ((username or "").strip(),)).fetchone()
    if row is None:
        _hash(password or "", "00" * 16, PBKDF2_ITER)                       # same cost as a real check, so timing does not reveal valid names
        activity.record_now(db, "login_failed", (username or "")[:60], detail={"reason": "unknown user"})
        raise AuthError("The user name or password is not correct.")
    now = _now_dt()
    if row["locked_until"] and row["locked_until"] > _iso(now):
        raise AuthError("This account is locked for a few minutes after repeated wrong passwords.")
    if not row["active"]:
        activity.record_now(db, "login_failed", row["username"], row["role"], detail={"reason": "disabled"})
        raise AuthError("The user name or password is not correct.")
    ok = hmac.compare_digest(_hash(password or "", row["pw_salt"], row["pw_iter"]), row["pw_hash"])
    with numbering.txn(db):
        if ok:
            db.execute("UPDATE users SET failed_attempts=0, locked_until=NULL, last_login=? WHERE id=?", (_iso(now), row["id"]))
            activity.record(db, "login_ok", row["username"], row["role"])
        else:
            n = row["failed_attempts"] + 1
            lock = _iso(now + timedelta(minutes=LOCK_MINUTES)) if n >= MAX_FAILED else None
            db.execute("UPDATE users SET failed_attempts=?, locked_until=? WHERE id=?", (0 if lock else n, lock, row["id"]))
            activity.record(db, "login_failed", row["username"], row["role"], detail={"reason": "wrong password", "locked": bool(lock)})
    if not ok:
        raise AuthError("The user name or password is not correct.")
    return public(db.execute("SELECT * FROM users WHERE id=?", (row["id"],)).fetchone())


def change_password(db, user, old, new):
    row = db.execute("SELECT * FROM users WHERE id=?", (user["id"],)).fetchone()
    if not hmac.compare_digest(_hash(old or "", row["pw_salt"], row["pw_iter"]), row["pw_hash"]):
        raise AuthError("The current password is not correct.")
    _check_password(new)
    salt = secrets.token_hex(16)
    with numbering.txn(db):
        db.execute("UPDATE users SET pw_salt=?, pw_hash=?, pw_iter=?, must_change=0 WHERE id=?", (salt, _hash(new, salt, PBKDF2_ITER), PBKDF2_ITER, row["id"]))
        activity.record(db, "password_changed", row["username"], row["role"])


def admin_set_password(db, acting, user_id, new, must_change=True):
    require(db, acting, "manage_users")
    _check_password(new)
    salt = secrets.token_hex(16)
    with numbering.txn(db):
        r = db.execute("SELECT username, role FROM users WHERE id=?", (user_id,)).fetchone()
        db.execute("UPDATE users SET pw_salt=?, pw_hash=?, pw_iter=?, must_change=?, failed_attempts=0, locked_until=NULL WHERE id=?", (salt, _hash(new, salt, PBKDF2_ITER), PBKDF2_ITER, int(must_change), user_id))
        activity.record(db, "password_reset", acting["username"], acting["role"], detail={"user": r["username"]})


def _admins_left(db, excluding):
    return db.execute("SELECT COUNT(*) FROM users WHERE role='administrator' AND active=1 AND id<>?", (excluding,)).fetchone()[0]


def update_user(db, acting, user_id, role=None, active=None, display_name=None):
    require(db, acting, "manage_users")
    with numbering.txn(db):
        r = db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        if r is None:
            raise ValueError("No such user.")
        new_role = role or r["role"]
        new_active = r["active"] if active is None else int(bool(active))
        if new_role not in ROLES:
            raise ValueError("Unknown role.")
        if r["role"] == "administrator" and (new_role != "administrator" or not new_active) and _admins_left(db, user_id) == 0:
            raise ValueError("There must always be at least one active Administrator.")
        db.execute("UPDATE users SET role=?, active=?, display_name=? WHERE id=?", (new_role, new_active, (display_name or r["display_name"]).strip(), user_id))
        if new_role != r["role"]:
            activity.record(db, "role_changed", acting["username"], acting["role"], detail={"user": r["username"], "from": r["role"], "to": new_role})
        if new_active != r["active"]:
            activity.record(db, "user_enabled" if new_active else "user_disabled", acting["username"], acting["role"], detail={"user": r["username"]})


def list_users(db):
    return [public(r) for r in db.execute("SELECT * FROM users ORDER BY username")]


def get(db, user_id):
    return public(db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone())
