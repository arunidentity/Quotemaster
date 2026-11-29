-- up
-- QuoteMaster 2.4.0: real-data activation. Additive: nothing existing is removed or rewritten.
-- Customer Master: branch, ledger group, customer type, provenance; aliases; review queue for uncertain duplicates.
ALTER TABLE customers ADD COLUMN branch TEXT;
ALTER TABLE customers ADD COLUMN ledger_group TEXT;
ALTER TABLE customers ADD COLUMN customer_type TEXT NOT NULL DEFAULT 'manual' CHECK(customer_type IN ('existing','prospect','manual'));
ALTER TABLE customers ADD COLUMN website TEXT;
ALTER TABLE customers ADD COLUMN source TEXT;
ALTER TABLE customers ADD COLUMN source_batch INTEGER;
ALTER TABLE customer_contacts ADD COLUMN source_batch INTEGER;
CREATE TABLE customer_aliases(
  id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL REFERENCES customers(id), alias TEXT NOT NULL, alias_key TEXT NOT NULL,
  source TEXT, source_batch INTEGER, created_at TEXT NOT NULL);
CREATE UNIQUE INDEX ux_alias_key ON customer_aliases(alias_key);
CREATE TABLE customer_review(
  id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL, other_id INTEGER NOT NULL, reason TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','kept_separate','merged')), created_at TEXT NOT NULL, resolved_at TEXT);
CREATE UNIQUE INDEX ux_review_pair ON customer_review(customer_id, other_id);
-- staging rows of a customer-list import (provenance and import history; the live data is in customers)
CREATE TABLE customer_import_rows(
  id INTEGER PRIMARY KEY, batch_id INTEGER NOT NULL REFERENCES import_batches(id), name TEXT, code TEXT, group_name TEXT, branch TEXT, address TEXT,
  city TEXT, emirate TEXT, country TEXT, phone TEXT, email TEXT, trn TEXT, payment_terms TEXT, website TEXT, customer_type TEXT,
  contact_person TEXT, contact_role TEXT, contact_phone TEXT, contact_email TEXT, dedupe_key TEXT, source_ref TEXT, raw_json TEXT);
-- Manufacturer price lists (successive revisions kept; nothing here is a verified landed cost)
CREATE TABLE price_list_items(
  id INTEGER PRIMARY KEY, batch_id INTEGER NOT NULL REFERENCES import_batches(id), manufacturer TEXT, sku TEXT, description TEXT, pack_size TEXT, uom TEXT,
  currency TEXT, list_price TEXT, discount TEXT, net_price TEXT, effective_date TEXT, list_version TEXT, dedupe_key TEXT, source_ref TEXT, raw_json TEXT);
CREATE INDEX ix_pl_sku ON price_list_items(sku);
CREATE INDEX ix_pl_batch ON price_list_items(batch_id);
-- down
DROP TABLE price_list_items; DROP TABLE customer_import_rows; DROP TABLE customer_review; DROP TABLE customer_aliases;
ALTER TABLE customer_contacts DROP COLUMN source_batch;
ALTER TABLE customers DROP COLUMN source_batch; ALTER TABLE customers DROP COLUMN source; ALTER TABLE customers DROP COLUMN website;
ALTER TABLE customers DROP COLUMN customer_type; ALTER TABLE customers DROP COLUMN ledger_group; ALTER TABLE customers DROP COLUMN branch;
