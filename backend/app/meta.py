import hashlib
import hmac
import json
import logging
import re

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response
from fastapi.responses import PlainTextResponse
from pydantic import ValidationError
from sqlalchemy import select

from . import whatsapp
from .auth import DB
from .channel import Channel, Incoming
from .db import Reminder
from .reminders import failure

log = logging.getLogger(__name__)
router = APIRouter()
LIMIT = 65536
MEDIA = ("audio", "image", "document", "video", "sticker")


def config() -> Channel:
    try:
        cfg = Channel()
    except ValidationError as error:
        log.error("Missing or invalid WhatsApp configuration")
        raise HTTPException(403) from error
    if not cfg.meta_phone_number_id:
        raise HTTPException(403)
    return cfg


@router.get("/webhook/meta")
def verify(request: Request) -> Response:
    try:
        cfg = Channel()
    except ValidationError:
        return Response(status_code=403)
    secret = cfg.meta_verify_token
    params = request.query_params
    if not secret or (
        params.get("hub.mode") != "subscribe"
        or not hmac.compare_digest(
            params.get("hub.verify_token", ""), secret.get_secret_value()
        )
    ):
        return Response(status_code=403)
    challenge = params.get("hub.challenge", "")
    if not re.fullmatch(r"[0-9]{1,32}", challenge):
        return Response(status_code=400)
    return PlainTextResponse(challenge)


def incoming(cfg: Channel, message: object) -> Incoming:
    if not isinstance(message, dict):
        raise ValueError("Invalid Meta message")
    kind = message.get("type")
    sender = message.get("from")
    sid = message.get("id")
    if not isinstance(kind, str) or not isinstance(sender, str):
        raise ValueError("Invalid Meta message")
    if not re.fullmatch(r"[1-9][0-9]{7,14}", sender) or not isinstance(sid, str):
        raise ValueError("Invalid Meta message")
    payload = message.get(kind) if kind in MEDIA else None
    if payload is not None and not isinstance(payload, dict):
        raise ValueError("Invalid Meta message")
    body = ""
    if kind == "text":
        text = message.get("text")
        body = text.get("body") if isinstance(text, dict) else None
        if not isinstance(body, str):
            raise ValueError("Invalid Meta message")
    elif payload:
        caption = payload.get("caption")
        body = caption if isinstance(caption, str) else ""
    data = {
        "From": f"whatsapp:+{sender}",
        "To": cfg.meta_whatsapp_number,
        "MessageSid": sid,
        "NumMedia": "1" if payload else "0",
        "Body": body[:4096],
        "provider": "meta",
    }
    if payload:
        media_id = payload.get("id")
        if not isinstance(media_id, str):
            raise ValueError("Invalid Meta media")
        data["MediaUrl0"] = media_id
        data["MediaContentType0"] = str(payload.get("mime_type") or "")[:120] or None
    return Incoming.model_validate(data)


def status(db, update: object) -> None:
    if not isinstance(update, dict):
        return
    sid = update.get("id")
    state = update.get("status")
    if not isinstance(sid, str) or state not in ("delivered", "read", "failed"):
        return
    reminder = db.scalar(select(Reminder).where(Reminder.sid == sid))
    if reminder is None:
        return
    if state == "failed":
        errors = update.get("errors")
        code = None
        if isinstance(errors, list) and errors and isinstance(errors[0], dict):
            code = errors[0].get("code")
        reminder.outcome = failure(code if isinstance(code, int) else None)
    else:
        reminder.outcome = "delivered"
    db.commit()


@router.post("/webhook/meta")
async def webhook(request: Request, tasks: BackgroundTasks, db: DB) -> Response:
    cfg = config()
    size = request.headers.get("content-length", "")
    if size.isdecimal() and int(size) > LIMIT:
        raise HTTPException(413)
    raw = await request.body()
    if len(raw) > LIMIT:
        raise HTTPException(413)
    secret = cfg.meta_app_secret
    if not secret or not secret.get_secret_value().strip():
        log.error("META_APP_SECRET required for inbound callbacks")
        raise HTTPException(403)
    if secret:
        signature = request.headers.get("x-hub-signature-256", "")
        digest = (
            "sha256="
            + hmac.new(secret.get_secret_value().encode(), raw, hashlib.sha256).hexdigest()
        )
        if not hmac.compare_digest(signature, digest):
            raise HTTPException(403)
    try:
        payload = json.loads(raw)
    except ValueError as error:
        raise HTTPException(400) from error
    if not isinstance(payload, dict) or payload.get("object") != (
        "whatsapp_business_account"
    ):
        raise HTTPException(400)
    if request.client is None:
        raise HTTPException(400)
    entries = payload.get("entry")
    if not isinstance(entries, list):
        raise HTTPException(400)
    for entry in entries:
        changes = entry.get("changes") if isinstance(entry, dict) else None
        if not isinstance(changes, list):
            continue
        for change in changes:
            value = change.get("value") if isinstance(change, dict) else None
            if not isinstance(value, dict):
                continue
            metadata = value.get("metadata")
            if (
                not isinstance(metadata, dict)
                or metadata.get("phone_number_id") != cfg.meta_phone_number_id
            ):
                raise HTTPException(403)
            updates = value.get("statuses")
            if isinstance(updates, list):
                for update in updates:
                    status(db, update)
            messages = value.get("messages")
            if not isinstance(messages, list):
                continue
            for message in messages:
                try:
                    note = incoming(cfg, message)
                except (ValidationError, ValueError) as error:
                    log.warning(
                        "Meta message skipped (%s)", type(error).__name__
                    )
                    continue
                tasks.add_task(whatsapp.process, cfg, note, request.client.host)
    return Response(status_code=200)
