-- up
-- QuoteMaster 2.4.3: persistent, human-reviewed Opportunity Radar actions. Additive; imported records are untouched.
CREATE TABLE opportunity_reviews(
  opportunity_key TEXT PRIMARY KEY,
  status TEXT NOT NULL DEFAULT 'new' CHECK(status IN ('new','investigate','approved_to_contact','contacted','completed','not_relevant')),
  note TEXT NOT NULL DEFAULT '', owner TEXT NOT NULL DEFAULT '', source_ref TEXT,
  updated_at TEXT NOT NULL);
CREATE TABLE opportunity_review_events(
  id INTEGER PRIMARY KEY, opportunity_key TEXT NOT NULL, status TEXT NOT NULL,
  note TEXT NOT NULL DEFAULT '', owner TEXT NOT NULL DEFAULT '', changed_at TEXT NOT NULL);
CREATE INDEX ix_ore_key ON opportunity_review_events(opportunity_key, id);
-- down
DROP TABLE opportunity_review_events;
DROP TABLE opportunity_reviews;
