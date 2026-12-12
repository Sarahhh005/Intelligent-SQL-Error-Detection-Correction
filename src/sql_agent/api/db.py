"""Application database: users, reports, uploaded schemas and approvals.

APP_DB_URL chooses the database:
- PostgreSQL (docker compose): tables live in the ``app`` schema of the sqlagent database,
  next to the Gold tables that /stats reads.
- SQLite (default, laptop runs and tests): ``data/app.db``; SQLite has no schemas, so the
  ``app`` schema is mapped to none.

The tables are created by Alembic (src/sql_agent/api/migrations); ``migrate()`` runs
``alembic upgrade head`` when the API starts (API_AUTO_MIGRATE=0 turns that off).
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import (
    JSON, Boolean, DateTime, ForeignKey, Integer, String, Text, create_engine, event,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

PROJECT_ROOT = Path(__file__).resolve().parents[3]
APP_SCHEMA = "app"


def default_url():
    return os.environ.get("APP_DB_URL") or f"sqlite:///{PROJECT_ROOT / 'data' / 'app.db'}"


def utcnow():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    __table_args__ = {"schema": APP_SCHEMA}

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(100))
    password_hash: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(20), default="user")  # "user" | "admin"
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SchemaDef(Base):
    """A schema a user uploaded (CREATE TABLE statements, parsed with SQLGlot, never run)."""
    __tablename__ = "schemas"
    __table_args__ = {"schema": APP_SCHEMA}

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey(f"{APP_SCHEMA}.users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    ddl: Mapped[str] = mapped_column(Text)
    tables: Mapped[dict] = mapped_column(JSON)  # {"table": ["col", ...]}
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Report(Base):
    """One analysis. ``report`` is the agent's FinalReport as JSON; the other columns are
    copies used for filtering and stats."""
    __tablename__ = "reports"
    __table_args__ = {"schema": APP_SCHEMA}

    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # FinalReport.request_id
    user_id: Mapped[int] = mapped_column(ForeignKey(f"{APP_SCHEMA}.users.id", ondelete="CASCADE"), index=True)
    schema_id: Mapped[int | None] = mapped_column(
        ForeignKey(f"{APP_SCHEMA}.schemas.id", ondelete="SET NULL"), nullable=True)
    session_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    sql: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(40), index=True)
    category: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    approval_required: Mapped[bool] = mapped_column(Boolean, default=False)
    approved: Mapped[bool] = mapped_column(Boolean, default=False)
    report: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)

    approvals: Mapped[list["Approval"]] = relationship(back_populates="report", cascade="all, delete-orphan")


class Approval(Base):
    __tablename__ = "approvals"
    __table_args__ = {"schema": APP_SCHEMA}

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    report_id: Mapped[str] = mapped_column(ForeignKey(f"{APP_SCHEMA}.reports.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey(f"{APP_SCHEMA}.users.id", ondelete="CASCADE"))
    approved_sql: Mapped[str] = mapped_column(Text)
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    report: Mapped[Report] = relationship(back_populates="approvals")


def make_engine(url=None):
    url = url or default_url()
    if url.startswith("sqlite"):
        if url.startswith("sqlite:///") and ":memory:" not in url:
            Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
        engine = create_engine(url, connect_args={"check_same_thread": False},
                               execution_options={"schema_translate_map": {APP_SCHEMA: None}})

        @event.listens_for(engine, "connect")
        def _sqlite_fk(dbapi_conn, _):
            dbapi_conn.execute("PRAGMA foreign_keys=ON")
        return engine
    return create_engine(url, pool_pre_ping=True)


class Database:
    """Engine + session factory. One per app; tests create their own."""

    def __init__(self, url=None):
        self.url = url or default_url()
        self.engine = make_engine(self.url)
        self.Session = sessionmaker(self.engine, expire_on_commit=False)

    def migrate(self):
        from alembic import command
        from alembic.config import Config

        cfg = Config()
        cfg.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
        cfg.set_main_option("sqlalchemy.url", self.url.replace("%", "%%"))
        with self.engine.begin() as conn:
            cfg.attributes["connection"] = conn
            command.upgrade(cfg, "head")

    def dispose(self):
        self.engine.dispose()
