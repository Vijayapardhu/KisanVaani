"""Deliver only committed officer transitions to the bound Telegram account."""

import re
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from .channel import Channel, identity, send
from .db import Claim, Contact, Role, StatusNotice, Transition, User, engine
from .telegram_ui import say


def now():
    return datetime.now(UTC).replace(tzinfo=None)


def deliver(event_id):
    from .reminders import cipher

    with Session(engine) as db:
        acquired = db.execute(
            update(StatusNotice)
            .where(
                StatusNotice.event_id == event_id,
                StatusNotice.delivery.in_(["pending", "retry"]),
                or_(StatusNotice.retry_at.is_(None), StatusNotice.retry_at <= now()),
            )
            .values(delivery="sending", attempts=StatusNotice.attempts + 1)
        )
        if not acquired.rowcount:
            return
        db.commit()
        job = db.get_one(StatusNotice, event_id)
        event = db.get_one(Transition, event_id)
        claim = db.get_one(Claim, event.claim_id)
        farmer = db.get_one(User, claim.farmer_id)
        contact = db.get(Contact, farmer.id)
        try:
            address = (
                cipher().decrypt(contact.encrypted_address).decode()
                if contact and contact.encrypted_address
                else ""
            )
            if claim.status != event.status:
                state = "superseded"
            elif (
                farmer.role != Role.farmer
                or not re.fullmatch(r"telegram:[1-9]\d*", address)
                or farmer.phone != identity(address)
            ):
                state = "unlinked"
            else:
                lang = contact.language or "en"
                label = {
                    "en": "Claim update",
                    "te": "క్లెయిమ్ వివరాలు",
                    "hi": "दावे की स्थिति",
                }[lang]
                body = f"{label} · {claim.id}\n{say(event.status.value, lang)}"
                send(
                    Channel(),
                    address,
                    body=body,
                    buttons=[[(say("track", lang), "track:" + claim.id)]],
                )
                state = "sent"
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.HTTPStatusError) as exc:
            retryable = (
                not isinstance(exc, httpx.HTTPStatusError)
                or exc.response.status_code == 429
                or exc.response.status_code >= 500
            )
            state = "retry" if retryable and job.attempts < 3 else "failed"
        except Exception:  # noqa: BLE001 - never log Telegram credentials or contact data
            state = "failed"
        job.delivery = state
        job.retry_at = (
            now() + timedelta(minutes=job.attempts) if state == "retry" else None
        )
        db.commit()


def flush():
    with Session(engine) as db:
        ids = db.scalars(
            select(StatusNotice.event_id)
            .where(
                StatusNotice.delivery.in_(["retry", "pending"]),
                or_(StatusNotice.retry_at.is_(None), StatusNotice.retry_at <= now()),
            )
            .limit(50)
        ).all()
    for event_id in ids:
        deliver(event_id)


def deliver_info(cid,message):
    """Best effort after commit, only to the same verified farmer binding."""
    import logging
    from .reminders import cipher
    from .config import settings
    if settings.demo_mode:
        return
    with Session(engine) as db:
        claim=db.get_one(Claim,cid)
        farmer=db.get_one(User,claim.farmer_id)
        contact=db.get(Contact,farmer.id)
        if not farmer.active or farmer.role!=Role.farmer or not contact or not contact.encrypted_address:
            return
        try:
            address=cipher().decrypt(contact.encrypted_address).decode()
            if re.fullmatch(r"telegram:[1-9]\d*",address) and identity(address)==farmer.phone:
                send(Channel(),address,body=f"{cid} · {message}")
        except Exception:
            logging.getLogger(__name__).warning("Information request delivery unavailable")
