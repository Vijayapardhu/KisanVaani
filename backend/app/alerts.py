"""Opt-in Telegram alerts, independent of the short-lived claim reminder address."""

import json
import logging
import re
from datetime import timedelta
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
from cryptography.fernet import InvalidToken
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import scheme_history
from .channel import Channel, identity, send, send_voice
from .db import (
    Announcement,
    Contact,
    FarmerState,
    Role,
    SchemeDelivery,
    SchemeMessage,
    SchemeSubscription,
    User,
    engine,
)
from .discovery import now
from .reminders import cipher
from .schemes import GUIDES, LINKS, tr
from .speech import speak
from .telegram_ui import choices, say

log = logging.getLogger(__name__)


def preferences(db, user, lang, command):
    sub = db.get(SchemeSubscription, user.id)
    if command == "unsubscribe":
        if sub:
            db.delete(sub)
        return say("alerts_off", lang), choices(lang, "subscribe", "schemes")
    saved = db.get(FarmerState, user.id)
    if not saved or saved.state not in LINKS:
        return say("intro", lang), choices(lang, "states", "menu")
    name = tr(GUIDES["names"][saved.state], lang)
    if command == "subscribe" and not sub:
        contact = db.get_one(Contact, user.id)
        if not contact.encrypted_address:
            return say("alerts_off", lang), choices(lang, "schemes")
        sub = SchemeSubscription(
            farmer_id=user.id, encrypted_address=contact.encrypted_address, since=now()
        )
        db.add(sub)
    return say("alerts_on" if sub else "alerts_info", lang).format(state=name), choices(
        lang, "unsubscribe" if sub else "subscribe", "states", "schemes"
    )


def headline(item, lang):
    return json.loads(item.translations or "{}").get(lang, item.title)


def bind_message(db, farmer_id, message_id, state, scheme):
    if message_id and str(message_id).isdigit():
        db.merge(
            SchemeMessage(
                farmer_id=farmer_id,
                message_id=int(message_id),
                state=state,
                scheme=scheme,
            )
        )


def notice_details(item, lang, requested=None):
    fields = json.loads(item.translations or "{}").get("_guide", {})
    lines = []
    missing = []
    for topic in [requested] if requested else ("benefits", "who", "apply"):
        if fields.get(topic):
            lines.append(say(topic, lang) + " — " + tr(fields[topic], lang))
        else:
            missing.append(say(topic, lang))
    if missing:
        lines.append(say("notice_missing", lang).format(fields=", ".join(missing)))
    return "\n".join(lines)


@lru_cache(maxsize=24)
def voice_audio(text, lang):
    # Public summaries only. Reuse identical audio across recipients.
    with TemporaryDirectory() as folder:
        path = Path(folder) / "notice.mp3"
        speak(text, lang, path)
        return path.read_bytes()


def deliver_audio(db, cfg, address, farmer_id, item, lang):
    key = item.key
    text = headline(item, lang)
    if len(text) > 165 or (
        lang != "en" and lang not in json.loads(item.translations or "{}")
    ):
        text = say("short_notice", lang)
    script = text.rstrip(".।") + ". " + notice_details(item, lang).replace("\n", " ")
    try:
        audio = voice_audio(script, lang)
    except Exception as exc:  # noqa: BLE001
        log.warning("Notice synthesis unavailable (%s)", type(exc).__name__)
        return
    # Recheck preferences after synthesis, before reserving this voice message.
    db.expire_all()
    sub = db.get(SchemeSubscription, farmer_id)
    contact = db.get(Contact, farmer_id)
    saved = db.get(FarmerState, farmer_id)
    if (
        not sub
        or not contact
        or contact.language != lang
        or not saved
        or item.state not in ("*", saved.state)
        or item.discovered < sub.since
    ):
        return
    reserved = db.execute(
        update(SchemeDelivery)
        .where(
            SchemeDelivery.farmer_id == farmer_id,
            SchemeDelivery.announcement == key,
            SchemeDelivery.status == "voice_pending",
        )
        .values(status="voice_reserved")
    )
    db.commit()
    if not reserved.rowcount:
        return
    delivery = db.get_one(SchemeDelivery, (farmer_id, key))
    try:
        message_id = send_voice(cfg, address, audio)
        bind_message(db, farmer_id, message_id, item.state, "notice:" + key)
        delivery.status = "sent"
    except (httpx.ConnectError, httpx.ConnectTimeout):
        delivery.status = "voice_pending"
    except httpx.HTTPStatusError as exc:
        delivery.status = (
            "voice_pending" if exc.response.status_code == 429 else "voice_failed"
        )
        if exc.response.status_code == 403:
            db.delete(sub)
    except Exception as exc:  # noqa: BLE001
        log.warning("Unconfirmed voice delivery (%s)", type(exc).__name__)
        delivery.status = "voice_unconfirmed"
    retry = delivery.status == "voice_pending"
    db.commit()
    if retry:
        return False


def recent(db, state, lang):
    rows = (
        select(Announcement)
        .where(
            Announcement.state.in_([state, "*"]),
            Announcement.baseline.is_(False),
            Announcement.discovered >= now() - timedelta(days=30),
        )
        .order_by(Announcement.discovered.desc())
        .limit(10)
    )
    return [
        {
            "id": a.key,
            "title": headline(a, lang),
            "source": a.url,
            "state": a.state,
            "discovered_at": a.discovered.isoformat() + "Z",
        }
        for a in db.scalars(rows)
    ]


def deliver(db, cfg, farmer_id, key):
    item = db.get_one(Announcement, key)
    sub = db.get(SchemeSubscription, farmer_id)
    saved = db.get(FarmerState, farmer_id)
    contact = db.get(Contact, farmer_id)
    user = db.get(User, farmer_id)
    if (
        not sub
        or not saved
        or saved.state not in LINKS
        or item.state not in ("*", saved.state)
        or item.baseline
        or item.discovered < sub.since
        or not contact
        or contact.language not in ("en", "hi", "te")
        or not user
        or user.role != Role.farmer
    ):
        return
    try:
        address = cipher().decrypt(sub.encrypted_address).decode()
    except InvalidToken:
        return
    if not re.fullmatch(r"telegram:[1-9]\d{0,19}", address) or user.phone != identity(
        address
    ):
        return
    lang = contact.language
    name = (
        say("national", lang)
        if item.state == "*"
        else tr(GUIDES["names"][saved.state], lang)
    )
    body = say("announcement", lang).format(state=name, title=headline(item, lang))
    body += "\n\n" + notice_details(item, lang)
    buttons = [[(say("official", lang), item.url)]] + choices(
        lang, "schemes", "unsubscribe"
    )
    # Commit a unique reservation before making the non-idempotent Telegram request.
    existing = db.get(SchemeDelivery, (farmer_id, key))
    if existing:
        if existing.status == "voice_pending":
            return deliver_audio(db, cfg, address, farmer_id, item, lang)
        return
    delivery = SchemeDelivery(farmer_id=farmer_id, announcement=key, status="reserved")
    db.add(delivery)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return
    try:
        message_id = send(cfg, address, body=body, buttons=buttons)
        bind_message(db, farmer_id, message_id, item.state, "notice:" + key)
        scheme_history.append(
            db, farmer_id, saved.state, scheme="notice:" + key, reply=body
        )
        delivery.status = "voice_pending"
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 403:
            db.delete(sub)
        if exc.response.status_code == 429:
            db.delete(delivery)
            db.commit()
            return False
        delivery.status = "failed"
    except (httpx.ConnectError, httpx.ConnectTimeout):
        db.delete(delivery)
        db.commit()
        return False
    except Exception as exc:  # noqa: BLE001
        log.warning("Unconfirmed Telegram alert (%s)", type(exc).__name__)
        delivery.status = "unconfirmed"
    db.commit()
    if delivery.status == "voice_pending":
        return deliver_audio(db, cfg, address, farmer_id, item, lang)


def dispatch():
    cfg = Channel()
    if not cfg.telegram_bot_token:
        return
    with Session(engine) as db:
        pending = (
            select(SchemeSubscription.farmer_id, Announcement.key)
            .join(FarmerState, FarmerState.farmer_id == SchemeSubscription.farmer_id)
            .join(
                Announcement,
                (Announcement.state == FarmerState.state) | (Announcement.state == "*"),
            )
            .outerjoin(
                SchemeDelivery,
                (SchemeDelivery.announcement == Announcement.key)
                & (SchemeDelivery.farmer_id == SchemeSubscription.farmer_id),
            )
            .where(
                SchemeDelivery.status.is_(None)
                | (SchemeDelivery.status == "voice_pending"),
                Announcement.baseline.is_(False),
                (Announcement.translations.is_not(None))
                | (Announcement.discovered < now() - timedelta(hours=1)),
                Announcement.discovered >= SchemeSubscription.since,
                Announcement.discovered >= now() - timedelta(days=7),
            )
            .order_by(Announcement.discovered)
        )
        for farmer, key in db.execute(pending).all():
            db.expire_all()
            if deliver(db, cfg, farmer, key) is False:
                break
