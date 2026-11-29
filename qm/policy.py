"""Commercial policy: minimum gross profit etc. Editable only with documented authorisation."""
import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

DEFAULTS = {"min_gp": "0.15", "history_max_age_days": 365, "stock_stale_days": 7, "version": 1, "log": []}
APPROVER_ROLES = ("technical_approver", "commercial_approver")


class Policy(dict):
    @property
    def min_gp(self):
        return Decimal(str(self["min_gp"]))


def load_policy(path=None):
    if path is None:                      # V2.1: the persisted commercial policy lives in the user data folder
        from .paths import policy_path
        path = policy_path() if policy_path().is_file() else None
    p = Policy(DEFAULTS)
    p["log"] = []
    if path and Path(path).is_file():
        p.update(json.loads(Path(path).read_text(encoding="utf-8")))
    return p


def set_min_gp(path, value, authorised_by, reason):
    """Lowering (or raising) the GP floor requires a named authoriser and a reason; it is logged."""
    value = Decimal(str(value))
    if not (Decimal(0) <= value < Decimal(1)):
        raise ValueError("Minimum gross profit must be a fraction between 0 and 1 (e.g. 0.15).")
    if not str(authorised_by).strip() or not str(reason).strip():
        raise ValueError("Changing the minimum GP policy needs the authoriser's name and a reason.")
    p = load_policy(path)
    p["log"].append({"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "from": str(p["min_gp"]),
                     "to": str(value), "by": authorised_by, "reason": reason})
    p["min_gp"] = str(value)
    p["version"] = int(p.get("version", 1)) + 1
    Path(path).write_text(json.dumps(p, indent=2), encoding="utf-8")
    return p
