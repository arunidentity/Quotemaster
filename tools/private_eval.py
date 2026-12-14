"""Evaluate RFQ extraction on a PRIVATE folder of real RFQs and print AGGREGATE metrics only.

    python tools/private_eval.py PRIVATE_FOLDER [--local-detail FILE]

PRIVATE_FOLDER (outside this repository) holds the RFQ files, one  <ID>.truth.json  per file (the lines a person verified:
{"items":[{"line","make","catalog","description","qty","unit"}, ...]}) and an INDEX.json  [{"id","file","kind"}, ...]  (same layout as tests/rfq_corpus).
Output: counts and percentages only - no customer names, no descriptions, no file names - safe to paste into a report.
--local-detail writes every failure (expected vs extracted) to a file YOU choose on your own computer; it is never printed."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import measure_extraction as M  # noqa: E402


def pct(a, b):
    return None if not b else round(100.0 * a / b, 2)


def summarise(res):
    f = res["fields"]
    docs = res["docs"]
    out = {"documents": len(docs), "documents_fully_correct": sum(d["ok"] for d in docs), "document_accuracy_pct": pct(sum(d["ok"] for d in docs), len(docs)),
           "rfq_lines": res["items_total"], "lines_found": res["items_found"], "missed_lines": res["items_total"] - res["items_found"], "line_recall_pct": pct(res["items_found"], res["items_total"]),
           "spurious_lines": res["spurious_items"], "fields": {}}
    for k, s in f.items():
        out["fields"][k] = {**s, "accuracy_pct": pct(s["correct"], s["total"])}
    allc, allt = sum(s["correct"] for s in f.values()), sum(s["total"] for s in f.values())
    out["all_fields_accuracy_pct"] = pct(allc, allt)
    strategies = {}
    for d in docs:
        strategies[d["strategy"] or "none"] = strategies.get(d["strategy"] or "none", 0) + 1
    out["strategies_used"] = strategies
    # uncertainty: documents where any field was wrong / missed / spurious, i.e. a person must check them
    out["documents_needing_human_check"] = sum(not d["ok"] for d in docs)
    out["note"] = ("Accuracy = correct / fields stated in the verified truth. Documents with any difference are listed as needing a human check; "
                   "QuoteMaster itself also flags unverified products and quantities in the quotation (never silently confirmed).")
    return out


def main(argv):
    if not argv or argv[0].startswith("-"):
        print(__doc__)
        return 2
    folder = Path(argv[0])
    if (ROOT in folder.resolve().parents) or folder.resolve() == ROOT:
        print("Refusing: the private folder must be OUTSIDE the repository.")
        return 2
    res = M.run(folder)
    if "--local-detail" in argv:
        Path(argv[argv.index("--local-detail") + 1]).write_text(json.dumps(res["failures"], indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summarise(res), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
