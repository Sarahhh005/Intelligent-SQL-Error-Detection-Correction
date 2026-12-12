"""The Airflow DAG files: ids, schedules and the Silver -> mining -> Gold chain.

Airflow is not installed in the test environment, so a minimal stand-in records what each
DAG file declares. The real parse check runs in Docker (`airflow dags list-import-errors`
in the airflow-init service).
"""
import importlib.util
import sys
import types
from pathlib import Path

import pytest

DAGS = Path(__file__).resolve().parents[2] / "airflow" / "dags"


class _DAG:
    current = None
    created = []

    def __init__(self, dag_id, schedule=None, **kw):
        self.dag_id, self.schedule, self.kw, self.tasks = dag_id, schedule, kw, {}
        _DAG.created.append(self)

    def __enter__(self):
        _DAG.current = self
        return self

    def __exit__(self, *exc):
        _DAG.current = None


class _Op:
    def __init__(self, task_id, **kw):
        self.task_id, self.kw, self.downstream = task_id, kw, []
        _DAG.current.tasks[task_id] = self

    def __rshift__(self, other):
        self.downstream.append(other.task_id)
        return other


@pytest.fixture()
def load_dag(monkeypatch):
    airflow = types.ModuleType("airflow")
    airflow.DAG = _DAG
    ops = types.ModuleType("airflow.operators")
    bash = types.ModuleType("airflow.operators.bash")
    bash.BashOperator = _Op
    py = types.ModuleType("airflow.operators.python")
    py.PythonOperator = _Op
    for name, mod in {"airflow": airflow, "airflow.operators": ops,
                      "airflow.operators.bash": bash, "airflow.operators.python": py}.items():
        monkeypatch.setitem(sys.modules, name, mod)
    monkeypatch.setitem(sys.modules, "airflow.sdk", None)  # force the Airflow 2 import path
    monkeypatch.setenv("PROJECT_ROOT", "/opt/project")
    _DAG.created = []

    def _load(filename):
        _DAG.created = []
        spec =importlib.util.spec_from_file_location(filename[:-3], DAGS / filename)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return {d.dag_id: d for d in _DAG.created}

    return _load


def test_pipeline_dag_chains_silver_mining_gold(load_dag):
    dag = load_dag("pipeline_dag.py")["sql_agent_pipeline"]
    assert dag.schedule == "@daily"
    assert dag.kw["max_active_runs"] == 1
    t = dag.tasks
    assert list(t) == ["silver_clean", "sessions_and_pairs", "gold_build_load_reconcile"]
    assert t["silver_clean"].downstream == ["sessions_and_pairs"]
    assert t["sessions_and_pairs"].downstream == ["gold_build_load_reconcile"]
    assert "sql_agent.pipeline.silver.clean_job" in t["silver_clean"].kw["bash_command"]
    assert "sql_agent.pipeline.mining" in t["sessions_and_pairs"].kw["bash_command"]
    assert "sql_agent.pipeline.gold.aggregations" in t["gold_build_load_reconcile"].kw["bash_command"]
    assert "cd /opt/project" in t["silver_clean"].kw["bash_command"]


@pytest.mark.parametrize("filename, dag_id", [
    ("silver_dag.py", "silver_dag"),
    ("sessions_mining_dag.py", "sessions_mining"),
    ("gold_dag.py", "gold_pipeline"),
])
def test_single_step_dags_are_manual_so_they_never_race_the_chain(load_dag, filename, dag_id):
    assert load_dag(filename)[dag_id].schedule is None


def test_only_one_daily_dag_runs_silver_mining_or_gold(load_dag):
    daily = []
    for f in ("pipeline_dag.py", "silver_dag.py", "sessions_mining_dag.py", "gold_dag.py"):
        daily += [d.dag_id for d in load_dag(f).values() if d.schedule == "@daily"]
    assert daily == ["sql_agent_pipeline"]


def test_bronze_dags_still_load(load_dag):
    dags = load_dag("bronze_dag.py")
    assert set(dags) == {"bronze_pipeline", "bronze_historical_load"}
    assert dags["bronze_historical_load"].schedule is None
