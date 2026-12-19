from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import secrets
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .config import settings
from .db import Role, User, UserSession, session

DB = Annotated[Session, Depends(session)]
bearer_scheme = HTTPBearer()


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(pattern=r"^[a-z][a-z0-9_]{2,31}$")
    password: SecretStr = Field(min_length=1, max_length=72)

    @field_validator("username", mode="before")
    @classmethod
    def normalize(cls, value: object) -> object:
        return value.strip().lower() if isinstance(value, str) else value

    @field_validator("password")
    @classmethod
    def bcrypt_limit(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value().encode()) > 72:
            raise ValueError("Password exceeds bcrypt limit")
        return value


class Token(BaseModel):
    access_token: str
    refresh_token: str
    role: Role
    scope: list[str] = []
    expires_in: int


class RefreshRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    refresh_token: str = Field(min_length=1)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def issue(user: User, scope: list[str] | None = None) -> Token:
    """Issue a new access + refresh token pair for a user."""
    access_expiry = _now() + timedelta(minutes=settings.access_token_expiry_minutes)
    refresh_expiry = _now() + timedelta(days=settings.refresh_token_expiry_days)
    villages = scope or []

    access_encoded = jwt.encode(
        {
            "sub": str(user.id),
            "exp": access_expiry,
            "iat": _now(),
            "scope": villages,
            "type": "access",
        },
        settings.jwt_secret.get_secret_value(),
        algorithm="HS256",
    )
    refresh_encoded = jwt.encode(
        {
            "sub": str(user.id),
            "exp": refresh_expiry,
            "iat": _now(),
            "type": "refresh",
            "jti": secrets.token_urlsafe(24),
        },
        settings.refresh_token_secret.get_secret_value(),
        algorithm="HS256",
    )
    return Token(
        access_token=access_encoded,
        refresh_token=refresh_encoded,
        role=user.role,
        scope=villages,
        expires_in=int(settings.access_token_expiry_minutes * 60),
    )


def decode_access_token(token: str) -> dict:
    """Decode and validate an access token, returning its payload."""
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=["HS256"],
            options={"require": ["sub", "exp", "type"]},
        )
        if payload.get("type") != "access":
            raise jwt.InvalidTokenError("wrong token type")
        return payload
    except jwt.InvalidTokenError as error:
        raise HTTPException(401, "Invalid or expired access token") from error


def decode_refresh_token(token: str) -> dict:
    """Decode and validate a refresh token, returning its payload."""
    try:
        payload = jwt.decode(
            token,
            settings.refresh_token_secret.get_secret_value(),
            algorithms=["HS256"],
            options={"require": ["sub", "exp", "type"]},
        )
        if payload.get("type") != "refresh":
            raise jwt.InvalidTokenError("wrong token type")
        return payload
    except jwt.InvalidTokenError as error:
        raise HTTPException(401, "Invalid or expired refresh token") from error


def current(
    db: DB, bearer: HTTPAuthorizationCredentials = Depends(bearer_scheme)
) -> User:
    payload = decode_access_token(bearer.credentials)
    user_id = int(payload["sub"])
    user = db.get(User, user_id)
    if user is None or not user.active:
        raise HTTPException(401, "Unknown account")
    check_idle_timeout(db, user)
    update_last_activity(db, user)
    db.commit()
    return user


def require(*roles: Role) -> Callable[..., User]:
    def check(user: User = Depends(current)) -> User:
        if user.role not in roles:
            raise HTTPException(403, "Access denied")
        return user

    return check


def create_session(
    db: Session,
    user: User,
    refresh_token: str,
    request_ip: str | None = None,
    user_agent: str | None = None,
) -> UserSession:
    """Create a tracked user session linked to a refresh token."""
    token_hash = sha256(refresh_token.encode()).hexdigest()
    # Enforce concurrent session limit
    existing = db.scalars(
        select(UserSession).where(
            UserSession.user_id == user.id,
            UserSession.revoked.is_(False),
            UserSession.expires_at > _now().replace(tzinfo=None),
        )
    ).all()
    if len(existing) >= settings.max_concurrent_sessions:
        # Revoke the oldest session to make room
        oldest = min(existing, key=lambda s: s.last_activity)
        oldest.revoked = True

    session_row = UserSession(
        user_id=user.id,
        token_hash=token_hash,
        expires_at=(_now() + timedelta(days=settings.refresh_token_expiry_days)).replace(tzinfo=None),
        ip=request_ip,
        user_agent=user_agent,
    )
    db.add(session_row)
    db.flush()
    return session_row


def revoke_session(db: Session, session_id: int) -> None:
    row = db.get(UserSession, session_id)
    if row:
        row.revoked = True


def revoke_all_sessions(db: Session, user_id: int) -> None:
    rows = db.scalars(
        select(UserSession).where(
            UserSession.user_id == user_id, UserSession.revoked.is_(False)
        )
    ).all()
    for row in rows:
        row.revoked = True


def check_idle_timeout(db: Session, user: User) -> None:
    """Raise 401 if the user has been idle longer than the idle timeout."""
    if user.last_activity is None:
        return
    last = user.last_activity
    if last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)
    idle_seconds = (_now() - last).total_seconds()
    if idle_seconds > settings.idle_timeout_minutes * 60:
        raise HTTPException(401, "sessionIdleTimeout")


def update_last_activity(db: Session, user: User) -> None:
    user.last_activity = _now().replace(tzinfo=None)
