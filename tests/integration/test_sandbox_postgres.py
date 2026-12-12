"""Sandbox safety against the real PostgreSQL role (needs Docker).

Run:  docker compose up -d postgres sandbox-seed
      set SANDBOX_DB_URL=postgresql://sandbox_ro:<password>@localhost:5432/sandbox
      pytest tests/integration/test_sandbox_postgres.py

Skipped when SANDBOX_DB_URL is not set.
"""
import os

import pytest

URL = os.getenv("SANDBOX_DB_URL")
pytestmark = pytest.mark.skipif(not URL, reason="SANDBOX_DB_URL not set (PostgreSQL not running)")


def test_role_is_not_privileged():
    from sql_agent.sandbox.db import Sandbox, check_role

    sb = Sandbox(url=URL)
    assert not any(check_role(sb.conn).values())
    sb.close()


def test_select_works_and_errors_have_sqlstate():
    from sql_agent.sandbox.db import Sandbox

    sb = Sandbox(url=URL)
    assert sb.run("shop", "SELECT COUNT(*) FROM customers")["ok"] is True
    assert sb.run("shop", "SELECT nope FROM customers")["sqlstate"] == "42703"
    assert sb.run("shop", "SELECT * FROM no_such_table")["sqlstate"] == "42P01"
    assert sb.run("shop", "SELEC * FROM customers")["sqlstate"] == "42601"
    sb.close()


def test_database_itself_refuses_writes_even_without_the_guard():
    """Bypass the Python guard and send writes directly: the role must still refuse."""
    import psycopg2

    conn = psycopg2.connect(URL)
    conn.autocommit = True
    cur = conn.cursor()
    for sql in ["DELETE FROM shop.customers", "CREATE TABLE shop.x (id int)",
                "SET default_transaction_read_only = off; DELETE FROM shop.customers"]:
        with pytest.raises(psycopg2.Error) as err:
            cur.execute(sql)
        # 25006 read_only_sql_transaction, 42501 insufficient_privilege
        assert err.value.pgcode in {"25006", "42501"}
    conn.close()


def test_statement_timeout_applies():
    from sql_agent.sandbox.db import Sandbox

    sb = Sandbox(url=URL, timeout_ms=300)
    r = sb.run("shop", "SELECT count(*) FROM generate_series(1, 300000000)")
    assert r["ok"] is False and r["sqlstate"] == "57014"  # query_canceled
    assert sb.run("shop", "SELECT 1")["ok"] is True
    sb.close()
