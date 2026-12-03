-- up
-- QuoteMaster 2.4.0: saved-quotation library (drafts and finalised quotations) and revision history. Additive.
CREATE TABLE quote_library(
  id INTEGER PRIMARY KEY,
  quote_key TEXT NOT NULL UNIQUE,            -- stable id of one quotation across drafts, revisions and re-exports
  number TEXT,                               -- MIQS number; empty while a draft has not been finalised
  customer TEXT, customer_id INTEGER, rfq_ref TEXT, quote_date TEXT,
  status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','final')),
  revision INTEGER NOT NULL DEFAULT 1,
  parent_key TEXT,                           -- the quotation this one was duplicated from (new enquiry)
  total TEXT, item_count INTEGER NOT NULL DEFAULT 0,
  search_text TEXT NOT NULL DEFAULT '',      -- lower-cased: number, customer, RFQ ref, catalogue numbers, descriptions
  job_json TEXT NOT NULL,
  formats TEXT, exported_at TEXT,
  source TEXT NOT NULL DEFAULT 'app',        -- app | folder import
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE INDEX ix_ql_number ON quote_library(number);
CREATE INDEX ix_ql_updated ON quote_library(updated_at);
CREATE INDEX ix_ql_status ON quote_library(status);
CREATE UNIQUE INDEX ux_ql_number ON quote_library(number) WHERE number<>'';
CREATE TABLE quote_revisions(
  id INTEGER PRIMARY KEY, quote_key TEXT NOT NULL, revision INTEGER NOT NULL, number TEXT, job_json TEXT NOT NULL, saved_at TEXT NOT NULL, note TEXT);
CREATE INDEX ix_qr_key ON quote_revisions(quote_key);
-- down
DROP TABLE quote_revisions; DROP TABLE quote_library;
