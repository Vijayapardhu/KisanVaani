import hmac
import logging
import re
from typing import Literal

import httpx
from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import whatsapp
from .channel import Channel, Incoming, answer_callback, telegram_ready
from .telegram_ui import action

router = APIRouter()
log = logging.getLogger(__name__)
MAX_UPDATE = 256 * 1024


class TelegramUser(BaseModel):
    id: int
    is_bot: bool = False


class TelegramChat(BaseModel):
    id: int
    type: Literal["private", "group", "supergroup", "channel"] = "private"


class TelegramFile(BaseModel):
    file_id: str = Field(min_length=1, max_length=1024)
    mime_type: str | None = Field(default=None, max_length=120)
    file_name: str | None = Field(default=None, max_length=255)
    file_size: int | None = Field(default=None, ge=0)


class TelegramPhoto(BaseModel):
    file_id: str = Field(min_length=1, max_length=1024)
    width: int = Field(ge=0, le=100000)
    height: int = Field(ge=0, le=100000)
    file_size: int | None = Field(default=None, ge=0)


class TelegramLocation(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    horizontal_accuracy: float | None = Field(default=None, ge=0, le=1500)


class ReplyTarget(BaseModel):
    message_id: int
    chat: TelegramChat
    sender: TelegramUser | None = Field(default=None, alias="from")
    text: str | None = None
    voice: TelegramFile | None = None


class SharedContact(BaseModel):
    user_id: int | None = None
    first_name: str
    last_name: str | None = ""
    phone_number: str


class TelegramMessage(BaseModel):
    model_config = ConfigDict(extra="ignore")
    message_id: int = Field(ge=1)
    chat: TelegramChat
    sender: TelegramUser | None = Field(default=None, alias="from")
    text: str | None = Field(default=None, max_length=4096)
    caption: str | None = Field(default=None, max_length=1024)
    voice: TelegramFile | None = None
    audio: TelegramFile | None = None
    photo: list[TelegramPhoto] | None = None
    document: TelegramFile | None = None
    location: TelegramLocation | None = None
    contact: SharedContact | None = None
    reply_to_message: ReplyTarget | None = None


class TelegramCallbackQuery(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)
    id: str = Field(min_length=1, max_length=128)
    sender: TelegramUser = Field(alias="from")
    message: TelegramMessage | None = None
    data: str | None = Field(default=None, max_length=64)


class TelegramUpdate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    update_id: int
    message: TelegramMessage | None = None
    callback_query: TelegramCallbackQuery | None = None


def command(text: str) -> str:
    value = text.strip()
    if not value.startswith("/"):
        return value
    name, _, argument = value.partition(" ")
    name = name.split("@", 1)[0].lower()
    argument = argument.strip()
    if name == "/start":
        if argument.startswith("connect_"):
            code = argument.removeprefix("connect_")
            return "connect " + code if re.fullmatch(r"[a-f0-9]{48}", code) else "help"
        return argument or "start"
    if name == "/help":
        return "help"
    if name == "/profile":
        return ("profile " + argument).strip()
    if name == "/login":
        return "login"
    if name == "/status":
        return ("status " + argument).strip()
    if name == "/connect":
        return "connect " + argument
    if name == "/photos":
        return "photos " + argument
    return argument or name.lstrip("/")


def document_mime(file: TelegramFile) -> str:
    if file.mime_type:
        return file.mime_type
    name = (file.file_name or "").lower()
    if name.endswith((".jpg", ".jpeg")):
        return "image/jpeg"
    if name.endswith((".ogg", ".oga")):
        return "audio/ogg"
    if name.endswith(".mp3"):
        return "audio/mpeg"
    if name.endswith(".m4a"):
        return "audio/mp4"
    if name.endswith(".wav"):
        return "audio/wav"
    return "application/octet-stream"


def translate(update: TelegramUpdate) -> Incoming | None:
    if update.callback_query is not None:
        callback = update.callback_query
        message = callback.message
        if (
            message is None
            or message.chat.type != "private"
            or callback.sender.is_bot
            or callback.sender.id != message.chat.id
            or not (command_text := action(callback.data))
        ):
            return None
        chat_id = message.chat.id
        return Incoming.model_validate(
            {
                "From": f"telegram:{chat_id}",
                "To": "telegram:0",
                "MessageSid": f"tg:{chat_id}:cb-{callback.id}",
                "NumMedia": 0,
                "Body": command_text,
            }
        )
    message = update.message
    if message is None or message.chat.type != "private":
        return None
    if message.sender is not None and message.sender.is_bot:
        return None
    body = message.caption or ""
    count = 0
    url = None
    mime = None
    compressed = False
    if message.contact:
        if (
            message.contact.user_id != message.chat.id
            or not message.sender
            or message.sender.id != message.chat.id
        ):
            body = "profile-retry"
        else:
            body = "shared-contact"
    elif message.voice:
        count, url = 1, message.voice.file_id
        mime = message.voice.mime_type or "audio/ogg"
    elif message.audio:
        count, url = 1, message.audio.file_id
        mime = document_mime(message.audio)
    elif message.photo:
        largest = max(
            message.photo,
            key=lambda item: (item.width * item.height, item.file_size or 0),
        )
        count, url, mime = 1, largest.file_id, "image/jpeg"
        compressed = True
    elif message.document:
        count, url = 1, message.document.file_id
        mime = document_mime(message.document)
    elif message.location:
        location = message.location
        body = f"location {location.latitude:.7f} {location.longitude:.7f}"
        if location.horizontal_accuracy:
            body += f" {location.horizontal_accuracy:.1f}"
    else:
        if not message.text:
            return None
        body = command(message.text)
    chat_id = message.chat.id
    target = message.reply_to_message
    if not (
        target and target.chat.id == chat_id and target.sender and target.sender.is_bot
    ):
        target = None
    return Incoming.model_validate(
        {
            "From": f"telegram:{chat_id}",
            "To": "telegram:0",
            "MessageSid": f"tg:{chat_id}:{message.message_id}",
            "reply_id": target.message_id if target else None,
            "reply_text": (target.text or "") if target else "",
            "reply_voice": target.voice.file_id if target and target.voice else None,
            "reply_mime": target.voice.mime_type if target and target.voice else None,
            "NumMedia": count,
            "Body": body[:4096],
            "MediaUrl0": url,
            "MediaContentType0": mime,
            "compressed": compressed,
            "shared_name": f"{message.contact.first_name} {message.contact.last_name or ''}".strip()
            if body == "shared-contact" and message.contact
            else None,
            "shared_phone": message.contact.phone_number
            if body == "shared-contact" and message.contact
            else None,
        }
    )


async def body(request: Request) -> bytes:
    raw = bytearray()
    async for block in request.stream():
        if len(raw) + len(block) > MAX_UPDATE:
            raise HTTPException(413)
        raw.extend(block)
    return bytes(raw)


@router.post("/webhook/telegram")
async def webhook(request: Request, tasks: BackgroundTasks) -> dict[str, bool]:
    try:
        cfg = Channel()
    except ValidationError as error:
        log.error("Missing or invalid Telegram configuration")
        raise HTTPException(403) from error
    if not telegram_ready(cfg) or not cfg.telegram_webhook_secret:
        raise HTTPException(403)
    supplied = request.headers.get("x-telegram-bot-api-secret-token", "")
    expected = cfg.telegram_webhook_secret.get_secret_value()
    if not hmac.compare_digest(supplied.encode(), expected.encode()):
        raise HTTPException(403)
    if (
        request.headers.get("content-type", "").split(";")[0].strip().lower()
        != "application/json"
    ):
        raise HTTPException(403)
    if not request.client:
        raise HTTPException(403)
    try:
        update = TelegramUpdate.model_validate_json(await body(request))
    except ValidationError as error:
        raise HTTPException(422, "Invalid Telegram update") from error
    incoming = translate(update)
    if update.callback_query is not None:

        def acknowledge() -> None:
            try:
                answer_callback(cfg, update.callback_query.id)
            except (httpx.HTTPError, ValueError) as error:
                log.warning(
                    "Telegram callback acknowledgement failed (%s)",
                    type(error).__name__,
                )

        tasks.add_task(acknowledge)
    if incoming is not None:
        tasks.add_task(whatsapp.process, cfg, incoming, request.client.host)
    return {"ok": True}
