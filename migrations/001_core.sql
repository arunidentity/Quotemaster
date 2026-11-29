-- up
CREATE TABLE import_batches(
  id INTEGER PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('stock','quotes','invoices','equivalences')),
  filename TEXT, sha256 TEXT, imported_at TEXT NOT NULL, snapshot_asof TEXT, mapping_json TEXT,
  rows_total INTEGER, rows_ok INTEGER, rows_error INTEGER, rows_dup INTEGER,
  status TEXT NOT NULL DEFAULT 'committed' CHECK(status IN ('committed','rolled_back')), note TEXT);
CREATE TABLE import_errors(batch_id INTEGER, row_no INTEGER, reason TEXT, raw_json TEXT);
CREATE TABLE stock_items(
  id INTEGER PRIMARY KEY, batch_id INTEGER NOT NULL REFERENCES import_batches(id),
  sku TEXT NOT NULL, manufacturer TEXT, description TEXT, uom TEXT, pack_size INTEGER,
  qty_on_hand TEXT, qty_reserved TEXT, atp TEXT, warehouse TEXT, batch_no TEXT, expiry TEXT,
  last_cost TEXT, landed_cost TEXT, cost_currency TEXT, cost_date TEXT, price_list TEXT,
  source_ref TEXT, raw_json TEXT);
CREATE INDEX ix_stock_sku ON stock_items(sku);
CREATE TABLE quote_history(
  id INTEGER PRIMARY KEY, batch_id INTEGER NOT NULL REFERENCES import_batches(id),
  quote_no TEXT NOT NULL, quote_date TEXT, customer TEXT, line_no TEXT, requested_code TEXT, offered_code TEXT,
  brand TEXT, qty TEXT, uom TEXT, unit_price TEXT, currency TEXT, discount TEXT, delivery TEXT,
  status TEXT, approval TEXT, revision TEXT, source_ref TEXT, raw_json TEXT);
CREATE INDEX ix_qh_code ON quote_history(offered_code);
CREATE TABLE invoice_history(
  id INTEGER PRIMARY KEY, batch_id INTEGER NOT NULL REFERENCES import_batches(id),
  invoice_no TEXT NOT NULL, invoice_date TEXT, customer TEXT, line_no TEXT, code TEXT, product TEXT,
  qty TEXT, uom TEXT, unit_price TEXT, currency TEXT, tax_treatment TEXT,
  is_credit_note INTEGER DEFAULT 0, is_void INTEGER DEFAULT 0, source_ref TEXT, raw_json TEXT);
CREATE INDEX ix_ih_code ON invoice_history(code);
CREATE TABLE equivalences(
  id INTEGER PRIMARY KEY, batch_id INTEGER, rfq_code TEXT NOT NULL, catalog_code TEXT NOT NULL,
  evidence TEXT, source TEXT, approved_by TEXT, approved_at TEXT,
  status TEXT NOT NULL DEFAULT 'approved' CHECK(status IN ('approved','revoked')));
CREATE TABLE audit_log(id INTEGER PRIMARY KEY, at TEXT NOT NULL, actor TEXT, action TEXT NOT NULL, detail_json TEXT);
-- down
DROP TABLE audit_log; DROP TABLE equivalences; DROP TABLE invoice_history; DROP TABLE quote_history;
DROP TABLE stock_items; DROP TABLE import_errors; DROP TABLE import_batches;
