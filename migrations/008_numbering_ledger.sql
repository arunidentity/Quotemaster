-- up
-- QuoteMaster 2.5.0: append-only, hash-chained MIQS numbering ledger and export recovery state. Additive.
CREATE TABLE numbering_ledger(
  id INTEGER PRIMARY KEY,
  at TEXT NOT NULL,
  event TEXT NOT NULL CHECK(event IN ('baseline','issued','adopted','legacy','released','revision','reexport','export_pending','export_done','export_failed','rejected')),
  number TEXT NOT NULL DEFAULT '',
  quote_key TEXT NOT NULL DEFAULT '',
  revision INTEGER,
  actor TEXT NOT NULL DEFAULT '',
  detail_json TEXT NOT NULL DEFAULT '{}',
  prev_hash TEXT NOT NULL,
  hash TEXT NOT NULL);
CREATE UNIQUE INDEX ux_nl_number ON numbering_ledger(number) WHERE event IN ('issued','adopted','legacy');
CREATE UNIQUE INDEX ux_nl_key ON numbering_ledger(quote_key) WHERE event IN ('issued','adopted','legacy');
CREATE INDEX ix_nl_number ON numbering_ledger(number);
CREATE INDEX ix_nl_key ON numbering_ledger(quote_key);
CREATE TRIGGER nl_no_update BEFORE UPDATE ON numbering_ledger BEGIN SELECT RAISE(ABORT, 'the numbering ledger is append-only'); END;
CREATE TRIGGER nl_no_delete BEFORE DELETE ON numbering_ledger BEGIN SELECT RAISE(ABORT, 'the numbering ledger is append-only'); END;
ALTER TABLE quote_library ADD COLUMN export_state TEXT NOT NULL DEFAULT '';
ALTER TABLE quote_library ADD COLUMN export_error TEXT;
-- down
DROP TRIGGER nl_no_delete; DROP TRIGGER nl_no_update;
DROP TABLE numbering_ledger;
ALTER TABLE quote_library DROP COLUMN export_error;
ALTER TABLE quote_library DROP COLUMN export_state;
