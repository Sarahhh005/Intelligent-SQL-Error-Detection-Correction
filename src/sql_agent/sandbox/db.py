"""PostgreSQL sandbox: runs one query read-only, with a timeout, and always rolls back.

Layers of protection (each one alone blocks a write):

1. ``safety.guard.find_destructive`` refuses writes, DDL, transaction and session
   commands, dangerous functions and multiple statements before anything is sent.
   Broken SQL (a misspelled SELECT) is still allowed, so the real PostgreSQL error
   and SQLSTATE can be captured for the dataset.
2. The connection uses a dedicated role (``sandbox_ro`` in Docker) that has only
   SELECT rights. Connecting as a superuser or as a role that can create objects
   is refused unless SANDBOX_ALLOW_PRIVILEGED=1 is set on purpose.
3. Every query runs in a READ ONLY transaction with a statement timeout.
4. The transaction is always rolled back.

Connection settings come from SANDBOX_DB_URL, for example
postgresql://sandbox_ro:sandbox_ro@localhost:5432/sandbox
"""
from __future__ import annotations

import os

from sql_agent.safety.guard import find_destructive

DEFAULT_URL = "postgresql://sandbox_ro:sandbox_ro@localhost:5432/sandbox"


class SandboxSecurityError(RuntimeError):
    """The sandbox connection has more rights than a read-only sandbox may have."""


def _connect(url: str):
    import psycopg2

    conn = psycopg2.connect(url)
    conn.set_client_encoding("UTF8")
    conn.set_session(readonly=True, autocommit=False)
    return conn


def check_role(conn) -> dict:
    """Return the privileges of the connected role."""
    cur = conn.cursor()
    try:
        cur.execute(
            "SELECT rolsuper, rolcreaterole, rolcreatedb, rolbypassrls "
            "FROM pg_roles WHERE rolname = current_user"
        )
        sup, createrole, createdb, bypassrls = cur.fetchone()
    finally:
        conn.rollback()
        cur.close()
    return {"superuser": sup, "createrole": createrole, "createdb": createdb,
            "bypassrls": bypassrls}


class Sandbox:
    """Runs one SQL query safely: guarded, read-only, with a timeout, always rolled back."""

    def __init__(self, timeout_ms: int = 5000, url: str | None = None, conn=None):
        self.timeout_ms = int(timeout_ms)
        self.conn = conn if conn is not None else _connect(url or os.getenv("SANDBOX_DB_URL", DEFAULT_URL))
        if os.getenv("SANDBOX_ALLOW_PRIVILEGED") != "1":
            role = check_role(self.conn)
            if any(role.values()):
                self.conn.close()
                raise SandboxSecurityError(
                    "The sandbox must connect with a read-only role, not one with "
                    f"{', '.join(k for k, v in role.items() if v)} rights. "
                    "Use the sandbox_ro role (see infra/postgres/init)."
                )

    def run(self, schema, sql):
        refusal = find_destructive(sql)
        if refusal:
            return {"ok": False, "sqlstate": "BLOCKED", "message": refusal, "rows_sample": 0}
        quoted_schema = '"' + str(schema).replace('"', '""') + '"'
        cur = self.conn.cursor()
        try:
            cur.execute("SET TRANSACTION READ ONLY")
            cur.execute("SELECT set_config('statement_timeout', %s, true)", (str(self.timeout_ms),))
            cur.execute("SELECT set_config('search_path', %s, true)", (quoted_schema,))
            cur.execute(sql)
            rows = cur.fetchmany(5) if cur.description else []
            return {"ok": True, "sqlstate": "00000", "message": "", "rows_sample": len(rows)}
        except Exception as e:  # psycopg2.Error, kept generic so tests can use a fake driver
            diag = getattr(e, "diag", None)
            msg = (getattr(diag, "message_primary", None) or str(e)).strip()
            return {"ok": False, "sqlstate": getattr(e, "pgcode", None) or "", "message": msg,
                    "rows_sample": 0}
        finally:
            self.conn.rollback()
            cur.close()

    def close(self):
        self.conn.close()


if __name__ == "__main__":
    sb = Sandbox()
    tests = [
        ("good query", "SELECT COUNT(*) FROM customers"),
        ("wrong column", "SELECT nope FROM customers"),
        ("wrong table", "SELECT * FROM no_such_table"),
        ("syntax error", "SELEC * FROM customers"),
        ("write attempt", "DELETE FROM customers"),
        ("hidden write", "SELECT 1; DROP TABLE customers"),
        ("slow query", "SELECT count(*) FROM generate_series(1, 100000000)"),
    ]
    for label, q in tests:
        r = sb.run(os.getenv("SANDBOX_SCHEMA", "shop"), q)
        print(f"{label:14} ok={str(r['ok']):5} sqlstate={r['sqlstate']}  {r['message']}")
    sb.close()
