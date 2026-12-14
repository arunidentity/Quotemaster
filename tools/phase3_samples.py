"""Generate representative quotation samples (synthetic data only) for visual review: python tools/phase3_samples.py OUT_DIR"""
import json
import sys
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from qm import exports  # noqa: E402
from qm.schema import migrate_job  # noqa: E402


def base():
    j = migrate_job(json.loads((ROOT / "fixtures" / "synthetic_previous.json").read_text(encoding="utf-8")))
    j["meta"].update({"number": "MIQS99901", "customer": "SYNTHETIC UNIVERSITY LAB", "attention": "Dr. Example Person"})
    return j


def long_text(n):
    return " ".join("Technical specification sentence %d: borosilicate glass 3.3, graduated, autoclavable to 121 C, supplied with certificate of conformity." % i for i in range(n))


def samples():
    one = base()
    many = base()
    proto = many["items"][0]
    many["items"] = []
    for i in range(1, 19):
        it = deepcopy(proto)
        it.update({"id": str(i), "row_id": "r%d" % i, "title": "Item %d reagent bottle with cap" % i, "catalog": "SYN-%03d" % i, "qty": str(i), "price": "%d.50" % (10 + i)})
        if i in (3, 11):
            it["title"] = "Long technical item %d" % i
            it["spec"] = long_text(14)
        many["items"].append(it)
    alt = deepcopy(many["items"][1])
    alt.update({"id": "2", "row_id": "r2alt", "offer_role": "alternative", "catalog": "SYN-002-ALT", "title": "Item 2 reagent bottle - alternative offer", "price": "14.00"})
    many["items"].insert(2, alt)
    draft = base()
    draft["meta"]["number"] = ""
    return {"S1_one_page": one, "S2_many_lines_long_text_alternative": many, "S3_draft_unreleased": draft}


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    for name, job in samples().items():
        job["meta"]["customer"] = job["meta"]["customer"]
        try:
            r = exports.save_formats(job, out / name, ("docx", "pdf"), report_dir=out / "internal")
            print(name, {k: Path(v).name for k, v in r["files"].items()}, r["label"] or "released")
        except Exception as exc:
            print(name, "FAILED", repr(exc))
