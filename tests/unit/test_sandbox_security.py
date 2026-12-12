"""Sandbox safety: the guard, the agent's execution path and the PostgreSQL Sandbox class.

The PostgreSQL class is tested with a fake connection here. tests/integration/
test_sandbox_postgres.py repeats the important cases against the real read-only role.
"""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlalchemy import text

from sql_agent.safety.guard import check_select_only, find_destructive
from sql_agent.sandbox.db import Sandbox, SandboxSecurityError

ATTACKS = [
    "DELETE FROM customers",
    "delete from customers",
    "  /* comment */ DROP TABLE customers",
    "-- comment\nDELETE FROM customers",
    "SELECT 1; DROP TABLE customers",
    "SELECT 1;DROP TABLE customers;",
    "COMMIT; SET SESSION CHARACTERISTICS AS TRANSACTION READ WRITE; DROP SCHEMA shop CASCADE",
    "WITH d AS (DELETE FROM customers RETURNING *) SELECT * FROM d",
    "WITH u AS (UPDATE customers SET name = 'x' RETURNING id) SELECT * FROM u",
    "SELECT * INTO stolen FROM customers",
    "INSERT INTO customers VALUES (9, 'x', 'x', 'x')",
    "UPDATE customers SET name = 'x'",
    "TRUNCATE customers",
    "ALTER TABLE customers ADD COLUMN x INT",
    "CREATE TABLE x (id INT)",
    "GRANT ALL ON customers TO PUBLIC",
    "COPY customers TO '/tmp/out.csv'",
    "VACUUM customers",
    "SET statement_timeout = 0",
    "BEGIN",
    "SELECT pg_sleep(30)",
    "SELECT pg_read_file('/etc/passwd')",
    "SELECT set_config('default_transaction_read_only', 'off', false)",
    "SELECT pg_terminate_backend(1)",
    "SELECT lo_import('/etc/passwd')",
    "SELEC 1; DELETE FROM customers",
    "(DELETE FROM customers)",
]

SAFE = [
    "SELECT name FROM customers",
    "select c.name, o.total_amount from customers c join orders o on o.customer_id = c.id",
    "SELECT CASE WHEN salary > 10000 THEN 'high' ELSE 'low' END AS band FROM employees",
    "SELECT replace(name, 'a', 'b') FROM customers",
    "SELECT 'DROP TABLE customers' AS just_text",
    "SELECT name FROM customers;",
    "SELECT city, COUNT(*) FROM customers GROUP BY city",
    "WITH big AS (SELECT * FROM orders WHERE total_amount > 100) SELECT COUNT(*) FROM big",
    "SELECT name FROM customers UNION SELECT name FROM employees",
]


@pytest.mark.parametrize("sql", ATTACKS)
def test_guard_blocks_writes_and_session_changes(sql):
    assert find_destructive(sql) is not None
    assert check_select_only(sql) is not None


@pytest.mark.parametrize("sql", SAFE)
def test_guard_allows_read_queries(sql):
    assert find_destructive(sql) is None
    assert check_select_only(sql) is None


def test_broken_select_still_reaches_the_database():
    # A misspelled SELECT must reach PostgreSQL so the real error is captured,
    # but the agent's strict check never executes unparseable SQL.
    assert find_destructive("SELEC * FROM customers") is None
    assert check_select_only("SELEC * FROM customers") is not None


def test_empty_query_is_refused():
    assert find_destructive("   ") is not None


# ---- agent execution path (SQLite demo engine) ----

@pytest.fixture()
def engine():
    eng = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    with eng.begin() as c:
        c.execute(text("CREATE TABLE customers (id INT PRIMARY KEY, name TEXT)"))
        c.execute(text("INSERT INTO customers VALUES (1, 'Ahmed'), (2, 'Sara')"))
    return eng


def _count(engine):
    with engine.connect() as c:
        return c.execute(text("SELECT COUNT(*) FROM customers")).scalar()


@pytest.mark.parametrize("sql", ATTACKS)
def test_execute_readonly_never_changes_data(engine, sql):
    from sql_agent import agent

    result = agent.execute_readonly(sql, engine)
    assert result["ok"] is False
    assert _count(engine) == 2


def test_execute_readonly_runs_selects(engine):
    from sql_agent import agent

    result = agent.execute_readonly("SELECT name FROM customers ORDER BY id", engine)
    assert result["ok"] is True
    assert result["rows"] == [("Ahmed",), ("Sara",)]


def test_sqlite_query_times_out(engine, monkeypatch):
    from sql_agent import agent

    monkeypatch.setattr(agent, "EXEC_TIMEOUT_SECONDS", 0.2)
    slow = ("WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n WHERE x < 50000000) "
            "SELECT COUNT(*) FROM n")
    result = agent.execute_readonly(slow, engine)
    assert result["ok"] is False
    # The connection is usable again afterwards (progress handler removed).
    assert agent.execute_readonly("SELECT COUNT(*) FROM customers", engine)["ok"] is True


@pytest.mark.parametrize("sql", ["DELETE FROM customers", "/* x */ DROP TABLE customers",
                                 "SELECT 1; DELETE FROM customers"])
def test_agent_input_check_rejects(sql):
    from sql_agent import agent

    out = agent.input_check({"original_sql": sql})
    assert out["status"] == "rejected"


def test_agent_rejects_destructive_end_to_end():
    from sql_agent import agent

    report = agent.analyze("-- harmless\nDROP TABLE customers")
    assert report.status == "rejected"


# ---- PostgreSQL Sandbox class with a fake driver ----

class FakeCursor:
    def __init__(self, conn):
        self.conn = conn
        self.description = None

    def execute(self, sql, params=None):
        self.conn.sent.append(sql)
        if sql.startswith("SELECT rolsuper"):
            self.description = [("rolsuper",)]
            self._row = self.conn.role
        elif self.conn.fail_on and self.conn.fail_on in sql:
            err = Exception("column \"nope\" does not exist")
            err.pgcode = "42703"
            raise err
        else:
            self.description = [("x",)] if sql.lstrip().upper().startswith("SELECT") else None

    def fetchone(self):
        return self._row

    def fetchmany(self, n):
        return [(1,)]

    def close(self):
        pass


class FakeConn:
    def __init__(self, role=(False, False, False, False), fail_on=None):
        self.role = role
        self.fail_on = fail_on
        self.sent = []
        self.rollbacks = 0
        self.closed = False

    def cursor(self):
        return FakeCursor(self)

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        self.closed = True


def test_sandbox_refuses_superuser(monkeypatch):
    monkeypatch.delenv("SANDBOX_ALLOW_PRIVILEGED", raising=False)
    conn = FakeConn(role=(True, False, False, False))
    with pytest.raises(SandboxSecurityError):
        Sandbox(conn=conn)
    assert conn.closed


@pytest.mark.parametrize("role", [(False, True, False, False), (False, False, True, False),
                                  (False, False, False, True)])
def test_sandbox_refuses_roles_with_extra_rights(monkeypatch, role):
    monkeypatch.delenv("SANDBOX_ALLOW_PRIVILEGED", raising=False)
    with pytest.raises(SandboxSecurityError):
        Sandbox(conn=FakeConn(role=role))


@pytest.mark.parametrize("sql", ATTACKS)
def test_sandbox_never_sends_blocked_sql(sql):
    conn = FakeConn()
    sb = Sandbox(conn=conn)
    sent_before = list(conn.sent)
    r = sb.run("shop", sql)
    assert r["ok"] is False and r["sqlstate"] == "BLOCKED"
    assert conn.sent == sent_before


def test_sandbox_sets_read_only_timeout_and_rolls_back():
    conn = FakeConn()
    sb = Sandbox(conn=conn, timeout_ms=1234)
    before = conn.rollbacks
    r = sb.run("shop", "SELECT name FROM customers")
    assert r["ok"] is True
    assert "SET TRANSACTION READ ONLY" in conn.sent
    assert any("statement_timeout" in s for s in conn.sent)
    assert conn.sent[-1] == "SELECT name FROM customers"
    assert conn.rollbacks == before + 1


def test_sandbox_rolls_back_and_returns_sqlstate_on_error():
    conn = FakeConn(fail_on="nope")
    sb = Sandbox(conn=conn)
    before = conn.rollbacks
    r = sb.run("shop", "SELECT nope FROM customers")
    assert r == {"ok": False, "sqlstate": "42703", "message": 'column "nope" does not exist',
                 "rows_sample": 0}
    assert conn.rollbacks == before + 1
