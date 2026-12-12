"""Alembic environment for the API database (see sql_agent.api.db).

Run by the API at start-up (Database.migrate) or by hand:
    alembic -c alembic.ini upgrade head          (uses APP_DB_URL)
"""
from alembic import context
from sqlalchemy import create_engine, text

from sql_agent.api.db import APP_SCHEMA, Base, default_url

config = context.config
target_metadata = Base.metadata


def _run(connection):
    is_pg = connection.dialect.name == "postgresql"
    if is_pg:
        connection.execute(text(f"CREATE SCHEMA IF NOT EXISTS {APP_SCHEMA}"))
    else:
        connection = connection.execution_options(schema_translate_map={APP_SCHEMA: None})
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        version_table_schema=APP_SCHEMA if is_pg else None,
        include_schemas=is_pg,
        render_as_batch=not is_pg,
    )
    with context.begin_transaction():
        context.run_migrations()


connection = config.attributes.get("connection")
if connection is not None:
    _run(connection)
else:
    url = config.get_main_option("sqlalchemy.url") or default_url()
    with create_engine(url).begin() as conn:
        _run(conn)
