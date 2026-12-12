"""End-to-end and recovery checks against the running Docker stack.

    docker compose up -d --build
    python scripts/e2e_verify.py e2e        # whole path, once
    python scripts/e2e_verify.py recovery   # restarts services in the middle of a run

Runs on the host (Windows, macOS or Linux) and talks to the published ports. Needs the
project's Python environment (confluent-kafka, psycopg2). Exit code 0 = every check passed.
The results are also written to data/logs/<mode>_results.json.

e2e:
  1. health: API (/health, both ML models "ok"), Airflow, Prometheus, Grafana, Pushgateway
  2. the agent through the API on the real PostgreSQL sandbox: a type error is found, the
     ML classifier gives a second opinion (ml_status), destructive SQL is refused
  3. read-only roles: sandbox_ro and grafana_ro cannot write
  4. N tagged events (+ duplicates) -> Kafka sql_queries -> validator -> valid_events -> Bronze
  5. Airflow sql_agent_pipeline (Silver -> mining -> Gold) runs to success
  6. every tagged event is in Gold fact_query_events exactly once (duplicates removed)
  7. the batch jobs pushed their metrics (Pushgateway)
  8. idempotency: running the pipeline again does not change the tagged rows

recovery:
  batch A is sent, spark-bronze is killed, batch B is sent while Bronze is down, the
  validator is restarted, Bronze is started again; then the pipeline runs and every event of
  A and B must be in Gold exactly once.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API = os.getenv("E2E_API_URL", "http://localhost:8000")
WEB = os.getenv("E2E_WEB_URL", "http://localhost")  # nginx: web app at /, API at /api
AIRFLOW = os.getenv("E2E_AIRFLOW_URL", "http://localhost:8080")
PROMETHEUS = os.getenv("E2E_PROMETHEUS_URL", "http://localhost:9090")
GRAFANA = os.getenv("E2E_GRAFANA_URL", "http://localhost:3000")
PUSHGATEWAY = os.getenv("E2E_PUSHGATEWAY_URL", "http://localhost:9091")
BRONZE_METRICS = os.getenv("E2E_BRONZE_METRICS_URL", "http://localhost:8002/metrics")
KAFKA = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
PG = dict(host=os.getenv("E2E_PG_HOST", "localhost"), port=int(os.getenv("E2E_PG_PORT", "5432")))
PG_USER = os.getenv("POSTGRES_USER", "sqlagent")
PG_PASSWORD = os.getenv("POSTGRES_PASSWORD", "sqlagent")
PG_DB = os.getenv("POSTGRES_DB", "sqlagent")
AIRFLOW_AUTH = (os.getenv("AIRFLOW_ADMIN_USER", "admin"), os.getenv("AIRFLOW_ADMIN_PASSWORD", "admin"))
DAG_ID = "sql_agent_pipeline"
SAMPLE = json.loads((ROOT / "data" / "samples" / "sample_event.json").read_text(encoding="utf-8"))

results: list[dict] = []


def check(name, ok, detail=""):
    results.append({"check": name, "passed": bool(ok), "detail": str(detail)[:500]})
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" - {detail}" if detail else ""), flush=True)
    return ok


# ---------------------------------------------------------------- HTTP helpers
def http(method, url, body=None, auth=None, timeout=15):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if isinstance(auth, str):  # API login token
        req.add_header("Authorization", f"Bearer {auth}")
    elif auth:
        token = base64.b64encode(f"{auth[0]}:{auth[1]}".encode()).decode()
        req.add_header("Authorization", f"Basic {token}")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
            return resp.status, (json.loads(raw) if raw.startswith(("{", "[")) else raw)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except Exception as e:  # connection refused, timeout
        return None, f"{type(e).__name__}: {e}"


def wait_for(name, fn, timeout_s=300, every=5):
    deadline = time.time() + timeout_s
    last = None
    while time.time() < deadline:
        try:
            ok, last = fn()
            if ok:
                return True, last
        except Exception as e:  # noqa: BLE001 - keep polling, report the last error
            last = f"{type(e).__name__}: {e}"
        time.sleep(every)
    return False, f"timed out after {timeout_s}s waiting for {name}; last: {last}"


def compose(*args):
    out = subprocess.run(["docker", "compose", *args], cwd=ROOT, capture_output=True, text=True)
    return out.returncode, (out.stdout + out.stderr).strip()


# ---------------------------------------------------------------- steps
def step_health():
    code, body = http("GET", f"{API}/health")
    ml = body.get("ml_models", {}) if isinstance(body, dict) else {}
    check("api /health is ok", code == 200 and isinstance(body, dict) and body.get("status") == "ok", body)
    check("api reports both ML models ok", ml and all(v == "ok" for v in ml.values()), ml)
    check("api runs queries on PostgreSQL", isinstance(body, dict) and body.get("database") == "postgresql",
          body.get("database") if isinstance(body, dict) else body)
    code, body = http("GET", f"{AIRFLOW}/health")
    check("airflow scheduler and metadb healthy", code == 200 and isinstance(body, dict)
          and body.get("scheduler", {}).get("status") == "healthy"
          and body.get("metadatabase", {}).get("status") == "healthy", body)
    code, _ = http("GET", f"{PROMETHEUS}/-/ready")
    check("prometheus ready", code == 200)
    code, body = http("GET", f"{GRAFANA}/api/health")
    check("grafana healthy", code == 200, body)
    code, _ = http("GET", f"{PUSHGATEWAY}/-/ready")
    check("pushgateway ready", code == 200)
    code, body = http("GET", f"{PROMETHEUS}/api/v1/targets")
    if code == 200 and isinstance(body, dict):
        down = [t["labels"].get("job") for t in body["data"]["activeTargets"] if t["health"] != "up"]
        check("all prometheus targets up", not down, f"down: {down}" if down else "")


def api_token():
    """Log in as the demo user (DEMO_EMAIL / DEMO_PASSWORD, created by api-seed), or register
    a throw-away user when no demo account is configured."""
    email, password = os.getenv("DEMO_EMAIL"), os.getenv("DEMO_PASSWORD")
    if email and password:
        code, body = http("POST", f"{API}/auth/login", {"email": email, "password": password})
    else:
        code, body = http("POST", f"{API}/auth/register",
                          {"email": f"e2e-{uuid.uuid4().hex[:8]}@sqlagent.dev", "password": uuid.uuid4().hex})
    check("api login", code in (200, 201) and isinstance(body, dict), body if code not in (200, 201) else "")
    return body.get("access_token") if isinstance(body, dict) else None


def step_web():
    code, _ = http("GET", f"{WEB}/login")
    check("web app answers through nginx", code == 200, code)
    code, body = http("GET", f"{WEB}/api/health")
    check("api answers through nginx at /api", code == 200 and isinstance(body, dict), code)
    code, _ = http("POST", f"{API}/analyze", {"sql": "SELECT 1"})
    check("api refuses /analyze without login", code == 401, code)


def step_agent():
    token = api_token()
    code, rep = http("POST", f"{API}/analyze", {"sql": "SELECT id, name FROM customers WHERE id = 'abc'"},
                     auth=token, timeout=60)
    ok = code == 200 and isinstance(rep, dict)
    cats = [e["category"] for e in rep.get("errors", [])] if ok else []
    check("agent finds the type error on PostgreSQL", ok and "DATA_TYPE_ERROR" in cats, cats or rep)
    check("agent reports the ML classifier status", ok and rep.get("ml_status") in
          ("agreed", "disagreed", "used", "below_threshold", "not_applicable"),
          {"ml_status": rep.get("ml_status"), "ml_predictions": rep.get("ml_predictions")} if ok else rep)
    code, rep = http("POST", f"{API}/analyze", {"sql": "DROP TABLE customers"}, auth=token)
    check("agent refuses destructive SQL", code == 200 and isinstance(rep, dict) and rep.get("status") == "rejected",
          rep.get("status") if isinstance(rep, dict) else rep)


def step_readonly_roles():
    import psycopg2

    for role, pw_env, db, stmt in [
        ("sandbox_ro", "SANDBOX_RO_PASSWORD", "sandbox", "DELETE FROM shop.customers"),
        ("grafana_ro", "GRAFANA_RO_PASSWORD", PG_DB, "CREATE TABLE e2e_should_fail (x int)"),
    ]:
        try:
            conn = psycopg2.connect(dbname=db, user=role, password=os.getenv(pw_env, role), **PG)
        except Exception as e:
            check(f"{role} can connect", False, e)
            continue
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.execute(stmt)
            check(f"{role} cannot write", False, f"'{stmt}' succeeded")
        except Exception as e:
            check(f"{role} cannot write", True, type(e).__name__)
        finally:
            conn.rollback()
            conn.close()


def make_events(tag, n, dup_every=10):
    now = datetime.now(timezone.utc)
    events = []
    for i in range(n):
        e = dict(SAMPLE)
        e.update(event_id=str(uuid.uuid4()), user_id=f"user_{tag}_{i % 7}", session_id=f"sess_{tag}_{i % 13}",
                 timestamp=now.isoformat(timespec="milliseconds"), database="shop")
        events.append(e)
    duplicates = [dict(e) for e in events[::dup_every]]  # same event_id sent twice
    return events, duplicates


def send(events):
    from confluent_kafka import Producer

    p = Producer({"bootstrap.servers": KAFKA, "enable.idempotence": True, "acks": "all"})
    errors = []
    for e in events:
        p.produce("sql_queries", key=e["user_id"], value=json.dumps(e),
                  on_delivery=lambda err, _m: err and errors.append(str(err)))
    left = p.flush(60)
    return not errors and left == 0, errors[:3] or left


def bronze_ingested():
    code, body = http("GET", BRONZE_METRICS)
    if code != 200:
        return None
    total = 0.0
    for line in str(body).splitlines():
        if line.startswith("bronze_rows_ingested_total"):
            total += float(line.split()[-1])
    return total


def run_dag():
    http("PATCH", f"{AIRFLOW}/api/v1/dags/{DAG_ID}", {"is_paused": False}, auth=AIRFLOW_AUTH)
    run_id = f"e2e_{uuid.uuid4().hex[:8]}"
    code, body = http("POST", f"{AIRFLOW}/api/v1/dags/{DAG_ID}/dagRuns", {"dag_run_id": run_id},
                      auth=AIRFLOW_AUTH)
    if code not in (200, 201):
        return False, f"trigger failed: {code} {body}"

    def state():
        _, b = http("GET", f"{AIRFLOW}/api/v1/dags/{DAG_ID}/dagRuns/{run_id}", auth=AIRFLOW_AUTH)
        s = b.get("state") if isinstance(b, dict) else b
        if s == "failed":
            raise SystemExit(f"DAG run {run_id} failed; see Airflow UI {AIRFLOW}")
        return s == "success", s

    ok, last = wait_for(f"DAG {DAG_ID}", state, timeout_s=int(os.getenv("E2E_DAG_TIMEOUT", "2400")), every=15)
    return ok, f"run {run_id}: {last}"


def gold_counts(event_ids):
    import psycopg2

    conn = psycopg2.connect(dbname=PG_DB, user=PG_USER, password=PG_PASSWORD, **PG)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT event_id, count(*) FROM fact_query_events WHERE event_id = ANY(%s) "
                        "GROUP BY event_id", (list(event_ids),))
            return dict(cur.fetchall())
    finally:
        conn.close()


def check_gold(name, event_ids):
    try:
        counts = gold_counts(event_ids)
    except Exception as e:
        return check(name, False, e)
    missing = len(set(event_ids) - set(counts))
    doubled = sum(1 for c in counts.values() if c != 1)
    return check(name, missing == 0 and doubled == 0,
                 f"{len(event_ids)} sent, {len(counts)} in Gold, {missing} missing, {doubled} not exactly once")


def step_pipeline(events, label):
    ok, detail = run_dag()
    check(f"{label}: Airflow {DAG_ID} succeeded (silver >> mining >> gold)", ok, detail)
    if ok:
        check_gold(f"{label}: every event in Gold exactly once", [e["event_id"] for e in events])
    return ok


def step_pushgateway():
    code, body = http("GET", f"{PUSHGATEWAY}/metrics")
    for job in ("silver", "mining", "gold"):
        check(f"pushgateway has pipeline_{job} metrics",
              code == 200 and f"pipeline_{job}_last_success_unixtime" in str(body))


def wait_bronze(before, expected):
    return wait_for("Bronze ingestion", lambda: (
        (bronze_ingested() or 0) - before >= expected, bronze_ingested()), timeout_s=300)


# ---------------------------------------------------------------- modes
def mode_e2e(n):
    step_health()
    step_web()
    step_agent()
    step_readonly_roles()
    events, dups = make_events("e2e", n)
    before = bronze_ingested() or 0
    ok, detail = send(events + dups)
    check(f"{len(events)} events + {len(dups)} duplicates sent to Kafka", ok, detail)
    ok, detail = wait_bronze(before, len(events))
    check("Bronze ingested the events (validator -> valid_events -> Delta)", ok, detail)
    if step_pipeline(events, "run 1"):
        step_pushgateway()
        before_ids = gold_counts([e["event_id"] for e in events])
        if step_pipeline(events, "run 2 (idempotency)"):
            check("second run changed nothing for the tagged events",
                  gold_counts([e["event_id"] for e in events]) == before_ids)


def mode_recovery(n):
    a, _ = make_events("recA", n, dup_every=10**9)
    b, _ = make_events("recB", n, dup_every=10**9)
    check("batch A sent", *send(a))
    time.sleep(10)
    rc, out = compose("kill", "spark-bronze")
    check("spark-bronze killed (simulated crash)", rc == 0, out[-200:])
    check("batch B sent while Bronze is down", *send(b))
    rc, out = compose("restart", "validator")
    check("validator restarted", rc == 0, out[-200:])
    rc, out = compose("up", "-d", "spark-bronze")
    check("spark-bronze started again", rc == 0, out[-200:])
    ok, detail = wait_for("Bronze metrics after restart", lambda: (bronze_ingested() is not None, None), 300)
    check("Bronze is back (resumes from its checkpoint)", ok, detail)
    time.sleep(60)  # let the restarted stream catch up on the checkpointed offsets
    step_pipeline(a + b, "recovery")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=["e2e", "recovery"])
    parser.add_argument("--events", type=int, default=200, help="tagged events per batch")
    args = parser.parse_args()
    started = time.time()
    try:
        (mode_e2e if args.mode == "e2e" else mode_recovery)(args.events)
    except SystemExit as e:
        check("run finished", False, e)
    passed = sum(r["passed"] for r in results)
    out = ROOT / "data" / "logs" / f"{args.mode}_results.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"mode": args.mode, "finished_at": datetime.now(timezone.utc).isoformat(),
                               "seconds": round(time.time() - started), "passed": passed,
                               "total": len(results), "checks": results}, indent=2), encoding="utf-8")
    print(f"\n{passed}/{len(results)} checks passed. Details: {out}")
    return 0 if results and passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
