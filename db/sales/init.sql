CREATE TABLE members (member_id text PRIMARY KEY, name text NOT NULL, phone text NOT NULL);
CREATE TABLE transactions (
  txn_id bigserial PRIMARY KEY, store_id text NOT NULL, ts timestamptz NOT NULL,  -- UTC
  member_id text, total numeric(12,0) NOT NULL);
CREATE INDEX ON transactions (store_id, ts);
CREATE TABLE transaction_lines (
  txn_id bigint NOT NULL REFERENCES transactions, item_id text NOT NULL,
  qty int NOT NULL, unit_price numeric(10,0) NOT NULL);
CREATE INDEX ON transaction_lines (txn_id);
