#!/bin/sh
set -e
psql -v ON_ERROR_STOP=1 -U postgres <<SQL
CREATE ROLE mcp_reader LOGIN PASSWORD 'reader_pw';
CREATE ROLE writer LOGIN PASSWORD 'writer_pw';
ALTER ROLE mcp_reader SET default_transaction_read_only = on;
ALTER ROLE mcp_reader SET statement_timeout = '5s';
CREATE DATABASE inventory;
CREATE DATABASE sales;
CREATE DATABASE cost;
SQL
for d in inventory sales cost; do
  psql -v ON_ERROR_STOP=1 -U postgres -d "$d" -f "/schemas/$d.sql"
  psql -v ON_ERROR_STOP=1 -U postgres -d "$d" <<SQL
REVOKE ALL ON DATABASE $d FROM PUBLIC;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT CONNECT ON DATABASE $d TO mcp_reader, writer;
GRANT USAGE ON SCHEMA public TO mcp_reader, writer;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO mcp_reader;
GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE ON ALL TABLES IN SCHEMA public TO writer;
GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA public TO writer;
SQL
done
