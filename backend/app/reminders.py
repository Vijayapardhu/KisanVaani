import base64
import hashlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from cryptography.fernet import Fernet
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.orm import Session
from twilio.base.exceptions import TwilioRestException

from .channel import Channel, identity, send
from .config import settings
from .db import Claim, Contact, Reminder, Role, User, Verification, engine
from .tracking import deadline

log = logging.getLogger(__name__)
PROMPTS = {
    "en": "Send three original JPEGs as documents here before the 72-hour deadline.",
    "hi": "72 घंटे की समय सीमा से पहले तीन मूल फ़ोटो दस्तावेज़ के रूप में भेजें।",
    "te": "72 గంటల గడువు ముగిసేలోపు మూడు అసలు ఫోటోలు డాక్యుమెంట్‌గా పంపండి.",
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
        log.warning("No active WhatsApp contact. In-app reminder remains active.")
        attempt.outcome = "in_app"
        return
    if now - contact.last_inbound.replace(tzinfo=UTC) >= timedelta(hours=24):
        log.warning(
            "Skipped WhatsApp reminder outside the 24-hour window. In-app reminder remains active."
        )
        attempt.outcome = "outside_window"
        return
    if not contact.encrypted_address:
        raise ValueError("Missing active address")
    address = cipher().decrypt(contact.encrypted_address).decode()
    user = db.get_one(User, claim.farmer_id)
    if user.role != Role.farmer or user.phone != identity(address):
        raise ValueError("Invalid sender binding")
    cfg = Channel()
    prompt = (
        PROMPTS[contact.language] if contact.language else "\n".join(PROMPTS.values())
    )
    body = f"{claim.id} · {prompt}\nhelp · status · login"
    attempt.sid = send(
        cfg, address, body=body, callback=cfg.public_base_url + "/webhook/reminder"
    )
    attempt.outcome = "queued"


def tick(at: datetime | None = None) -> None:
    now = datetime.now(UTC) if at is None else at
    with Session(engine) as db:
        pending = (
            select(Claim).outerjoin(Verification).where(Verification.claim_id.is_(None))
        )
        for claim in db.scalars(pending).all():
            remaining = (deadline(claim.loss_date) - now).total_seconds()
            if not 0 < remaining <= 24 * 3600:
                continue
            hour = 66 if remaining <= 6 * 3600 else 48
            if db.get(Reminder, (claim.id, hour)):
                continue
            attempt = Reminder(claim_id=claim.id, hour=hour, outcome="reserved")
            db.add(attempt)
            db.commit()
            try:
                if db.get(Verification, claim.id):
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
        stale = Contact.last_inbound <= (now - timedelta(hours=24)).astimezone(
            UTC
        ).replace(tzinfo=None)
        for old in db.scalars(
            select(Contact).where(stale, Contact.encrypted_address.is_not(None))
        ):
            old.encrypted_address = None
        db.commit()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    scheduler = BackgroundScheduler(timezone=UTC)
    scheduler.add_job(
        tick,
        "interval",
        minutes=1,
        next_run_time=datetime.now(UTC),
        max_instances=1,
        coalesce=True,
    )
    scheduler.start()
    try:
        yield
    finally:
        scheduler.shutdown(wait=True)
