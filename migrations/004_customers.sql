-- up
-- QuoteMaster 2.3.1 Customer Master. Purely additive: no existing table is touched.
-- Business data stays local; the application never ships customer records.
CREATE TABLE customers(
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,                 -- the only mandatory field
  name_key TEXT NOT NULL,             -- normalised name used for duplicate detection
  code TEXT, address TEXT, city TEXT, emirate TEXT, country TEXT,
  phone TEXT, email TEXT, trn TEXT, payment_terms TEXT, notes TEXT,
  status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','archived')),
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE UNIQUE INDEX ux_customers_active_name ON customers(name_key) WHERE status='active';
CREATE INDEX ix_customers_name ON customers(name COLLATE NOCASE);
CREATE TABLE customer_contacts(
  id INTEGER PRIMARY KEY,
  customer_id INTEGER NOT NULL REFERENCES customers(id),
  name TEXT NOT NULL,                 -- exactly as it should appear after 'Attn:' (titles and capitalisation kept)
  role TEXT, phone TEXT, email TEXT, notes TEXT,
  status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','archived')),
  last_used_at TEXT, created_at TEXT NOT NULL);
CREATE UNIQUE INDEX ux_contacts_active ON customer_contacts(customer_id, LOWER(name)) WHERE status='active';
CREATE INDEX ix_contacts_customer ON customer_contacts(customer_id);
-- down
DROP TABLE customer_contacts; DROP TABLE customers;
