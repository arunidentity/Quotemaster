"""Scan what is about to leave this machine for private business data. Use on the EXACT staged diff and on every built archive before any push.

    python tools/privacy_scan.py --staged            # git diff --cached (added lines and added file names)
    python tools/privacy_scan.py --tree DIR          # a checked-out tree
    python tools/privacy_scan.py --archive FILE.zip  # a source ZIP / portable ZIP / installer payload folder zipped
Exit code 1 when anything suspicious is found. Findings print the rule and file only - never the matching text, so the scan log is itself safe to keep.
"""
import argparse
import hashlib
import re
import subprocess
import sys
import zipfile
from pathlib import Path

FORBIDDEN_EXT = {".qmdata", ".db", ".sqlite", ".sqlite3", ".db-wal", ".db-shm", ".bak", ".pst", ".ost", ".key", ".pem", ".pfx"}
# binary documents are only allowed where they are the project's own synthetic samples / templates / assets
BINARY_EXT = {".xlsx", ".xlsm", ".xlsb", ".docx", ".pdf", ".png", ".jpg", ".jpeg", ".tif", ".zip", ".xls", ".doc"}
BINARY_OK = re.compile(r"^(docs/|assets/|fixtures/|data/synthetic/|packaging/|tests/|legacy_v11_original/|MILAB Layout\.docx$|QUOTE$)", re.I)
SYNTHETIC_HINT = re.compile(r"(?i)synthetic|sample|demo|fixture|test|example|MIQS99\d{3}")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})")
OK_EMAIL_DOMAIN = re.compile(r"(?i)(\.invalid|\.example|^example\.(com|org|net)|^test\.com|^invalid|^localhost|users\.noreply\.github\.com|noreply\.github\.com|anthropic\.com|github\.com|^milab\.example)$")
TRN = re.compile(r"\b100\d{12}\b")                                     # UAE tax registration numbers are 15 digits starting 100
OK_TRN = re.compile(r"^1000000000\d{5}$")                              # the synthetic ones used by the tests
# Identifiers already in the 2.5.0 repository and reviewed: MILAB's OWN tax number (printed on every MILAB quotation) and one invented test number.
# Allowed by hash so this file does not repeat them. Anything else with the same shape is a finding.
OK_TRN_HASH = {"a442cd7c6b5ad1df", "94e9f2ed38a4f838"}
OK_EMAIL_EXACT_DOMAIN = {"milabscientific.com"}                        # the company's own letterhead address on its own quotation templates
PATHS = re.compile(r"(?i)\b[A-Z]:\\Users\\(?!runneradmin|user\b|you\b|someone\b|name\b|<)[A-Za-z0-9._-]+\\")
SECRET = re.compile(r"(?i)(ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----)")
TEXT_EXT = {".py", ".md", ".txt", ".json", ".yml", ".yaml", ".cmd", ".ps1", ".iss", ".spec", ".sql", ".csv", ".html", ".cfg", ".ini", ".toml", ".gitignore", ""}


def check_name(name):
    f = []
    ext = Path(name).suffix.lower()
    if ext in FORBIDDEN_EXT:
        f.append(("forbidden file type", name))
    if ext in BINARY_EXT and not BINARY_OK.match(name.replace("\\", "/")) and not SYNTHETIC_HINT.search(name):
        f.append(("binary document outside the synthetic/asset folders", name))
    return f


def check_text(name, text):
    f = []
    for m in EMAIL.finditer(text):
        if not OK_EMAIL_DOMAIN.search(m.group(1)) and m.group(1).lower() not in OK_EMAIL_EXACT_DOMAIN:
            f.append(("email address that is not an example/noreply domain", name))
            break
    for m in TRN.finditer(text):
        if not OK_TRN.match(m.group(0)) and hashlib.sha256(m.group(0).encode()).hexdigest()[:16] not in OK_TRN_HASH:
            f.append(("15-digit tax registration number that is not a synthetic one", name))
            break
    if PATHS.search(text):
        f.append(("personal Windows profile path", name))
    if SECRET.search(text):
        f.append(("credential-like string", name))
    return f


def scan_staged():
    out = []
    names = subprocess.run(["git", "diff", "--cached", "--name-only", "--diff-filter=AMR"], capture_output=True, text=True, check=True).stdout.splitlines()
    for n in names:
        out += check_name(n)
    diff = subprocess.run(["git", "diff", "--cached", "-U0"], capture_output=True, text=True, errors="replace", check=True).stdout
    cur = None
    buf = {}
    for line in diff.splitlines():
        if line.startswith("+++ b/"):
            cur = line[6:]
        elif line.startswith("+") and not line.startswith("+++") and cur:
            buf.setdefault(cur, []).append(line[1:])
    for n, lines in buf.items():
        out += check_text(n, "\n".join(lines))
    return out, len(names)


def scan_tree(root):
    out, n = [], 0
    for p in Path(root).rglob("*"):
        if p.is_file() and ".git" not in p.parts and "__pycache__" not in p.parts:
            n += 1
            rel = p.relative_to(root).as_posix()
            out += check_name(rel)
            if p.suffix.lower() in TEXT_EXT and p.stat().st_size < 5_000_000:
                out += check_text(rel, p.read_text(errors="replace"))
    return out, n


def scan_archive(zf):
    out, n = [], 0
    with zipfile.ZipFile(zf) as z:
        tops = {i.filename.split("/", 1)[0] for i in z.infolist() if "/" in i.filename}
        strip = len(tops) == 1 and all("/" in i.filename for i in z.infolist() if not i.is_dir())      # one wrapper folder (e.g. QuoteMaster-2.6.0/)
        for i in z.infolist():
            if i.is_dir():
                continue
            n += 1
            nm = i.filename.split("/", 1)[1] if strip else i.filename
            out += check_name(nm)
            if Path(nm).suffix.lower() in TEXT_EXT and i.file_size < 5_000_000:
                out += check_text(nm, z.read(i).decode("utf-8", "replace"))
    return out, n


def main(argv=None):
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--staged", action="store_true")
    g.add_argument("--tree")
    g.add_argument("--archive")
    a = ap.parse_args(argv)
    f, n = scan_staged() if a.staged else scan_tree(a.tree) if a.tree else scan_archive(a.archive)
    f = sorted(set(f))
    for rule, name in f:
        print("FINDING: %s: %s" % (rule, name))
    print("scanned %d file(s): %s" % (n, "NOTHING SUSPICIOUS" if not f else "%d finding(s)" % len(f)))
    return 1 if f else 0


if __name__ == "__main__":
    sys.exit(main())
