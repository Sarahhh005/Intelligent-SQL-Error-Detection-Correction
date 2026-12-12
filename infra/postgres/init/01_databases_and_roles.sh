#!/bin/bash
# Runs once, the first time the PostgreSQL volume is created.
#
# Databases:
#   sqlagent  (POSTGRES_DB)  Gold star schema and views, owned by POSTGRES_USER
#   sandbox                  demo tables the agent runs user queries against
#   airflow                  Airflow metadata
#
# Roles:
#   sandbox_ro   LOGIN, SELECT only on sandbox.shop, read-only by default, 3 s timeout
#   grafana_ro   LOGIN, SELECT only on the Gold tables and views
#   airflow      owner of the airflow database
set -euo pipefail

: "${SANDBOX_RO_PASSWORD:?SANDBOX_RO_PASSWORD is required}"
: "${GRAFANA_RO_PASSWORD:?GRAFANA_RO_PASSWORD is required}"
: "${AIRFLOW_DB_PASSWORD:?AIRFLOW_DB_PASSWORD is required}"

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v sandbox_pw="$SANDBOX_RO_PASSWORD" \
  -v grafana_pw="$GRAFANA_RO_PASSWORD" \
  -v airflow_pw="$AIRFLOW_DB_PASSWORD" <<'EOSQL'
CREATE ROLE sandbox_ro LOGIN PASSWORD :'sandbox_pw'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS
  CONNECTION LIMIT 20;
ALTER ROLE sandbox_ro SET default_transaction_read_only = on;
ALTER ROLE sandbox_ro SET statement_timeout = '3s';
ALTER ROLE sandbox_ro SET idle_in_transaction_session_timeout = '10s';

CREATE ROLE grafana_ro LOGIN PASSWORD :'grafana_pw'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
ALTER ROLE grafana_ro SET default_transaction_read_only = on;
ALTER ROLE grafana_ro SET statement_timeout = '10s';

CREATE ROLE airflow LOGIN PASSWORD :'airflow_pw';

CREATE DATABASE sandbox;
CREATE DATABASE airflow OWNER airflow;

-- Gold database: grafana_ro may read, never write. Tables are created later by the
-- Gold loader (as POSTGRES_USER), so grant on future tables too.
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT CONNECT ON DATABASE :"DBNAME" TO grafana_ro;
GRANT USAGE ON SCHEMA public TO grafana_ro;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO grafana_ro;
REVOKE CONNECT ON DATABASE :"DBNAME" FROM sandbox_ro;
EOSQL

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname sandbox <<'EOSQL'
REVOKE ALL ON DATABASE sandbox FROM PUBLIC;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT CONNECT ON DATABASE sandbox TO sandbox_ro;
CREATE SCHEMA shop;
GRANT USAGE ON SCHEMA shop TO sandbox_ro;
ALTER DEFAULT PRIVILEGES IN SCHEMA shop GRANT SELECT ON TABLES TO sandbox_ro;
ALTER ROLE sandbox_ro IN DATABASE sandbox SET search_path = shop;
EOSQL

echo "databases and roles created"
