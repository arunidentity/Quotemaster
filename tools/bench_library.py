"""Benchmark the saved-quotation library with N synthetic quotations (no real data): python tools/bench_library.py [N]"""
import json
import random
import statistics
import sys
import tempfile
import time
import uuid
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from qm import db as qdb, library, numbering  # noqa: E402
from qm.schema import migrate_job  # noqa: E402

CUST = ["Alpha University", "Beta Hospital", "Gamma Research Institute", "Delta Water Lab", "Epsilon Petroleum Lab", "Zeta Food Safety", "Eta Dairy", "Theta Pharma", "Iota Customs Lab", "Kappa Polytechnic"]
PROD = ["Reagent bottle", "Centrifuge tube", "Nitrile gloves", "Pipette tips", "Petri dish", "Volumetric flask", "Syringe filter", "HPLC vial", "Sodium chloride AnalaR", "Hydrochloric acid 37%"]


def make(i, base):
    j = deepcopy(base)
    j["library_key"] = uuid.uuid4().hex
    j["meta"].update({"number": "", "customer": "%s %d" % (random.choice(CUST), i % 97), "rfq_ref": "RFQ-%05d" % i, "date": "2026-%02d-%02d" % (1 + i % 12, 1 + i % 28)})
    for it in j["items"]:
        it.update({"catalog": "CAT-%06d" % random.randint(0, 999999), "title": random.choice(PROD) + " %d" % random.randint(1, 500)})
    return j


def timed(fn, reps=7):
    ts = []
    for _ in range(reps):
        t = time.perf_counter(); fn(); ts.append((time.perf_counter() - t) * 1000)
    return statistics.median(ts), max(ts)


def run(n):
    base = migrate_job(json.loads((ROOT / "fixtures" / "synthetic_previous.json").read_text(encoding="utf-8")))
    d = Path(tempfile.mkdtemp(prefix="qm-bench-"))
    c = qdb.connect(d / "b.db"); qdb.migrate(c)
    library.set_baseline(c, "MIQS00000" if False else "MIQS10000")
    random.seed(7)
    t = time.perf_counter()
    with numbering.txn(c):
        for i in range(n):
            j = make(i, base)
            if i % 4:                                   # three quarters are finished quotations with a number
                library.finalize(c, j, "bench", commit=False)
            else:
                library._upsert(c, j, "draft")
    ins = time.perf_counter() - t
    size = (d / "b.db").stat().st_size / 1e6
    probe = library.search(c, "", limit=1)[0]
    cat = c.execute("SELECT job_json FROM quote_library WHERE id=?", (n // 2,)).fetchone()[0]
    code = json.loads(cat)["items"][0]["catalog"]
    res = {"quotations": n, "insert_seconds": round(ins, 1), "db_MB": round(size, 1), "count": library.count(c)}
    tests = {
        "list newest 1000 (Saved Quotes screen)": lambda: library.search(c, "", limit=1000),
        "page 5 of 100 (offset 400)": lambda: library.search(c, "", limit=100, offset=400),
        "search customer word": lambda: library.search(c, "hospital", limit=1000),
        "search two words any order": lambda: library.search(c, "water 17", limit=1000),
        "search catalogue number (exact)": lambda: library.search(c, code, limit=1000),
        "search quotation number": lambda: library.search(c, "MIQS10500", limit=1000),
        "search no match": lambda: library.search(c, "zzzzzz", limit=1000),
        "status filter finished": lambda: library.search(c, "", status="final", limit=1000),
        "date range + text": lambda: library.search(c, "lab", date_from="2026-01-01", date_to="2026-12-31", limit=1000),
        "count": lambda: library.count(c),
        "open one quotation": lambda: library.load_job(c, probe["quote_key"]),
        "next MIQS number": lambda: library.next_number(c),
        "ledger verify (full chain)": lambda: numbering.verify(c),
    }
    res["timings_ms"] = {k: dict(zip(("median", "worst"), map(lambda x: round(x, 1), timed(f)))) for k, f in tests.items()}
    res["search_hits"] = {"hospital": len(library.search(c, "hospital", limit=100000)), "catalogue exact": len(library.search(c, code, limit=100000))}
    return res


if __name__ == "__main__":
    print(json.dumps(run(int(sys.argv[1]) if len(sys.argv) > 1 else 10000), indent=2))
