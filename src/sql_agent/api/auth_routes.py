"""POST /auth/register, POST /auth/login, GET /me."""
import os

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select

from sql_agent.api import security
from sql_agent.api.db import User
from sql_agent.api.schemas import LoginRequest, RegisterRequest, TokenResponse, UserOut

router = APIRouter(tags=["auth"])


def _token_response(user):
    token, expires_in = security.create_token(user)
    return TokenResponse(access_token=token, expires_in=expires_in, user=UserOut.model_validate(user))


@router.post("/auth/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
@security.limiter.limit(lambda: security.AUTH_LIMIT)
def register(request: Request, body: RegisterRequest, session=Depends(security.get_db_session)):
    if os.environ.get("ALLOW_REGISTRATION", "true").lower() == "false":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Registration is closed. Ask an admin for an account.")
    email = body.email.lower()
    if session.scalar(select(User).where(func.lower(User.email) == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists.")
    user = User(email=email, display_name=(body.display_name or email.split("@")[0]).strip(),
                password_hash=security.hash_password(body.password), role="user")
    session.add(user)
    session.commit()
    return _token_response(user)


@router.post("/auth/login", response_model=TokenResponse)
@security.limiter.limit(lambda: security.AUTH_LIMIT)
def login(request: Request, body: LoginRequest, session=Depends(security.get_db_session)):
    user = session.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    if user is None or not security.verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong email or password.")
    return _token_response(user)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(security.current_user)):
    return user
