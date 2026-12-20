import logging
from datetime import UTC, date, datetime, timedelta
from secrets import token_hex
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from twilio.base.exceptions import TwilioRestException
from twilio.request_validator import RequestValidator


@pytest.fixture
def case() -> tuple[TestClient, list[dict[str, str]]]:
    from app.auth import issue
    from app.db import Claim, Role, Status, Transition, User, engine
    from app.main import app

    with Session(engine) as db:
        users = [
            User(username=f"demo{i}", role=r, password_hash=b"x")
            for i, r in enumerate([Role.farmer, Role.officer, Role.farmer, Role.admin])
        ]
        db.add_all(users)
        db.flush()
        claim = Claim(
            id="KV-2025-000001",
            farmer_id=users[0].id,
            status=Status.submitted,
            crop="Rice",
            damage_type="flood",
            survey_no="42",
            village="Test",
            area_acres=3,
            loss_date=date(2025, 5, 1),
            created_at=datetime(2025, 5, 31, 18, 30),
            transcript="Test 1234 5678 9012",
        )
        db.add(claim)
        db.flush()
        db.add(Transition(claim_id=claim.id, status=claim.status, actor_id=users[0].id))
        db.commit()
        return TestClient(app), [
            {"Authorization": "Bearer " + issue(u).access_token} for u in users
        ]


BASE = "/claims/KV-2025-000001"


@pytest.mark.parametrize("decision", ["approved", "rejected"])
def test_flow(case: tuple[TestClient, list[dict[str, str]]], decision: str) -> None:
    from app.db import Audit, Verification, engine

    client, (farmer, officer, other, admin) = case
    assert client.get(BASE, headers=other).status_code == 404
    assert client.get(BASE, headers=admin).status_code == 403
    assert client.get("/officer/claims", headers=officer).json()[0]["overdue"]
    assert "1234" not in client.get(BASE, headers=officer).text
    path = BASE + "/status"
    assert (
        client.post(path, headers=farmer, json={"status": "under_review"}).status_code
        == 403
    )

    def move(status: str, expected: int = 200) -> None:
        result = client.post(path, headers=officer, json={"status": status})
        assert result.status_code == expected, result.text

    move("approved", 409)
    move("under_review")
    move("under_review", 409)
    assert (
        client.get("/officer" + BASE + "/delivery", headers=officer).json()["delivery"]
        == "unlinked"
    )
    move("verified", 409)
    with Session(engine) as db:
        db.add(
            Verification(
                claim_id=BASE.split("/")[-1],
                fingerprint="test",
                result_json='{"claim_id":"KV-2025-000001","outcome":"pass","reasons":[],"photos":[],"weather":{"days":7,"rain_mm":2,"max_c":32,"max_kmh":12}}',
            )
        )
        db.commit()
    move("verified")
    move(decision)
    assert (
        client.post(
            BASE + "/withdraw", headers=farmer, json={"confirm": True}
        ).status_code
        == 409
    )
    move("settled")
    move("rejected", 409)
    data = client.get(BASE, headers=farmer).json()
    assert not data["overdue"] and data["status"] == "settled"
    assert [e["status"] for e in data["history"]] == [
        "submitted",
        "under_review",
        "verified",
        decision,
        "settled",
    ]
    assert all(e["timestamp"].endswith("Z") for e in data["history"])
    report = "/reports/monthly"
    assert client.get(report + "?month=2025-06", headers=farmer).status_code == 403
    assert client.get(report + "?month=2025-05", headers=officer).json()["total"] == 0
    assert client.get(report + "?month=2025-13", headers=officer).status_code == 422
    summary = client.get(report + "?month=2025-06", headers=officer).json()
    assert summary == dict(
        month="2025-06",
        total=1,
        crop={"rice": 1},
        damage_type={"flood": 1},
        status={"settled": 1},
    )
    csv = client.get(report + ".csv?month=2025-06", headers=officer)
    assert "2025-06,status,settled,1" in csv.text
    with Session(engine) as db:
        assert db.query(Audit).filter_by(action="export").count() == 1
        assert db.query(Audit).filter_by(action="status_change").count() == 4


def test_reminders(
    case: tuple[TestClient, list[dict[str, str]]],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    from app import reminders
    from app.channel import identity
    from app.db import Reminder, User, engine
    from app.tracking import deadline

    client, _ = case
    token = token_hex(16)
    sender = "whatsapp:+12025550101"
    for k, v in dict(
        TWILIO_ACCOUNT_SID="AC" + token_hex(16),
        TWILIO_AUTH_TOKEN=token,
        TWILIO_WHATSAPP_NUMBER="whatsapp:+12025550102",
        PUBLIC_BASE_URL="https://example.org",
        SARVAM_API_KEY=token_hex(16),
    ).items():
        monkeypatch.setenv(k, v)
    start = deadline(date(2025, 5, 1)) - timedelta(hours=72)
    with Session(engine) as db:
        user = db.query(User).filter_by(username="demo0").one()
        user.phone = identity(sender)
        contact = reminders.inbound(db, user, sender)
        contact.last_inbound = (
            (start + timedelta(hours=47)).astimezone(UTC).replace(tzinfo=None)
        )
        contact.language = "te"
        db.commit()
        assert sender.encode() not in contact.encrypted_address
    sid = "SM" + token_hex(16)
    send = Mock(side_effect=[sid, TwilioRestException(400, "mock", code=63016)])
    monkeypatch.setattr(reminders, "send", send)
    caplog.set_level(logging.ERROR)
    for hour, expected in [(47, 0), (48, 1), (49, 1), (66, 2), (66, 2), (72, 2)]:
        reminders.tick(start + timedelta(hours=hour))
        assert send.call_count == expected
    assert "మూడు" in send.call_args.kwargs["body"]
    assert "24-hour" in caplog.text and sender not in caplog.text
    path = "/webhook/reminder"
    form = {"MessageSid": sid, "MessageStatus": "undelivered", "ErrorCode": "63016"}
    assert client.post(path, data=form).status_code == 403
    sig = RequestValidator(token).compute_signature("https://example.org" + path, form)
    assert (
        client.post(path, data=form, headers={"X-Twilio-Signature": sig}).status_code
        == 204
    )
    with Session(engine) as db:
        assert db.query(Reminder).filter_by(outcome="outside_window").count() == 2


def test_closed_window(
    case: tuple[TestClient, list[dict[str, str]]], monkeypatch: pytest.MonkeyPatch
) -> None:
    from app import reminders
    from app.db import Contact, Reminder, engine
    from app.tracking import deadline

    due = deadline(date(2025, 5, 1))
    send = Mock()
    monkeypatch.setattr(reminders, "send", send)
    with Session(engine) as db:
        db.add(
            Contact(
                farmer_id=1,
                language="hi",
                encrypted_address=b"expired",
                last_inbound=(due - timedelta(hours=48))
                .astimezone(UTC)
                .replace(tzinfo=None),
            )
        )
        db.commit()
    reminders.tick(due - timedelta(hours=24))
    reminders.tick(due)
    send.assert_not_called()
    with Session(engine) as db:
        assert db.query(Reminder).one().outcome == "outside_window"
        assert db.get_one(Contact, 1).encrypted_address is None


def test_farmer_details_and_alert(case, monkeypatch):
    from app import reminders, status_alerts
    from app.channel import Channel, identity
    from app.chat import handle
    from app.db import PhotoTarget, User, engine
    from app.telegram import TelegramUpdate, translate

    client, (farmer, officer, other, _admin) = case
    path = "/officer" + BASE
    assert client.get(path + "/farmer", headers=other).status_code == 403
    assert (
        client.post(
            "/farmer/profile", headers=farmer, json={"name": "Test", "phone": "123"}
        ).status_code
        == 422
    )
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://example.org")
    monkeypatch.setenv("SARVAM_API_KEY", "test-local-config")
    alert = Mock()
    monkeypatch.setattr(status_alerts, "send", alert)
    monkeypatch.setattr("app.chat.step_reply", Mock())
    message = {
        "message_id": 1,
        "chat": {"type": "private", "id": 123},
        "from": {"id": 123, "is_bot": False},
        "contact": {
            "user_id": 123,
            "first_name": "🌾 Test_123 👨‍🌾",
            "phone_number": "+91 98765-43210",
        },
    }
    with Session(engine) as db:
        user = db.get_one(User, 1)
        user.phone = identity("telegram:123")
        contact = reminders.inbound(db, user, "telegram:123")
        contact.language = "te"
        db.add(
            PhotoTarget(
                farmer_id=user.id,
                claim_id=BASE.split("/")[-1],
                expires=datetime.now(UTC).replace(tzinfo=None) + timedelta(minutes=10),
            )
        )
        db.commit()
        monkeypatch.setattr("app.chat.state_at", lambda *_: None)
        monkeypatch.setattr("app.chat.greet", Mock())
        pin = {
            **message,
            "message_id": 2,
            "location": {"latitude": 16, "longitude": 81},
        }
        del pin["contact"]
        assert handle(
            db, Channel(), translate(TelegramUpdate(update_id=2, message=pin)), user
        )
        note = translate(TelegramUpdate(update_id=3, message=message))
        assert handle(db, Channel(), note, user)
        db.commit()
        message["contact"]["user_id"] = 888
        assert not translate(TelegramUpdate(update_id=4, message=message)).shared_phone
    data = client.get(path + "/farmer", headers=officer).json()
    assert data["profile"] == {"name": "Test", "phone": "+919876543210"}
    assert data["locations"][0]["lat"] == 16
    assert client.get("/farmer/profile", headers=other).json() is None
    for expected in (200, 409):
        assert (
            client.post(
                BASE + "/status", headers=officer, json={"status": "under_review"}
            ).status_code
            == expected
        )
    alert.assert_called_once()
    assert alert.call_args.args[1] == "telegram:123"
    assert "పరిశీలన" in alert.call_args.kwargs["body"]
    assert client.get(path + "/delivery", headers=officer).json()["delivery"] == "sent"


def test_remembered_farmer(case):
    from hashlib import sha256

    from app.db import AccessCode, engine

    client, (farmer, officer, _, _) = case
    client.base_url = "https://testserver"
    h = {"X-KV-Session": "1"}
    assert client.post("/auth/remember", headers=officer | h).status_code == 403
    assert client.post("/auth/remember", headers=farmer).status_code == 403
    r = client.post("/auth/remember", headers=farmer | h)
    assert r.status_code == 200
    assert "HttpOnly" in r.headers["set-cookie"]
    key = client.cookies["kv_farmer"]
    assert (
        client.post(
            "/auth/session", headers=h | {"Sec-Fetch-Site": "cross-site"}
        ).status_code
        == 403
    )
    session = client.post("/auth/session", headers=h).json()
    assert (
        session["role"] == "farmer" and session["session_id"] == r.json()["session_id"]
    )
    assert client.post("/auth/logout", headers=h).status_code == 200
    client.cookies.set("kv_farmer", key)
    assert client.post("/auth/session", headers=h).status_code == 401
    client.cookies.clear()
    client.post("/auth/remember", headers=farmer | h)
    with Session(engine) as db:
        entry = db.get_one(
            AccessCode, sha256(client.cookies["kv_farmer"].encode()).hexdigest()
        )
        entry.expires = datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=1)
        db.commit()
    assert client.post("/auth/session", headers=h).status_code == 401


@pytest.mark.parametrize("started", [True, False])
def test_withdraw_own_application(case, started):
    client, (farmer, officer, other, admin) = case
    url = BASE + "/withdraw"
    confirm = {"confirm": True}
    if started:
        assert (
            client.post(
                BASE + "/status", headers=officer, json={"status": "under_review"}
            ).status_code
            == 200
        )
    for who, code in ((other, 404), (officer, 403), (admin, 403)):
        assert client.post(url, headers=who, json=confirm).status_code == code
    assert client.post(url, headers=farmer, json={"confirm": False}).status_code == 409
    assert client.post(url, headers=farmer, json={}).status_code == 422
    assert client.post(url, headers=farmer, json=confirm).status_code == 200
    assert client.post(url, headers=farmer, json=confirm).status_code == 409
    claim = client.get(BASE, headers=officer).json()
    assert (
        claim["status"] == "withdrawn" and not claim["actions"] and not claim["overdue"]
    )
    assert claim["history"][-1]["status"] == "withdrawn"
    assert (
        client.post(
            BASE + "/status", headers=officer, json={"status": "under_review"}
        ).status_code
        == 409
    )


def test_restore_withdrawn_claim(case):
    """Farmer can restore a withdrawn claim within 30 days."""
    from app.db import Claim, Status, engine

    client, (farmer, officer, other, admin) = case

    # First withdraw the claim
    assert client.post(BASE + "/withdraw", headers=farmer, json={"confirm": True}).status_code == 200

    # Non-farmer cannot restore
    for who, code in ((officer, 403), (admin, 403), (other, 404)):
        assert client.post(BASE + "/restore", headers=who, json={"confirm": True}).status_code == code

    # Missing confirm -> 422
    assert client.post(BASE + "/restore", headers=farmer, json={}).status_code == 422

    # Restore successfully
    r = client.post(BASE + "/restore", headers=farmer, json={"confirm": True})
    assert r.status_code == 200
    assert r.json()["status"] == "submitted"

    # Cannot restore again (not withdrawn anymore)
    assert client.post(BASE + "/restore", headers=farmer, json={"confirm": True}).status_code == 409

    # Claim is back in the claims list
    claims = client.get("/claims", headers=farmer).json()
    assert any(c["id"] == "KV-2025-000001" for c in claims)


def test_restore_window_expired(case):
    """Cannot restore a claim withdrawn more than 30 days ago."""
    from app.db import Claim, Status, engine
    from datetime import UTC, datetime, timedelta

    client, (farmer, officer, other, admin) = case

    # Withdraw the claim
    assert client.post(BASE + "/withdraw", headers=farmer, json={"confirm": True}).status_code == 200

    # Backdate deleted_at to 31 days ago
    with Session(engine) as db:
        claim = db.get(Claim, "KV-2025-000001")
        claim.deleted_at = datetime.now(UTC) - timedelta(days=31)
        db.commit()

    # Restore should fail
    r = client.post(BASE + "/restore", headers=farmer, json={"confirm": True})
    assert r.status_code == 409

    # Restore within 30 days should work
    with Session(engine) as db:
        claim = db.get(Claim, "KV-2025-000001")
        claim.deleted_at = datetime.now(UTC) - timedelta(days=15)
        db.commit()

    r = client.post(BASE + "/restore", headers=farmer, json={"confirm": True})
    assert r.status_code == 200
    assert r.json()["status"] == "submitted"


def test_appeal_rejected_claim(case):
    """Farmer can appeal a rejected claim; MAO can verify or reject again."""
    from app.db import Claim, Status, engine

    client, (farmer, officer, other, admin) = case

    # First, reject the claim
    with Session(engine) as db:
        claim = db.get(Claim, "KV-2025-000001")
        claim.status = Status.rejected
        db.commit()

    # Non-farmer cannot appeal
    for who, code in ((officer, 403), (admin, 403), (other, 404)):
        assert client.post(BASE + "/appeal", headers=who, json={"reason": "test"}).status_code == code

    # Missing reason -> 422
    assert client.post(BASE + "/appeal", headers=farmer, json={}).status_code == 422
    # Empty reason -> 422
    assert client.post(BASE + "/appeal", headers=farmer, json={"reason": ""}).status_code == 422

    # Farmer appeals successfully
    r = client.post(BASE + "/appeal", headers=farmer, json={"reason": "Weather data was incorrect"})
    assert r.status_code == 200
    assert r.json()["status"] == "appeal_review"

    # Cannot appeal again
    assert client.post(BASE + "/appeal", headers=farmer, json={"reason": "again"}).status_code == 409

    # Admin can decide to verify
    r = client.post(
        BASE + "/appeal/decide",
        headers=admin,
        json={"decision": "verify", "note": "Evidence rechecked"},
    )
    assert r.status_code == 200
    assert r.json()["status"] == "verified"


def test_appeal_decide_reject(case):
    """MAO can reject an appealed claim again."""
    from app.db import Claim, Status, engine

    client, (farmer, officer, other, admin) = case

    # Set claim to appeal_review directly
    with Session(engine) as db:
        claim = db.get(Claim, "KV-2025-000001")
        claim.status = Status.appeal_review
        db.commit()

    # Non-MAO cannot decide
    for who, code in ((farmer, 403), (other, 403)):
        assert client.post(
            BASE + "/appeal/decide", headers=who, json={"decision": "verify"}
        ).status_code == code

    # Missing decision -> 422
    assert client.post(BASE + "/appeal/decide", headers=admin, json={}).status_code == 422
    # Invalid decision -> 422
    assert client.post(
        BASE + "/appeal/decide", headers=admin, json={"decision": "approve"}
    ).status_code == 422

    # Admin rejects again
    r = client.post(
        BASE + "/appeal/decide",
        headers=admin,
        json={"decision": "reject", "note": "Still insufficient evidence"},
    )
    assert r.status_code == 200
    assert r.json()["status"] == "rejected"


def test_merge_duplicate_claims(case):
    """Admin can merge a duplicate claim into the original."""
    from app.db import Claim, Evidence, Transition, User, Status, engine
    from sqlalchemy import select

    client, (farmer, officer, other, admin) = case

    # Create a duplicate claim
    with Session(engine) as db:
        farmer_user = db.scalar(select(User).where(User.username == "demo0"))
        dup = Claim(
            id="KV-2025-000002",
            farmer_id=farmer_user.id,
            status=Status.submitted,
            crop="Rice",
            damage_type="flood",
            survey_no="43",
            village="Test",
            area_acres=2,
            loss_date=date(2025, 5, 1),
            transcript="Duplicate claim",
        )
        db.add(dup)
        db.flush()
        # Add evidence to duplicate
        db.add(Evidence(
            claim_id="KV-2025-000002",
            path="/fake/path.jpg",
            latitude=10.0,
            longitude=70.0,
            taken_at=datetime(2025, 5, 1),
            phash="abc123",
            label="flood",
            confidence=0.9,
        ))
        db.commit()

    # Non-admin cannot merge
    for who, code in ((farmer, 403), (officer, 403), (other, 403)):
        r = client.post("/admin/claims/merge", headers=who, json={
            "source_claim_id": "KV-2025-000002",
            "target_claim_id": "KV-2025-000001",
            "reason": "Duplicate claim",
        })
        assert r.status_code == code

    # Same source and target
    r = client.post("/admin/claims/merge", headers=admin, json={
        "source_claim_id": "KV-2025-000001",
        "target_claim_id": "KV-2025-000001",
        "reason": "Duplicate claim",
    })
    assert r.status_code == 422

    # Valid merge
    r = client.post("/admin/claims/merge", headers=admin, json={
        "source_claim_id": "KV-2025-000002",
        "target_claim_id": "KV-2025-000001",
        "reason": "Duplicate claim filed twice",
    })
    assert r.status_code == 200
    assert r.json()["source_claim_id"] == "KV-2025-000002"
    assert r.json()["target_claim_id"] == "KV-2025-000001"

    # Source claim is marked as merged
    with Session(engine) as db:
        source = db.get(Claim, "KV-2025-000002")
        assert source.merged_into == "KV-2025-000001"

    # Evidence transferred to target
    with Session(engine) as db:
        ev = db.scalars(select(Evidence).where(Evidence.claim_id == "KV-2025-000001")).all()
        assert len(ev) >= 1

    # Source claim no longer appears in claims list
    claims = client.get("/claims", headers=farmer).json()
    claim_ids = [c["id"] for c in claims]
    assert "KV-2025-000002" not in claim_ids


def test_mobile_formats():
    from app.farmer_info import telegram_profile

    assert telegram_profile("🌾", "+919876543210").phone == "+919876543210"
    for phone in ("०९८७६५४३२१०", "00919876543210", "91 98765 43210", "(98765) 43210"):
        profile = telegram_profile("రాము 🌱", phone)
        assert profile.name == "రాము" and profile.phone == "+919876543210"


def test_land_and_receipt(case):
    from io import BytesIO

    from pypdf import PdfReader

    client, (farmer, officer, other, _) = case
    assert client.get("/farmer/land", headers=other).json() == []
    assert client.get("/farmer/land", headers=officer).status_code == 403
    assert client.get("/farmer/land", headers=farmer).json() == [
        {
            "id": BASE.split("/")[-1],
            "village": "Test",
            "crop": "Rice",
            "survey_no": "42",
            "area_acres": 3,
            "loss_date": "2025-05-01",
            "status": "submitted",
        }
    ]
    url = BASE + "/receipt"
    assert client.get(url, headers=other).status_code == 404
    assert client.get(url, headers=officer).status_code == 403
    before = client.get(url, headers=farmer)
    assert "Not shared" in PdfReader(BytesIO(before.content)).pages[0].extract_text()
    assert (
        client.post(
            "/farmer/profile",
            headers=farmer,
            json={"name": "Test Farmer", "phone": "9876543210"},
        ).status_code
        == 200
    )
    result = client.get(url, headers=farmer)
    assert "no-store" in result.headers["cache-control"]
    pdf = PdfReader(BytesIO(result.content))
    assert len(pdf.pages) == 1
    text = pdf.pages[0].extract_text()
    for value in (
        "Test Farmer",
        "Mobile number",
        "+919876543210",
        "Test",
        "Rice",
        "42",
        "3 acres",
    ):
        assert value in text


def test_partial_farmer_gallery(case):
    from app.db import ChatPhoto, FieldPin, engine

    client, (farmer, _, other, _) = case
    with Session(engine) as db:
        key = BASE.split("/")[-1]
        db.add(
            FieldPin(claim_id=key, latitude=16, longitude=81, captured=datetime.now())
        )
        db.add(ChatPhoto(claim_id=key, digest="demo", jpeg=b"test"))
        db.commit()
    result = client.get(BASE + "/media", headers=farmer)
    assert "no-store" in result.headers["cache-control"]
    assert result.json()["locations"][0]["lat"] == 16
    url = BASE + "/" + result.json()["photos"][0]
    assert client.get(url, headers=farmer).content == b"test"
    assert client.get(url, headers=other).status_code == 404
