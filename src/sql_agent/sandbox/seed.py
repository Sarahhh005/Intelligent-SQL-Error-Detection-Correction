"""Create and fill the sandbox tables with Faker data (run once by the `sandbox-seed` service).

The tables match ``agent.SCHEMA_DDL`` (customers, orders, employees), so the agent's
schema checks and the real PostgreSQL execution agree. The first rows are the same
fixed rows as the SQLite demo database, so the demo examples give the same answers on
both; the rest is generated with a fixed Faker seed, so every run creates the same data.

Runs as the database owner (SANDBOX_ADMIN_URL). The read-only role sandbox_ro gets
SELECT through the default privileges set in infra/postgres/init.

Idempotent: tables are created only when missing and rows are upserted by id.
"""
from __future__ import annotations

import os
import random
import sys

from sql_agent.agent import SCHEMA_DDL

SCHEMA = os.getenv("SANDBOX_SCHEMA", "shop")
N_CUSTOMERS = int(os.getenv("SANDBOX_CUSTOMERS", "500"))
N_ORDERS = int(os.getenv("SANDBOX_ORDERS", "3000"))
N_EMPLOYEES = int(os.getenv("SANDBOX_EMPLOYEES", "120"))

FIXED_CUSTOMERS = [(1, "Ahmed", "ahmed@x.com", "Cairo"), (2, "Sara", "sara@x.com", "Cairo"),
                   (3, "Omar", "omar@x.com", "Giza"), (4, "Mona", "mona@x.com", "Alexandria")]
FIXED_ORDERS = [(1, 1, 250.0, "2026-01-05", "paid"), (2, 1, 90.0, "2026-02-11", "paid"),
                (3, 2, 430.0, "2026-03-02", "pending"), (4, 3, 120.0, "2026-03-09", "paid")]
FIXED_EMPLOYEES = [(1, "Ahmed", 9000, 10), (2, "Sara", 12000, 10), (3, "Omar", 7000, 20)]


def generate(seed: int = 42):
    """Return (customers, orders, employees) rows. Deterministic for a given seed."""
    from faker import Faker

    fake = Faker()
    Faker.seed(seed)
    rnd = random.Random(seed)
    cities = ["Cairo", "Giza", "Alexandria", "Mansoura", "Aswan", "Luxor", "Tanta", "Suez"]

    customers = list(FIXED_CUSTOMERS)
    for i in range(len(customers) + 1, N_CUSTOMERS + 1):
        customers.append((i, fake.name()[:100], fake.unique.email()[:255], rnd.choice(cities)))

    orders = list(FIXED_ORDERS)
    for i in range(len(orders) + 1, N_ORDERS + 1):
        orders.append((
            i,
            rnd.randint(1, len(customers)),
            round(rnd.uniform(5, 2000), 2),
            fake.date_between(start_date="-2y", end_date="today").isoformat(),
            rnd.choice(["paid", "pending", "cancelled", "refunded"]),
        ))

    employees = list(FIXED_EMPLOYEES)
    for i in range(len(employees) + 1, N_EMPLOYEES + 1):
        employees.append((i, fake.name()[:100], round(rnd.uniform(4000, 30000), 2),
                          rnd.choice([10, 20, 30, 40, 50])))
    return customers, orders, employees


def create_tables_sql(schema: str = SCHEMA) -> list[str]:
    """CREATE TABLE IF NOT EXISTS statements for the sandbox schema."""
    out = []
    for stmt in SCHEMA_DDL.split(";"):
        stmt = stmt.strip()
        if stmt:
            out.append(stmt.replace("CREATE TABLE ", f'CREATE TABLE IF NOT EXISTS "{schema}".', 1))
    return out


def main() -> int:
    import psycopg2
    from psycopg2.extras import execute_values

    url = os.getenv("SANDBOX_ADMIN_URL")
    if not url:
        print("SANDBOX_ADMIN_URL is not set", file=sys.stderr)
        return 2
    customers, orders, employees = generate()
    conn = psycopg2.connect(url)
    try:
        with conn, conn.cursor() as cur:
            cur.execute(f'CREATE SCHEMA IF NOT EXISTS "{SCHEMA}"')
            for stmt in create_tables_sql():
                cur.execute(stmt.replace("REFERENCES customers", f'REFERENCES "{SCHEMA}".customers'))
            execute_values(cur, f'INSERT INTO "{SCHEMA}".customers VALUES %s '
                                'ON CONFLICT (id) DO UPDATE SET name=EXCLUDED.name, '
                                'email=EXCLUDED.email, city=EXCLUDED.city', customers)
            execute_values(cur, f'INSERT INTO "{SCHEMA}".orders VALUES %s '
                                'ON CONFLICT (id) DO UPDATE SET customer_id=EXCLUDED.customer_id, '
                                'total_amount=EXCLUDED.total_amount, order_date=EXCLUDED.order_date, '
                                'status=EXCLUDED.status', orders)
            execute_values(cur, f'INSERT INTO "{SCHEMA}".employees VALUES %s '
                                'ON CONFLICT (id) DO UPDATE SET name=EXCLUDED.name, '
                                'salary=EXCLUDED.salary, department_id=EXCLUDED.department_id', employees)
            cur.execute(f'GRANT USAGE ON SCHEMA "{SCHEMA}" TO sandbox_ro')
            cur.execute(f'GRANT SELECT ON ALL TABLES IN SCHEMA "{SCHEMA}" TO sandbox_ro')
            for table in ("customers", "orders", "employees"):
                cur.execute(f'SELECT count(*) FROM "{SCHEMA}".{table}')
                print(f"{SCHEMA}.{table}: {cur.fetchone()[0]} rows")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
