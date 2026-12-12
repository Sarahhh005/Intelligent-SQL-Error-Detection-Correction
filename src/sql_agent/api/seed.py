"""Create the demo accounts and the demo schema (idempotent).

    python -m sql_agent.api.seed

Reads from the environment (see .env.example):
  ADMIN_EMAIL / ADMIN_PASSWORD   an admin account (sees /stats/overview and all reports)
  DEMO_EMAIL / DEMO_PASSWORD     a normal user with the demo shop schema uploaded
An account is skipped when its email or password is empty. Existing accounts are left
as they are (passwords are not reset).
"""
import os

from sqlalchemy import func, select

from sql_agent import agent
from sql_agent.api.db import Database, SchemaDef, User
from sql_agent.api.schema_routes import parse_ddl
from sql_agent.api.security import hash_password

DEMO_SCHEMA_NAME = "Demo shop"


def ensure_user(session, email, password, role, display_name):
    email = (email or "").strip().lower()
    if not email or not password:
        return None, False
    user = session.scalar(select(User).where(func.lower(User.email) == email))
    if user is not None:
        return user, False
    user = User(email=email, password_hash=hash_password(password), role=role, display_name=display_name)
    session.add(user)
    session.flush()
    return user, True


def seed(db=None):
    db = db or Database()
    db.migrate()
    done = []
    with db.Session() as session:
        admin, created = ensure_user(session, os.environ.get("ADMIN_EMAIL"), os.environ.get("ADMIN_PASSWORD"),
                                     "admin", "Admin")
        if created:
            done.append(f"admin {admin.email}")
        demo, created = ensure_user(session, os.environ.get("DEMO_EMAIL"), os.environ.get("DEMO_PASSWORD"),
                                    "user", "Demo user")
        if created:
            done.append(f"user {demo.email}")
        for owner in (u for u in (admin, demo) if u is not None):
            exists = session.scalar(select(SchemaDef).where(
                SchemaDef.user_id == owner.id, SchemaDef.name == DEMO_SCHEMA_NAME))
            if exists is None:
                session.add(SchemaDef(user_id=owner.id, name=DEMO_SCHEMA_NAME, ddl=agent.SCHEMA_DDL.strip(),
                                      tables=parse_ddl(agent.SCHEMA_DDL)))
                done.append(f"schema '{DEMO_SCHEMA_NAME}' for {owner.email}")
        session.commit()
    print("seed: " + ("; ".join(done) if done else "nothing to do (already seeded or no accounts configured)"))


if __name__ == "__main__":
    seed()
