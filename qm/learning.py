"""Controlled improvement: human-approved corrections -> QUARANTINED candidate rules -> evaluated against a fixed
regression suite plus holdout -> promoted only by explicit approval -> versioned, reversible.
Nothing here edits live commercial rules on its own; matching reads only rules with status='active'."""
import json
import sqlite3
from datetime import datetime, timezone

from . import matching, recommend as _rec, specs as _specs


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def record_correction(db, kind, rfq_ref, field, original, approved, rationale, source, approver):
    for name, v in (("approved value", approved), ("rationale", rationale), ("source", source), ("approver", approver)):
        if not str(v or "").strip():
            raise ValueError(f"A correction needs a {name}.")
    cur = db.execute("INSERT INTO corrections(at,kind,rfq_ref,field,original_value,approved_value,rationale,source,approver) VALUES(?,?,?,?,?,?,?,?,?)",
                     (_now(), kind, rfq_ref, field, original, approved, rationale, source, approver))
    db.commit()
    return cur.lastrowid


def propose_rules(db):
    """Turn approved code corrections into quarantined candidate rules (idempotent). Returns new rule ids."""
    new = []
    for c in db.execute("SELECT * FROM corrections WHERE kind='code_alias' AND original_value IS NOT NULL"):
        if db.execute("SELECT 1 FROM rules WHERE correction_id=?", (c["id"],)).fetchone():
            continue
        payload = {"from": c["original_value"], "to": c["approved_value"], "rationale": c["rationale"], "source": c["source"]}
        cur = db.execute("INSERT INTO rules(rule_type,payload_json,status,correction_id,created_at) VALUES('code_alias',?,'quarantine',?,?)",
                         (json.dumps(payload), c["id"], _now()))
        new.append(cur.lastrowid)
    db.commit()
    return new


def propose_candidate_block(db, requirement_text, code, rationale, source, approver):
    """The operator rejected a recommended stock item for a requirement. Creates the correction and a QUARANTINED
    'candidate_block' rule (not active until it passes the recommendation regression suite and is promoted)."""
    cid = record_correction(db, "candidate_block", None, "stock candidate", code, "rejected for: " + requirement_text, rationale, source, approver)
    payload = {"code": code, "req_key": _specs.normalize_key(requirement_text), "requirement": requirement_text, "rationale": rationale, "source": source}
    cur = db.execute("INSERT INTO rules(rule_type,payload_json,status,correction_id,created_at) VALUES('candidate_block',?,'quarantine',?,?)", (json.dumps(payload), cid, _now()))
    db.commit()
    return cur.lastrowid


def _score_recommend(conn, cases):
    """Case: {id,title,uom,qty,expected_code|null}. expected null = nothing at tier 1/2 may be offered.
    A 'false substitution' is any tier-1/2 candidate other than the expected one (extra wrong offers count too)."""
    ok, false_sub, detail = 0, 0, []
    for c in cases:
        it = {"title": c["title"], "rfq_title": c["title"], "rfq_uom": c.get("uom", "pcs"), "uom": c.get("uom", "pcs"), "rfq_qty": str(c.get("qty", "1")), "qty": str(c.get("qty", "1")), "rfq_spec": ""}
        res = _rec.recommend(conn, it)
        offered = [x["code"] for x in res["candidates"] if x["tier"] in (1, 2)]
        exp = c.get("expected_code")
        passed = (exp in offered) if exp else (not offered)
        wrong = [x for x in offered if x != exp]
        ok += passed
        false_sub += len(wrong)
        detail.append({"id": c["id"], "expected": exp, "offered": offered, "pass": passed, "false_substitutions": len(wrong)})
    return ok, false_sub, detail


def _clone(db):
    mem = sqlite3.connect(":memory:")
    mem.row_factory = sqlite3.Row
    db.backup(mem)
    return mem


def _score(conn, cases):
    ok, false_match, detail = 0, 0, []
    for c in cases:
        item = {"catalog": c["rfq_code"], "rfq_title": c.get("title", ""), "rfq_qty": str(c.get("qty", "1")), "rfq_uom": c.get("uom", "EA"), "qty": str(c.get("qty", "1")), "uom": c.get("uom", "EA")}
        res = matching.rank(conn, item)
        top = res["candidates"][0] if res["candidates"] else None
        exp = c.get("expected_code")
        got = top["code"] if top and top["tier"] in (1, 2) else None
        passed = (got == exp)
        wrong = got is not None and got != exp
        ok += passed
        false_match += wrong
        detail.append({"id": c["id"], "expected": exp, "got": got, "pass": passed, "false_match": wrong})
    return ok, false_match, detail


def evaluate_rule(db, rule_id, dataset):
    """Compare ruleset WITHOUT the candidate vs WITH it on the fixed suite and the holdout. Verdict PASS only if
    the candidate never fixes one case by breaking another (no per-case regression) and false matches do not rise."""
    rule = db.execute("SELECT * FROM rules WHERE id=?", (rule_id,)).fetchone()
    if rule is None:
        raise ValueError("Unknown rule.")
    base, cand = _clone(db), _clone(db)
    cand.execute("UPDATE rules SET status='active' WHERE id=?", (rule_id,))
    out = {}
    for part in ("suite", "holdout"):
        cases = dataset.get(part, [])
        scorer = _score_recommend if dataset.get("engine") == "recommend" else _score
        b_ok, b_fm, b_d = scorer(base, cases)
        c_ok, c_fm, c_d = scorer(cand, cases)
        regress = [x["id"] for x, y in zip(b_d, c_d) if x["pass"] and not y["pass"]]
        out[part] = {"n": len(cases), "base_pass": b_ok, "cand_pass": c_ok, "base_false": b_fm, "cand_false": c_fm,
                     "regressions": regress, "fixed": [y["id"] for x, y in zip(b_d, c_d) if not x["pass"] and y["pass"]]}
    base.close(); cand.close()
    verdict = "PASS" if all(not v["regressions"] and v["cand_pass"] >= v["base_pass"] and v["cand_false"] <= v["base_false"] for v in out.values()) \
        and any(v["fixed"] or v["cand_false"] < v["base_false"] for v in out.values()) else "FAIL"
    db.execute("INSERT INTO rule_evals(rule_id,at,dataset_version,suite_n,holdout_n,base_pass,cand_pass,base_holdout_pass,cand_holdout_pass,false_matches_base,false_matches_cand,verdict,detail_json)"
               " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
               (rule_id, _now(), dataset.get("version"), out["suite"]["n"], out["holdout"]["n"], out["suite"]["base_pass"], out["suite"]["cand_pass"],
                out["holdout"]["base_pass"], out["holdout"]["cand_pass"], out["suite"]["base_false"] + out["holdout"]["base_false"],
                out["suite"]["cand_false"] + out["holdout"]["cand_false"], verdict, json.dumps(out)))
    db.commit()
    return {"verdict": verdict, **out}


def _snapshot_version(db, action, by):
    ids = [r["id"] for r in db.execute("SELECT id FROM rules WHERE status='active' ORDER BY id")]
    v = (db.execute("SELECT COALESCE(MAX(version),0) FROM ruleset_versions").fetchone()[0]) + 1
    db.execute("INSERT INTO ruleset_versions VALUES(?,?,?,?,?)", (v, _now(), action, by, json.dumps(ids)))
    return v


def promote(db, rule_id, approver, note=""):
    """Explicit approval. Refuses without a passing evaluation on record or without a named approver."""
    if not str(approver or "").strip():
        raise ValueError("Promotion needs a named approver.")
    ev = db.execute("SELECT verdict FROM rule_evals WHERE rule_id=? ORDER BY id DESC LIMIT 1", (rule_id,)).fetchone()
    if ev is None or ev["verdict"] != "PASS":
        raise ValueError("Rule has no passing regression/holdout evaluation; it stays in quarantine.")
    if db.execute("SELECT COUNT(*) FROM ruleset_versions").fetchone()[0] == 0:
        _snapshot_version(db, "baseline before first promotion", approver)      # always keep a restore point
    db.execute("UPDATE rules SET status='active', promoted_by=?, promoted_at=? WHERE id=?", (approver, _now(), rule_id))
    v = _snapshot_version(db, f"promote rule {rule_id}: {note}", approver)
    db.execute("UPDATE rules SET ruleset_version=? WHERE id=?", (v, rule_id))
    db.commit()
    return v


def reject(db, rule_id, approver):
    db.execute("UPDATE rules SET status='rejected' WHERE id=?", (rule_id,))
    db.commit()


def rollback_ruleset(db, version, approver):
    """Restore the exact set of active rules recorded in `version`; others become retired. Itself versioned."""
    row = db.execute("SELECT active_rule_ids FROM ruleset_versions WHERE version=?", (version,)).fetchone()
    if row is None:
        raise ValueError("Unknown ruleset version.")
    keep = set(json.loads(row["active_rule_ids"]))
    for r in db.execute("SELECT id,status FROM rules WHERE status IN ('active','retired')").fetchall():
        db.execute("UPDATE rules SET status=? WHERE id=?", ("active" if r["id"] in keep else "retired", r["id"]))
    v = _snapshot_version(db, f"rollback to {version}", approver)
    db.commit()
    return v
