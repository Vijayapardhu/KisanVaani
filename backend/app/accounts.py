import secrets
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from urllib.parse import urlencode

import bcrypt
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from slowapi import Limiter
from slowapi.util import get_remote_address
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .auth import DB, Login, Token, issue
from .channel import Channel, identity
from .db import AccessCode, Role, User
from .evidence import Farmer
from .tracking import audit

router = APIRouter()
limiter = Limiter(key_func=get_remote_address)


class Registration(Login):
    @model_validator(mode="after")
    def strong(self) -> "Registration":
        value = self.password.get_secret_value()
        if (
            len(value) < 10
            or not any(c.isalpha() for c in value)
            or not any(c.isdecimal() for c in value)
        ):
            raise ValueError("passwordRules")
        return self


class Exchange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(pattern=r"^[a-f0-9]{48}$")


@router.post("/register", status_code=201)
@limiter.limit("5/minute")
def register(request: Request, data: Registration, db: DB) -> Token:
    password = bcrypt.hashpw(
        data.password.get_secret_value().encode(), bcrypt.gensalt()
    )
    user = User(username=data.username, password_hash=password, role=Role.farmer)
    db.add(user)
    try:
        db.flush()
    except IntegrityError as err:
        db.rollback()
        raise HTTPException(409, "usernameTaken") from err
    audit(db, user, request, "register", str(user.id))
    audit(db, user, request, "login", str(user.id))
    db.commit()
    return issue(user)


def grant(db: Session, user: User, purpose: str) -> str:
    now = datetime.now(UTC).replace(tzinfo=None)
    db.execute(delete(AccessCode).where(AccessCode.expires <= now))
    code = secrets.token_hex(24)
    db.add(
        AccessCode(
            digest=sha256(code.encode()).hexdigest(),
            purpose=purpose,
            farmer_id=user.id,
            expires=now + timedelta(minutes=10),
        )
    )
    db.commit()
    return code


def redeem(db: Session, code: str, purpose: str) -> User:
    row = db.scalar(
        delete(AccessCode)
        .where(
            AccessCode.digest == sha256(code.encode()).hexdigest(),
            AccessCode.purpose == purpose,
            AccessCode.expires > datetime.now(UTC).replace(tzinfo=None),
        )
        .returning(AccessCode.farmer_id)
    )
    if row is None:
        raise HTTPException(401, "expiredLink")
    user = db.get_one(User, row)
    if user.role != Role.farmer:
        raise HTTPException(403, "Access denied")
    return user


@router.post("/auth/whatsapp")
@limiter.limit("12/minute")
def exchange(request: Request, data: Exchange, db: DB) -> Token:
    user = redeem(db, data.code, "login")
    if not user.phone:
        raise HTTPException(401, "expiredLink")
    audit(db, user, request, "login", str(user.id))
    db.commit()
    return issue(user)


def chat_url(cfg: Channel, text: str) -> str:
    return (
        "https://wa.me/"
        + cfg.twilio_whatsapp_number.removeprefix("whatsapp:+")
        + "?"
        + urlencode({"text": text})
    )


@router.get("/support/whatsapp")
def support() -> dict[str, str | None]:
    try:
        cfg = Channel()
    except ValidationError:
        return {"url": None}
    return {"url": chat_url(cfg, "help")}


@router.post("/auth/connect")
@limiter.limit("10/minute")
def connect(request: Request, db: DB, user: Farmer) -> dict[str, str]:
    try:
        cfg = Channel()
    except ValidationError as exc:
        raise HTTPException(503, "chatOffline") from exc
    if user.phone:
        return {"url": chat_url(cfg, "help")}
    return {"url": chat_url(cfg, "connect " + grant(db, user, "connect"))}


def chat_farmer(db: Session, sender: str) -> User:
    binding = identity(sender)
    user = db.scalar(select(User).where(User.phone == binding))
    if user is None:
        user = User(
            username="kv_" + secrets.token_hex(6),
            role=Role.farmer,
            phone=binding,
            password_hash=bcrypt.hashpw(secrets.token_bytes(32), bcrypt.gensalt()),
        )
        db.add(user)
        db.flush()
    if user.role != Role.farmer:
        raise HTTPException(403, "Access denied")
    return user


def pair(db: Session, sender: str, code: str) -> None:
    target = redeem(db, code, "connect")
    linked = db.scalar(select(User).where(User.phone == identity(sender)))
    if linked or target.phone:
        raise HTTPException(409, "alreadyLinked")
    target.phone = identity(sender)
    db.commit()
