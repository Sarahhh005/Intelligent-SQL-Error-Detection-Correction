"""The daily batch pipeline as ONE chained DAG: Silver -> sessions + mining -> Gold.

Before, silver_dag, sessions_mining and gold_pipeline were three separate @daily DAGs that
all started at midnight, so Gold could read Silver while Silver was still being written.
They are now manual-only (schedule=None, kept for re-running one step), and this DAG runs
the steps in order. A failed step stops the chain: Gold never loads PostgreSQL from a
half-written Silver table (and gold.quality.check_fact blocks a bad fact table).

Each task is a Spark job in local mode inside the Airflow container (image
Dockerfile.pipeline). The jobs are idempotent (Silver MERGEs on event_id, mining and Gold
recompute from Silver and overwrite, the PostgreSQL load merges on event_id), so retries are
safe.
"""
import os
from datetime import datetime, timedelta

try:  # Airflow 3
    from airflow.sdk import DAG
    from airflow.providers.standard.operators.bash import BashOperator
except ImportError:  # Airflow 2
    from airflow import DAG
    from airflow.operators.bash import BashOperator

ROOT = os.environ.get(
    "PROJECT_ROOT",
    os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")),
)
PY = os.environ.get("PIPELINE_PYTHON", "python")
RUN = f"cd {ROOT} && PYTHONPATH={ROOT}/src {PY} -m"

default_args = {
    "owner": "pipeline",
    "retries": 2,
    "retry_delay": timedelta(minutes=2),
    "execution_timeout": timedelta(hours=1),
}

with DAG(
    dag_id="sql_agent_pipeline",
    description="Silver -> sessions and error-fix mining -> Gold build, PostgreSQL load, reconciliation",
    start_date=datetime(2026, 12, 1),
    schedule="@daily",
    catchup=False,
    max_active_runs=1,
    default_args=default_args,
    tags=["pipeline", "silver", "mining", "gold"],
) as dag:
    silver = BashOperator(
        task_id="silver_clean",
        bash_command=f"{RUN} sql_agent.pipeline.silver.clean_job",
    )
    mining = BashOperator(
        task_id="sessions_and_pairs",
        bash_command=f"{RUN} sql_agent.pipeline.mining",
    )
    gold = BashOperator(
        task_id="gold_build_load_reconcile",
        bash_command=f"{RUN} sql_agent.pipeline.gold.aggregations",
    )

    silver >> mining >> gold
