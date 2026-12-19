from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from sqlalchemy.orm import Session

from .config import settings
from .db import Role, User, session

DB = Annotated[Session, Depends(session)]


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
    role: Role
    scope: list[str] = []


def issue(user: User, scope: list[str] | None = None) -> Token:
    expiry = datetime.now(timezone.utc) + timedelta(minutes=30)
    villages = scope or []
    encoded = jwt.encode(
        {"sub": str(user.id), "exp": expiry, "scope": villages},
        settings.jwt_secret.get_secret_value(),
        algorithm="HS256",
    )
    return Token(access_token=encoded, role=user.role, scope=villages)


def current(
    db: DB, bearer: HTTPAuthorizationCredentials = Depends(HTTPBearer())
) -> User:
    try:
        payload = jwt.decode(
            bearer.credentials,
            settings.jwt_secret.get_secret_value(),
            algorithms=["HS256"],
            options={"require": ["sub", "exp"]},
        )
        user_id = int(payload["sub"])
    except (jwt.InvalidTokenError, ValueError) as error:
        raise HTTPException(401, "Invalid or expired token") from error
    user = db.get(User, user_id)
    if user is None or not user.active:
        raise HTTPException(401, "Unknown account")
    return user


def require(*roles: Role) -> Callable[..., User]:
    def check(user: User = Depends(current)) -> User:
        if user.role not in roles:
            raise HTTPException(403, "Access denied")
        return user

    return check
