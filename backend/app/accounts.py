import secrets
import json
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from urllib.parse import urlencode

import bcrypt
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .limits import limiter
from .auth import (
    DB,
    Login,
    Token,
    issue,
    create_session,
    revoke_all_sessions,
    decode_refresh_token,
    update_last_activity,
)
from .channel import (
    Channel,
    identity,
    own_whatsapp,
    telegram_link_ready,
    whatsapp_ready,
)
from .db import AccessCode, Contact, Role, User, UserSession
from .evidence import Farmer
from .tracking import audit

router = APIRouter()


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


class RefreshRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    refresh_token: str = Field(min_length=1)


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
    tokens = issue(user)
    create_session(
        db, user, tokens.refresh_token, request.client.host if request.client else None, None
    )
    db.commit()
    return tokens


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
    tokens = issue(user)
    create_session(
        db, user, tokens.refresh_token, request.client.host if request.client else None, None
    )
    db.commit()
    return tokens


def chat_url(cfg: Channel, text: str) -> str:
    number = own_whatsapp(cfg)
    if number is None:
        raise ValueError("WhatsApp is not configured")
    return (
        "https://wa.me/"
        + number.removeprefix("whatsapp:+")
        + "?"
        + urlencode({"text": text})
    )


def telegram_url(cfg: Channel, start: str) -> str:
    return f"https://t.me/{cfg.telegram_bot_username}?start={start}"


@router.get("/support/whatsapp")
def support() -> dict[str, str | None]:
    try:
        cfg = Channel()
    except ValidationError:
        return {"url": None}
    if not whatsapp_ready(cfg):
        return {"url": None}
    return {"url": chat_url(cfg, "help")}


@router.get("/support/telegram")
def support_telegram() -> dict[str, str | None]:
    try:
        cfg = Channel()
    except ValidationError:
        return {"url": None}
    if not telegram_link_ready(cfg):
        return {"url": None}
    return {"url": telegram_url(cfg, "login")}


@router.post("/auth/connect")
@limiter.limit("10/minute")
def connect(request: Request, db: DB, user: Farmer) -> dict[str, str]:
    try:
        cfg = Channel()
    except ValidationError as exc:
        raise HTTPException(503, "chatOffline") from exc
    if telegram_link_ready(cfg):
        payload = "help" if user.phone else "connect_" + grant(db, user, "connect")
        return {"url": telegram_url(cfg, payload)}
    if not whatsapp_ready(cfg):
        raise HTTPException(503, "chatOffline")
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


COOKIE = "kv_farmer"
LIFETIME = timedelta(days=30)


def browser_digest(request: Request) -> str:
    if request.headers.get("x-kv-session") != "1" or request.headers.get(
        "sec-fetch-site"
    ) not in (None, "same-origin"):
        raise HTTPException(403, "Same-origin browser request required")
    return sha256(request.cookies.get(COOKIE, "").encode()).hexdigest()


def forget(request: Request, db: DB):
    digest = browser_digest(request)
    db.execute(
        delete(AccessCode).where(
            AccessCode.purpose == "browser", AccessCode.digest == digest
        )
    )


@router.post("/auth/remember")
def remember(request: Request, response: Response, db: DB, user: Farmer):
    forget(request, db)
    key = secrets.token_hex(32)
    now = datetime.now(UTC).replace(tzinfo=None)
    db.execute(delete(AccessCode).where(AccessCode.expires <= now))
    db.add(
        AccessCode(
            digest=sha256(key.encode()).hexdigest(),
            farmer_id=user.id,
            purpose="browser",
            expires=now + LIFETIME,
        )
    )
    db.commit()
    local = request.url.hostname in ("localhost", "127.0.0.1", "[::1]", "::1")
    response.set_cookie(
        COOKIE,
        key,
        max_age=int(LIFETIME.total_seconds()),
        httponly=True,
        secure=not local or request.url.scheme == "https",
        samesite="lax",
        path="/",
    )
    response.headers["Cache-Control"] = "no-store"
    contact = db.get(Contact, user.id)
    return {
        "session_id": sha256(key.encode()).hexdigest()[:24],
        "language": contact.language if contact else None,
    }


@router.post("/auth/session")
def resume(request: Request, response: Response, db: DB):
    digest = browser_digest(request)
    entry = db.get(AccessCode, digest)
    if (
        not entry
        or entry.purpose != "browser"
        or entry.expires <= datetime.now(UTC).replace(tzinfo=None)
    ):
        raise HTTPException(401, "Session expired")
    user = db.get(User, entry.farmer_id)
    if not user or user.role != Role.farmer:
        raise HTTPException(401, "Invalid session")
    update_last_activity(db, user)
    contact = db.get(Contact, user.id)
    response.headers["Cache-Control"] = "no-store"
    return {
        **issue(user).model_dump(),
        "language": contact.language if contact else None,
        "session_id": digest[:24],
    }


@router.post("/auth/logout")
def logout(
    request: Request,
    response: Response,
    db: DB,
    data: RefreshRequest | None = None,
):
    digest = browser_digest(request)
    entry = db.get(AccessCode, digest)
    if entry and entry.purpose == "browser":
        revoke_all_sessions(db, entry.farmer_id)
    if data and data.refresh_token:
        token_hash = sha256(data.refresh_token.encode()).hexdigest()
        session_row = db.scalar(
            select(UserSession).where(UserSession.token_hash == token_hash)
        )
        if session_row and (not entry or session_row.user_id == entry.farmer_id):
            session_row.revoked = True
    forget(request, db)
    db.commit()
    response.delete_cookie(COOKIE, path="/", httponly=True, samesite="lax")
    return {"logged_out": True}


@router.post("/auth/refresh")
@limiter.limit("30/minute")
def refresh(
    request: Request, data: RefreshRequest, db: DB
) -> Token:
    payload = decode_refresh_token(data.refresh_token)
    user_id = int(payload["sub"])
    user = db.get(User, user_id)
    if not user or not user.active:
        raise HTTPException(401, "Unknown account")
    # Revoke the old refresh token's session
    token_hash = sha256(data.refresh_token.encode()).hexdigest()
    session_row = db.scalar(
        select(UserSession).where(
            UserSession.token_hash == token_hash,
            UserSession.user_id == user_id,
            UserSession.revoked.is_(False),
        )
    )
    if not session_row:
        raise HTTPException(401, "Refresh token revoked or invalid")
    session_row.revoked = True
    # Create a new session and issue new tokens
    tokens = issue(user)
    create_session(
        db, user, tokens.refresh_token, request.client.host if request.client else None, None
    )
    db.commit()
    return tokens


class NotificationPreferences(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    sms_opt_in: bool | None = None
    whatsapp_opt_in: bool | None = None


@router.get("/auth/notification-preferences")
def get_notification_preferences(db: DB, user: Farmer):
    """Get user's notification preferences."""
    prefs = {}
    if user.notification_preferences:
        try:
            prefs = json.loads(user.notification_preferences)
        except Exception:
            prefs = {}
    return {"sms_opt_in": prefs.get("sms_opt_in", True), "whatsapp_opt_in": prefs.get("whatsapp_opt_in", True)}


@router.patch("/auth/notification-preferences")
def update_notification_preferences(
    data: NotificationPreferences,
    request: Request,
    db: DB,
    user: Farmer,
):
    """Update user's notification preferences."""
    prefs = {}
    if user.notification_preferences:
        try:
            prefs = json.loads(user.notification_preferences)
        except Exception:
            prefs = {}
    if data.sms_opt_in is not None:
        prefs["sms_opt_in"] = data.sms_opt_in
    if data.whatsapp_opt_in is not None:
        prefs["whatsapp_opt_in"] = data.whatsapp_opt_in
    user.notification_preferences = json.dumps(prefs, ensure_ascii=False)
    audit(db, user, request, "notification_preferences_update", str(user.id))
    db.commit()
    return {"sms_opt_in": prefs.get("sms_opt_in", True), "whatsapp_opt_in": prefs.get("whatsapp_opt_in", True)}
