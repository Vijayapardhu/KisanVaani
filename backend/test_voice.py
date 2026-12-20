import json
from secrets import token_hex
from unittest.mock import Mock

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from twilio.request_validator import RequestValidator


def test_voice(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import whatsapp as bot
    from app.channel import identity
    from app.db import Claim, Conversation, Role, Transition, User, engine
    from app.groq import Fields
    from app.main import app

    token = token_hex(16)
    account = "AC" + token_hex(16)
    url = "https://demo.example/webhook/whatsapp"
    sender = "whatsapp:+12025550101"
    recipient = "whatsapp:+12025550102"
    for key, value in dict(
        TWILIO_ACCOUNT_SID=account,
        TWILIO_AUTH_TOKEN=token,
        TWILIO_WHATSAPP_NUMBER=recipient,
        PUBLIC_BASE_URL="https://demo.example",
        SARVAM_API_KEY=token_hex(20),
    ).items():
        monkeypatch.setenv(key, value)
    with Session(engine) as db:
        db.add(
            User(
                username="farmer",
                role=Role.farmer,
                phone=identity(sender),
                password_hash=b"x",
            )
        )
        db.commit()
    client = TestClient(app)
    sid = "SM" + token_hex(16)
    form = {
        "From": sender,
        "To": recipient,
        "Body": "",
        "NumMedia": "1",
        "MessageSid": sid,
        "MediaContentType0": "audio/ogg",
        "MediaUrl0": f"https://api.twilio.com/2010-04-01/Accounts/{account}/Messages/{sid}/Media/ME{token_hex(16)}",
    }

    def deliver() -> None:
        signature = RequestValidator(token).compute_signature(url, form)
        response = client.post(
            "/webhook/whatsapp", data=form, headers={"X-Twilio-Signature": signature}
        )
        assert response.status_code == 200

    assert (
        client.post(
            "/webhook/whatsapp", data=form, headers={"X-Twilio-Signature": "bad"}
        ).status_code
        == 403
    )
    with monkeypatch.context() as trial:
        trial.setenv("TWILIO_INBOUND_ONLY", "true")
        process = Mock()
        trial.setattr(bot, "process", process)
        signature = RequestValidator(token).compute_signature(url, form)
        response = client.post(
            "/webhook/whatsapp", data=form, headers={"X-Twilio-Signature": signature}
        )
        assert response.status_code == 204
        assert response.headers["content-type"].startswith("text/plain")
        process.assert_not_called()
    outgoing = Mock()
    monkeypatch.setattr(bot, "send", outgoing)
    monkeypatch.setattr(
        bot, "speak", lambda text, language, path: path.write_bytes(b"mp3")
    )
    monkeypatch.setattr(bot, "download", lambda cfg, note: (b"audio", "ogg"))
    first = dict(
        crop="rice",
        area_acres=3,
        village="रामपुर",
        survey_no=None,
        loss_date="2025-06-02",
        damage_type="flood",
    )
    second = dict.fromkeys(Fields.model_fields)
    second["survey_no"] = "42"

    def response(data: dict) -> httpx.Response:
        return httpx.Response(200, json=data, request=httpx.Request("POST", url))

    def extraction(data: dict) -> httpx.Response:
        return response({"choices": [{"message": {"content": json.dumps(data)}}]})

    api = Mock(
        side_effect=[
            extraction(first),
            extraction(second),
        ]
    )
    monkeypatch.setattr(bot, "transcribe", lambda *_: bot.Transcript(text="వరి", language="te"))
    monkeypatch.setattr(httpx, "post", api)
    deliver()
    assert "సర్వే" in outgoing.call_args_list[0].kwargs["body"]
    with Session(engine) as db:
        assert db.query(Conversation).one().pending_field == "survey_no"
    engine.dispose()
    form.update(MessageSid="SM" + token_hex(16), NumMedia="0", Body="42")
    deliver()
    deliver()
    assert outgoing.call_count == 5
    payload = api.call_args.kwargs["json"]
    assert payload["model"] == "sarvam-105b"
    assert api.call_args.args[0] == "https://api.sarvam.ai/v2/chat/completions"
    assert "api-subscription-key" in api.call_args.kwargs["headers"]
    schema = payload["response_format"]["json_schema"]
    assert schema["strict"] and set(schema["schema"]["required"]) == set(
        Fields.model_fields
    )
    pdf = outgoing.call_args_list[3].kwargs["media"]
    assert client.get(pdf).content.startswith(b"%PDF")
    with Session(engine) as db:
        claim = db.query(Claim).one()
        assert claim.survey_no == "42" and claim.transcript == "వరి\n42"
        assert not db.query(Conversation).count()
        assert db.query(Transition).one().claim_id == claim.id
        form.update(MessageSid="SM" + token_hex(16), Body="status " + claim.id)
    deliver()
    assert outgoing.call_args.kwargs["body"].endswith("submitted")


def test_transcribe_hints_language_and_domain_terms(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app import groq

    calls: list[dict[str, object]] = []

    def post(*args: object, **kwargs: object) -> httpx.Response:
        calls.append(kwargs)
        return httpx.Response(
            200,
            json={"language": "Telugu", "text": "వరి పంటకు వరద నష్టం"},
            request=httpx.Request("POST", "https://api.groq.com"),
        )

    monkeypatch.setattr(httpx, "post", post)
    note = groq.transcribe("key", b"audio", "ogg", "te")
    assert note.language == "te"
    assert note.text == "వరి పంటకు వరద నష్టం"
    data = calls[0]["data"]
    assert data["language"] == "te"
    assert "వరి" in data["prompt"] and "వరద" in data["prompt"]
    assert "whisper-large-v3" in data["model"]


def test_download(monkeypatch: pytest.MonkeyPatch) -> None:
    from collections.abc import Iterator
    from contextlib import contextmanager

    from app import channel

    account = "AC" + token_hex(16)
    sid = "MM" + token_hex(16)
    token = token_hex(16)
    cfg = channel.Channel(
        twilio_account_sid=account,
        twilio_auth_token=token,
        twilio_whatsapp_number="whatsapp:+12025550101",
        public_base_url="https://demo.example",
        sarvam_api_key=token_hex(16),
    )
    note = channel.Incoming.model_validate(
        dict(
            From="whatsapp:+12025550102",
            To=cfg.twilio_whatsapp_number,
            MessageSid=sid,
            Body="",
            NumMedia=1,
            MediaContentType0="audio/ogg",
            MediaUrl0=f"https://api.twilio.com/2010-04-01/Accounts/{account}/Messages/{sid}/Media/ME{token_hex(16)}",
        )
    )
    data = b"OggS" + bytes(32) + b"OpusHead"

    @contextmanager
    def stream(method: str, url: str, **kwargs: object) -> Iterator[httpx.Response]:
        assert kwargs["auth"] == (account, token)
        yield httpx.Response(
            200,
            request=httpx.Request(method, url),
            content=data,
            headers={"content-type": "audio/ogg"},
        )

    monkeypatch.setattr(httpx, "stream", stream)
    assert channel.download(cfg, note) == (data, "ogg")
    with pytest.raises(ValueError, match="single"):
        channel.download(cfg, note.model_copy(update={"mime": "image/jpeg"}))
    with pytest.raises(ValueError, match="single"):
        channel.download(cfg, note.model_copy(update={"url": "https://example.org"}))
    monkeypatch.setattr(channel, "LIMIT", 20)
    with pytest.raises(ValueError, match="8 MiB"):
        channel.download(cfg, note)


def test_sandbox_spacing(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import channel

    cfg = channel.Channel(
        twilio_account_sid="AC" + token_hex(16),
        twilio_auth_token=token_hex(16),
        twilio_whatsapp_number="whatsapp:+12025550101",
        public_base_url="https://demo.example",
        sarvam_api_key=token_hex(16),
    )
    client = Mock()
    clock = Mock()
    clock.monotonic.side_effect = [10, 11, 12, 15]
    monkeypatch.setattr(channel, "_next_send", 0.0)
    monkeypatch.setattr(channel, "time", clock)
    monkeypatch.setattr(channel, "Client", client)
    channel.send(cfg, "whatsapp:+12025550102", body="Test")
    channel.send(
        cfg, "whatsapp:+12025550102", media="https://demo.example/media/test.pdf"
    )
    clock.sleep.assert_called_once_with(2)
    assert client.return_value.messages.create.call_count == 2
