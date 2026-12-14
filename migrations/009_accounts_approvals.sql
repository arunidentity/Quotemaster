-- up
-- QuoteMaster 2.5.0: user accounts, roles, submission / approval state and an append-only, hash-chained activity log. Additive.
CREATE TABLE users(
  id INTEGER PRIMARY KEY,
  username TEXT NOT NULL UNIQUE COLLATE NOCASE,
  display_name TEXT NOT NULL,
  role TEXT NOT NULL CHECK(role IN ('administrator','manager','sales_engineer','coordinator')),
  pw_salt TEXT NOT NULL, pw_hash TEXT NOT NULL, pw_iter INTEGER NOT NULL,
  active INTEGER NOT NULL DEFAULT 1,
  must_change INTEGER NOT NULL DEFAULT 0,
  failed_attempts INTEGER NOT NULL DEFAULT 0,
  locked_until TEXT,
  exchange_key TEXT NOT NULL,                 -- per-user key that signs approval packages exchanged between computers
  created_at TEXT NOT NULL, created_by TEXT, last_login TEXT);
CREATE TABLE site_info(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE activity_log(
  id INTEGER PRIMARY KEY,
  at TEXT NOT NULL,
  event TEXT NOT NULL,
  actor TEXT NOT NULL DEFAULT '', role TEXT NOT NULL DEFAULT '',
  quote_key TEXT NOT NULL DEFAULT '', number TEXT NOT NULL DEFAULT '', revision INTEGER,
  snapshot_hash TEXT NOT NULL DEFAULT '', comment TEXT NOT NULL DEFAULT '',
  detail_json TEXT NOT NULL DEFAULT '{}',
  prev_hash TEXT NOT NULL, hash TEXT NOT NULL);
CREATE INDEX ix_al_key ON activity_log(quote_key);
CREATE INDEX ix_al_event ON activity_log(event);
CREATE TRIGGER al_no_update BEFORE UPDATE ON activity_log BEGIN SELECT RAISE(ABORT, 'the activity log is append-only'); END;
CREATE TRIGGER al_no_delete BEFORE DELETE ON activity_log BEGIN SELECT RAISE(ABORT, 'the activity log is append-only'); END;
ALTER TABLE quote_library ADD COLUMN submit_state TEXT NOT NULL DEFAULT '';
ALTER TABLE quote_library ADD COLUMN prepared_by TEXT NOT NULL DEFAULT '';
ALTER TABLE quote_library ADD COLUMN submitted_by TEXT NOT NULL DEFAULT '';
ALTER TABLE quote_library ADD COLUMN submitted_at TEXT NOT NULL DEFAULT '';
ALTER TABLE quote_library ADD COLUMN submitted_hash TEXT NOT NULL DEFAULT '';
ALTER TABLE quote_library ADD COLUMN decided_by TEXT NOT NULL DEFAULT '';
ALTER TABLE quote_library ADD COLUMN decided_at TEXT NOT NULL DEFAULT '';
ALTER TABLE quote_library ADD COLUMN decision_comment TEXT NOT NULL DEFAULT '';
CREATE INDEX ix_ql_submit ON quote_library(submit_state);
-- down
DROP INDEX ix_ql_submit;
ALTER TABLE quote_library DROP COLUMN decision_comment;
ALTER TABLE quote_library DROP COLUMN decided_at;
ALTER TABLE quote_library DROP COLUMN decided_by;
ALTER TABLE quote_library DROP COLUMN submitted_hash;
ALTER TABLE quote_library DROP COLUMN submitted_at;
ALTER TABLE quote_library DROP COLUMN submitted_by;
ALTER TABLE quote_library DROP COLUMN prepared_by;
ALTER TABLE quote_library DROP COLUMN submit_state;
DROP TRIGGER al_no_delete; DROP TRIGGER al_no_update;
DROP TABLE activity_log; DROP TABLE site_info; DROP TABLE users;
