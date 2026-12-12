"""The API on a real PostgreSQL: Alembic migrations in the ``app`` schema, login, reports,
and /stats/overview read from the Gold tables.

Runs only when APP_TEST_PG_URL is set (CI job "pipeline"), e.g.
    APP_TEST_PG_URL=postgresql+psycopg2://sqlagent:sqlagent@localhost:5432/sqlagent_test
"""
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest

URL = os.environ.get("APP_TEST_PG_URL")
pytestmark = pytest.mark.skipif(not URL, reason="APP_TEST_PG_URL not set")

if URL:
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine, text

    from sql_agent import agent
    from sql_agent.api import security
    from sql_agent.api.db import Database
    from sql_agent.api.main import create_app

ROOT = Path(__file__).resolve().parents[2]
PASSWORD = "correct-horse-1"


@pytest.fixture
def pg(monkeypatch, tmp_path):
    engine = create_engine(URL)
    with engine.begin() as conn:  # a clean start: no app schema, no Gold tables
        conn.execute(text("DROP SCHEMA IF EXISTS app CASCADE"))
        for t in ("fact_query_events", "stg_fact_query_events", "dim_user", "dim_error_category", "dim_date"):
            conn.execute(text(f"DROP TABLE IF EXISTS {t} CASCADE"))
    monkeypatch.setattr(agent, "LLM_FN", lambda *a, **k: None)
    monkeypatch.setattr(agent, "AUDIT_LOG", str(tmp_path / "audit.jsonl"))
    monkeypatch.delenv("AGENT_PUBLISH_EVENTS", raising=False)
    monkeypatch.delenv("GOLD_DB_URL", raising=False)
    monkeypatch.setenv("JWT_SECRET", "test-secret-test-secret-test-secret")
    security.limiter.reset()
    yield engine
    engine.dispose()


def client_for(admin=False):
    db = Database(URL)
    c = TestClient(create_app(db))
    c.__enter__()
    email = f"{uuid.uuid4().hex[:8]}@team.dev"
    r = c.post("/auth/register", json={"email": email, "password": PASSWORD})
    assert r.status_code == 201, r.text
    if admin:
        with db.engine.begin() as conn:
            conn.execute(text("UPDATE app.users SET role = 'admin' WHERE email = :e"), {"e": email})
        r = c.post("/auth/login", json={"email": email, "password": PASSWORD})
    c.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
    return c


def test_migrations_create_the_app_schema(pg):
    c = client_for()
    with pg.connect() as conn:
        tables = set(conn.execute(text(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'app'")).scalars())
    assert {"users", "reports", "schemas", "approvals", "alembic_version"} <= tables
    # running them again (a second API start) is a no-op
    Database(URL).migrate()
    c.__exit__(None, None, None)


def test_reports_and_stats_on_postgres(pg):
    c = client_for(admin=True)
    rid = c.post("/analyze", json={
        "sql": "SELECT name, salary FROM employees WHERE department_id = 10 GROUP BY name"}).json()["request_id"]
    assert c.post(f"/reports/{rid}/approve").json()["approved"] is True
    assert c.get("/reports", params={"q": "salary"}).json()["total"] == 1
    me = c.get("/stats/me").json()
    assert me["total_queries"] == 1 and me["approved"] == 1 and len(me["trend"]) == 1

    # no Gold tables yet: the overview falls back to the reports table
    assert c.get("/stats/overview").json()["source"] == "app"

    # load the Gold schema with two events: the overview now reads Gold
    with pg.begin() as conn:
        conn.execute(text((ROOT / "sql" / "gold" / "star_schema.sql").read_text(encoding="utf-8")))
        today = datetime.now(timezone.utc).date()
        key = int(today.strftime("%Y%m%d"))
        conn.execute(text("INSERT INTO dim_date VALUES (:k, :d, :y, :m, :dd, :w)"),
                     dict(k=key, d=today, y=today.year, m=today.month, dd=today.day, w=today.isoweekday()))
        conn.execute(text("INSERT INTO dim_user (user_hash) VALUES ('h1')"))
        for i, (cat, status, approved) in enumerate([("GROUP_BY_ERROR", "fixed_verified", True), (None, None, None)]):
            conn.execute(text("""
                INSERT INTO fact_query_events (event_id, date_key, user_key, category_key, dialect_code,
                    has_error, event_ts, analysis_status, approved)
                SELECT :id, :k, 1, (SELECT category_key FROM dim_error_category WHERE category_code = :c),
                       'postgres', :err, now(), :s, :a"""),
                dict(id=f"e{i}", k=key, c=cat, err=cat is not None, s=status, a=approved))
    o = c.get("/stats/overview").json()
    assert o["source"] == "gold", o
    assert o["total_queries"] == 2 and o["with_errors"] == 1 and o["fixed"] == 1
    assert o["approved"] == 1 and o["active_users"] == 1
    assert o["top_errors"][0]["category"] == "GROUP_BY_ERROR" and o["trend"][0]["total"] == 2
    assert c.get("/stats/overview", params={"source": "app"}).json()["source"] == "app"
    c.__exit__(None, None, None)
