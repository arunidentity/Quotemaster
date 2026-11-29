"""Build every golden fixture and render DOCX->PDF (LibreOffice) for visual comparison."""
import json, subprocess, sys, shutil
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from qm import docengine, schema
out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
for n in ("nrc_hermle", "khalifa_university", "gmsc_sterile", "liwa_university"):
    j = schema.migrate_job(json.loads((ROOT / "fixtures" / f"{n}.json").read_text(encoding="utf-8")))
    docengine.build(j, out / f"{n}.docx", label="")
soffice = shutil.which("soffice")
subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", str(out)] + [str(p) for p in out.glob("*.docx")], capture_output=True, timeout=280)
