"""Initial customer master (V2.4.0).

The installer ships `seed/customers_seed.json` (MILAB's own Tally address book, cleaned: nothing invented). On start-up the application
loads it into the Customer Master:
* once per seed version (recorded in the audit log), so later edits and archived customers are never reverted;
* an existing customer (same name key) is NEVER overwritten: only EMPTY fields are filled; customers added by hand are untouched;
* repeated or interrupted runs create no duplicates (one transaction; names are checked first);
* if the seed file is absent the database is left as it is and `status()` says exactly which file is missing."""
import json
from datetime import datetime, timezone

from . import activate, customers as C
from .paths import app_root

SEED_REL = "seed/customers_seed.json"
ACTION = "customer_seed_applied"


def seed_path():
    return app_root() / SEED_REL


def load(path=None):
    p = path or seed_path()
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def applied_hashes(db):
    return {json.loads(r["detail_json"]).get("sha256") for r in db.execute("SELECT detail_json FROM audit_log WHERE action=?", (ACTION,))}


def status(db, path=None):
    """{'available','count','applied','customers','missing'} for the Settings screen and tests."""
    seed = load(path)
    n = db.execute("SELECT COUNT(*) c FROM customers WHERE status='active'").fetchone()["c"]
    if seed is None:
        return {"available": False, "count": 0, "applied": False, "customers": n,
                "missing": f"{SEED_REL} is not part of this installation (the MILAB customer list was not bundled)."}
    return {"available": True, "count": seed["count"], "applied": seed["sha256"] in applied_hashes(db), "customers": n, "missing": ""}


def apply(db, path=None, force=False):
    """Load the seed. Returns {'added','filled','unchanged','skipped'(already applied)}. Safe to call at every start."""
    seed = load(path)
    if seed is None:
        return {"added": 0, "filled": 0, "unchanged": 0, "skipped": False, "missing": True}
    if not force and seed["sha256"] in applied_hashes(db):
        return {"added": 0, "filled": 0, "unchanged": 0, "skipped": True, "missing": False}
    res = activate._new_res()
    ix = C._Index(db)
    archived = {r["name_key"] for r in db.execute("SELECT name_key FROM customers WHERE status='archived'")}
    res["archived_skipped"] = 0
    try:
        for rec in seed["customers"]:
            if C.name_key(rec["name"]) in archived:           # the user archived this customer on purpose: never bring it back
                res["archived_skipped"] += 1
                continue
            cid = activate._upsert(db, ix, rec, "existing", "MILAB customer master (installer)", None, res)
            ct = rec.get("contact")
            if cid and ct and ct.get("name") and not C.find_contact(db, cid, ct["name"]):
                C.add_contact(db, cid, ct["name"], "", ct.get("phone", ""), ct.get("email", ""), _commit=False)
                res["contacts"] += 1
        db.execute("INSERT INTO audit_log(at,actor,action,detail_json) VALUES(?,?,?,?)",
                   (datetime.now(timezone.utc).isoformat(timespec="seconds"), "installer", ACTION,
                    json.dumps({"sha256": seed["sha256"], "count": seed["count"], "added": res["added"], "filled": res["filled"], "source": seed["source"]})))
        db.commit()
    except BaseException:
        db.rollback()
        raise
    return {"added": res["added"], "filled": res["filled"], "unchanged": res["unchanged"], "contacts": res["contacts"], "review": res["review"], "archived_skipped": res["archived_skipped"],
            "skipped": False, "missing": False}
