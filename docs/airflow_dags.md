# Airflow DAGs

Airflow 2.10.5 runs in Docker (`airflow-init`, `airflow-scheduler`, `airflow-webserver`) with the
LocalExecutor and its metadata in the `airflow` PostgreSQL database. UI: http://localhost:8080
(user/password from `.env`, default `admin` / `admin`). All DAGs start **paused**: unpause them in the
UI (or `scripts/e2e_verify.py` does it for `sql_agent_pipeline`).

The image (`Dockerfile.pipeline`) contains Java 17, PySpark 3.5.1, Delta 3.2.0 and the Spark jars
(pre-downloaded at build time), so every task runs its Spark job in local mode inside the Airflow
container with the project code mounted at `/opt/project`.

| DAG id | File | Schedule | Tasks | Purpose |
|---|---|---|---|---|
| `sql_agent_pipeline` | `pipeline_dag.py` | `@daily`, `max_active_runs=1` | `silver_clean` >> `sessions_and_pairs` >> `gold_build_load_reconcile` | **The** daily batch pipeline |
| `bronze_pipeline` | `bronze_dag.py` | `@daily` | `streaming_health_check` >> `delta_maintenance` | Checks the Bronze stream is alive, then OPTIMIZE / VACUUM |
| `bronze_historical_load` | `bronze_dag.py` | manual | `historical_load` | Loads `error_dataset_verified.csv` into Bronze once (idempotent MERGE) |
| `silver_dag` | `silver_dag.py` | manual | `run_silver` | Re-run only Silver |
| `sessions_mining` | `sessions_mining_dag.py` | manual | `sessions_and_pairs` | Re-run only sessions + mining |
| `ml_training` | `sessions_mining_dag.py` | manual | `train_classifier` | Re-train the 6-class classifier; writes `models/error_classifier` and `docs/reports/ml_evaluation.md` |
| `gold_pipeline` | `gold_dag.py` | manual | `build_load_reconcile` | Re-run only Gold |
| `gold_backfill` | `gold_dag.py` | manual, config `{"start": "YYYY-MM-DD", "end": "YYYY-MM-DD"}` | `backfill` | Rebuild a date range |

## Why one chained DAG

Silver, mining and Gold used to be three separate `@daily` DAGs that all started at midnight, so Gold
could read Silver while Silver was still being written. Now only `sql_agent_pipeline` is scheduled and
it runs the steps in order; a failed step stops the chain (and the Gold quality check blocks a bad
fact table before the PostgreSQL load). The single-step DAGs stay for manual re-runs.

## Retries and idempotency

Every task: 2 retries, 2 minutes apart, 1 hour timeout. Retrying is safe: Bronze and Silver MERGE on
`event_id`, mining and the Gold Delta table are recomputed from all of Silver and overwritten, and the
PostgreSQL load goes through a staging table merged on `event_id`.

## Monitoring

The batch jobs push `pipeline_<job>_*` metrics (row counts, quality results,
`pipeline_<job>_last_success_unixtime`) to the Pushgateway, which Prometheus scrapes. Airflow's own
health: `GET http://localhost:8080/health` (scheduler + metadata DB).

## Environment (set in `docker-compose.yml`)

`PROJECT_ROOT=/opt/project`, `MINIO_*`, `GOLD_PG_DSN`, `SILVER_SALT` (required), `PUSHGATEWAY_URL`,
`SPARK_MASTER=local[2]`.
