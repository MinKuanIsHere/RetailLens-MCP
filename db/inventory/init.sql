CREATE TABLE stores (store_id text PRIMARY KEY, name text NOT NULL, region text NOT NULL);
CREATE TABLE items (item_id text PRIMARY KEY, name text NOT NULL, category text NOT NULL);
CREATE TABLE stock_levels (
  store_id text NOT NULL, item_id text NOT NULL,
  qty_on_hand int NOT NULL, safety_stock int NOT NULL, snapshot_at timestamptz NOT NULL,
  PRIMARY KEY (store_id, item_id));
CREATE TABLE inbound (id serial PRIMARY KEY, store_id text NOT NULL, item_id text NOT NULL, qty int NOT NULL, eta timestamptz NOT NULL);
