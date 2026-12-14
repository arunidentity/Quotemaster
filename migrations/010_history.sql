-- up
-- QuoteMaster 2.6.0 Quotation Intelligence and Historical Memory. Purely additive: no existing table is altered.
-- All rows are private business data and live only in the local database / private data package.
CREATE TABLE hist_batches(
  id INTEGER PRIMARY KEY, kind TEXT NOT NULL, started_at TEXT NOT NULL, finished_at TEXT,
  folder TEXT, status TEXT NOT NULL DEFAULT 'running' CHECK(status IN ('running','done','rolled_back','failed')),
  backup_path TEXT, counts_json TEXT NOT NULL DEFAULT '{}', note TEXT);
CREATE TABLE hist_documents(
  id INTEGER PRIMARY KEY, batch_id INTEGER REFERENCES hist_batches(id),
  sha256 TEXT NOT NULL, path TEXT NOT NULL, name TEXT NOT NULL, ext TEXT, size INTEGER,
  doc_class TEXT NOT NULL,             -- quotation | customer_rfq | customer_po | supplier_price_list | sales_history | customer_list | inventory | letter | image | other
  doc_state TEXT NOT NULL DEFAULT 'unique' CHECK(doc_state IN ('unique','duplicate','rejected')),
  duplicate_of INTEGER REFERENCES hist_documents(id),
  parse_state TEXT NOT NULL DEFAULT 'ok' CHECK(parse_state IN ('ok','partial','uncertain','rejected','not_parsed')),
  flags_json TEXT NOT NULL DEFAULT '[]', note TEXT, imported_at TEXT NOT NULL);
CREATE UNIQUE INDEX ux_hist_doc_sha ON hist_documents(sha256) WHERE doc_state<>'duplicate';
CREATE INDEX ix_hist_doc_class ON hist_documents(doc_class);
CREATE TABLE hist_quotes(
  id INTEGER PRIMARY KEY, doc_id INTEGER NOT NULL REFERENCES hist_documents(id),
  quote_key TEXT NOT NULL,             -- MIQS number when assigned, else 'UNNUMBERED:<fingerprint>'
  quote_no TEXT, number_state TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL CHECK(status IN ('final','draft','revised')),
  is_canonical INTEGER NOT NULL DEFAULT 1,   -- the version counted for statistics; others are kept but superseded
  quote_date TEXT, date_text TEXT,
  customer_id INTEGER REFERENCES customers(id), customer_name TEXT, customer_key TEXT,
  department TEXT, contact_name TEXT, email TEXT, phone TEXT, rfq_ref TEXT, trn TEXT, subject TEXT, title TEXT,
  currency TEXT, subtotal_fils INTEGER, vat_fils INTEGER, total_fils INTEGER,
  supplier_text TEXT, delivery TEXT, payment TEXT, validity TEXT, warranty TEXT,
  line_count INTEGER NOT NULL DEFAULT 0, priced_lines INTEGER NOT NULL DEFAULT 0,
  flags_json TEXT NOT NULL DEFAULT '[]', header_raw TEXT, created_at TEXT NOT NULL);
CREATE INDEX ix_hq_no ON hist_quotes(quote_no);
CREATE INDEX ix_hq_key ON hist_quotes(quote_key);
CREATE INDEX ix_hq_cust ON hist_quotes(customer_key);
CREATE INDEX ix_hq_date ON hist_quotes(quote_date);
CREATE TABLE hist_products(
  id INTEGER PRIMARY KEY, cat_key TEXT NOT NULL, catalogue TEXT NOT NULL, brand TEXT, brand_key TEXT NOT NULL DEFAULT '',
  pack TEXT, pack_key TEXT NOT NULL DEFAULT '', description TEXT, first_seen TEXT, last_seen TEXT, times_quoted INTEGER NOT NULL DEFAULT 0);
CREATE UNIQUE INDEX ux_hist_product ON hist_products(cat_key, brand_key, pack_key);
CREATE INDEX ix_hp_cat ON hist_products(cat_key);
CREATE TABLE hist_lines(
  id INTEGER PRIMARY KEY, quote_id INTEGER NOT NULL REFERENCES hist_quotes(id), product_id INTEGER REFERENCES hist_products(id),
  line_no INTEGER NOT NULL, rfq_no TEXT, is_alt INTEGER NOT NULL DEFAULT 0, section TEXT, uom TEXT, qty_text TEXT, qty_num TEXT,
  title TEXT, brand TEXT, coo TEXT, pack TEXT, spec TEXT, catalogue TEXT, cat_key TEXT,
  unit_price_fils INTEGER, unit_price_text TEXT, amount_fils INTEGER, currency TEXT,
  priced INTEGER NOT NULL DEFAULT 0, no_quote INTEGER NOT NULL DEFAULT 0,
  confidence TEXT NOT NULL DEFAULT 'exact' CHECK(confidence IN ('exact','heuristic')),
  trusted INTEGER NOT NULL DEFAULT 1,   -- 0 = excluded from price history until an operator verifies it
  flags_json TEXT NOT NULL DEFAULT '[]', src_ref TEXT, raw_json TEXT);
CREATE INDEX ix_hl_quote ON hist_lines(quote_id);
CREATE INDEX ix_hl_prod ON hist_lines(product_id);
CREATE INDEX ix_hl_cat ON hist_lines(cat_key);
CREATE TABLE hist_prices(
  id INTEGER PRIMARY KEY, product_id INTEGER REFERENCES hist_products(id), line_id INTEGER REFERENCES hist_lines(id),
  kind TEXT NOT NULL CHECK(kind IN ('quoted_selling','invoiced','supplier_list','supplier_cost','landed_cost')),
  price_fils INTEGER NOT NULL, currency TEXT NOT NULL, qty TEXT, as_of TEXT,
  customer_key TEXT, customer_name TEXT, doc_id INTEGER REFERENCES hist_documents(id), src_ref TEXT, verified INTEGER NOT NULL DEFAULT 0);
CREATE INDEX ix_hpr_prod ON hist_prices(product_id, kind);
CREATE TABLE hist_customer_candidates(
  customer_key TEXT PRIMARY KEY, name TEXT NOT NULL, loose_key TEXT, customer_id INTEGER REFERENCES customers(id),
  quotes INTEGER NOT NULL DEFAULT 0, first_date TEXT, last_date TEXT, state TEXT NOT NULL DEFAULT 'new' CHECK(state IN ('new','matched','activated','skipped')),
  possible_same_as TEXT);
CREATE TABLE hist_contact_candidates(
  id INTEGER PRIMARY KEY, customer_key TEXT NOT NULL, name TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('person','department')),
  quotes INTEGER NOT NULL DEFAULT 1, last_date TEXT, state TEXT NOT NULL DEFAULT 'new', UNIQUE(customer_key, name));
CREATE TABLE hist_number_audit(
  id INTEGER PRIMARY KEY, quote_no TEXT NOT NULL, found_in_docs INTEGER, ledger_state TEXT NOT NULL, decision TEXT NOT NULL DEFAULT 'pending',
  decided_at TEXT, actor TEXT, note TEXT);
CREATE UNIQUE INDEX ux_hna ON hist_number_audit(quote_no);
CREATE TABLE hist_conflicts(
  id INTEGER PRIMARY KEY, kind TEXT NOT NULL, ref TEXT, detail_json TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'open' CHECK(state IN ('open','resolved','ignored')), created_at TEXT NOT NULL);
CREATE TABLE hist_corrections(
  id INTEGER PRIMARY KEY, line_id INTEGER, field TEXT NOT NULL, old_value TEXT, new_value TEXT, actor TEXT, at TEXT NOT NULL, confirmed INTEGER NOT NULL DEFAULT 1);
CREATE TABLE amend_sessions(
  id INTEGER PRIMARY KEY, target_key TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE amend_log(
  id INTEGER PRIMARY KEY, session_id INTEGER NOT NULL REFERENCES amend_sessions(id), seq INTEGER NOT NULL, instruction TEXT NOT NULL,
  plan_json TEXT NOT NULL, before_json TEXT, after_json TEXT, state TEXT NOT NULL CHECK(state IN ('previewed','applied','undone','rejected')),
  material INTEGER NOT NULL DEFAULT 0, invalidates_approval INTEGER NOT NULL DEFAULT 0, at TEXT NOT NULL);
CREATE VIRTUAL TABLE hist_fts USING fts5(title, spec, catalogue, brand, customer, tokenize='unicode61 remove_diacritics 2');
-- down
DROP TABLE hist_fts; DROP TABLE amend_log; DROP TABLE amend_sessions; DROP TABLE hist_corrections; DROP TABLE hist_conflicts;
DROP TABLE hist_number_audit; DROP TABLE hist_contact_candidates; DROP TABLE hist_customer_candidates; DROP TABLE hist_prices;
DROP TABLE hist_lines; DROP TABLE hist_products; DROP TABLE hist_quotes; DROP TABLE hist_documents; DROP TABLE hist_batches;
