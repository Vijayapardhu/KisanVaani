import hashlib
import hmac
import json
from secrets import token_hex
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest

META_TOKEN = "EAAG" + token_hex(20)
META_PHONE_ID = "1234567890123456"
META_NUMBER = "whatsapp:+12025550181"
META_VERIFY = "verify-token-" + token_hex(8)
META_SECRET = token_hex(16)
SENDER = "12025550199"
WAMID = "wamid.HBgM" + token_hex(8)


def configure(monkeypatch: pytest.MonkeyPatch, **extra: object) -> None:
    values: dict[str, object] = dict(
        META_WHATSAPP_TOKEN=META_TOKEN,
        META_PHONE_NUMBER_ID=META_PHONE_ID,
        META_WHATSAPP_NUMBER=META_NUMBER,
        META_VERIFY_TOKEN=META_VERIFY,
        META_APP_SECRET=None,
        PUBLIC_BASE_URL="https://demo.example",
        SARVAM_API_KEY=token_hex(20),
    )
    values.update(extra)
    for key, value in values.items():
        if value is None:
            monkeypatch.delenv(key, raising=False)
        else:
            monkeypatch.setenv(key, str(value))
    for key in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_WHATSAPP_NUMBER"):
        monkeypatch.delenv(key, raising=False)


def payload(
    messages: list[dict] | None = None,
    statuses: list[dict] | None = None,
    phone_id: str = META_PHONE_ID,
) -> dict:
    value: dict[str, object] = {
        "messaging_product": "whatsapp",
        "metadata": {"phone_number_id": phone_id},
    }
    if messages is not None:
        value["messages"] = messages
    if statuses is not None:
        value["statuses"] = statuses
    return {
        "object": "whatsapp_business_account",
        "entry": [{"id": "1", "changes": [{"field": "messages", "value": value}]}],
    }


def text_message(body: str = "help", sid: str = WAMID) -> dict:
    return {"from": SENDER, "id": sid, "type": "text", "text": {"body": body}}


def audio_message(media_id: str = "media-12345", sid: str = WAMID) -> dict:
    return {
        "from": SENDER,
        "id": sid,
        "type": "audio",
        "audio": {
            "id": media_id,
            "mime_type": "audio/ogg; codecs=opus",
            "voice": True,
        },
    }


def test_handshake(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.main import app
    from fastapi.testclient import TestClient

    configure(monkeypatch)
    client = TestClient(app)
    ok = client.get(
        "/webhook/meta",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": META_VERIFY,
            "hub.challenge": "12345",
        },
    )
    assert ok.status_code == 200
    assert ok.text == "12345"
    assert ok.headers["content-type"].startswith("text/plain")
    wrong = client.get(
        "/webhook/meta",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": "wrong-token-000000",
            "hub.challenge": "12345",
        },
    )
    assert wrong.status_code == 403
    bad_mode = client.get(
        "/webhook/meta",
        params={
            "hub.mode": "unsubscribe",
            "hub.verify_token": META_VERIFY,
            "hub.challenge": "12345",
        },
    )
    assert bad_mode.status_code == 403
    bad_challenge = client.get(
        "/webhook/meta",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": META_VERIFY,
            "hub.challenge": "<script>",
        },
    )
    assert bad_challenge.status_code == 400
    with monkeypatch.context() as trial:
        trial.delenv("META_VERIFY_TOKEN", raising=False)
        unset = client.get(
            "/webhook/meta",
            params={
                "hub.mode": "subscribe",
                "hub.verify_token": META_VERIFY,
                "hub.challenge": "12345",
            },
        )
        assert unset.status_code == 403


def test_inbound_text_and_known_bad(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import whatsapp
    from app.main import app
    from fastapi.testclient import TestClient

    configure(monkeypatch, META_APP_SECRET=META_SECRET)
    process = Mock()
    monkeypatch.setattr(whatsapp, "process", process)
    client = TestClient(app)
    def sign(request):
        request.headers["x-hub-signature-256"] = "sha256=" + hmac.new(META_SECRET.encode(), request.content, hashlib.sha256).hexdigest()
    client.event_hooks["request"].append(sign)
    response = client.post("/webhook/meta", json=payload([text_message()]))
    assert response.status_code == 200
    assert process.call_count == 1
    cfg, note, ip = process.call_args.args
    assert note.sender == f"whatsapp:+{SENDER}"
    assert note.recipient == META_NUMBER
    assert note.sid == WAMID
    assert note.body == "help"
    assert note.count == 0
    assert note.provider == "meta"
    assert ip

    process.reset_mock()
    wrong = client.post(
        "/webhook/meta", json=payload([text_message()], phone_id="999999999")
    )
    assert wrong.status_code == 403
    process.assert_not_called()

    assert (
        client.post(
            "/webhook/meta", json={"object": "page", "entry": []}
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/webhook/meta", content=b"{not json", headers={"Content-Type": "application/json"}
        ).status_code
        == 400
    )
    skipped = client.post(
        "/webhook/meta", json=payload([{"type": "text", "id": WAMID}])
    )
    assert skipped.status_code == 200
    process.assert_not_called()
    audio = client.post("/webhook/meta", json=payload([audio_message()]))
    assert audio.status_code == 200
    assert process.call_count == 1
    note = process.call_args.args[1]
    assert note.count == 1
    assert note.url == "media-12345"
    assert note.mime == "audio/ogg; codecs=opus"
    assert note.body == ""

    assert (
        client.post(
            "/webhook/meta",
            content=b"{}",
        ).status_code
        == 400
    )


def test_signature_required_when_secret_set(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import whatsapp
    from app.main import app
    from fastapi.testclient import TestClient

    configure(monkeypatch, META_APP_SECRET=META_SECRET)
    process = Mock()
    monkeypatch.setattr(whatsapp, "process", process)
    client = TestClient(app)
    raw = json.dumps(payload([text_message()])).encode()
    assert (
        client.post(
            "/webhook/meta", content=raw, headers={"Content-Type": "application/json"}
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/webhook/meta",
            content=raw,
            headers={
                "Content-Type": "application/json",
                "X-Hub-Signature-256": "sha256=" + "0" * 64,
            },
        ).status_code
        == 403
    )
    process.assert_not_called()
    digest = hmac.new(META_SECRET.encode(), raw, hashlib.sha256).hexdigest()
    good = client.post(
        "/webhook/meta",
        content=raw,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": "sha256=" + digest,
        },
    )
    assert good.status_code == 200
    assert process.call_count == 1


def test_send_routes_to_meta(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import channel

    configure(
        monkeypatch,
        TWILIO_ACCOUNT_SID="AC" + token_hex(16),
        TWILIO_AUTH_TOKEN=token_hex(16),
        TWILIO_WHATSAPP_NUMBER="whatsapp:+12025550182",
    )
    calls: list[httpx.Request] = []
    result = {"messages": [{"id": WAMID}]}

    def post(url: str, **kwargs: object) -> httpx.Response:
        request = httpx.Request(
            "POST",
            url,
            json=kwargs.get("json"),  # type: ignore[arg-type]
            headers=kwargs.get("headers"),  # type: ignore[arg-type]
        )
        calls.append(request)
        return httpx.Response(200, json=result, request=request)

    monkeypatch.setattr(channel.httpx, "post", post)
    cfg = channel.Channel()
    assert channel.send(cfg, "whatsapp:+12025550199", body="hello") == WAMID
    url = str(calls[-1].url)
    assert url == f"https://graph.facebook.com/v21.0/{META_PHONE_ID}/messages"
    assert calls[-1].headers["authorization"] == f"Bearer {META_TOKEN}"
    body = json.loads(calls[-1].content)
    assert body == {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": "12025550199",
        "type": "text",
        "text": {"body": "hello", "preview_url": False},
    }
    channel.send(
        cfg, "whatsapp:+12025550199", media="https://demo.example/media/abc.pdf"
    )
    pdf = json.loads(calls[-1].content)
    assert pdf["type"] == "document"
    assert pdf["document"] == {
        "link": "https://demo.example/media/abc.pdf",
        "filename": "abc.pdf",
    }
    channel.send(cfg, "whatsapp:+12025550199", media="https://demo.example/media/a.mp3")
    audio = json.loads(calls[-1].content)
    assert audio["type"] == "audio"
    assert audio["audio"] == {"link": "https://demo.example/media/a.mp3"}


def test_send_error_is_meta_api_error(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import channel

    configure(monkeypatch)

    def reject(url: str, **kwargs: object) -> httpx.Response:
        request = httpx.Request("POST", url)
        return httpx.Response(
            400,
            json={"error": {"code": 131047, "message": "Re-engagement message"}},
            request=request,
        )

    monkeypatch.setattr(channel.httpx, "post", reject)
    cfg = channel.Channel()
    with pytest.raises(channel.MetaAPIError) as caught:
        channel.send(cfg, "whatsapp:+12025550199", body="hello")
    assert caught.value.code == 131047
    assert "Re-engagement" in str(caught.value)

    def gateway(url: str, **kwargs: object) -> httpx.Response:
        return httpx.Response(
            502, content=b"<html>bad gateway</html>", request=httpx.Request("POST", url)
        )

    monkeypatch.setattr(channel.httpx, "post", gateway)
    with pytest.raises(channel.MetaAPIError) as caught:
        channel.send(cfg, "whatsapp:+12025550199", body="hello")
    assert caught.value.code is None


def test_partial_meta_config_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.channel import Channel
    from pydantic import ValidationError

    monkeypatch.setenv("META_WHATSAPP_TOKEN", META_TOKEN)
    monkeypatch.setenv("META_PHONE_NUMBER_ID", META_PHONE_ID)
    monkeypatch.delenv("META_WHATSAPP_NUMBER", raising=False)
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://demo.example")
    monkeypatch.setenv("SARVAM_API_KEY", token_hex(20))
    with pytest.raises(ValidationError):
        Channel()
    monkeypatch.setenv("META_WHATSAPP_NUMBER", "")
    with pytest.raises(ValidationError):
        Channel()
    monkeypatch.setenv("META_WHATSAPP_NUMBER", META_NUMBER)
    monkeypatch.setenv("META_WHATSAPP_TOKEN", "")
    with pytest.raises(ValidationError):
        Channel()
    monkeypatch.setenv("META_WHATSAPP_TOKEN", META_TOKEN)
    assert Channel().meta_whatsapp_number == META_NUMBER


def test_meta_media_download_and_known_bad(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import channel, meta

    configure(monkeypatch)
    cfg = channel.Channel()
    note = meta.incoming(cfg, audio_message())
    data = b"OggS" + bytes(32) + b"OpusHead"
    info = {
        "mime_type": "audio/ogg; codecs=opus",
        "url": "https://cdn.example/media/abc",
        "sha256": hashlib.sha256(data).hexdigest(),
    }

    def lookup(url: str, **kwargs: object) -> httpx.Response:
        request = httpx.Request("GET", url)
        assert url == f"https://graph.facebook.com/v21.0/media-12345"
        assert kwargs["params"] == {"access_token": META_TOKEN}
        if "media-12345" in url:
            return httpx.Response(200, json=info, request=request)
        return httpx.Response(404, request=request)

    def fake_stream(method: str, url: str, **kwargs: object):
        class Stream:
            def __init__(self, response: httpx.Response) -> None:
                self.response = response

            def __enter__(self) -> httpx.Response:
                return self.response

            def __exit__(self, *args: object) -> None:
                return None

        return Stream(
            httpx.Response(200, request=httpx.Request(method, url), content=data)
        )

    monkeypatch.setattr(channel.httpx, "get", lookup)
    monkeypatch.setattr(channel.httpx, "stream", fake_stream)
    assert channel.download(cfg, note) == (data, "ogg")
    with pytest.raises(ValueError, match="single Meta"):
        channel.download(cfg, note.model_copy(update={"url": "../secret"}))
    with pytest.raises(ValueError, match="single Meta"):
        channel.download(cfg, note.model_copy(update={"count": 2}))
    monkeypatch.setattr(
        channel.httpx,
        "get",
        lambda url, **kwargs: httpx.Response(
            200,
            json={
                "mime_type": "image/jpeg",
                "url": "http://insecure.example/x",
            },
            request=httpx.Request("GET", url),
        ),
    )
    with pytest.raises(ValueError, match="Unexpected media type"):
        channel.download(cfg, note)
    monkeypatch.setattr(channel.httpx, "get", lookup)
    monkeypatch.setattr(
        channel,
        "LIMIT",
        20,
    )
    with pytest.raises(ValueError, match="8 MiB"):
        channel.download(cfg, note)
    monkeypatch.setattr(channel, "LIMIT", 8 * 1024 * 1024)
    monkeypatch.setattr(
        channel.httpx,
        "get",
        lambda url, **kwargs: httpx.Response(
            200,
            json={**info, "sha256": "0" * 64},
            request=httpx.Request("GET", url),
        ),
    )
    with pytest.raises(ValueError, match="checksum"):
        channel.download(cfg, note)


def test_reminder_status_mapping(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import meta

    reminder = SimpleNamespace(outcome="queued")
    db = Mock()
    db.scalar.return_value = reminder
    meta.status(db, {"id": WAMID, "status": "delivered"})
    assert reminder.outcome == "delivered"
    assert db.commit.called
    reminder.outcome = "queued"
    meta.status(db, {"id": WAMID, "status": "read"})
    assert reminder.outcome == "delivered"
    reminder.outcome = "queued"
    meta.status(db, {"id": WAMID, "status": "failed", "errors": [{"code": 131026}]})
    assert reminder.outcome == "failed"
    reminder.outcome = "queued"
    meta.status(db, {"id": WAMID, "status": "sent"})
    assert reminder.outcome == "queued"
    meta.status(db, {"status": "delivered"})
    assert reminder.outcome == "queued"
    db.scalar.return_value = None
    meta.status(db, {"id": WAMID, "status": "delivered"})


def test_support_link_uses_meta(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.main import app
    from fastapi.testclient import TestClient

    configure(monkeypatch)
    client = TestClient(app)
    response = client.get("/support/whatsapp")
    assert response.status_code == 200
    assert response.json() == {"url": "https://wa.me/12025550181?text=help"}
