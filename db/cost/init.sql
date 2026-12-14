CREATE TABLE suppliers (supplier_id text PRIMARY KEY, name text NOT NULL);
CREATE TABLE purchase_costs (
  item_id text NOT NULL, supplier_id text NOT NULL REFERENCES suppliers,
  unit_cost numeric(10,2) NOT NULL, valid_from date NOT NULL, PRIMARY KEY (item_id, valid_from));
CREATE TABLE store_opex (
  store_id text NOT NULL, month text NOT NULL,  -- 'YYYY-MM'
  rent numeric(12,0) NOT NULL, labor numeric(12,0) NOT NULL, utilities numeric(12,0) NOT NULL,
  PRIMARY KEY (store_id, month));
