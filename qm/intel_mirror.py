"""Mirror verified, final historical quotation lines into the existing quote_history table so the 2.5.0 price-evidence, matching and
Opportunity Radar engines see them as QUOTED evidence. Drafts and untrusted PDF lines are NOT mirrored (they stay in the hist_* tables)."""
import hashlib
import json
from datetime import datetime, timezone
from decimal import Decimal


def mirror_quote_history(db):
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    old = [r[0] for r in db.execute("SELECT id FROM import_batches WHERE source_type='quote_register' AND filename='MILAB historical quotations (2.6.0 history)'")]
    for b in old:
        db.execute("DELETE FROM quote_history WHERE batch_id=?", (b,))
        db.execute("DELETE FROM import_batches WHERE id=?", (b,))
    rows = db.execute("SELECT l.*, q.quote_no, q.quote_date, q.customer_name, q.delivery, q.status qstatus, q.revision, d.name docname FROM hist_lines l JOIN hist_quotes q ON q.id=l.quote_id "
                      "JOIN hist_documents d ON d.id=q.doc_id WHERE q.is_canonical=1 AND q.status IN ('final','revised') AND l.trusted=1 AND l.priced=1 AND l.catalogue IS NOT NULL AND q.quote_no IS NOT NULL").fetchall()
    if not rows:
        return 0
    bid = db.execute("INSERT INTO import_batches(kind,filename,sha256,imported_at,snapshot_asof,mapping_json,rows_total,rows_ok,rows_error,rows_dup,note,source_type,sheet_name,header_row,currency,rows_excluded_total,control_json) "
                     "VALUES('quotes','MILAB historical quotations (2.6.0 history)',?,?,NULL,'{}',?,?,0,0,'Mirrored from hist_* tables; final/revised, arithmetic-verified, catalogued lines only','quote_register','hist',1,'AED',0,'{}')",
                     (hashlib.sha256(str(len(rows)).encode()).hexdigest(), now, len(rows), len(rows))).lastrowid
    n = 0
    for r in rows:
        dk = hashlib.sha1(f"{r['quote_no']}|{r['line_no']}|{r['revision']}|{r['catalogue']}".encode()).hexdigest()
        db.execute("INSERT INTO quote_history(batch_id,quote_no,quote_date,customer,line_no,requested_code,offered_code,brand,qty,uom,unit_price,currency,discount,delivery,status,approval,revision,source_ref,raw_json,dedupe_key) "
                   "VALUES(?,?,?,?,?,NULL,?,?,?,?,?,?,NULL,?,?,NULL,?,?,?,?)",
                   (bid, r["quote_no"], r["quote_date"], r["customer_name"], r["rfq_no"] or str(r["line_no"]), r["catalogue"], r["brand"], r["qty_num"], r["uom"],
                    str(Decimal(r["unit_price_fils"]) / 100), r["currency"] or "AED", r["delivery"], r["qstatus"], str(r["revision"]), f"{r['docname']} {r['src_ref']}",
                    json.dumps({"hist_line_id": r["id"]}), dk))
        n += 1
    db.commit()
    return n
