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
        GROQ_API_KEY=token_hex(16),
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
