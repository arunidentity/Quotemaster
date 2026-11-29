-- up
-- QuoteMaster 2.2 business-data layer. Additive: every V2.1 row (stock, quote and invoice history, equivalences,
-- corrections, rules, audit log) is preserved. import_batches is rebuilt only to drop its kind CHECK and add
-- provenance columns (the standard SQLite create-copy-drop-rename procedure; migrate() runs it with foreign keys off).
CREATE TABLE import_batches_v22(
  id INTEGER PRIMARY KEY, kind TEXT NOT NULL,
  filename TEXT, sha256 TEXT, imported_at TEXT NOT NULL, snapshot_asof TEXT, mapping_json TEXT,
  rows_total INTEGER, rows_ok INTEGER, rows_error INTEGER, rows_dup INTEGER,
  status TEXT NOT NULL DEFAULT 'committed' CHECK(status IN ('committed','rolled_back','superseded')), note TEXT,
  source_type TEXT, sheet_name TEXT, header_row INTEGER, currency TEXT, rows_excluded_total INTEGER DEFAULT 0,
  pre_import_backup TEXT, control_json TEXT);
INSERT INTO import_batches_v22(id,kind,filename,sha256,imported_at,snapshot_asof,mapping_json,rows_total,rows_ok,rows_error,rows_dup,status,note)
  SELECT id,kind,filename,sha256,imported_at,snapshot_asof,mapping_json,rows_total,rows_ok,rows_error,rows_dup,status,note FROM import_batches;
DROP TABLE import_batches;
ALTER TABLE import_batches_v22 RENAME TO import_batches;

-- inventory (Tally item-wise inventory movement): physical closing quantity is NOT available-to-promise
ALTER TABLE stock_items ADD COLUMN source_product_id TEXT;
ALTER TABLE stock_items ADD COLUMN alt_code TEXT;
ALTER TABLE stock_items ADD COLUMN opening_qty TEXT;
ALTER TABLE stock_items ADD COLUMN qty_in TEXT;
ALTER TABLE stock_items ADD COLUMN qty_out TEXT;
ALTER TABLE stock_items ADD COLUMN closing_value TEXT;
ALTER TABLE stock_items ADD COLUMN last_purchase_date TEXT;
ALTER TABLE stock_items ADD COLUMN last_sale_date TEXT;
ALTER TABLE stock_items ADD COLUMN last_sale_rate TEXT;
ALTER TABLE stock_items ADD COLUMN last_sale_customer TEXT;
ALTER TABLE stock_items ADD COLUMN qty_flag TEXT;
ALTER TABLE stock_items ADD COLUMN dedupe_key TEXT;
CREATE INDEX ix_stock_batch ON stock_items(batch_id);

-- invoice lines without catalogue numbers (Tally Invoice Items): description-based, identity via crosswalk
ALTER TABLE invoice_history ADD COLUMN voucher_type TEXT;
ALTER TABLE invoice_history ADD COLUMN lpo_no TEXT;
ALTER TABLE invoice_history ADD COLUMN sales_name TEXT;
ALTER TABLE invoice_history ADD COLUMN division TEXT;
ALTER TABLE invoice_history ADD COLUMN level1 TEXT;
ALTER TABLE invoice_history ADD COLUMN sales_value TEXT;
ALTER TABLE invoice_history ADD COLUMN product_key TEXT;
ALTER TABLE invoice_history ADD COLUMN dedupe_key TEXT;
ALTER TABLE invoice_history ADD COLUMN data_flags TEXT;
CREATE INDEX ix_ih_key ON invoice_history(dedupe_key);
CREATE INDEX ix_ih_pk ON invoice_history(product_key);
CREATE INDEX ix_ih_batch ON invoice_history(batch_id);
ALTER TABLE quote_history ADD COLUMN dedupe_key TEXT;

-- distinct dated control snapshot (Tally Stock Group Summary): never summed with inventory movement
CREATE TABLE stock_control_items(
  id INTEGER PRIMARY KEY, batch_id INTEGER NOT NULL REFERENCES import_batches(id),
  item_name TEXT NOT NULL, code TEXT, uom TEXT, qty TEXT, rate TEXT, value TEXT, source_ref TEXT, raw_json TEXT, dedupe_key TEXT);
CREATE INDEX ix_sc_batch ON stock_control_items(batch_id);

-- management sales/cost analytics (Sales YTD MI): no quantity, no catalogue code
CREATE TABLE sales_mi_lines(
  id INTEGER PRIMARY KEY, batch_id INTEGER NOT NULL REFERENCES import_batches(id),
  sale_date TEXT, voucher_no TEXT, customer TEXT, item TEXT, net_sales TEXT, recorded_cost TEXT, gross_profit TEXT,
  sales_name TEXT, division TEXT, source_ref TEXT, raw_json TEXT, dedupe_key TEXT);
CREATE INDEX ix_mi_batch ON sales_mi_lines(batch_id);
CREATE INDEX ix_mi_voucher ON sales_mi_lines(voucher_no);

-- customer / supplier invoiced value by year (revenue roll-ups; supplier = revenue ATTRIBUTED to a brand, not purchases)
CREATE TABLE year_rollups(
  id INTEGER PRIMARY KEY, batch_id INTEGER NOT NULL REFERENCES import_batches(id),
  dimension TEXT NOT NULL CHECK(dimension IN ('customer','supplier')), name TEXT NOT NULL, year INTEGER NOT NULL, amount TEXT, source_ref TEXT, dedupe_key TEXT);
CREATE INDEX ix_yr_batch ON year_rollups(batch_id);

-- open purchase orders (internal demand/follow-up only; NOT reservations, NOT sales)
CREATE TABLE pending_po_lines(
  id INTEGER PRIMARY KEY, batch_id INTEGER NOT NULL REFERENCES import_batches(id),
  po_date TEXT, po_no TEXT, party TEXT, item TEXT, code TEXT, uom TEXT, ordered_qty TEXT, pending_qty TEXT, rate TEXT,
  pending_amount TEXT, due_date TEXT, flag TEXT, source_ref TEXT, raw_json TEXT, dedupe_key TEXT);
CREATE INDEX ix_po_batch ON pending_po_lines(batch_id);

-- receivable snapshot (internal advisory only; no overdue days or default is ever inferred)
CREATE TABLE ar_balances(
  id INTEGER PRIMARY KEY, batch_id INTEGER NOT NULL REFERENCES import_batches(id),
  customer TEXT NOT NULL, net_balance TEXT, due TEXT, not_due TEXT, source_ref TEXT, raw_json TEXT, dedupe_key TEXT);
CREATE INDEX ix_ar_batch ON ar_balances(batch_id);

-- identities are kept apart: Tally ledger customers vs laboratory sites (leads). Linking needs human approval.
CREATE TABLE ledger_customers(
  id INTEGER PRIMARY KEY, batch_id INTEGER NOT NULL REFERENCES import_batches(id),
  name TEXT NOT NULL, address TEXT, phone TEXT, email TEXT, trn TEXT, source_ref TEXT, dedupe_key TEXT);
CREATE INDEX ix_lc_batch ON ledger_customers(batch_id);
CREATE TABLE lab_sites(
  id INTEGER PRIMARY KEY, batch_id INTEGER NOT NULL REFERENCES import_batches(id),
  site_name TEXT NOT NULL, group_name TEXT, emirate TEXT, city TEXT, technology TEXT, tally_ledger_name TEXT, source_ref TEXT, dedupe_key TEXT);
CREATE INDEX ix_ls_batch ON lab_sites(batch_id);
CREATE TABLE identity_links(
  id INTEGER PRIMARY KEY, ledger_name TEXT NOT NULL, site_name TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'suggested' CHECK(status IN ('suggested','approved','rejected')),
  approved_by TEXT, approved_at TEXT, UNIQUE(ledger_name, site_name));

-- supplier price lists / current supplier quotes (cost evidence; verified landed cost only when flagged so)
CREATE TABLE supplier_prices(
  id INTEGER PRIMARY KEY, batch_id INTEGER NOT NULL REFERENCES import_batches(id),
  supplier TEXT, quote_ref TEXT, quote_date TEXT, valid_until TEXT, sku TEXT NOT NULL, description TEXT, uom TEXT, pack_size TEXT,
  unit_price TEXT, currency TEXT, price_basis TEXT, landed_cost TEXT, source_ref TEXT, dedupe_key TEXT);
CREATE INDEX ix_sp_sku ON supplier_prices(sku);

-- product identity crosswalk: invoice description key -> catalogue code. Suggestions never count until approved.
CREATE TABLE product_identity(
  id INTEGER PRIMARY KEY, norm_key TEXT NOT NULL, catalogue_code TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'suggested'
    CHECK(status IN ('suggested','approved','rejected')),
  confidence REAL, evidence TEXT, specs_json TEXT, created_at TEXT NOT NULL, approved_by TEXT, approved_at TEXT,
  UNIQUE(norm_key, catalogue_code));
CREATE INDEX ix_pi_code ON product_identity(catalogue_code);

-- remembered column mappings per source type (the operator fixes a mapping once)
CREATE TABLE mapping_profiles(
  source_type TEXT PRIMARY KEY, sheet_name TEXT, header_row INTEGER, mapping_json TEXT NOT NULL, updated_at TEXT NOT NULL);
-- down
DROP TABLE mapping_profiles; DROP TABLE product_identity; DROP TABLE supplier_prices; DROP TABLE identity_links; DROP TABLE lab_sites;
DROP TABLE ledger_customers; DROP TABLE ar_balances; DROP TABLE pending_po_lines; DROP TABLE year_rollups; DROP TABLE sales_mi_lines;
DROP TABLE stock_control_items;

DROP INDEX IF EXISTS ix_stock_batch; DROP INDEX IF EXISTS ix_ih_key; DROP INDEX IF EXISTS ix_ih_pk; DROP INDEX IF EXISTS ix_ih_batch;
ALTER TABLE stock_items DROP COLUMN source_product_id;
ALTER TABLE stock_items DROP COLUMN alt_code;
ALTER TABLE stock_items DROP COLUMN opening_qty;
ALTER TABLE stock_items DROP COLUMN qty_in;
ALTER TABLE stock_items DROP COLUMN qty_out;
ALTER TABLE stock_items DROP COLUMN closing_value;
ALTER TABLE stock_items DROP COLUMN last_purchase_date;
ALTER TABLE stock_items DROP COLUMN last_sale_date;
ALTER TABLE stock_items DROP COLUMN last_sale_rate;
ALTER TABLE stock_items DROP COLUMN last_sale_customer;
ALTER TABLE stock_items DROP COLUMN qty_flag;
ALTER TABLE stock_items DROP COLUMN dedupe_key;
ALTER TABLE invoice_history DROP COLUMN voucher_type;
ALTER TABLE invoice_history DROP COLUMN lpo_no;
ALTER TABLE invoice_history DROP COLUMN sales_name;
ALTER TABLE invoice_history DROP COLUMN division;
ALTER TABLE invoice_history DROP COLUMN level1;
ALTER TABLE invoice_history DROP COLUMN sales_value;
ALTER TABLE invoice_history DROP COLUMN product_key;
ALTER TABLE invoice_history DROP COLUMN dedupe_key;
ALTER TABLE invoice_history DROP COLUMN data_flags;
ALTER TABLE quote_history DROP COLUMN dedupe_key;
-- note: import_batches keeps its widened shape on downgrade (V2.1 reads only status='committed').
