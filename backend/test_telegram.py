import json
from collections.abc import Iterator
from contextlib import contextmanager
from secrets import token_hex
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from demo import fixture
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

TELEGRAM_TOKEN = "123456789:ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefgh"
TELEGRAM_USERNAME = "kisan_test_bot"
SECRET = "test-webhook-secret-1234567890"


def configure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.chat.speak", lambda text, lang, path: path.write_bytes(b"step")
    )
    monkeypatch.setattr(
        "app.whatsapp.speak", lambda text, lang, path: path.write_bytes(b"step")
    )
    monkeypatch.setattr("app.whatsapp.send_voice", lambda *args, **kwargs: 1)
    monkeypatch.setattr("app.channel.send_voice", lambda *args, **kwargs: 1)
    for key, value in dict(
        TELEGRAM_BOT_TOKEN=TELEGRAM_TOKEN,
        TELEGRAM_BOT_USERNAME=TELEGRAM_USERNAME,
        TELEGRAM_WEBHOOK_SECRET=SECRET,
        PUBLIC_BASE_URL="https://demo.example",
        SARVAM_API_KEY=token_hex(16),
    ).items():
        monkeypatch.setenv(key, value)
    for key in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_WHATSAPP_NUMBER"):
        monkeypatch.delenv(key, raising=False)


def update(message: dict[str, Any], update_id: int = 1) -> dict[str, Any]:
    return {"update_id": update_id, "message": message}


def message(
    chat_id: int,
    message_id: int,
    *,
    text: str | None = None,
    chat_type: str = "private",
    **extra: Any,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "message_id": message_id,
        "chat": {"id": chat_id, "type": chat_type},
        "from": {"id": chat_id, "is_bot": False},
    }
    if text is not None:
        body["text"] = text
    body.update(extra)
    return body


def webhook(
    client: TestClient,
    payload: dict[str, Any] | str,
    *,
    secret: str | None = SECRET,
    content_type: str = "application/json",
):
    headers = {"Content-Type": content_type}
    if secret is not None:
        headers["X-Telegram-Bot-Api-Secret-Token"] = secret
    content = payload if isinstance(payload, str) else __import__("json").dumps(payload)
    return client.post("/webhook/telegram", content=content, headers=headers)


def test_webhook_security_help_and_dedupe(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import channel
    from app.channel import identity
    from app.db import Contact, Receipt, Role, User, engine
    from app.main import app

    configure(monkeypatch)
    calls: list[tuple[str, dict[str, str]]] = []

    def telegram(cfg: channel.Channel, method: str, data: dict[str, str], **_: Any):
        calls.append((method, dict(data)))
        if method == "answerCallbackQuery":
            return True
        assert method == "sendMessage"
        return {"message_id": len(calls)}

    def sent() -> list[dict[str, str]]:
        return [data for method, data in calls if method == "sendMessage"]

    monkeypatch.setattr(channel, "_telegram_post", telegram)
    client = TestClient(app)
    voices = []

    def voice(cfg, recipient, audio, *, buttons):
        voices.append((len(calls), audio, buttons))
        return 1

    monkeypatch.setattr(channel, "send_voice", voice)
    first = update(message(9001, 1, text="/start"), 10)
    assert webhook(client, first, secret=None).status_code == 403
    assert webhook(client, first, secret="wrong-secret-1234567890").status_code == 403
    assert webhook(client, first, content_type="text/plain").status_code == 403
    assert webhook(client, "{not json").status_code == 422
    assert webhook(client, "x" * (256 * 1024 + 1)).status_code == 413
    assert webhook(client, first).json() == {"ok": True}
    assert len(calls) == 1
    method, data = calls[0]
    assert method == "sendMessage"
    assert data["chat_id"] == "9001"
    assert "Welcome to KisanVaani" in data["text"]
    assert "अपनी भाषा चुनें" in data["text"]
    assert "మీ భాషను ఎంచుకోండి" in data["text"]
    assert "location" not in data["text"]
    assert json.loads(data["reply_markup"]) == {"remove_keyboard": True}
    from app.greetings import audio_path

    assert voices[0][1] == audio_path("intro").read_bytes()
    assert voices[0][0] == 1 and len(voices[0][1]) > 1000
    assert [v for _, v in voices[0][2][0]] == ["lang:en", "lang:hi", "lang:te"]
    with Session(engine) as db:
        user = db.scalar(select(User).where(User.phone == identity("telegram:9001")))
        assert user is not None and user.role == Role.farmer
        assert db.get(Receipt, "tg:9001:1") is not None
        assert db.get(Contact, user.id).language is None
    # Telegram retries duplicate deliveries; processing must be idempotent.
    assert webhook(client, first).status_code == 200
    assert len(calls) == 1

    callback = {
        "update_id": 11,
        "callback_query": {
            "id": "cb1",
            "from": {"id": 9001, "is_bot": False},
            "message": {
                "message_id": 2,
                "chat": {"id": 9001, "type": "private"},
            },
            "data": "lang:hi",
        },
    }
    assert webhook(client, callback).status_code == 200
    assert any(
        method == "answerCallbackQuery" and data == {"callback_query_id": "cb1"}
        for method, data in calls
    )
    assert len(sent()) == 2
    assert "लोकेशन" in sent()[-1]["text"]
    assert "request_location" in sent()[-1]["reply_markup"]
    assert len(voices) == 2 and voices[1][2] is None
    with Session(engine) as db:
        user = db.scalar(select(User).where(User.phone == identity("telegram:9001")))
        assert db.get(Contact, user.id).language == "hi"
        assert db.get(Receipt, "tg:9001:cb-cb1") is not None
    # Duplicate callback deliveries must not send another reply.
    assert webhook(client, callback).status_code == 200
    assert len(sent()) == 2

    assert (
        webhook(client, update(message(9001, 3, text="english"), 12)).status_code == 200
    )
    assert len(sent()) == 3
    assert "location" in sent()[-1]["text"]
    assert "हिंदी" not in sent()[-1]["text"]
    assert "request_location" in sent()[-1]["reply_markup"]
    assert any(
        method == "answerCallbackQuery" and data == {"callback_query_id": "cb1"}
        for method, data in calls
    )

    # Group messages and bot messages are ignored without creating receipts.
    assert (
        webhook(
            client,
            update(message(9001, 4, text="help", chat_type="group"), 13),
        ).status_code
        == 200
    )
    assert (
        webhook(
            client,
            update(
                {
                    "message_id": 5,
                    "chat": {"id": 9001, "type": "private"},
                    "from": {"id": 9001, "is_bot": True},
                    "text": "help",
                },
                14,
            ),
        ).status_code
        == 200
    )
    assert len(sent()) == 3
    assert (
        webhook(client, update(message(9001, 6, text="/start"), 15)).status_code == 200
    )
    assert len(sent()) == 4
    assert "Welcome to KisanVaani" in sent()[-1]["text"]
    assert "request_location" not in sent()[-1]["reply_markup"]
    assert voices[-1][1] == audio_path("intro").read_bytes()
    assert "reply_markup" in sent()[-1]
    for i, (action, expected) in enumerate(
        [
            ("act:report", "Which crop"),
            ("act:status", "any claims"),
            ("act:file", "JPEG"),
            ("act:pin", "30 minutes"),
            ("act:menu", "voice note"),
        ],
        100,
    ):
        query = dict(callback["callback_query"], id=f"cb{i}", data=action)
        assert (
            webhook(client, {"update_id": i, "callback_query": query}).status_code
            == 200
        )
        assert expected in sent()[-1]["text"]
        assert len(json.loads(sent()[-1]["reply_markup"])["inline_keyboard"][0]) == 2
    from app import whatsapp
    from app.groq import Fields

    monkeypatch.setattr(
        whatsapp,
        "extract",
        lambda *_: Fields(
            crop="rice",
            damage_type=None,
            loss_date=None,
            area_acres=None,
            village=None,
            survey_no=None,
        ),
    )
    assert (
        webhook(client, update(message(9001, 22, text="My rice crop"), 110)).status_code
        == 200
    )
    assert "What caused" in sent()[-1]["text"]
    assert "crop:" in sent()[-1]["reply_markup"]
    with Session(engine) as db:
        user = db.scalar(select(User).where(User.phone == identity("telegram:9001")))
        assert db.get(Contact, user.id).language == "en"


def test_support_connect_and_linking(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import channel
    from app.channel import identity
    from app.db import Role, User, engine
    from app.main import app

    configure(monkeypatch)
    calls: list[tuple[str, dict[str, str]]] = []

    def telegram(cfg: channel.Channel, method: str, data: dict[str, str], **_: Any):
        calls.append((method, dict(data)))
        return {"message_id": len(calls)}

    monkeypatch.setattr(channel, "_telegram_post", telegram)
    client = TestClient(app)
    assert client.get("/support/telegram").json() == {
        "url": "https://t.me/kisan_test_bot?start=login"
    }
    assert client.get("/support/whatsapp").json() == {"url": None}

    registered = client.post(
        "/register", json={"username": "tgfarmer", "password": "abcdefgh1234"}
    )
    assert registered.status_code == 201
    headers = {"Authorization": "Bearer " + registered.json()["access_token"]}
    linked = client.post("/auth/connect", headers=headers)
    assert linked.status_code == 200
    url = linked.json()["url"]
    assert url.startswith("https://t.me/kisan_test_bot?start=connect_")
    start = parse_qs(urlparse(url).query)["start"][0]
    assert len(start) == len("connect_") + 48

    assert (
        webhook(
            client,
            update(message(9002, 5, text="/start " + start), 20),
        ).status_code
        == 200
    )
    assert calls[-1][0] == "sendMessage"
    assert "Account linked" in calls[-1][1]["text"]
    with Session(engine) as db:
        user = db.scalar(select(User).where(User.username == "tgfarmer"))
        assert user is not None and user.role == Role.farmer
        assert user.phone == identity("telegram:9002")

    # An already linked account gets the plain help deep link.
    again = client.post("/auth/connect", headers=headers)
    assert again.json() == {"url": "https://t.me/kisan_test_bot?start=help"}

    # Malformed deep-link payloads fall back to help and never leak codes.
    count = len(calls)
    assert (
        webhook(
            client,
            update(message(9003, 6, text="/start connect_not-a-code"), 21),
        ).status_code
        == 200
    )
    assert len(calls) == count + 1
    assert "Choose your language" in calls[-1][1]["text"]
    assert "reply_markup" in calls[-1][1]
    assert "connect_not-a-code" not in calls[-1][1]["text"]

    # Reusing a consumed connection code returns the localized bad-code reply.
    assert (
        webhook(
            client,
            update(message(9004, 7, text="/start " + start), 22),
        ).status_code
        == 200
    )
    assert "Link expired" in calls[-1][1]["text"] or "expired" in calls[-1][1]["text"]


def test_telegram_location_pin_and_photos(monkeypatch: pytest.MonkeyPatch) -> None:
    from datetime import date
    from unittest.mock import Mock

    from app import channel, chat, evidence
    from app.channel import identity
    from app.db import (
        ChatLocation,
        ChatPhoto,
        Claim,
        Contact,
        Evidence,
        FarmerState,
        Status,
        User,
        Verification,
        engine,
    )
    from app.main import app
    from app.weather import Weather

    configure(monkeypatch)
    calls: list[tuple[str, dict[str, str]]] = []
    documents, recordings = [], []

    def record(text, lang, path):
        path.write_bytes(text.encode())

    monkeypatch.setattr(chat, "speak", record)
    monkeypatch.setattr(
        channel,
        "send_voice",
        lambda cfg, sender, audio, **kw: (
            recordings.append((len(calls), audio.decode())) or 55
        ),
    )

    def telegram(cfg: channel.Channel, method: str, data: dict[str, str], **_: Any):
        if method == "sendDocument":
            documents.append(_["files"]["document"])
        calls.append((method, dict(data)))
        return {"message_id": len(calls)}

    monkeypatch.setattr(channel, "_telegram_post", telegram)
    monkeypatch.setattr(
        evidence,
        "lookup",
        Mock(return_value=Weather(days=7, rain_mm=80, max_c=32, max_kmh=22)),
    )
    monkeypatch.setattr(evidence, "predict", Mock(return_value=[("flood", 0.94)] * 3))
    photos = iter(fixture(i, gps=False) for i in range(3))
    monkeypatch.setattr(
        chat,
        "media_bytes",
        Mock(side_effect=lambda *_: (next(photos), "image/jpeg")),
    )
    client = TestClient(app)
    webhook(client, update(message(9201, 1, text="/start"), 1))
    webhook(
        client,
        {
            "update_id": 2,
            "callback_query": {
                "id": "loc-lang",
                "from": {"id": 9201, "is_bot": False},
                "message": {
                    "message_id": 1,
                    "chat": {"id": 9201, "type": "private"},
                },
                "data": "lang:te",
            },
        },
    )
    with Session(engine) as db:
        user = db.scalar(select(User).where(User.phone == identity("telegram:9201")))
        assert user is not None
        assert db.get(Contact, user.id).language == "te"
        claim = Claim(
            id="KV-2025-000001",
            farmer_id=user.id,
            crop="rice",
            status=Status.submitted,
            village="Demo",
            survey_no="A",
            area_acres=1,
            loss_date=date.today(),
            damage_type="flood",
        )
        db.add(claim)
        db.commit()

    compressed = update(
        message(
            9201,
            2,
            photo=[
                {"file_id": "small", "width": 90, "height": 90},
                {"file_id": "large", "width": 800, "height": 600},
            ],
        ),
        3,
    )
    assert webhook(client, compressed).status_code == 200
    assert "JPEG" in calls[-1][1]["text"]
    assert "act:file" in calls[-1][1]["reply_markup"]
    assert "act:pin" in calls[-1][1]["reply_markup"]
    with Session(engine) as db:
        assert not db.query(ChatPhoto).count()

    located = update(
        message(
            9201,
            3,
            location={
                "latitude": 16.5,
                "longitude": 80.65,
                "horizontal_accuracy": 25,
            },
        ),
        4,
    )
    assert webhook(client, located).status_code == 200
    assert "వాయిస్ మెసేజ్" in calls[-1][1]["text"]
    rows = json.loads(calls[-1][1]["reply_markup"])["inline_keyboard"]
    assert [[button["callback_data"] for button in row] for row in rows] == [
        ["act:report"],
        ["act:schemes"],
        ["act:status"],
    ]
    with Session(engine) as db:
        assert db.get(FarmerState, 1).state == "Andhra Pradesh"
        saved = db.get(ChatLocation, 1)
        assert saved is not None and saved.accuracy_m == 25

    assert (
        webhook(
            client,
            {
                "update_id": 5,
                "callback_query": {
                    "id": "pick-claim",
                    "from": {"id": 9201},
                    "message": {
                        "message_id": 4,
                        "chat": {"id": 9201, "type": "private"},
                    },
                    "data": "photos:KV-2025-000001",
                },
            },
        ).status_code
        == 200
    )
    assert "KV-2025-000001" in calls[-1][1]["text"]
    assert "act:pin" not in calls[-1][1]["reply_markup"]
    for message_id in (5, 6, 7):
        attachment = (
            {
                "photo": [
                    {
                        "file_id": f"telegram-photo-{message_id}",
                        "width": 800,
                        "height": 600,
                    }
                ]
            }
            if message_id != 6
            else {"document": {"file_id": "photo-file-6", "file_name": "p6.jpg"}}
        )
        doc = update(
            message(9201, message_id, **attachment),
            message_id + 4,
        )
        assert webhook(client, doc).status_code == 200
        response = calls[-1][1]
        assert "KV-2025-000001" in response["text"]
        assert "act:pin" not in response["reply_markup"]
        if message_id < 7:
            with Session(engine) as db:
                assert db.query(ChatPhoto).count() == message_id - 4
                assert db.get(ChatLocation, 1) is not None
    assert "3/3" in calls[-1][1]["text"]
    assert "act:status" in calls[-1][1]["reply_markup"]
    assert calls[-2][0] == "sendDocument"
    assert documents[0][0] == "KV-2025-000001.pdf"
    assert documents[0][1].startswith(b"%PDF")
    assert recordings[-1][0] == len(calls)
    assert "పరిశీలన" in recordings[-1][1] and "డౌన్‌లోడ్" in recordings[-1][1]
    total = len(recordings)
    assert webhook(client, doc).status_code == 200
    assert len(recordings) == total
    assert sum(m == "sendDocument" for m, _ in calls) == 1
    assert (
        webhook(client, update(message(9201, 8, text="/schemes"), 12)).status_code
        == 200
    )
    assert "ఆంధ్రప్రదేశ్" in calls[-1][1]["text"]
    with Session(engine) as db:
        rows = db.scalars(select(Evidence)).all()
        assert len(rows) == 3
        assert all(
            row.source == "telegram_location" and row.accuracy_m == 25 for row in rows
        )
        saved = db.scalar(select(Verification))
        assert saved is not None
        result = json.loads(saved.result_json)
        assert result["outcome"] == "flag"
        assert "weakLocation" in result["reasons"]
        assert db.get(ChatLocation, 1) is None
        assert not db.query(ChatPhoto).count()
    from app.schemes import STATES

    assert (
        webhook(client, update(message(9201, 9, text="/status"), 13)).status_code == 200
    )
    assert "track:KV-2025-000001" in calls[-1][1]["reply_markup"]

    def tap(idx, data, uid=9201):
        response = webhook(
            client,
            {
                "update_id": idx,
                "callback_query": {
                    "id": f"tap-{idx}",
                    "from": {"id": uid},
                    "message": {
                        "message_id": 9,
                        "chat": {"id": uid, "type": "private"},
                    },
                    "data": data,
                },
            },
        )
        assert response.status_code == 200

    tap(101, "track:KV-2025-000001")
    assert "పరిశీలన కోసం" in calls[-1][1]["text"]
    assert "pdf:KV-2025-000001" in calls[-1][1]["reply_markup"]
    from app import whatsapp
    from app.groq import Transcript

    monkeypatch.setattr(whatsapp, "download", lambda *_: (b"voice", "ogg"))
    monkeypatch.setattr(
        whatsapp, "transcribe", lambda *_: Transcript(language="te", text="నా క్లెయిమ్‌లు.")
    )
    assert (
        webhook(
            client,
            update(
                message(
                    9201,
                    104,
                    voice={"file_id": "VoiceNoteExample", "mime_type": "audio/ogg"},
                ),
                104,
            ),
        ).status_code
        == 200
    )
    assert "track:KV-2025-000001" in calls[-1][1]["reply_markup"]
    assert "పరిశీలన కోసం" in recordings[-1][1]
    with Session(engine) as db:
        db.get(Claim, "KV-2025-000001").status = Status.under_review
        db.commit()
    tap(102, "track:KV-2025-000001")
    assert "పరిశీలనలో ఉంది" in calls[-1][1]["text"]
    tap(103, "track:KV-2025-000001", 9202)
    assert "KV-2025-000001" not in str(calls[-1])
    tap(14, "pdf:KV-2025-000001")
    assert calls[-1][0] == "sendDocument"
    tap(15, "pdf:KV-2025-000001", 9202)
    assert sum(m == "sendDocument" for m, _ in calls) == 2
    tap(16, "act:states")
    assert "states:1" in calls[-1][1]["reply_markup"]
    tap(17, f"state:{STATES.index('Telangana')}")
    assert "రైతు భరోసా" in calls[-1][1]["reply_markup"]
    tap(18, "act:schemes")
    assert "తెలంగాణ" in calls[-1][1]["text"]
    assert "pick:ts" in calls[-1][1]["reply_markup"]
    tap(181, "pick:ts")
    assert "guide:ts:docs" in calls[-1][1]["reply_markup"]
    tap(19, "guide:ts:benefits")
    assert "₹6,000" in calls[-1][1]["text"]
    tap(20, "guide:ts:docs")
    assert "ఆధార్" in calls[-1][1]["text"]
    tap(21, "lang:hi")
    tap(22, "guide:ts:apply")
    assert "कृषि कार्यालय" in calls[-1][1]["text"]
    tap(23, "guide:ap:who")
    assert "guide:ts:benefits" in calls[-1][1]["reply_markup"]
    assert "guide:ap" not in calls[-1][1]["reply_markup"]


def test_guides_for_every_language_and_state():
    from app.schemes import STATES, TOPICS, catalog, guide_page, scheme_menu
    from app.telegram_ui import action

    for state in STATES:
        for lang, alphabet in [("en", r"[A-Za-z]"), ("hi", r"[अ-ह]"), ("te", r"[అ-హ]")]:
            import re

            body, menu = scheme_menu(state, lang)
            assert re.search(alphabet, body)
            assert len(catalog(state)) >= 3
            for key in catalog(state):
                assert any(
                    button[1] == f"guide:{key}:benefits"
                    for row in menu
                    for button in row
                )
                for topic in TOPICS:
                    body, rows = guide_page(state, lang, key, topic)
                    assert re.search(alphabet, body.splitlines()[3])
                    assert len(body) < 4096
                    for row in rows:
                        for _, data in row:
                            if not data.startswith("https://"):
                                assert action(data) and len(data.encode()) <= 64
    assert action("guide:wrong:apply") is None


def test_offline_state_catalog():
    from urllib.parse import urlsplit

    from app.schemes import LINKS
    from app.states import boundaries, state_at

    assert len(LINKS) == 36
    assert set(LINKS) == set(boundaries())
    assert state_at(17.385, 78.486) == "Telangana"
    assert state_at(12.9716, 77.5946) == "Karnataka"
    assert state_at(0, 0) is None
    for _, url in LINKS.values():
        link = urlsplit(url)
        assert link.scheme == "https" and link.hostname.endswith((".gov.in", ".nic.in"))


def test_telegram_send_and_download(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import channel
    from app.channel import Channel, Incoming, download, send

    configure(monkeypatch)
    cfg = Channel()
    ogg = b"OggS" + bytes(32) + b"OpusHead"
    calls: list[tuple[str, dict[str, str]]] = []
    meta: dict[str, Any] = {"file_path": "voice/file_1.oga", "file_size": len(ogg)}

    def telegram(cfg: channel.Channel, method: str, data: dict[str, str], **_: Any):
        calls.append((method, dict(data)))
        if method == "getFile":
            return dict(meta)
        assert method in ("sendMessage", "sendAudio", "sendDocument")
        return {"message_id": 77}

    monkeypatch.setattr(channel, "_telegram_post", telegram)
    note = Incoming.model_validate(
        {
            "From": "telegram:12345",
            "To": "telegram:0",
            "MessageSid": "tg:12345:5",
            "NumMedia": 1,
            "Body": "",
            "MediaUrl0": "AgACAgUAAx1234567890",
            "MediaContentType0": "audio/ogg",
        }
    )

    @contextmanager
    def stream(method: str, url: str, **kwargs: object) -> Iterator[httpx.Response]:
        assert TELEGRAM_TOKEN in url
        yield httpx.Response(
            200,
            request=httpx.Request(method, url),
            content=ogg,
        )

    monkeypatch.setattr(httpx, "stream", stream)
    assert download(cfg, note) == (ogg, "ogg")
    assert calls[-1] == ("getFile", {"file_id": "AgACAgUAAx1234567890"})
    with pytest.raises(ValueError, match="single"):
        download(cfg, note.model_copy(update={"mime": "image/jpeg"}))
    with pytest.raises(ValueError, match="single"):
        download(cfg, note.model_copy(update={"url": "../../etc/passwd"}))
    with pytest.raises(ValueError, match="Telegram"):
        download(cfg, note.model_copy(update={"count": 2}))
    meta["file_path"] = "../../secret"
    with pytest.raises(ValueError, match="Invalid Telegram file path"):
        download(cfg, note)
    meta.update(file_path="voice/file_1.oga", file_size=9_000_000)
    with pytest.raises(ValueError, match="8 MiB"):
        download(cfg, note)
    meta["file_size"] = len(ogg)

    calls.clear()
    assert send(cfg, "telegram:12345", body="hello") == "77"
    assert calls == [("sendMessage", {"chat_id": "12345", "text": "hello"})]
    assert (
        send(
            cfg,
            "telegram:12345",
            body="Choose your language",
            buttons=[
                [
                    ("English", "lang:en"),
                    ("हिंदी", "lang:hi"),
                    ("తెలుగు", "lang:te"),
                ]
            ],
        )
        == "77"
    )
    method, payload = calls[-1]
    assert method == "sendMessage"
    assert payload["chat_id"] == "12345"
    assert payload["text"] == "Choose your language"
    assert json.loads(payload["reply_markup"]) == {
        "inline_keyboard": [
            [
                {"text": "English", "callback_data": "lang:en"},
                {"text": "हिंदी", "callback_data": "lang:hi"},
                {"text": "తెలుగు", "callback_data": "lang:te"},
            ]
        ]
    }
    assert (
        send(
            cfg,
            "telegram:12345",
            media="https://demo.example/media/" + "a" * 64 + ".pdf",
        )
        == "77"
    )
    assert calls[-1][0] == "sendDocument"
    assert calls[-1][1]["chat_id"] == "12345"
    assert (
        send(
            cfg,
            "telegram:12345",
            media="https://demo.example/media/" + "b" * 64 + ".mp3",
        )
        == "77"
    )
    assert calls[-1][0] == "sendAudio"
    assert calls[-1][1]["chat_id"] == "12345"


def test_telegram_translate() -> None:
    from app.telegram import TelegramUpdate, command, translate

    assert command("/start@kisan_test_bot help") == "help"
    assert command("/start") == "start"
    assert command("/start@kisan_test_bot") == "start"
    assert command("/start connect_" + "a" * 48) == "connect " + "a" * 48
    assert command("/start connect_bad") == "help"
    assert command("/status KV-2025-000001") == "status KV-2025-000001"
    assert command("/login") == "login"
    assert command("/connect abc") == "connect abc"
    assert command("/photos KV-2025-000001") == "photos KV-2025-000001"
    assert command("/unknown") == "unknown"

    voice = translate(
        TelegramUpdate.model_validate(
            update(
                message(
                    8001,
                    10,
                    voice={
                        "file_id": "AgACAgUAAx1234567890",
                        "mime_type": "audio/ogg",
                    },
                )
            )
        )
    )
    assert voice is not None and voice.count == 1 and voice.mime == "audio/ogg"
    assert voice.sender == "telegram:8001"
    assert voice.sid == "tg:8001:10"

    document = translate(
        TelegramUpdate.model_validate(
            update(
                message(
                    8001,
                    11,
                    document={
                        "file_id": "BQACAgUAAx1234567890",
                        "file_name": "photo.jpg",
                    },
                )
            )
        )
    )
    assert document is not None and document.mime == "image/jpeg"
    assert document.url == "BQACAgUAAx1234567890"

    photo = translate(
        TelegramUpdate.model_validate(
            update(
                message(
                    8001,
                    12,
                    photo=[
                        {"file_id": "small_file_12345", "width": 90, "height": 90},
                        {"file_id": "large_file_12345", "width": 800, "height": 600},
                    ],
                    caption="caption",
                )
            )
        )
    )
    assert photo is not None and photo.url == "large_file_12345"
    assert photo.body == "caption" and photo.mime == "image/jpeg"
    assert photo.compressed is True
    assert document.compressed is False

    position = translate(
        TelegramUpdate.model_validate(
            update(
                message(
                    8001,
                    18,
                    location={
                        "latitude": 16.5,
                        "longitude": 80.65,
                        "horizontal_accuracy": 25,
                    },
                )
            )
        )
    )
    assert position is not None and position.count == 0
    assert position.body == "location 16.5000000 80.6500000 25.0"
    assert position.url is None and position.compressed is False

    callback = translate(
        TelegramUpdate.model_validate(
            {
                "update_id": 15,
                "callback_query": {
                    "id": "abc-123",
                    "from": {"id": 8001, "is_bot": False},
                    "message": {
                        "message_id": 20,
                        "chat": {"id": 8001, "type": "private"},
                    },
                    "data": "lang:te",
                },
            }
        )
    )
    assert callback is not None and callback.body == "language te"
    assert callback.sid == "tg:8001:cb-abc-123"
    assert callback.sender == "telegram:8001"
    assert (
        translate(
            TelegramUpdate.model_validate(
                {
                    "update_id": 16,
                    "callback_query": {
                        "id": "abc-124",
                        "from": {"id": 8001, "is_bot": False},
                        "message": {
                            "message_id": 20,
                            "chat": {"id": 8001, "type": "private"},
                        },
                        "data": "lang:fr",
                    },
                }
            )
        )
        is None
    )
    assert (
        translate(
            TelegramUpdate.model_validate(
                {
                    "update_id": 17,
                    "callback_query": {
                        "id": "abc-125",
                        "from": {"id": 8001, "is_bot": False},
                        "message": {
                            "message_id": 20,
                            "chat": {"id": 8001, "type": "group"},
                        },
                        "data": "lang:en",
                    },
                }
            )
        )
        is None
    )

    assert (
        translate(
            TelegramUpdate.model_validate(
                update(message(8001, 13, text="help", chat_type="group"))
            )
        )
        is None
    )
    assert (
        translate(
            TelegramUpdate.model_validate(
                update({"message_id": 14, "chat": {"id": 8001, "type": "private"}})
            )
        )
        is None
    )


def test_telegram_reminder_ignores_whatsapp_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from datetime import UTC, date, datetime, timedelta
    from typing import Any

    from app import channel, reminders
    from app.channel import identity
    from app.db import Claim, Contact, Reminder, Role, Status, User, engine
    from app.tracking import deadline

    configure(monkeypatch)
    calls: list[tuple[str, dict[str, Any]]] = []

    def telegram(cfg: channel.Channel, method: str, data: dict[str, Any], **_: Any):
        calls.append((method, dict(data)))
        assert method == "sendMessage"
        return {"message_id": 78}

    monkeypatch.setattr(channel, "_telegram_post", telegram)
    due = deadline(date(2025, 5, 1))
    with Session(engine) as db:
        user = User(
            username="tgreminder",
            role=Role.farmer,
            phone=identity("telegram:777"),
            password_hash=b"x",
        )
        db.add(user)
        db.flush()
        claim = Claim(
            id="KV-2025-000777",
            farmer_id=user.id,
            status=Status.submitted,
            crop="rice",
            damage_type="flood",
            survey_no="1",
            village="Test",
            area_acres=1,
            loss_date=date(2025, 5, 1),
            created_at=datetime(2025, 5, 1),
        )
        db.add(claim)
        db.flush()
        db.add(
            Contact(
                farmer_id=user.id,
                language="en",
                encrypted_address=reminders.cipher().encrypt(b"telegram:777"),
                last_inbound=(due - timedelta(hours=50))
                .astimezone(UTC)
                .replace(tzinfo=None),
            )
        )
        attempt = Reminder(claim_id=claim.id, hour=48, outcome="reserved")
        db.add(attempt)
        db.commit()
        reminders.deliver(db, claim, attempt, due - timedelta(hours=24))
        db.commit()
        assert attempt.outcome == "queued"
        assert attempt.sid == "78"
    assert calls == [
        (
            "sendMessage",
            {
                "chat_id": "777",
                "text": calls[0][1]["text"],
            },
        )
    ]
    text = calls[0][1]["text"]
    assert "KV-2025-000777" in text and "help" in text and "login" in text
