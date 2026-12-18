import logging
import re
import secrets
import time
from pathlib import Path
from threading import Lock
from urllib.parse import parse_qsl

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session
from twilio.request_validator import RequestValidator

from .channel import SID, Channel, Incoming, download, identity, send
from .claims import record
from .config import settings
from .db import Claim, Contact, Conversation, Receipt, Reminder, Role, User, engine
from .groq import Transcript, extract, transcribe
from .messages import message
from .packet import packet
from .reminders import failure, inbound
from .speech import Language, speak

router = APIRouter()
log = logging.getLogger(__name__)
serial = Lock()
media = settings.database_path.parent / "media"


def allocate(extension: str) -> Path:
    media.mkdir(exist_ok=True)
    return media / (secrets.token_hex(32) + extension)


@router.api_route("/media/{filename}", methods=["GET", "HEAD"])
def file(filename: str) -> FileResponse:
    if not re.fullmatch(r"[a-f0-9]{64}\.(mp3|pdf)", filename):
        raise HTTPException(404)
    path = media / filename
    if not path.is_file() or time.time() - path.stat().st_mtime > 3600:
        raise HTTPException(404)
    return FileResponse(path, headers={"Cache-Control": "private, no-store"})


def respond(cfg: Channel, incoming: Incoming, ip: str, db: Session, user: User) -> None:
    sender = incoming.sender
    draft = db.get(Conversation, user.id)
    status = re.fullmatch(
        r"status\s+(KV-\d{4}-\d{6})", incoming.body.strip(), re.IGNORECASE
    )
    if not incoming.count and status:
        claim = db.scalar(
            select(Claim).where(
                Claim.id == status[1].upper(), Claim.farmer_id == user.id
            )
        )
        send(
            cfg,
            sender,
            body=f"{claim.id} {claim.status.value}" if claim else "Claim not found",
        )
        return

    key = cfg.groq_api_key.get_secret_value()
    if incoming.count:
        try:
            audio, extension = download(cfg, incoming)
        except ValueError:
            send(
                cfg,
                sender,
                body=message("invalid", draft.language)
                if draft
                else "\n".join(message("invalid", lang) for lang in ("en", "hi", "te")),
            )
            return
        note = transcribe(key, audio, extension)
    elif draft and incoming.body.strip():
        note = Transcript(text=incoming.body.strip(), language=draft.language)
    else:
        send(
            cfg,
            sender,
            body="\n".join(message("invalid", lang) for lang in ("en", "hi", "te")),
        )
        return

    language: Language = draft.language if draft else note.language
    db.get_one(Contact, user.id).language = language
    facts = extract(key, note.text, draft.pending_field if draft else None)
    result = record(db, user, note, facts, ip)
    prompt = message(result if isinstance(result, str) else "complete", language)
    reply = prompt
    pdf = None
    if isinstance(result, Claim):
        pdf = allocate(".pdf")
        packet(result, user.username, pdf)
        reply = (
            f"{result.id}\n{prompt}\n{cfg.public_base_url}/portal/?claim={result.id}"
        )
    audio_path = allocate(".mp3")
    speak(prompt, language, audio_path)
    db.add(Receipt(sid=incoming.sid))
    db.commit()
    send(cfg, sender, body=reply)
    if pdf:
        send(cfg, sender, media=f"{cfg.public_base_url}/media/{pdf.name}")
    send(cfg, sender, media=f"{cfg.public_base_url}/media/{audio_path.name}")


def process(cfg: Channel, incoming: Incoming, ip: str) -> None:
    # Single sandbox worker serializes draft updates and annual sequence allocation.
    with serial, Session(engine) as db:
        try:
            if db.get(Receipt, incoming.sid):
                return
            user = db.scalar(
                select(User).where(
                    User.phone == identity(incoming.sender), User.role == Role.farmer
                )
            )
            if not user:
                send(
                    cfg,
                    incoming.sender,
                    body="Link your sandbox number to a demo farmer first.",
                )
                return
            inbound(db, user, incoming.sender)
            respond(cfg, incoming, ip, db, user)
        except Exception as exc:
            db.rollback()
            log.error("WhatsApp processing or delivery failed (%s)", type(exc).__name__)
            if not db.get(Receipt, incoming.sid):
                try:
                    send(
                        cfg,
                        incoming.sender,
                        body="\n".join(
                            message("retry", lang) for lang in ("en", "hi", "te")
                        ),
                    )
                except Exception as error:
                    log.error("Error notification failed (%s)", type(error).__name__)


async def signed(request: Request, path: str) -> tuple[Channel, dict[str, str]]:
    signature = request.headers.get("x-twilio-signature")
    if (
        not signature
        or request.headers.get("content-type", "").split(";")[0]
        != "application/x-www-form-urlencoded"
    ):
        raise HTTPException(403)
    try:
        cfg = Channel()
    except ValidationError as error:
        log.error("Missing or invalid WhatsApp configuration")
        raise HTTPException(403) from error
    raw = bytearray()
    async for block in request.stream():
        if len(raw) + len(block) > 65536:
            raise HTTPException(413)
        raw.extend(block)
    try:
        pairs = parse_qsl(
            raw.decode(),
            keep_blank_values=True,
            strict_parsing=True,
            max_num_fields=100,
        )
    except ValueError as error:
        raise HTTPException(403) from error
    form = dict(pairs)
    validator = RequestValidator(cfg.twilio_auth_token.get_secret_value())
    if (
        len(form) != len(pairs)
        or request.url.query
        or not validator.validate(cfg.public_base_url + path, form, signature)
    ):
        raise HTTPException(403)
    return cfg, form


@router.post("/webhook/whatsapp")
async def webhook(request: Request, tasks: BackgroundTasks) -> Response:
    cfg, form = await signed(request, "/webhook/whatsapp")
    try:
        incoming = Incoming.model_validate(form)
    except ValidationError as error:
        raise HTTPException(422, "Invalid WhatsApp form") from error
    if incoming.recipient != cfg.twilio_whatsapp_number or not request.client:
        raise HTTPException(403)
    tasks.add_task(process, cfg, incoming, request.client.host)
    return Response("<Response/>", media_type="application/xml")


class Delivery(BaseModel):
    sid: SID = Field(alias="MessageSid")
    status: str = Field(alias="MessageStatus", max_length=32)
    code: int | None = Field(None, alias="ErrorCode", ge=0)


@router.post("/webhook/reminder")
async def delivery(request: Request) -> Response:
    _, form = await signed(request, "/webhook/reminder")
    try:
        event = Delivery.model_validate(form)
    except ValidationError as error:
        raise HTTPException(422, "Invalid delivery update") from error
    with Session(engine) as db:
        attempt = db.scalar(select(Reminder).where(Reminder.sid == event.sid))
        if event.status in ("failed", "undelivered"):
            reason = failure(event.code)
            if attempt:
                attempt.outcome = reason
        elif attempt and event.status in ("delivered", "read"):
            attempt.outcome = "delivered"
        db.commit()
    return Response(status_code=204)
