"""Pydantic request and response models for the API.

Owner: member 6
"""
from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, EmailStr, Field

from sql_agent.agent import FinalReport


# ---------------------------------------------------------------- agent
class AnalyzeRequest(BaseModel):
    sql: str = Field(..., min_length=1, max_length=10000, description="The query to check")
    schema_id: Optional[int] = Field(
        None, description="An uploaded schema (POST /schemas). Takes precedence over schema_ddl.")
    schema_ddl: Optional[str] = Field(
        None, max_length=200000,
        description="CREATE TABLE statements. Empty = the built-in demo schema.",
    )
    expected_rows: Optional[list[list[Any]]] = Field(
        None, description="Rows the query should return, to check logical errors",
    )
    expected_behavior: Optional[str] = Field(None, max_length=2000)
    db_error_message: Optional[str] = Field(None, max_length=5000,
                                            description="Error the database returned, if any")
    session_id: Optional[str] = Field(None, max_length=200)
    database: str = Field("demo", max_length=100)

    model_config = {
        "json_schema_extra": {
            "examples": [{
                "sql": "SELECT name, salary FROM employees WHERE department_id = 10 GROUP BY name",
            }]
        }
    }


class ApproveRequest(BaseModel):
    """Legacy body for POST /approve. New clients use POST /reports/{id}/approve."""
    request_id: str = Field(..., min_length=1, max_length=64)
    session_id: Optional[str] = Field(None, max_length=200)


class HealthResponse(BaseModel):
    status: str
    llm_enabled: bool
    database: str
    events_enabled: bool
    app_database: str = ""
    # {"sql_only": "ok" | reason, "sql_and_message": "ok" | reason}; {"disabled": ...} when off
    ml_models: dict[str, str] = Field(default_factory=dict)


AnalyzeResponse = FinalReport


# ---------------------------------------------------------------- auth
class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    display_name: Optional[str] = Field(None, max_length=100)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)


class UserOut(BaseModel):
    id: int
    email: str
    display_name: str
    role: Literal["user", "admin"]
    created_at: datetime

    model_config = {"from_attributes": True}


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user: UserOut


# ---------------------------------------------------------------- reports / history
class ReportSummary(BaseModel):
    id: str
    sql: str
    status: str
    category: Optional[str] = None
    approval_required: bool
    approved: bool
    schema_id: Optional[int] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class ReportPage(BaseModel):
    items: list[ReportSummary]
    total: int
    page: int
    page_size: int


class ReportDetail(ReportSummary):
    report: FinalReport
    approved_at: Optional[datetime] = None


# ---------------------------------------------------------------- schemas
class SchemaCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    ddl: str = Field(..., min_length=1, max_length=200000,
                     description="CREATE TABLE statements only. Parsed with SQLGlot, never executed.")


class SchemaOut(BaseModel):
    id: int
    name: str
    tables: dict[str, list[str]]
    created_at: datetime

    model_config = {"from_attributes": True}


class SchemaDetail(SchemaOut):
    ddl: str


# ---------------------------------------------------------------- stats
class CategoryCount(BaseModel):
    category: str
    label: str
    count: int
    share: float


class DailyPoint(BaseModel):
    date: str
    total: int
    with_errors: int
    error_rate: float


class Stats(BaseModel):
    source: Literal["app", "gold"] = Field(
        description="app = the API's own reports table; gold = the Gold views in PostgreSQL")
    total_queries: int
    with_errors: int
    error_rate: float
    fixed: int
    fix_rate: float
    approval_required: int
    approved: int
    approval_rate: float
    rejected: int
    top_errors: list[CategoryCount]
    trend: list[DailyPoint]


class OverviewStats(Stats):
    active_users: int
