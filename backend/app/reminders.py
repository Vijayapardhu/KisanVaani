import base64
import hashlib
import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from cryptography.fernet import Fernet, InvalidToken
from fastapi import FastAPI
from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from twilio.base.exceptions import TwilioRestException

from .channel import Channel, identity, send
from .config import settings
from .db import (
    Claim,
    Contact,
    Reminder,
    Role,
    SchemeHistory,
    Status,
    User,
    Verification,
    engine,
)
from .government import refresh
from .prices import fetch_prices
from .tracking import deadline

log = logging.getLogger(__name__)
PROMPTS = {
    "en": "Send three original JPEGs as files here before the 72-hour deadline.",
    "hi": "72 घंटे की समय सीमा से पहले तीन मूल JPEG फ़ाइलें यहाँ भेजें।",
    "te": "72 గంటల గడువు ముగిసేలోపు మూడు అసలు JPEG ఫైల్‌లను ఇక్కడ పంపండి.",
}


def cipher() -> Fernet:
    secret = settings.jwt_secret.get_secret_value().encode()
    return Fernet(
        base64.urlsafe_b64encode(hashlib.sha256(b"reminder-address:" + secret).digest())
    )


def inbound(db: Session, user: User, sender: str) -> Contact:
    contact = db.get(Contact, user.id)
    if not contact:
        contact = Contact(farmer_id=user.id)
        db.add(contact)
    contact.encrypted_address = cipher().encrypt(sender.encode())
    contact.last_inbound = datetime.now(UTC).replace(tzinfo=None)
    db.commit()
    return contact


def failure(code: int | None) -> str:
    if code == 63016:
        log.error(
            "WhatsApp reminder rejected outside the 24-hour window. In-app reminder remains active."
        )
        return "outside_window"
    log.error(
        "WhatsApp reminder failed (code %s). In-app reminder remains active.", code
    )
    return "failed"


def deliver(db: Session, claim: Claim, attempt: Reminder, now: datetime) -> None:
    contact = db.get(Contact, claim.farmer_id)
    if not contact:
        log.warning("No active chat contact. In-app reminder remains active.")
        attempt.outcome = "in_app"
        return
    address = ""
    if contact.encrypted_address:
        try:
            address = cipher().decrypt(contact.encrypted_address).decode()
        except InvalidToken:
            address = ""
    if not address.startswith("telegram:") and now - contact.last_inbound.replace(
        tzinfo=UTC
    ) >= timedelta(hours=24):
        log.warning(
            "Skipped WhatsApp reminder outside the 24-hour window. In-app reminder remains active."
        )
        attempt.outcome = "outside_window"
        return
    if not address:
        raise ValueError("Missing active address")
    user = db.get_one(User, claim.farmer_id)
    if user.role != Role.farmer or user.phone != identity(address):
        raise ValueError("Invalid sender binding")
    cfg = Channel()
    prompt = (
        PROMPTS[contact.language] if contact.language else "\n".join(PROMPTS.values())
    )
    body = f"{claim.id} · {prompt}\nhelp · status · login"
    callback = (
        None
        if address.startswith("telegram:")
        else cfg.public_base_url + "/webhook/reminder"
    )
    attempt.sid = send(cfg, address, body=body, callback=callback)
    attempt.outcome = "queued"


def tick(at: datetime | None = None) -> None:
    now = datetime.now(UTC) if at is None else at
    with Session(engine) as db:
        db.execute(
            delete(SchemeHistory).where(
                SchemeHistory.expires <= now.replace(tzinfo=None)
            )
        )
        db.commit()
        pending = (
            select(Claim)
            .outerjoin(Verification)
            .where(
                Verification.claim_id.is_(None),
                Claim.status.in_(
                    [Status.submitted, Status.under_review, Status.returned]
                ),
            )
        )
        for claim in db.scalars(pending).all():
            remaining = (deadline(claim) - now).total_seconds()
            if not 0 < remaining <= 24 * 3600:
                continue
            hour = 66 if remaining <= 6 * 3600 else 48
            if db.get(Reminder, (claim.id, hour)):
                continue
            attempt = Reminder(claim_id=claim.id, hour=hour, outcome="reserved")
            db.add(attempt)
            db.commit()
            try:
                if claim.status == Status.withdrawn or db.get(Verification, claim.id):
                    attempt.outcome = "completed"
                else:
                    deliver(db, claim, attempt, now)
            except TwilioRestException as error:
                attempt.outcome = failure(error.code)
            except Exception as error:
                log.error(
                    "Reminder delivery error (%s). In-app reminder remains active.",
                    type(error).__name__,
                )
                attempt.outcome = "failed"
            db.commit()
        # Retain the chosen language without keeping a recoverable address.
        # Telegram has no 24-hour customer-service window, so allow its
        # reminders until the 72-hour evidence deadline.
        contacts = db.scalars(
            select(Contact).where(Contact.encrypted_address.is_not(None))
        ).all()
        for contact in contacts:
            try:
                address = cipher().decrypt(contact.encrypted_address).decode()
            except InvalidToken:
                address = ""
            retention = (
                timedelta(hours=72)
                if address.startswith("telegram:")
                else timedelta(hours=24)
            )
            stale = contact.last_inbound <= (now - retention).astimezone(UTC).replace(
                tzinfo=None
            )
            if stale:
                contact.encrypted_address = None
        db.commit()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    from .status_alerts import flush

    scheduler = BackgroundScheduler(timezone=UTC)
    scheduler.add_job(
        flush,
        "interval",
        seconds=30,
        max_instances=1,
        coalesce=True,
        id="status-notices",
    )

    def deadline_notifications() -> None:
        from .notify import scan_deadlines

        with Session(engine) as db:
            scan_deadlines(db)
            from .sla import scan_sla
            scan_sla(db)

    scheduler.add_job(
        deadline_notifications,
        "interval",
        minutes=5,
        max_instances=1,
        coalesce=True,
        id="mao-deadline-notifications",
    )
    if os.getenv("SCHEME_REFRESH", "1") != "0":
        from .alerts import dispatch
        from .discovery import discover

        scheduler.add_job(
            discover,
            "interval",
            minutes=30,
            next_run_time=datetime.now(UTC),
            max_instances=1,
            coalesce=True,
            id="scheme-discovery",
        )
        scheduler.add_job(
            dispatch,
            "interval",
            minutes=5,
            max_instances=1,
            coalesce=True,
            id="scheme-alerts",
        )
        scheduler.add_job(
            refresh,
            "interval",
            hours=1,
            next_run_time=datetime.now(UTC),
            max_instances=1,
            coalesce=True,
            id="government-guides",
        )
    scheduler.add_job(
        tick,
        "interval",
        minutes=1,
        next_run_time=datetime.now(UTC),
        max_instances=1,
        coalesce=True,
    )
    if os.getenv("PRICE_FETCH", "1") != "0":
        scheduler.add_job(
            fetch_prices,
            "interval",
            minutes=15,
            next_run_time=datetime.now(UTC),
            max_instances=1,
            coalesce=True,
            id="price-fetch",
        )
    scheduler.start()
    try:
        yield
    finally:
        scheduler.shutdown(wait=True)
