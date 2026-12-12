"""GET /stats/me (your own numbers) and GET /stats/overview (admins: everyone).

/stats/me is computed from the API's reports table, so it is up to date right after an
analysis. /stats/overview reads the Gold views in PostgreSQL (gold_daily_summary,
gold_error_categories, gold_feedback_quality, fact_query_events) when they exist and hold
data, and falls back to the reports table otherwise (``source`` says which one).

GOLD_DB_URL chooses the Gold database; by default it is APP_DB_URL when that is PostgreSQL.
"""
import logging
import os
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import case, create_engine, func, select, text

from sql_agent.agent import CATEGORY_LABELS
from sql_agent.api import security
from sql_agent.api.db import Report, User
from sql_agent.api.schemas import CategoryCount, DailyPoint, OverviewStats, Stats

log = logging.getLogger(__name__)
router = APIRouter(tags=["stats"])

FIXED = ("fixed_verified", "fixed_unverified")
_gold_engine = None


def _rate(num, den):
    return round(num / den, 4) if den else 0.0


def _day(value):
    return value.isoformat() if isinstance(value, (date, datetime)) else str(value)[:10]


def app_stats(session, user_id=None, days=30):
    def scoped(q):
        return q.where(Report.user_id == user_id) if user_id is not None else q

    has_error = Report.category.is_not(None)
    totals = session.execute(scoped(select(
        func.count(),
        func.count().filter(has_error),
        func.count().filter(Report.status.in_(FIXED)),
        func.count().filter(Report.approval_required),
        func.count().filter(Report.approved),
        func.count().filter(Report.status == "rejected"),
        func.count(func.distinct(Report.user_id)),
    ).select_from(Report))).one()
    total, with_errors, fixed, approval_required, approved, rejected, users = totals

    cats = session.execute(scoped(
        select(Report.category, func.count()).where(has_error).group_by(Report.category)
        .order_by(func.count().desc())
    )).all()

    since = datetime.now(timezone.utc) - timedelta(days=days)
    day = func.date(Report.created_at)
    trend = session.execute(scoped(
        select(day, func.count(), func.sum(case((has_error, 1), else_=0)))
        .where(Report.created_at >= since).group_by(day).order_by(day)
    )).all()

    return dict(
        source="app",
        total_queries=total, with_errors=with_errors, error_rate=_rate(with_errors, total),
        fixed=fixed, fix_rate=_rate(fixed, with_errors),
        approval_required=approval_required, approved=approved,
        approval_rate=_rate(approved, approval_required), rejected=rejected,
        top_errors=[CategoryCount(category=c, label=CATEGORY_LABELS.get(c, c), count=n,
                                  share=_rate(n, with_errors)) for c, n in cats],
        trend=[DailyPoint(date=_day(d), total=t, with_errors=int(e or 0), error_rate=_rate(int(e or 0), t))
               for d, t, e in trend],
        active_users=users,
    )


def gold_engine(request):
    global _gold_engine
    url = os.environ.get("GOLD_DB_URL")
    if url:
        if _gold_engine is None:
            _gold_engine = create_engine(url, pool_pre_ping=True)
        return _gold_engine
    app_engine = request.app.state.db.engine
    return app_engine if app_engine.dialect.name == "postgresql" else None


def gold_stats(engine, days=30):
    """Numbers from the Gold layer, or None when the Gold tables are missing or empty."""
    try:
        with engine.connect() as conn:
            row = conn.execute(text("""
                SELECT COUNT(*), COUNT(*) FILTER (WHERE has_error),
                       COUNT(*) FILTER (WHERE analysis_status IN ('fixed_verified', 'fixed_unverified')),
                       COUNT(*) FILTER (WHERE analysis_status = 'rejected'),
                       COUNT(DISTINCT user_key)
                FROM fact_query_events""")).one()
            total, with_errors, fixed, rejected, users = row
            if not total:
                return None
            fb = conn.execute(text("SELECT proposed, approved FROM gold_feedback_quality")).one()
            cats = conn.execute(text(
                "SELECT category_code, category_label, failed_queries, share "
                "FROM gold_error_categories ORDER BY failed_queries DESC")).all()
            trend = conn.execute(text(
                "SELECT full_date, total_queries, failed_queries FROM gold_daily_summary "
                "WHERE full_date >= CURRENT_DATE - :days ORDER BY full_date"), {"days": days}).all()
    except Exception as exc:  # no Gold tables yet, or no PostgreSQL: use the app reports
        log.info("Gold stats unavailable (%s: %s)", type(exc).__name__, str(exc).splitlines()[0])
        return None
    return dict(
        source="gold",
        total_queries=total, with_errors=with_errors, error_rate=_rate(with_errors, total),
        fixed=fixed, fix_rate=_rate(fixed, with_errors),
        approval_required=fb.proposed or 0, approved=fb.approved or 0,
        approval_rate=_rate(fb.approved or 0, fb.proposed or 0), rejected=rejected,
        top_errors=[CategoryCount(category=c, label=lbl or CATEGORY_LABELS.get(c, c), count=n,
                                  share=float(s or 0)) for c, lbl, n, s in cats],
        trend=[DailyPoint(date=_day(d), total=t, with_errors=f, error_rate=_rate(f, t)) for d, t, f in trend],
        active_users=users,
    )


@router.get("/stats/me", response_model=Stats)
def my_stats(days: int = Query(30, ge=1, le=365), user: User = Depends(security.current_user),
             session=Depends(security.get_db_session)):
    stats = app_stats(session, user_id=user.id, days=days)
    stats.pop("active_users")
    return stats


@router.get("/stats/overview", response_model=OverviewStats)
def overview(request: Request, days: int = Query(30, ge=1, le=365),
             source: Literal["auto", "gold", "app"] = Query("auto"),
             admin: User = Depends(security.require_admin), session=Depends(security.get_db_session)):
    if source in ("auto", "gold"):
        engine = gold_engine(request)
        stats = gold_stats(engine, days) if engine is not None else None
        if stats is not None:
            return stats
    return app_stats(session, days=days)
