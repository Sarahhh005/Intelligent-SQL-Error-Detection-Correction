"""FastAPI service (member 6): agent routes, login, history, schemas, stats and limits."""
import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
pytest.importorskip("jwt")
pytest.importorskip("slowapi")
pytest.importorskip("alembic")

from fastapi.testclient import TestClient  # noqa: E402

from sql_agent import agent  # noqa: E402
from sql_agent.api import security  # noqa: E402
from sql_agent.api.db import Database  # noqa: E402
from sql_agent.api.main import create_app  # noqa: E402

GROUP_BY_SQL = "SELECT name, salary FROM employees WHERE department_id = 10 GROUP BY name"
PASSWORD = "correct-horse-1"


@pytest.fixture
def db_url(tmp_path):
    return f"sqlite:///{tmp_path / 'app.db'}"


@pytest.fixture
def make_client(monkeypatch, tmp_path, db_url):
    monkeypatch.setattr(agent, "LLM_FN", lambda *a, **k: None)
    monkeypatch.setattr(agent, "AUDIT_LOG", str(tmp_path / "audit.jsonl"))
    monkeypatch.delenv("AGENT_PUBLISH_EVENTS", raising=False)
    monkeypatch.setenv("JWT_SECRET", "test-secret-test-secret-test-secret")
    security.limiter.reset()
    clients = []

    def make():
        c = TestClient(create_app(Database(db_url)))
        c.__enter__()  # runs the lifespan: Alembic migrations
        clients.append(c)
        return c

    yield make
    for c in clients:
        try:
            c.__exit__(None, None, None)
        except RuntimeError:  # already closed by the test
            pass
        c.app.state.db.dispose()


def register(client, email="sara@team.dev", password=PASSWORD):
    r = client.post("/auth/register", json={"email": email, "password": password})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def client(make_client):
    c = make_client()
    c.headers.update(register(c))
    return c


# ---------------------------------------------------------------- agent (as before, now logged in)
def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok" and r.json()["app_database"] == "sqlite"
    # the trained models are reported, never hidden
    assert set(r.json()["ml_models"]) >= {"sql_only", "sql_and_message"}
    assert all(v == "ok" for v in r.json()["ml_models"].values()), r.json()["ml_models"]


def test_analyze_and_approve(client):
    r = client.post("/analyze", json={"sql": GROUP_BY_SQL})
    assert r.status_code == 200
    report = r.json()
    assert report["status"] == "fixed_verified"
    assert "GROUP BY name, salary" in report["corrections"][0]["sql"]
    assert report["approval_required"] and not report["approved"]

    r = client.post(f"/reports/{report['request_id']}/approve")
    assert r.status_code == 200 and r.json()["approved"] is True
    # approving twice is harmless; the old route still works
    r = client.post("/approve", json={"request_id": report["request_id"]})
    assert r.status_code == 200 and r.json()["approved"] is True


def test_destructive_query_is_rejected(client):
    r = client.post("/analyze", json={"sql": "DROP TABLE customers"})
    assert r.json()["status"] == "rejected"


def test_expected_rows_and_custom_schema(client):
    r = client.post("/analyze", json={
        "sql": "SELECT name FROM customers WHERE city = 'Cairo'",
        "expected_rows": [["Ahmed"], ["Sara"]],
    })
    assert r.json()["status"] == "no_errors_detected"
    r = client.post("/analyze", json={
        "sql": "SELECT titel FROM books",
        "schema_ddl": "CREATE TABLE books (id INT, title TEXT);",
    })
    errors = r.json()["errors"]
    assert errors[0]["category"] == "INVALID_COLUMN" and errors[0]["suggestion"] == "title"


def test_approve_errors(client):
    assert client.post("/approve", json={"request_id": "nope"}).status_code == 404
    rid = client.post("/analyze", json={"sql": "SELECT id FROM customers"}).json()["request_id"]
    assert client.post(f"/reports/{rid}/approve").status_code == 409


def test_input_validation(client):
    assert client.post("/analyze", json={"sql": ""}).status_code == 422
    assert client.post("/analyze", json={"sql": "x" * 10001}).status_code == 422


def test_metrics_endpoint(client):
    client.post("/analyze", json={"sql": "SELECT id FROM customers"})
    r = client.get("/metrics/")
    assert r.status_code == 200 and "api_analyses_total" in r.text


# ---------------------------------------------------------------- auth
def test_login_required(make_client):
    c = make_client()
    assert c.post("/analyze", json={"sql": "SELECT 1"}).status_code == 401
    assert c.get("/reports").status_code == 401
    assert c.get("/me", headers={"Authorization": "Bearer not-a-token"}).status_code == 401


def test_register_login_me(make_client):
    c = make_client()
    register(c, "Omar@Team.dev")
    assert c.post("/auth/register", json={"email": "omar@team.dev", "password": PASSWORD}).status_code == 409
    assert c.post("/auth/register", json={"email": "x@team.dev", "password": "short"}).status_code == 422
    assert c.post("/auth/login", json={"email": "omar@team.dev", "password": "wrong-pass"}).status_code == 401
    r = c.post("/auth/login", json={"email": "OMAR@team.dev", "password": PASSWORD})
    assert r.status_code == 200
    me = c.get("/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"}).json()
    assert me["email"] == "omar@team.dev" and me["role"] == "user"


def test_user_id_comes_from_the_token(client, monkeypatch):
    seen = {}
    real = agent.analyze

    def spy(sql, **kwargs):
        seen.update(kwargs)
        return real(sql, **kwargs)

    monkeypatch.setattr(agent, "analyze", spy)
    # a user_id in the body is not part of the API any more and is ignored
    r = client.post("/analyze", json={"sql": "SELECT id FROM customers", "user_id": "someone_else"})
    assert r.status_code == 200
    assert seen["user_id"] == str(client.get("/me").json()["id"])


# ---------------------------------------------------------------- history and restart
def test_history_filters_and_privacy(client, make_client):
    client.post("/analyze", json={"sql": GROUP_BY_SQL})
    client.post("/analyze", json={"sql": "SELECT id FROM customers"})
    client.post("/analyze", json={"sql": "DROP TABLE customers"})

    page = client.get("/reports").json()
    assert page["total"] == 3 and len(page["items"]) == 3
    assert page["items"][0]["created_at"] >= page["items"][-1]["created_at"]
    assert client.get("/reports", params={"status": "rejected"}).json()["total"] == 1
    assert client.get("/reports", params={"category": "GROUP_BY_ERROR"}).json()["total"] == 1
    assert client.get("/reports", params={"q": "salary"}).json()["total"] == 1
    assert client.get("/reports", params={"page_size": 2, "page": 2}).json()["items"].__len__() == 1

    rid = page["items"][0]["id"]
    detail = client.get(f"/reports/{rid}").json()
    assert detail["report"]["request_id"] == rid

    # another user sees none of it
    other = make_client()
    other.headers.update(register(other, "mona@team.dev"))
    assert other.get("/reports").json()["total"] == 0
    assert other.get(f"/reports/{rid}").status_code == 404
    assert other.post(f"/reports/{rid}/approve").status_code == 404
    assert other.get("/reports", params={"all_users": True}).status_code == 403


def test_approval_survives_a_restart(make_client):
    first = make_client()
    first.headers.update(register(first))
    rid = first.post("/analyze", json={"sql": GROUP_BY_SQL}).json()["request_id"]
    first.__exit__(None, None, None)
    first.app.state.db.dispose()

    # a new process: nothing in memory, same database, log in again
    second = make_client()
    token = second.post("/auth/login", json={"email": "sara@team.dev", "password": PASSWORD}).json()["access_token"]
    second.headers["Authorization"] = f"Bearer {token}"
    r = second.post(f"/reports/{rid}/approve")
    assert r.status_code == 200 and r.json()["approved"] is True
    detail = second.get(f"/reports/{rid}").json()
    assert detail["approved"] is True and detail["approved_at"]


# ---------------------------------------------------------------- uploaded schemas
def test_upload_schema_and_analyze_with_it(client):
    r = client.post("/schemas", json={"name": "Library", "ddl": "CREATE TABLE books (id INT, title TEXT);"})
    assert r.status_code == 201, r.text
    schema = r.json()
    assert schema["tables"] == {"books": ["id", "title"]}
    assert [s["name"] for s in client.get("/schemas").json()] == ["Library"]

    r = client.post("/analyze", json={"sql": "SELECT titel FROM books", "schema_id": schema["id"]})
    assert r.json()["errors"][0]["suggestion"] == "title"
    assert client.get("/reports").json()["items"][0]["schema_id"] == schema["id"]

    assert client.delete(f"/schemas/{schema['id']}").status_code == 204
    assert client.get(f"/schemas/{schema['id']}").status_code == 404
    assert client.post("/analyze", json={"sql": "SELECT 1", "schema_id": schema["id"]}).status_code == 404


@pytest.mark.parametrize("ddl", [
    "DROP TABLE customers;",
    "CREATE TABLE a (id INT); DELETE FROM a;",
    "CREATE TABLE a AS SELECT 1 AS x;",
    "CREATE VIEW v AS SELECT 1;",
    "CREATE TABLE (",
])
def test_schema_upload_rejects_anything_but_create_table(client, ddl):
    r = client.post("/schemas", json={"name": "bad", "ddl": ddl})
    assert r.status_code == 422, r.text


# ---------------------------------------------------------------- stats
def test_stats_me_and_overview(client, make_client, monkeypatch):
    client.post("/analyze", json={"sql": GROUP_BY_SQL})
    client.post("/analyze", json={"sql": "SELECT id FROM customers"})
    rid = client.post("/analyze", json={"sql": GROUP_BY_SQL}).json()["request_id"]
    client.post(f"/reports/{rid}/approve")

    s = client.get("/stats/me").json()
    assert s["source"] == "app"
    assert s["total_queries"] == 3 and s["with_errors"] == 2 and s["fixed"] == 2
    assert s["approval_required"] == 2 and s["approved"] == 1 and s["approval_rate"] == 0.5
    assert s["top_errors"][0]["category"] == "GROUP_BY_ERROR" and s["top_errors"][0]["share"] == 1.0
    assert sum(p["total"] for p in s["trend"]) == 3

    assert client.get("/stats/overview").status_code == 403  # users only see their own numbers

    monkeypatch.setenv("ADMIN_EMAIL", "admin@team.dev")
    monkeypatch.setenv("ADMIN_PASSWORD", PASSWORD)
    from sql_agent.api.seed import seed
    seed(client.app.state.db)
    token = client.post("/auth/login", json={"email": "admin@team.dev", "password": PASSWORD}).json()["access_token"]
    o = client.get("/stats/overview", headers={"Authorization": f"Bearer {token}"}).json()
    assert o["source"] == "app" and o["total_queries"] == 3 and o["active_users"] == 1


def test_seed_is_idempotent(client, monkeypatch, capsys):
    from sql_agent.api.seed import seed
    monkeypatch.setenv("DEMO_EMAIL", "demo@team.dev")
    monkeypatch.setenv("DEMO_PASSWORD", PASSWORD)
    seed(client.app.state.db)
    seed(client.app.state.db)
    assert "nothing to do" in capsys.readouterr().out
    token = client.post("/auth/login", json={"email": "demo@team.dev", "password": PASSWORD}).json()["access_token"]
    schemas = client.get("/schemas", headers={"Authorization": f"Bearer {token}"}).json()
    assert [s["name"] for s in schemas] == ["Demo shop"]


# ---------------------------------------------------------------- hardening
def test_cors_allows_the_frontend(client):
    r = client.options("/analyze", headers={"Origin": "http://localhost:3000",
                                            "Access-Control-Request-Method": "POST"})
    assert r.headers.get("access-control-allow-origin") == "http://localhost:3000"
    r = client.options("/analyze", headers={"Origin": "http://evil.example",
                                            "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in r.headers


def test_rate_limit_per_user(client, monkeypatch):
    monkeypatch.setattr(security, "ANALYZE_LIMIT", "2/minute")
    codes = [client.post("/analyze", json={"sql": "SELECT id FROM customers"}).status_code for _ in range(3)]
    assert codes == [200, 200, 429]


def test_request_size_limit(client):
    r = client.post("/analyze", content=b"{" + b" " * (1024 * 1024 + 10) + b"}",
                    headers={"Content-Type": "application/json"})
    assert r.status_code == 413
