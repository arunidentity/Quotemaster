"""Render reference vs generated PDFs to PNG, build side-by-side sheets and an ADVISORY similarity score.
Usage: visual_compare.py <generated_dir> <reference_pdf_dir> <report_dir>
Automated similarity is advisory only; the gate is page-count parity + structural tests + human review."""
import json, subprocess, sys
from pathlib import Path
from PIL import Image, ImageChops
import numpy as np

PAIRS = {"nrc_hermle": "NRC_HERMLE_Z446_MIQS62788_FINAL", "khalifa_university": "MIQS62832-CONSUMABLES_GLASSWARE_KHALIFA_UNIVERSITY_FINAL",
         "gmsc_sterile": "MIQS62834-GMSC_STERILE_CONSUMABLES_FINAL", "liwa_university": "MILAB_Liwa_University_Quotation_FINAL"}
gen, ref, rep = map(Path, sys.argv[1:4]); rep.mkdir(parents=True, exist_ok=True)
DPI = 70


def png(pdf, tag):
    subprocess.run(["pdftoppm", "-r", str(DPI), "-png", str(pdf), str(rep / tag)], check=True)
    return sorted(rep.glob(f"{tag}-*.png"))


results = {}
for k, refname in PAIRS.items():
    g, r = png(gen / f"{k}.pdf", f"{k}_gen"), png(ref / f"{refname}.pdf", f"{k}_ref")
    pages = []
    for i in range(max(len(g), len(r))):
        a = Image.open(r[i]).convert("L") if i < len(r) else None
        b = Image.open(g[i]).convert("L") if i < len(g) else None
        if a is None or b is None:
            pages.append({"page": i + 1, "similarity": None, "note": "page exists on only one side"}); continue
        w, h = max(a.width, b.width), max(a.height, b.height)
        A, B = Image.new("L", (w, h), 255), Image.new("L", (w, h), 255)
        A.paste(a, (0, 0)); B.paste(b, (0, 0))
        diff = np.asarray(ImageChops.difference(A, B), dtype=float) / 255.0
        sim = 1 - float(diff.mean()) / max(float((255 - np.asarray(A, dtype=float)).mean() / 255.0), 1e-6) * 0 - 0
        # ink-overlap score: share of reference ink pixels that also carry ink in the generated page
        ra, rb = np.asarray(A) < 160, np.asarray(B) < 160
        overlap = float((ra & rb).sum() / max(ra.sum(), 1))
        side = Image.new("RGB", (w * 2 + 10, h), (200, 0, 0))
        side.paste(A.convert("RGB"), (0, 0)); side.paste(B.convert("RGB"), (w + 10, 0))
        side.save(rep / f"{k}_p{i+1}_ref_vs_generated.png")
        pages.append({"page": i + 1, "mean_abs_pixel_diff": round(float(diff.mean()), 4), "ink_overlap_of_reference": round(overlap, 3)})
    results[k] = {"reference_pages": len(r), "generated_pages": len(g), "page_count_match": len(r) == len(g), "pages": pages}
(rep / "visual_comparison.json").write_text(json.dumps(results, indent=1))
for k, v in results.items():
    print(k, "pages ref/gen", v["reference_pages"], v["generated_pages"], [p.get("ink_overlap_of_reference") for p in v["pages"]])
