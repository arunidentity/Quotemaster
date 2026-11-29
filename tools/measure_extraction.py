"""Measure RFQ extraction accuracy on the synthetic corpus at FIELD level and write a transparent report.

python tools/measure_extraction.py [report.md] [--json out.json]
Every failure is listed (expected vs extracted). Used by tests/test_v23_extraction.py and the Windows CI."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
CORPUS = ROOT / "tests" / "rfq_corpus"
FIELDS = ("line", "make", "catalog", "description", "qty", "unit")


def _n(field, v):
    from qm import brands, rfq_extract
    v = (v or "").strip()
    if field == "make":
        return brands.canonical(v).casefold()
    if field == "unit":
        return rfq_extract.canon_unit(v).casefold()
    if field == "qty":
        q = rfq_extract.to_qty(v)
        return q or v
    if field == "description":
        v = v.replace("μ", "µ").casefold()
        return re.sub(r"[\s,;.:\-–—|()]+", " ", v).strip()
    if field == "catalog":
        return re.sub(r"\s+", " ", v).casefold().strip(".")
    return v.casefold()


def _sim(a, b):
    if not a or not b:
        return 0.0
    ta, tb = set(re.findall(r"\w+", a.casefold())), set(re.findall(r"\w+", b.casefold()))
    return len(ta & tb) / max(1, len(ta | tb))


def align(truth, pred):
    """Greedy alignment on catalogue / description similarity, then on position."""
    pairs, used = [], set()
    for i, t in enumerate(truth):
        best, bs = None, 0.0
        for j, p in enumerate(pred):
            if j in used:
                continue
            s = 0.0
            if t["catalog"] and _n("catalog", t["catalog"]) == _n("catalog", p.get("rfq_catalog", "")):
                s += 2
            s += _sim(t["description"], p.get("title", ""))
            if t["line"] == p.get("id"):
                s += 0.3
            if s > bs:
                best, bs = j, s
        if best is not None and bs >= 0.3:
            used.add(best)
            pairs.append((i, best))
        else:
            pairs.append((i, None))
    return pairs, [j for j in range(len(pred)) if j not in used]


def pred_field(p, f):
    return {"line": p.get("id"), "make": p.get("rfq_make"), "catalog": p.get("rfq_catalog"), "description": p.get("title"),
            "qty": p.get("rfq_qty"), "unit": p.get("rfq_uom")}[f] or ""


def run(corpus=CORPUS):
    import rfq_import
    index = json.loads((corpus / "INDEX.json").read_text(encoding="utf-8"))
    stats = {f: {"correct": 0, "wrong": 0, "missed": 0, "spurious": 0, "total": 0} for f in FIELDS}
    docs, failures = [], []
    items_total = items_found = spurious_items = 0
    for case in index:
        truth = json.loads((corpus / (case["id"] + ".truth.json")).read_text(encoding="utf-8"))["items"]
        try:
            _, pred, _ = rfq_import.read_file(corpus / case["file"])
            err = ""
        except Exception as exc:          # a reader failure counts as every field missed
            pred, err = [], f"{type(exc).__name__}: {exc}"
        pairs, extra = align(truth, pred)
        doc_ok = not extra and not err
        items_total += len(truth)
        spurious_items += len(extra)
        for i, j in pairs:
            t = truth[i]
            p = pred[j] if j is not None else {}
            if j is not None:
                items_found += 1
            for f in FIELDS:
                tv, pv = _n(f, t[f]), _n(f, pred_field(p, f)) if p else ""
                if tv:
                    stats[f]["total"] += 1
                    if pv == tv:
                        stats[f]["correct"] += 1
                        continue
                    stats[f]["missed" if not pv else "wrong"] += 1
                elif pv:
                    stats[f]["spurious"] += 1
                else:
                    continue
                doc_ok = False
                failures.append({"rfq": case["id"], "kind": case["kind"], "line": t["line"], "field": f,
                                 "expected": t[f], "extracted": pred_field(p, f) if p else "(line not found)"})
        for j in extra:
            failures.append({"rfq": case["id"], "kind": case["kind"], "line": pred[j].get("id"), "field": "(extra line)",
                             "expected": "", "extracted": pred[j].get("rfq_catalog") or pred[j].get("title")})
        if err:
            failures.append({"rfq": case["id"], "kind": case["kind"], "line": "", "field": "(reader)", "expected": "", "extracted": err})
        docs.append({"id": case["id"], "kind": case["kind"], "ok": doc_ok, "expected": len(truth), "found": len(pred),
                     "strategy": (pred[0].get("extraction") or {}).get("strategy") if pred else ""})
    return {"fields": stats, "docs": docs, "failures": failures, "items_total": items_total, "items_found": items_found,
            "spurious_items": spurious_items}


def pct(a, b):
    return f"{100.0 * a / b:.1f}%" if b else "n/a"


def report(res):
    f = res["fields"]
    lines = ["# RFQ extraction accuracy (synthetic corpus)", "",
             f"Documents: {len(res['docs'])}; fully correct: {sum(d['ok'] for d in res['docs'])} ({pct(sum(d['ok'] for d in res['docs']), len(res['docs']))})",
             f"RFQ lines: {res['items_total']}; found: {res['items_found']} ({pct(res['items_found'], res['items_total'])}); extra (spurious) lines: {res['spurious_items']}", "",
             "| Field | Correct | Wrong | Missed | Spurious | Accuracy |", "|---|---|---|---|---|---|"]
    for k, s in f.items():
        lines.append(f"| {k} | {s['correct']} | {s['wrong']} | {s['missed']} | {s['spurious']} | {pct(s['correct'], s['total'])} |")
    allc = sum(s["correct"] for s in f.values())
    allt = sum(s["total"] for s in f.values())
    lines += ["", f"**All fields: {allc}/{allt} = {pct(allc, allt)}**", "",
              "Accuracy = correct / fields stated in the document. Wrong = a different value; Missed = left blank; Spurious = a value",
              "extracted where the document states none (e.g. a description invented from other text).", "", "## Per document", "",
              "| RFQ | Kind | Lines | Found | Strategy | All correct |", "|---|---|---|---|---|---|"]
    for d in res["docs"]:
        lines.append(f"| {d['id']} | {d['kind']} | {d['expected']} | {d['found']} | {d['strategy']} | {'yes' if d['ok'] else '**NO**'} |")
    lines += ["", "## Every failure", ""]
    if not res["failures"]:
        lines.append("None.")
    else:
        lines += ["| RFQ | Line | Field | Expected | Extracted |", "|---|---|---|---|---|"]
        for x in res["failures"]:
            lines.append(f"| {x['rfq']} | {x['line']} | {x['field']} | {x['expected']} | {x['extracted']} |".replace("\n", " "))
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    import os
    import tempfile
    os.environ.setdefault("QUOTEMASTER_HOME", tempfile.mkdtemp(prefix="qm-measure-"))
    r = run()
    text = report(r)
    out = Path(sys.argv[1]) if len(sys.argv) > 1 and not sys.argv[1].startswith("--") else None
    if out:
        out.write_text(text, encoding="utf-8")
    if "--json" in sys.argv:
        Path(sys.argv[sys.argv.index("--json") + 1]).write_text(json.dumps(r, indent=1), encoding="utf-8")
    head = text.split("## Per document")[0]
    fails = text.split("## Every failure", 1)[1] if "## Every failure" in text else ""
    print(head + "\nEVERY FAILURE:" + fails)
