"""GET /reports (my past queries, paged and filtered) and GET /reports/{id}."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select

from sql_agent.api import security
from sql_agent.api.db import Approval, Report, User
from sql_agent.api.schemas import ReportDetail, ReportPage, ReportSummary

router = APIRouter(tags=["history"])


@router.get("/reports", response_model=ReportPage)
def list_reports(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: Optional[str] = Query(None, max_length=40, description="e.g. fixed_verified"),
    category: Optional[str] = Query(None, max_length=40, description="e.g. GROUP_BY_ERROR"),
    q: Optional[str] = Query(None, max_length=200, description="text to find in the SQL"),
    all_users: bool = Query(False, description="admins only: every user's reports"),
    user: User = Depends(security.current_user),
    session=Depends(security.get_db_session),
):
    if all_users and user.role != "admin":
        raise HTTPException(403, "Admins only.")
    query = select(Report)
    if not all_users:
        query = query.where(Report.user_id == user.id)
    if status:
        query = query.where(Report.status == status)
    if category:
        query = query.where(Report.category == category)
    if q:
        escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        query = query.where(Report.sql.ilike(f"%{escaped}%", escape="\\"))

    total = session.scalar(select(func.count()).select_from(query.subquery()))
    rows = session.scalars(
        query.order_by(Report.created_at.desc(), Report.id).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return ReportPage(items=[ReportSummary.model_validate(r) for r in rows],
                      total=total, page=page, page_size=page_size)


@router.get("/reports/{report_id}", response_model=ReportDetail)
def get_report(report_id: str, user: User = Depends(security.current_user),
               session=Depends(security.get_db_session)):
    row = session.get(Report, report_id)
    if row is None or (row.user_id != user.id and user.role != "admin"):
        raise HTTPException(404, "Unknown report id.")
    approved_at = session.scalar(
        select(func.max(Approval.approved_at)).where(Approval.report_id == row.id))
    return ReportDetail(**ReportSummary.model_validate(row).model_dump(),
                        report=row.report, approved_at=approved_at)
