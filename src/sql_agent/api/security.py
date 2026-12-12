"""Passwords, JWT tokens, the current user, roles and rate limiting.

- Passwords are hashed with bcrypt.
- Tokens are HS256 JWTs signed with JWT_SECRET; ``sub`` is the user id, so the API never
  trusts a user_id sent by the client.
- Rate limits (slowapi) are per user when a valid token is sent, otherwise per IP.
"""
from __future__ import annotations

import logging
import os
import secrets
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from slowapi import Limiter
from slowapi.util import get_remote_address

from sql_agent.api.db import User

log = logging.getLogger(__name__)

JWT_ALGORITHM = "HS256"
TOKEN_MINUTES = int(os.environ.get("JWT_EXPIRE_MINUTES", "720"))


def _secret():
    secret = os.environ.get("JWT_SECRET", "").strip()
    if secret:
        return secret
    # Laptop runs without .env: a random secret per process (tokens end when the API
    # restarts). docker compose always passes JWT_SECRET.
    global _RANDOM_SECRET
    if _RANDOM_SECRET is None:
        log.warning("JWT_SECRET is not set: using a random secret; tokens will not survive a restart.")
        _RANDOM_SECRET = secrets.token_hex(32)
    return _RANDOM_SECRET


_RANDOM_SECRET = None


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("ascii"))
    except ValueError:
        return False


def create_token(user: User) -> tuple[str, int]:
    expires = timedelta(minutes=TOKEN_MINUTES)
    now = datetime.now(timezone.utc)
    payload = {"sub": str(user.id), "role": user.role, "iat": now, "exp": now + expires}
    return jwt.encode(payload, _secret(), algorithm=JWT_ALGORITHM), int(expires.total_seconds())


def decode_token(token: str) -> dict:
    return jwt.decode(token, _secret(), algorithms=[JWT_ALGORITHM], options={"require": ["sub", "exp"]})


bearer = HTTPBearer(auto_error=False)


def get_db_session(request: Request):
    session = request.app.state.db.Session()
    try:
        yield session
    finally:
        session.close()


def current_user(request: Request,
                 creds: HTTPAuthorizationCredentials | None = Depends(bearer),
                 session=Depends(get_db_session)) -> User:
    if creds is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Log in first (missing bearer token).",
                            headers={"WWW-Authenticate": "Bearer"})
    try:
        payload = decode_token(creds.credentials)
        user = session.get(User, int(payload["sub"]))
    except (jwt.PyJWTError, ValueError):
        user = None
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token. Log in again.",
                            headers={"WWW-Authenticate": "Bearer"})
    request.state.user_id = user.id
    return user


def require_admin(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admins only.")
    return user


def rate_limit_key(request: Request) -> str:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        try:
            return "user:" + decode_token(auth[7:].strip())["sub"]
        except jwt.PyJWTError:
            pass
    return "ip:" + get_remote_address(request)


ANALYZE_LIMIT = os.environ.get("RATE_LIMIT_ANALYZE", "30/minute")
AUTH_LIMIT = os.environ.get("RATE_LIMIT_AUTH", "10/minute")

limiter = Limiter(key_func=rate_limit_key, enabled=os.environ.get("RATE_LIMIT_ENABLED", "true").lower() != "false")
