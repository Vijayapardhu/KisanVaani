from datetime import date
from secrets import token_hex
from unittest.mock import Mock
from urllib.parse import parse_qs, urlparse

import pytest
from demo import fixture
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from twilio.request_validator import RequestValidator


def test_registration() -> None:
    from app.main import app

    client = TestClient(app)
    body = {"username": "  Harvest_71  ", "password": token_hex(12) + "1x"}
    assert client.post("/register", json={**body, "role": "officer"}).status_code == 422
    assert (
        client.post("/register", json={**body, "password": "tiny"}).status_code == 422
    )
    result = client.post("/register", json=body)
    assert result.status_code == 201 and result.json()["role"] == "farmer"
    assert client.post("/register", json=body).status_code == 409
    assert (
        client.post("/login", json={**body, "username": "harvest_71"}).status_code
        == 200
    )
    assert client.post("/login", json=body).status_code == 200
    assert (
        client.get(
            "/officer/claims",
            headers={"Authorization": "Bearer " + result.json()["access_token"]},
        ).status_code
        == 403
    )


def test_chat_intake(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import chat, evidence, whatsapp
    from app.db import ChatPhoto, Claim, Status, User, Verification, engine
    from app.groq import Fields, Transcript
    from app.main import app
    from app.weather import Weather

    client = TestClient(app)
    token = token_hex(16)
    to = "whatsapp:+12025550102"
    for key, value in dict(
        TWILIO_ACCOUNT_SID="AC" + token_hex(16),
        TWILIO_AUTH_TOKEN=token,
        TWILIO_WHATSAPP_NUMBER=to,
        PUBLIC_BASE_URL="https://sandbox.example",
        SARVAM_API_KEY=token_hex(16),
    ).items():
        monkeypatch.setenv(key, value)
    sender = "whatsapp:+12025550101"
    outgoing = Mock()
    monkeypatch.setattr(chat, "send", outgoing)
    monkeypatch.setattr(whatsapp, "send", outgoing)
    monkeypatch.setattr(whatsapp, "speak", Mock())
    monkeypatch.setattr(whatsapp, "download", Mock(return_value=(b"note", "ogg")))
    monkeypatch.setattr(
        whatsapp,
        "transcribe",
        Mock(return_value=Transcript(language="en", text="test")),
    )
    monkeypatch.setattr(
        whatsapp,
        "extract",
        Mock(
            return_value=Fields(
                crop="rice",
                damage_type="flood",
                loss_date=date(2025, 6, 2),
                area_acres=2,
                village="Demo",
                survey_no="ABC",
            )
        ),
    )
    monkeypatch.setattr(
        evidence,
        "lookup",
        Mock(return_value=Weather(days=7, rain_mm=10, max_c=26, max_kmh=18)),
    )
    monkeypatch.setattr(evidence, "predict", Mock(return_value=[("flood", 0.9)] * 3))

    def send(body: str = "", mime: str = "", sid: str = "") -> None:
        form = {
            "MessageSid": sid or "SM" + token_hex(16),
            "NumMedia": "1" if mime else "0",
            "Body": body,
            "From": sender,
            "To": to,
            "MediaContentType0": mime,
        }
        path = "/webhook/whatsapp"
        sig = RequestValidator(token).compute_signature(
            "https://sandbox.example" + path, form
        )
        assert (
            client.post(
                path, data=form, headers={"X-Twilio-Signature": sig}
            ).status_code
            == 200
        )

    send(mime="audio/ogg")
    assert "JPEG" in outgoing.call_args_list[0].kwargs["body"]
    with Session(engine) as db:
        claim_id = db.query(Claim).one().id
        assert db.query(User).one().phone != sender

    def photo(index: int, gps: bool = True, sid: str = "") -> str:
        monkeypatch.setattr(
            chat,
            "media_bytes",
            Mock(return_value=(fixture(index, gps=gps), "image/jpeg")),
        )
        send(mime="image/jpeg", sid=sid)
        return outgoing.call_args.kwargs["body"]

    link = photo(0, False)
    code = link.split("#access=")[1]
    assert claim_id in link
    auth = client.post("/auth/whatsapp", json={"code": code})
    assert auth.status_code == 200
    assert client.post("/auth/whatsapp", json={"code": code}).status_code == 401
    headers = {"Authorization": "Bearer " + auth.json()["access_token"]}
    assert client.get("/claims", headers=headers).json() == [
        {"id": claim_id, "status": Status.submitted.value}
    ]
    with Session(engine) as db:
        db.add(
            Claim(
                id="KV-2020-000001",
                farmer_id=db.query(User).one().id,
                status=Status.submitted,
                crop="maize",
                damage_type="pest",
                survey_no="2",
                village="Example",
                area_acres=4,
                loss_date=date(2020, 1, 1),
            )
        )
        db.commit()
    assert "Choose a claim" in photo(1)
    send("photos " + claim_id)
    assert "30 minutes" in outgoing.call_args.kwargs["body"]
    sid = "SM" + token_hex(16)
    assert "1/3" in photo(1, sid=sid)
    count = outgoing.call_count
    photo(1, sid=sid)
    assert outgoing.call_count == count
    assert "different" in photo(1)
    engine.dispose()
    assert "2/3" in photo(2)
    assert "3/3" in photo(3)
    with Session(engine) as db:
        assert db.get(Verification, claim_id)
        assert not db.query(ChatPhoto).count()
    send("status")
    assert claim_id in outgoing.call_args.kwargs["body"]
    send("login")
    assert "#access=" in outgoing.call_args.kwargs["body"]

    registered = client.post(
        "/register", json={"username": "demo2", "password": token_hex(10) + "4a"}
    )
    access = {"Authorization": "Bearer " + registered.json()["access_token"]}
    url = client.post("/auth/connect", headers=access).json()["url"]
    command = parse_qs(urlparse(url).query)["text"][0]
    send(command)
    assert "Already linked" in outgoing.call_args.kwargs["body"]
    sender = "whatsapp:+12025550103"
    send(command)
    assert "Account linked" in outgoing.call_args.kwargs["body"]
    send("login")
    linked_code = outgoing.call_args.kwargs["body"].split("#access=")[1]
    login = client.post("/auth/whatsapp", json={"code": linked_code}).json()
    assert (
        client.get(
            "/claims", headers={"Authorization": "Bearer " + login["access_token"]}
        ).json()
        == []
    )
