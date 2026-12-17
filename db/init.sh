#!/bin/sh
# One reader account per department MCP server. Each may CONNECT only to the databases its
# department reads (departments.yaml); all readers are SELECT-only, read-only, 5 s timeout.
set -e
psql -v ON_ERROR_STOP=1 -U postgres <<SQL
CREATE ROLE ops_reader LOGIN PASSWORD 'ops_pw';
CREATE ROLE sales_reader LOGIN PASSWORD 'sales_pw';
CREATE ROLE fin_reader LOGIN PASSWORD 'fin_pw';
CREATE ROLE writer LOGIN PASSWORD 'writer_pw';
ALTER ROLE ops_reader SET default_transaction_read_only = on;
ALTER ROLE sales_reader SET default_transaction_read_only = on;
ALTER ROLE fin_reader SET default_transaction_read_only = on;
ALTER ROLE ops_reader SET statement_timeout = '5s';
ALTER ROLE sales_reader SET statement_timeout = '5s';
ALTER ROLE fin_reader SET statement_timeout = '5s';
CREATE DATABASE inventory;
CREATE DATABASE sales;
CREATE DATABASE cost;
SQL
readers_for() {
  case "$1" in
    inventory) echo "ops_reader, sales_reader, fin_reader" ;;
    sales)     echo "ops_reader, sales_reader, fin_reader" ;;
    cost)      echo "fin_reader" ;;
  esac
}
for d in inventory sales cost; do
  readers=$(readers_for "$d")
  psql -v ON_ERROR_STOP=1 -U postgres -d "$d" -f "/schemas/$d.sql"
  psql -v ON_ERROR_STOP=1 -U postgres -d "$d" <<SQL
REVOKE ALL ON DATABASE $d FROM PUBLIC;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT CONNECT ON DATABASE $d TO $readers, writer;
GRANT USAGE ON SCHEMA public TO $readers, writer;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO $readers;
GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE ON ALL TABLES IN SCHEMA public TO writer;
GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA public TO writer;
SQL
done
