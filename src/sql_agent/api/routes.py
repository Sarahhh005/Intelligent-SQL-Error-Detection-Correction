"""Agent routes: analyze a query, approve its correction, health.

Owner: member 6

POST /analyze                analyze a query; the report is saved for the logged-in user
POST /reports/{id}/approve   approve the correction of one of your reports
POST /approve                same, old body ({"request_id": ...}); kept for old clients
GET  /health                 liveness and configuration

Reports are stored in the app database, so approvals work after an API restart.
"""
import os
import threading
import time

from fastapi import APIRouter, Depends, HTTPException, Request

from sql_agent import agent
from sql_agent.api import security
from sql_agent.api.db import Approval, Report, SchemaDef, User
from sql_agent.api.schemas import AnalyzeRequest, AnalyzeResponse, ApproveRequest, HealthResponse
from sql_agent.events.publish import enabled as events_enabled

router = APIRouter()

# The demo SQLite database is one shared in-memory connection: analyze one query at a time.
# A real PostgreSQL (DB_URL) uses a connection pool and needs no lock.
_sqlite_lock = threading.Lock() if agent.DEMO_ENGINE.dialect.name == "sqlite" else None

try:
    from prometheus_client import Counter, Histogram

    ANALYSES = Counter("api_analyses_total", "Analyses by final status", ["status"])
    LATENCY = Histogram("api_analyze_seconds", "Time to analyze one query",
                        buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30))
    APPROVALS = Counter("api_approvals_total", "Approved corrections")
except ImportError:  # metrics are optional
    ANALYSES = LATENCY = APPROVALS = None


def _ml_models_status():
    if not agent.ML_ENABLED:
        return {"disabled": "ML_ENABLED is false"}
    try:
        from sql_agent.ml.predict import status
        return status()
    except Exception as exc:  # e.g. scikit-learn missing: report it, do not fail /health
        return {"error": f"{type(exc).__name__}: {exc}"}


@router.get("/health", response_model=HealthResponse, tags=["ops"])
def health(request: Request):
    # status stays "ok" while the API answers; a missing model degrades classification
    # (the rule engine still works) and is shown in ml_models, not hidden.
    return HealthResponse(
        status="ok",
        llm_enabled=bool(os.getenv("GROQ_API_KEY")),
        database=agent.DEMO_ENGINE.dialect.name,
        app_database=request.app.state.db.engine.dialect.name,
        events_enabled=events_enabled(),
        ml_models=_ml_models_status(),
    )


@router.post("/analyze", response_model=AnalyzeResponse, tags=["agent"])
@security.limiter.limit(lambda: security.ANALYZE_LIMIT)
def analyze(request: Request, req: AnalyzeRequest,
            user: User = Depends(security.current_user),
            session=Depends(security.get_db_session)):
    schema_ddl = req.schema_ddl or agent.SCHEMA_DDL
    if req.schema_id is not None:
        schema = session.get(SchemaDef, req.schema_id)
        if schema is None or schema.user_id != user.id:
            raise HTTPException(404, "Unknown schema_id.")
        schema_ddl = schema.ddl

    start = time.perf_counter()
    kwargs = dict(
        schema_ddl=schema_ddl,
        expected_rows=req.expected_rows,
        expected_behavior=req.expected_behavior,
        db_error_message=req.db_error_message,
        user_id=str(user.id),  # from the token, never from the client
        session_id=req.session_id,
        database=req.database,
    )
    if _sqlite_lock:
        with _sqlite_lock:
            report = agent.analyze(req.sql, **kwargs)
    else:
        report = agent.analyze(req.sql, **kwargs)

    session.add(Report(
        id=report.request_id, user_id=user.id, schema_id=req.schema_id, session_id=req.session_id,
        sql=req.sql, status=report.status,
        category=report.errors[0].category if report.errors else None,
        approval_required=report.approval_required, approved=report.approved,
        report=report.model_dump(mode="json"),
    ))
    session.commit()
    if ANALYSES:
        ANALYSES.labels(status=report.status).inc()
        LATENCY.observe(time.perf_counter() - start)
    return report


def approve_report(session, user, report_id):
    row = session.get(Report, report_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(404, "Unknown report id. Analyze the query again.")
    report = agent.FinalReport.model_validate(row.report)
    if row.approved:
        return report
    if not row.approval_required:
        raise HTTPException(409, f"This report has no correction to approve (status: {row.status}).")
    approved = agent.approve_correction(report, user_id=str(user.id), session_id=row.session_id)
    row.approved = True
    row.report = approved.model_dump(mode="json")
    session.add(Approval(report_id=row.id, user_id=user.id, approved_sql=approved.corrections[0].sql))
    session.commit()
    if APPROVALS:
        APPROVALS.inc()
    return approved


@router.post("/reports/{report_id}/approve", response_model=AnalyzeResponse, tags=["agent"])
def approve(report_id: str, user: User = Depends(security.current_user),
            session=Depends(security.get_db_session)):
    return approve_report(session, user, report_id)


@router.post("/approve", response_model=AnalyzeResponse, tags=["agent"], deprecated=True)
def approve_legacy(req: ApproveRequest, user: User = Depends(security.current_user),
                   session=Depends(security.get_db_session)):
    return approve_report(session, user, req.request_id)
