"""Uploaded schemas: POST /schemas, GET /schemas, GET /schemas/{id}, DELETE /schemas/{id}.

The DDL is parsed with SQLGlot and must contain only CREATE TABLE statements. It is never
executed: the agent uses it to check table and column names.
"""
import os

import sqlglot
from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select
from sqlglot import exp

from sql_agent import agent
from sql_agent.api import security
from sql_agent.api.db import SchemaDef, User
from sql_agent.api.schemas import SchemaCreate, SchemaDetail, SchemaOut

router = APIRouter(tags=["schemas"])

MAX_SCHEMAS_PER_USER = int(os.environ.get("MAX_SCHEMAS_PER_USER", "50"))
MAX_TABLES = 200


def parse_ddl(ddl):
    """{table: [columns]} from CREATE TABLE statements; ValueError for anything else."""
    try:
        statements = [s for s in sqlglot.parse(ddl, read=agent.DIALECT) if s is not None]
    except sqlglot.errors.ParseError as exc:
        raise ValueError(f"The DDL does not parse: {str(exc).splitlines()[0]}") from exc
    if not statements:
        raise ValueError("The DDL is empty.")
    for stmt in statements:
        if not (isinstance(stmt, exp.Create) and (stmt.args.get("kind") or "").upper() == "TABLE"):
            raise ValueError(f"Only CREATE TABLE statements are allowed, found: {stmt.sql()[:80]}")
        if not isinstance(stmt.this, exp.Schema):
            raise ValueError("CREATE TABLE ... AS SELECT is not allowed: list the columns.")
    tables = agent.build_schema(ddl)
    if len(tables) > MAX_TABLES:
        raise ValueError(f"At most {MAX_TABLES} tables per schema.")
    empty = [t for t, cols in tables.items() if not cols]
    if empty:
        raise ValueError(f"Tables without columns: {', '.join(empty)}")
    return tables


@router.post("/schemas", response_model=SchemaDetail, status_code=status.HTTP_201_CREATED)
def create_schema(body: SchemaCreate, user: User = Depends(security.current_user),
                  session=Depends(security.get_db_session)):
    count = session.scalar(select(func.count()).select_from(SchemaDef).where(SchemaDef.user_id == user.id))
    if count >= MAX_SCHEMAS_PER_USER:
        raise HTTPException(409, f"You already have {count} schemas. Delete one first.")
    try:
        tables = parse_ddl(body.ddl)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    row = SchemaDef(user_id=user.id, name=body.name.strip(), ddl=body.ddl, tables=tables)
    session.add(row)
    session.commit()
    return row


@router.get("/schemas", response_model=list[SchemaOut])
def list_schemas(user: User = Depends(security.current_user), session=Depends(security.get_db_session)):
    return session.scalars(
        select(SchemaDef).where(SchemaDef.user_id == user.id).order_by(SchemaDef.created_at.desc())
    ).all()


def _own_schema(session, user, schema_id):
    row = session.get(SchemaDef, schema_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(404, "Unknown schema id.")
    return row


@router.get("/schemas/{schema_id}", response_model=SchemaDetail)
def get_schema(schema_id: int, user: User = Depends(security.current_user),
               session=Depends(security.get_db_session)):
    return _own_schema(session, user, schema_id)


@router.delete("/schemas/{schema_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_schema(schema_id: int, user: User = Depends(security.current_user),
                  session=Depends(security.get_db_session)):
    session.delete(_own_schema(session, user, schema_id))
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
