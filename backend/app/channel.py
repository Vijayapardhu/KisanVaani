import hashlib
import hmac
import re
import time
from threading import Lock
from typing import Annotated

import httpx
from pydantic import BaseModel, Field, SecretStr, StringConstraints
from pydantic_settings import BaseSettings
from twilio.rest import Client

from .config import settings

SID = Annotated[str, StringConstraints(pattern=r"^(SM|MM)[a-fA-F0-9]{32}$")]
Address = Annotated[str, StringConstraints(pattern=r"^whatsapp:\+[1-9][0-9]{7,14}$")]
LIMIT = 8 * 1024 * 1024
TYPES = {
    "audio/ogg": "ogg",
    "audio/mpeg": "mp3",
    "audio/mp4": "m4a",
    "audio/wav": "wav",
}


class Channel(BaseSettings):
    twilio_account_sid: str = Field(pattern=r"^AC[0-9a-fA-F]{32}$")
    twilio_auth_token: SecretStr = Field(min_length=16)
    twilio_whatsapp_number: Address
    public_base_url: str = Field(pattern=r"^https://[a-zA-Z0-9.-]+$")
    groq_api_key: SecretStr = Field(min_length=10)


class Incoming(BaseModel):
    sender: Address = Field(alias="From")
    recipient: Address = Field(alias="To")
    sid: SID = Field(alias="MessageSid")
    count: int = Field(alias="NumMedia", ge=0, le=10)
    body: str = Field(alias="Body", max_length=4096)
    url: str | None = Field(None, alias="MediaUrl0", max_length=512)
    mime: str | None = Field(None, alias="MediaContentType0", max_length=120)


def identity(sender: str) -> str:
    return hmac.new(
        settings.jwt_secret.get_secret_value().encode(), sender.encode(), hashlib.sha256
    ).hexdigest()


def media_bytes(cfg: Channel, note: Incoming, allowed: set[str]) -> tuple[bytes, str]:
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


def send(
    cfg: Channel,
    recipient: str,
    *,
    body: str | None = None,
    media: str | None = None,
    callback: str | None = None,
) -> str:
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
