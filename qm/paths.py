"""Single source of truth for WHERE things live (V2.1).

* app_root()  - read-only program resources: templates, migrations, PowerShell helpers.
                Source run: the project folder.  Frozen (PyInstaller one-dir): sys._MEIPASS (the _internal folder).
* data_dir()  - ALL mutable business data. Windows: %LOCALAPPDATA%\\MILAB\\QuoteMaster. Never inside the install folder.
                Override with the QUOTEMASTER_HOME environment variable (tests, portable use).
"""
import os
import sys
from pathlib import Path

APP_NAME = "QuoteMaster"
VENDOR = "MILAB"


def frozen():
    return bool(getattr(sys, "frozen", False))


def app_root():
    if frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent.parent


def version():
    try:
        return (app_root() / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return "unknown"


def base_for(osname, env, home):
    """Pure function (unit-testable for Windows without Windows). env = mapping of environment variables."""
    from pathlib import PureWindowsPath, PurePosixPath
    if env.get("QUOTEMASTER_HOME"):
        return Path(env["QUOTEMASTER_HOME"])
    if osname == "nt":
        root = env.get("LOCALAPPDATA") or str(PureWindowsPath(home) / "AppData" / "Local")
        return PureWindowsPath(root) / VENDOR / APP_NAME
    return Path(env.get("XDG_DATA_HOME") or Path(home) / ".local" / "share") / VENDOR / APP_NAME


def data_dir(create=True):
    base = Path(base_for(os.name, os.environ, str(Path.home())))   # concrete path: PureWindowsPath has no mkdir()
    if create:
        for sub in ("", "backups", "logs", "reports", "jobs"):
            (base / sub).mkdir(parents=True, exist_ok=True)
    return base


def db_path():
    return data_dir() / "quotemaster.db"


def policy_path():
    return data_dir() / "policy.json"


def settings_path():
    return data_dir() / "settings.json"


def backups_dir():
    return data_dir() / "backups"


def logs_dir():
    return data_dir() / "logs"


def reports_dir():
    return data_dir() / "reports"
