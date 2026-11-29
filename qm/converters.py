"""Detect local DOCX->PDF converters (V2.1). Local only; no paid or cloud service is ever used."""
import os
import shutil
import subprocess
import sys

LO_WIN = [r"%ProgramFiles%\LibreOffice\program\soffice.exe", r"%ProgramFiles(x86)%\LibreOffice\program\soffice.exe",
          r"%LOCALAPPDATA%\Programs\LibreOffice\program\soffice.exe"]


def word_available():
    if os.name != "nt":
        return False
    try:
        r = subprocess.run(["reg", "query", r"HKCR\Word.Application\CLSID"], capture_output=True, text=True,
                           timeout=10, creationflags=subprocess.CREATE_NO_WINDOW)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def libreoffice():
    found = shutil.which("soffice") or shutil.which("libreoffice")
    if found:
        return found
    for p in LO_WIN:
        p = os.path.expandvars(p)
        if os.path.isfile(p):
            return p
    return None


def detect():
    """-> {'word': bool, 'libreoffice': path|None, 'summary': str}"""
    w, lo = word_available(), libreoffice()
    if w and lo:
        s = "PDF export: Microsoft Word (LibreOffice also available as fallback)."
    elif w:
        s = "PDF export: Microsoft Word."
    elif lo:
        s = "PDF export: LibreOffice."
    else:
        s = "PDF export unavailable: install Microsoft Word or LibreOffice. Word (.docx) export still works."
    return {"word": w, "libreoffice": lo, "summary": s}
