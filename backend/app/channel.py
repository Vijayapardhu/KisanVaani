import hashlib
import hmac
import json
import re
import time
from threading import Lock
from typing import Annotated
from urllib.parse import urlsplit

import httpx
from pydantic import (
    BaseModel,
    Field,
    SecretStr,
    StringConstraints,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings
from twilio.rest import Client

from .config import settings

SID = Annotated[
    str,
    StringConstraints(
        pattern=r"^(?:(?:SM|MM)[a-fA-F0-9]{32}|tg:-?[0-9]{1,20}:(?:[0-9]{1,20}|cb-[A-Za-z0-9_-]{1,64})|wamid\.[A-Za-z0-9_+/=-]{8,200})$"
    ),
]
Address = Annotated[
    str,
    StringConstraints(
        pattern=r"^(?:whatsapp:\+[1-9][0-9]{7,14}|telegram:-?[0-9]{1,20})$"
    ),
]
LIMIT = 8 * 1024 * 1024
TYPES = {
    "audio/ogg": "ogg",
    "audio/mpeg": "mp3",
    "audio/mp4": "m4a",
    "audio/wav": "wav",
}
TELEGRAM_API = "https://api.telegram.org"
META_API = "https://graph.facebook.com/v21.0"


class Channel(BaseSettings):
    twilio_inbound_only: bool = False
    twilio_account_sid: str | None = Field(default=None, pattern=r"^AC[0-9a-fA-F]{32}$")
    twilio_auth_token: SecretStr | None = Field(default=None, min_length=16)
    twilio_whatsapp_number: Address | None = None
    telegram_bot_token: SecretStr | None = Field(default=None, min_length=20)
    telegram_bot_username: str | None = Field(
        default=None, pattern=r"^[A-Za-z0-9_]{5,32}$"
    )
    telegram_webhook_secret: SecretStr | None = Field(default=None, min_length=16)
    public_base_url: str = Field(pattern=r"^https://[a-zA-Z0-9.-]+$")
    groq_api_key: SecretStr = Field(min_length=10)
    sarvam_api_key: SecretStr | None = None
    meta_whatsapp_token: SecretStr | None = Field(default=None, min_length=20)
    meta_phone_number_id: str | None = Field(default=None, pattern=r"^[0-9]{5,32}$")
    meta_whatsapp_number: Address | None = None
    meta_verify_token: SecretStr | None = Field(default=None, min_length=16)
    meta_app_secret: SecretStr | None = Field(default=None, min_length=16)

    @field_validator(
        "twilio_account_sid",
        "twilio_auth_token",
        "twilio_whatsapp_number",
        "telegram_bot_token",
        "telegram_bot_username",
        "telegram_webhook_secret",
        "sarvam_api_key",
        "meta_whatsapp_token",
        "meta_phone_number_id",
        "meta_whatsapp_number",
        "meta_verify_token",
        "meta_app_secret",
        mode="before",
    )
    @classmethod
    def blank_is_unset(cls, value: object) -> object:
        return None if value == "" else value

    @model_validator(mode="after")
    def meta_together(self) -> "Channel":
        values = (
            self.meta_whatsapp_token,
            self.meta_phone_number_id,
            self.meta_whatsapp_number,
        )
        if any(values) and not all(values):
            raise ValueError(
                "META_WHATSAPP_TOKEN, META_WHATSAPP_PHONE_ID and "
                "META_WHATSAPP_NUMBER must be set together"
            )
        return self


def twilio_ready(cfg: Channel) -> bool:
    return bool(
        not cfg.twilio_inbound_only
        and cfg.twilio_account_sid
        and cfg.twilio_auth_token
        and cfg.twilio_whatsapp_number
    )


def meta_ready(cfg: Channel) -> bool:
    return bool(
        cfg.meta_whatsapp_token
        and cfg.meta_phone_number_id
        and cfg.meta_whatsapp_number
    )


def whatsapp_ready(cfg: Channel) -> bool:
    return meta_ready(cfg) or twilio_ready(cfg)


def own_whatsapp(cfg: Channel) -> str | None:
    if meta_ready(cfg):
        return cfg.meta_whatsapp_number
    if twilio_ready(cfg):
        return cfg.twilio_whatsapp_number
    return None


def telegram_ready(cfg: Channel) -> bool:
    return bool(cfg.telegram_bot_token)


def telegram_link_ready(cfg: Channel) -> bool:
    return bool(cfg.telegram_bot_token and cfg.telegram_bot_username)


class Incoming(BaseModel):
    sender: Address = Field(alias="From")
    recipient: Address = Field(alias="To")
    sid: SID = Field(alias="MessageSid")
    count: int = Field(alias="NumMedia", ge=0, le=10)
    body: str = Field(alias="Body", max_length=4096)
    url: str | None = Field(None, alias="MediaUrl0", max_length=1024)
    mime: str | None = Field(None, alias="MediaContentType0", max_length=120)
    compressed: bool = False
    shared_name: str | None = None
    shared_phone: str | None = None
    reply_id: int | None = None
    reply_text: str = ""
    reply_voice: str | None = None
    reply_mime: str | None = None
    provider: str = "twilio"


def identity(sender: str) -> str:
    return hmac.new(
        settings.jwt_secret.get_secret_value().encode(), sender.encode(), hashlib.sha256
    ).hexdigest()


def _twilio_media_bytes(
    cfg: Channel, note: Incoming, allowed: set[str]
) -> tuple[bytes, str]:
    if not twilio_ready(cfg):
        raise ValueError("WhatsApp is not configured")
    prefix = f"https://api.twilio.com/2010-04-01/Accounts/{cfg.twilio_account_sid}/Messages/{note.sid}/Media/"
    mime = (note.mime or "").partition(";")[0]
    if (
        note.count != 1
        or mime not in allowed
        or not note.url
        or not re.fullmatch(re.escape(prefix) + r"ME[0-9a-fA-F]{32}", note.url)
    ):
        raise ValueError("Expected a single Twilio voice note")
    auth = (cfg.twilio_account_sid, cfg.twilio_auth_token.get_secret_value())
    # httpx removes Authorization on cross-origin CDN redirects.
    with httpx.stream(
        "GET", note.url, auth=auth, follow_redirects=True, timeout=15
    ) as response:
        response.raise_for_status()
        if response.headers["content-type"].partition(";")[0] != mime:
            raise ValueError("Unexpected media type")
        data = bytearray()
        for block in response.iter_bytes(65536):
            if len(data) + len(block) > LIMIT:
                raise ValueError("Media exceeds 8 MiB")
            data.extend(block)
    return bytes(data), mime


def _meta_media_bytes(
    cfg: Channel, note: Incoming, allowed: set[str]
) -> tuple[bytes, str]:
    if not meta_ready(cfg):
        raise ValueError("WhatsApp is not configured")
    media_id = note.url or ""
    if note.count != 1 or not re.fullmatch(r"[A-Za-z0-9_-]{5,128}", media_id):
        raise ValueError("Expected a single Meta attachment")
    token = cfg.meta_whatsapp_token.get_secret_value()
    try:
        info = httpx.get(
            f"{META_API}/{media_id}", params={"access_token": token}, timeout=15
        )
        info.raise_for_status()
        detail = info.json()
    except (httpx.HTTPError, ValueError) as error:
        raise ValueError("Meta media lookup failed") from error
    if not isinstance(detail, dict):
        raise ValueError("Invalid Meta media response")
    mime = str(detail.get("mime_type", "")).partition(";")[0].strip().lower()
    url = detail.get("url")
    if (
        mime not in allowed
        or not isinstance(url, str)
        or not url.startswith("https://")
    ):
        raise ValueError("Unexpected media type")
    try:
        with httpx.stream("GET", url, follow_redirects=True, timeout=30) as response:
            response.raise_for_status()
            data = bytearray()
            for block in response.iter_bytes(65536):
                if len(data) + len(block) > LIMIT:
                    raise ValueError("Media exceeds 8 MiB")
                data.extend(block)
    except httpx.HTTPError as error:
        raise ValueError("Meta media download failed") from error
    digest = detail.get("sha256")
    if isinstance(digest, str) and hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Media checksum mismatch")
    return bytes(data), mime


def _telegram_post(
    cfg: Channel,
    method: str,
    data: dict[str, str],
    *,
    timeout: float = 20,
    files=None,
) -> object:
    if not telegram_ready(cfg):
        raise ValueError("Telegram is not configured")
    token = cfg.telegram_bot_token.get_secret_value()
    response = httpx.post(
        f"{TELEGRAM_API}/bot{token}/{method}",
        data=data,
        timeout=timeout,
        **({"files": files} if files else {}),
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or not payload.get("ok"):
        raise ValueError("Telegram API error")
    return payload.get("result")


def send_claim_pdf(cfg, sender, claim_id, pdf):
    if not re.fullmatch(r"telegram:[1-9]\d*", sender):
        raise ValueError("Private Telegram chat required")
    return _telegram_post(
        cfg,
        "sendDocument",
        {"chat_id": sender.removeprefix("telegram:")},
        files={"document": (claim_id + ".pdf", pdf, "application/pdf")},
        timeout=30,
    )


def _telegram_media_bytes(
    cfg: Channel, note: Incoming, allowed: set[str]
) -> tuple[bytes, str]:
    mime = (note.mime or "").partition(";")[0].strip().lower()
    file_id = note.url or ""
    if (
        note.count != 1
        or mime not in allowed
        or not re.fullmatch(r"[A-Za-z0-9_\-+/=]{10,1024}", file_id)
    ):
        raise ValueError("Expected a single Telegram attachment")
    meta = _telegram_post(cfg, "getFile", {"file_id": file_id}, timeout=15)
    if not isinstance(meta, dict):
        raise ValueError("Invalid Telegram file response")
    if isinstance(meta.get("file_size"), int) and meta["file_size"] > LIMIT:
        raise ValueError("Media exceeds 8 MiB")
    path = meta.get("file_path")
    if (
        not isinstance(path, str)
        or not re.fullmatch(r"[A-Za-z0-9_\-./]{1,512}", path)
        or path.startswith("/")
        or ".." in path.split("/")
    ):
        raise ValueError("Invalid Telegram file path")
    token = cfg.telegram_bot_token.get_secret_value()
    url = f"{TELEGRAM_API}/file/bot{token}/{path}"
    with httpx.stream("GET", url, follow_redirects=True, timeout=15) as response:
        response.raise_for_status()
        data = bytearray()
        for block in response.iter_bytes(65536):
            if len(data) + len(block) > LIMIT:
                raise ValueError("Media exceeds 8 MiB")
            data.extend(block)
    return bytes(data), mime


def media_bytes(cfg: Channel, note: Incoming, allowed: set[str]) -> tuple[bytes, str]:
    if note.sender.startswith("telegram:"):
        return _telegram_media_bytes(cfg, note, allowed)
    if note.provider == "meta":
        return _meta_media_bytes(cfg, note, allowed)
    return _twilio_media_bytes(cfg, note, allowed)


def download(cfg: Channel, note: Incoming) -> tuple[bytes, str]:
    data, mime = media_bytes(cfg, note, set(TYPES))
    ext = TYPES[mime]
    valid = {
        "ogg": data.startswith(b"OggS") and b"OpusHead" in data[:128],
        "mp3": data.startswith((b"ID3", b"\xff\xfb", b"\xff\xf3", b"\xff\xf2")),
        "m4a": data[4:8] == b"ftyp",
        "wav": data[:4] == b"RIFF" and data[8:12] == b"WAVE",
    }
    if not valid[ext]:
        raise ValueError("Invalid audio header")
    return bytes(data), ext


_outbound = Lock()
_next_send = 0.0


def answer_callback(cfg: Channel, callback_id: str) -> None:
    _telegram_post(
        cfg,
        "answerCallbackQuery",
        {"callback_query_id": callback_id},
        timeout=10,
    )


def send_voice(cfg: Channel, recipient: str, audio: bytes, *, buttons=None) -> int:
    if not cfg.telegram_bot_token or not re.fullmatch(r"telegram:[1-9]\d*", recipient):
        raise ValueError("Private Telegram chat required")
    token = cfg.telegram_bot_token.get_secret_value()
    data = {"chat_id": recipient.removeprefix("telegram:")}
    if buttons:
        data["reply_markup"] = json.dumps(
            {
                "inline_keyboard": [
                    [{"text": label, "callback_data": value} for label, value in row]
                    for row in buttons
                ]
            }
        )
    response = httpx.post(
        f"{TELEGRAM_API}/bot{token}/sendVoice",
        data=data,
        files={"voice": ("scheme.mp3", audio, "audio/mpeg")},
        timeout=30,
    )
    response.raise_for_status()
    result = response.json()
    if not result.get("ok"):
        raise ValueError("Telegram voice delivery failed")
    return result["result"]["message_id"]


def _telegram_send(
    cfg: Channel,
    recipient: str,
    *,
    body: str | None = None,
    media: str | None = None,
    buttons: list[list[tuple[str, str]]] | None = None,
) -> str:
    chat_id = recipient.removeprefix("telegram:")
    if media:
        suffix = urlsplit(media).path.lower()
        if suffix.endswith((".mp3", ".m4a", ".ogg")):
            method, field = "sendAudio", "audio"
        else:
            method, field = "sendDocument", "document"
        result = _telegram_post(
            cfg, method, {"chat_id": chat_id, field: media}, timeout=30
        )
    else:
        if body is None:
            raise ValueError("Missing Telegram message body")
        data = {"chat_id": chat_id, "text": body}
        if buttons and buttons[0][0][1] == "remove_keyboard":
            data["reply_markup"] = json.dumps({"remove_keyboard": True})
        elif buttons and buttons[0][0][1] in ("request_location", "request_contact"):
            data["reply_markup"] = json.dumps(
                {
                    "keyboard": [[{"text": buttons[0][0][0], buttons[0][0][1]: True}]],
                    "resize_keyboard": True,
                    "one_time_keyboard": True,
                },
                ensure_ascii=False,
            )
        elif buttons:
            data["reply_markup"] = json.dumps(
                {
                    "inline_keyboard": [
                        [
                            {
                                "text": label,
                                "url"
                                if value.startswith("https://")
                                else "callback_data": value,
                            }
                            for label, value in row
                        ]
                        for row in buttons
                    ]
                },
                ensure_ascii=False,
            )
        result = _telegram_post(cfg, "sendMessage", data, timeout=20)
    if not isinstance(result, dict) or "message_id" not in result:
        raise ValueError("Invalid Telegram send response")
    return str(result["message_id"])


class MetaAPIError(Exception):
    def __init__(self, code: int | None, message: str) -> None:
        super().__init__(message)
        self.code = code


def _meta_send(
    cfg: Channel,
    recipient: str,
    *,
    body: str | None = None,
    media: str | None = None,
) -> str:
    if not meta_ready(cfg):
        raise ValueError("WhatsApp is not configured")
    if media:
        suffix = urlsplit(media).path.lower()
        if suffix.endswith((".mp3", ".m4a", ".ogg")):
            payload = {"type": "audio", "audio": {"link": media}}
        else:
            payload = {
                "type": "document",
                "document": {
                    "link": media,
                    "filename": urlsplit(media).path.rsplit("/", 1)[-1] or "file",
                },
            }
    else:
        if body is None:
            raise ValueError("Missing WhatsApp message body")
        payload = {"type": "text", "text": {"body": body, "preview_url": False}}
    response = httpx.post(
        f"{META_API}/{cfg.meta_phone_number_id}/messages",
        headers={
            "Authorization": f"Bearer {cfg.meta_whatsapp_token.get_secret_value()}"
        },
        json={
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": recipient.removeprefix("whatsapp:+"),
            **payload,
        },
        timeout=30,
    )
    try:
        data = response.json()
    except ValueError:
        data = None
    if response.status_code >= 400 or not isinstance(data, dict):
        error = data.get("error") if isinstance(data, dict) else None
        code = error.get("code") if isinstance(error, dict) else None
        detail = error.get("message") if isinstance(error, dict) else None
        raise MetaAPIError(
            code if isinstance(code, int) else None,
            str(detail or f"Meta API error {response.status_code}"),
        )
    try:
        return str(data["messages"][0]["id"])
    except (KeyError, IndexError, TypeError) as error:
        raise ValueError("Invalid Meta send response") from error


def send(
    cfg: Channel,
    recipient: str,
    *,
    body: str | None = None,
    media: str | None = None,
    callback: str | None = None,
    buttons: list[list[tuple[str, str]]] | None = None,
) -> str:
    if recipient.startswith("telegram:"):
        return _telegram_send(cfg, recipient, body=body, media=media, buttons=buttons)
    if meta_ready(cfg):
        return _meta_send(cfg, recipient, body=body, media=media)
    if not twilio_ready(cfg):
        raise ValueError("WhatsApp is not configured")
    global _next_send
    client = Client(cfg.twilio_account_sid, cfg.twilio_auth_token.get_secret_value())
    # The shared sandbox accepts one outbound message per three seconds.
    with _outbound:
        delay = _next_send - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        message = client.messages.create(
            status_callback=callback,
            to=recipient,
            from_=cfg.twilio_whatsapp_number,
            body=body,
            media_url=[media] if media else None,
        )
        _next_send = time.monotonic() + 3
        return message.sid
