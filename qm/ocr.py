"""Optional OCR for scanned RFQs (V2.3): Tesseract (open source, Apache-2.0) bundled with the Windows installer.
Used ONLY when a PDF has no text layer or for image files. OCR text is less reliable than a text layer, so every line read
by OCR is marked for review. Local only: no cloud OCR service is used."""
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from .paths import app_root

IMAGE_TYPES = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp")
WIN_PATHS = [r"%ProgramFiles%\Tesseract-OCR\tesseract.exe", r"%ProgramFiles(x86)%\Tesseract-OCR\tesseract.exe",
             r"%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe"]


def find_tesseract():
    for p in (os.environ.get("QUOTEMASTER_TESSERACT"), str(app_root() / "tesseract" / "tesseract.exe"), str(app_root() / "tesseract" / "tesseract")):
        if p and os.path.isfile(p):
            return p
    found = shutil.which("tesseract")
    if found:
        return found
    for p in WIN_PATHS:
        p = os.path.expandvars(p)
        if os.path.isfile(p):
            return p
    return None


def available():
    return find_tesseract() is not None


def _env(exe):
    env = dict(os.environ)
    tess = Path(exe).parent / "tessdata"
    if tess.is_dir():
        env["TESSDATA_PREFIX"] = str(tess)
    return env


def _run(exe, image, psm):
    r = subprocess.run([exe, str(image), "-", "--psm", str(psm), "-c", "preserve_interword_spaces=1"], capture_output=True,
                       timeout=180, env=_env(exe), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode != 0:
        raise RuntimeError("OCR failed: " + r.stderr.decode("utf-8", "replace")[:300])
    return r.stdout.decode("utf-8", "replace")


def pdf_pages_to_images(pdf_path, folder, dpi=200, max_pages=20):
    """Render PDF pages to greyscale PGM images (no imaging library needed)."""
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(str(pdf_path))
    out = []
    try:
        for i in range(min(len(doc), max_pages)):
            bmp = doc[i].render(scale=dpi / 72, grayscale=True)
            w, h, stride = bmp.width, bmp.height, bmp.stride
            buf = bytes(bmp.buffer)
            if bmp.n_channels != 1:
                raise RuntimeError("unexpected bitmap format")
            rows = b"".join(buf[r * stride: r * stride + w] for r in range(h)) if stride != w else buf[: w * h]
            f = Path(folder) / f"page{i + 1}.pgm"
            f.write_bytes(b"P5\n%d %d\n255\n" % (w, h) + rows)
            out.append(f)
    finally:
        doc.close()
    return out


def ocr_texts(path):
    """-> list of (mode, text) candidates for a scanned PDF or an image. Raises ValueError if OCR is unavailable."""
    exe = find_tesseract()
    if not exe:
        raise ValueError("This document is a scanned image. The OCR component was not found, so the text cannot be read automatically. "
                         "Paste the items into Paste e-mail enquiry, or reinstall QuoteMaster.")
    tmp = Path(tempfile.mkdtemp(prefix="quotemaster-ocr-"))
    try:
        images = pdf_pages_to_images(path, tmp) if str(path).lower().endswith(".pdf") else [Path(path)]
        out = []
        for psm, mode in ((4, "OCR page-layout"), (6, "OCR text-block")):
            out.append((mode, "\n".join(_run(exe, img, psm) for img in images)))
        return out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
