# Database schema

One PostgreSQL 16 server (`postgres` service) holds three databases. They are created the
first time the `pg-data` volume starts, by `infra/postgres/init/01_databases_and_roles.sh`.

| Database | Owner | Purpose | Written by | Read by |
|---|---|---|---|---|
| `sqlagent` (`POSTGRES_DB`) | `POSTGRES_USER` | Gold star schema and views | Gold loader (`pipeline/gold/load_postgres.py`) | Grafana as `grafana_ro` |
| `sandbox` | `POSTGRES_USER` | Demo shop tables the agent runs user queries against | `sandbox-seed` service (`sandbox/seed.py`) | Agent / API as `sandbox_ro` |
| `airflow` | `airflow` | Airflow metadata | Airflow | Airflow |

## Roles

| Role | Rights | Safety settings |
|---|---|---|
| `POSTGRES_USER` (default `sqlagent`) | owner of `sqlagent` and `sandbox` | used only by the loader and the seed job |
| `sandbox_ro` | `CONNECT` on `sandbox`, `USAGE` on schema `shop`, `SELECT` on its tables; no access to `sqlagent` | `default_transaction_read_only=on`, `statement_timeout=3s`, `idle_in_transaction_session_timeout=10s`, 20 connections max, `search_path=shop` |
| `grafana_ro` | `CONNECT` on `sqlagent`, `SELECT` on current and future Gold tables and views | `default_transaction_read_only=on`, `statement_timeout=10s` |
| `airflow` | owner of `airflow` | - |

No role except the owner can create objects in `public` (`REVOKE CREATE ... FROM PUBLIC`).
On top of the role settings, the agent itself (`sandbox/db.py`, `agent.execute_readonly`) refuses
destructive SQL, accepts only one `SELECT`, runs it in a `READ ONLY` transaction with a statement
timeout and always rolls back. `Sandbox()` refuses to start with a superuser / createrole / createdb /
bypassrls role unless `SANDBOX_ALLOW_PRIVILEGED=1`.

## `sandbox` database, schema `shop`

Created by `sandbox/seed.py` from `agent.SCHEMA_DDL`, so the agent's schema checks and real execution
agree. Fixed first rows (same as the SQLite demo) + Faker rows with seed 42; idempotent upserts.

| Table | Columns | Rows (defaults) |
|---|---|---|
| `customers` | `id` PK, `name`, `email`, `city` | 500 (`SANDBOX_CUSTOMERS`) |
| `orders` | `id` PK, `customer_id` -> customers, `total_amount`, `order_date`, `status` | 3000 (`SANDBOX_ORDERS`) |
| `employees` | `id` PK, `name`, `salary`, `department_id` | 120 (`SANDBOX_EMPLOYEES`) |

## `sqlagent` database: Gold star schema (`sql/gold/star_schema.sql`)

```
dim_date (date_key PK)          dim_user (user_key PK, user_hash UNIQUE)
        \                         /
         fact_query_events (event_id PK) --- dim_error_category (category_key PK)
```

| Table | Key | Notes |
|---|---|---|
| `fact_query_events` | `event_id` (PK) | one row per query event. `date_key`, `user_key`, `category_key` (NULL when no error), `dialect_code`, `sql_fingerprint`, `has_error`, `validation_status`, `execution_ms`, `retry_count`, `event_ts`, `session_key`, `database_name`, `event_type`, `source`, `analysis_status`, `approved`, `fixed_in_session`, `fix_method`, `seconds_to_fix`, `is_late`, `sql_masked` (values replaced by `?`), `loaded_at` |
| `dim_date` | `date_key` (e.g. 20261211) | year, month, day, ISO day of week |
| `dim_user` | `user_key` | `user_hash` only: the raw user id is hashed with `SILVER_SALT` in Silver and never reaches Gold |
| `dim_error_category` | `category_key` | the 9 agent categories (6 ML classes + `CONSTRAINT_VIOLATION`, `LOGICAL_SUSPECTED`, `EXECUTION_ERROR`) |
| `stg_fact_query_events` | - | UNLOGGED staging table, rebuilt by every load, then merged into the fact table |

Indexes: `fact_query_events` on `date_key`, `category_key`, `user_key`, `event_ts`.

Views (always consistent with the fact table; Grafana reads them):

| View | Content |
|---|---|
| `gold_daily_summary` | per day: queries, failed queries, error rate, user fixes, fix rate, average seconds to fix, active users, late events |
| `gold_error_categories` | failed queries and fix rate per error category |
| `gold_error_trend` | failed queries per day and category |
| `gold_correction_success` | fixes by the agent (verified) vs by users later in the session |
| `gold_feedback_quality` | approved / rejected corrections |
| `gold_user_summary` | per hashed user |

Load guarantees: the Gold job checks the fact table first (`pipeline/gold/quality.py`, 13 rules; a
failure stops the job before anything is written), loads through the staging table keyed on
`event_id` (re-running the same day does not duplicate rows), then reconciles Gold totals with Silver.

## Data lake (MinIO, Delta Lake)

| Bucket / path | Layer | Written by |
|---|---|---|
| `s3a://bronze/events` | raw valid events, append + MERGE on `event_id` | `spark-bronze` (streaming), historical loader |
| `s3a://quarantine/bronze_events` | Bronze rows that failed quality checks | `spark-bronze` |
| `s3a://silver/events` | cleaned, deduplicated, user id hashed, SQL masked | Silver job |
| `s3a://quarantine/silver_events` | Silver rejects (raw SQL redacted) | Silver job |
| `s3a://silver/sessions`, `s3a://silver/error_fix_pairs` | sessions and mined error -> fix pairs | mining job |
| `s3a://gold/fact_query_events` | Gold fact table (Delta copy of what is loaded to PostgreSQL) | Gold job |
