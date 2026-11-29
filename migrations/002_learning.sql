-- up
CREATE TABLE corrections(
  id INTEGER PRIMARY KEY, at TEXT NOT NULL, kind TEXT NOT NULL, rfq_ref TEXT, field TEXT,
  original_value TEXT, approved_value TEXT NOT NULL, rationale TEXT NOT NULL, source TEXT NOT NULL, approver TEXT NOT NULL);
CREATE TABLE rules(
  id INTEGER PRIMARY KEY, rule_type TEXT NOT NULL, payload_json TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'quarantine' CHECK(status IN ('quarantine','rejected','active','retired')),
  correction_id INTEGER REFERENCES corrections(id), created_at TEXT NOT NULL,
  promoted_by TEXT, promoted_at TEXT, retired_at TEXT, ruleset_version INTEGER);
CREATE TABLE rule_evals(
  id INTEGER PRIMARY KEY, rule_id INTEGER NOT NULL REFERENCES rules(id), at TEXT NOT NULL, dataset_version TEXT,
  suite_n INTEGER, holdout_n INTEGER, base_pass TEXT, cand_pass TEXT, base_holdout_pass TEXT, cand_holdout_pass TEXT,
  false_matches_base INTEGER, false_matches_cand INTEGER, verdict TEXT, detail_json TEXT);
CREATE TABLE ruleset_versions(version INTEGER PRIMARY KEY, at TEXT NOT NULL, action TEXT, by TEXT, active_rule_ids TEXT);
-- down
DROP TABLE ruleset_versions; DROP TABLE rule_evals; DROP TABLE rules; DROP TABLE corrections;
