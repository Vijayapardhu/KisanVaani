import json
from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.orm import Session


def test_discovery_and_delivery(monkeypatch):
    from app import alerts, discovery
    from app.channel import identity
    from app.chat import telegram_menu
    from app.db import (
        Announcement,
        FarmerState,
        Role,
        SchemeMessage,
        SchemeSubscription,
        User,
        engine,
    )
    from app.reminders import inbound
    from app.telegram import command
    from app.telegram_ui import action

    sent = []
    voices = []
    attempts = []

    def synthesize(text, lang):
        attempts.append(lang)
        if len(attempts) == 1:
            raise TimeoutError
        return text.encode()

    monkeypatch.setattr(alerts, "voice_audio", synthesize)
    monkeypatch.setattr(
        alerts,
        "send_voice",
        lambda cfg, address, data: (
            voices.append((address, data.decode())) or 100 + len(voices)
        ),
    )
    monkeypatch.setattr(
        alerts,
        "send",
        lambda cfg, recipient, **kw: (
            sent.append((recipient, kw)) or str(200 + len(sent))
        ),
    )
    monkeypatch.setattr(
        alerts, "Channel", lambda: SimpleNamespace(telegram_bot_token=True)
    )
    url = discovery.PORTALS["Telangana"]
    old = b'<a href="/scheme/old">Old farmers scheme</a>'
    fresh = b'<a href="/new">Telangana launches new irrigation subsidy scheme</a>'
    with Session(engine) as db:
        discovery.record(db, url, "Telangana", old)
        for i, state in enumerate(["Telangana", "Bihar", "Telangana"], 1):
            sender = f"telegram:{i}"
            user = User(
                username=str(i),
                password_hash=b"x",
                phone=identity(sender),
                role=Role.farmer,
            )
            db.add(user)
            db.flush()
            contact = inbound(db, user, sender)
            contact.language = "en"
            db.add(FarmerState(farmer_id=user.id, state=state))
            db.commit()
            if i != 3:
                telegram_menu(db, user, "en", action("act:subscribe"))
                db.commit()
            contact.encrypted_address = None
            contact.language = "te" if i == 1 else "hi"
            db.commit()
        discovery.record(db, url, "Telangana", old + fresh)
        discovery.record(db, url, "Telangana", fresh)
        item = db.scalars(
            select(Announcement).where(Announcement.baseline.is_(False))
        ).one()
        item.translations = json.dumps(
            {
                "te": "తెలంగాణ నీటిపారుదల పథకం",
                "_guide": {
                    "benefits": ["Water support", "सिंचाई सहायता", "నీటి సాయం"],
                    "who": ["Small farmers", "छोटे किसान", "చిన్న రైతులు"],
                    "apply": ["Apply locally", "स्थानीय आवेदन", "స్థానికంగా దరఖాస్తు చేయండి"],
                },
            }
        )
        db.commit()
        assert not alerts.recent(db, "Bihar", "hi")
        assert (
            "తెలంగాణ" in telegram_menu(db, db.get(User, 1), "te", command("/latest"))[0]
        )
    alerts.dispatch()
    assert not voices
    alerts.dispatch()
    alerts.dispatch()
    assert attempts == ["te", "te"]
    assert len(voices) == 1 and voices[0][0] == "telegram:1"
    assert all(phrase in voices[0][1] for phrase in ("నీటి సాయం", "చిన్న రైతులు", "స్థానికంగా"))
    assert len(sent) == 1 and sent[0][0] == "telegram:1"
    assert "తెలంగాణ" in sent[0][1]["body"]
    assert sent[0][1]["buttons"][0][0][1] == url + "new"
    with Session(engine) as db:
        assert (
            db.get(SchemeMessage, (1, 201)).scheme
            == db.get(SchemeMessage, (1, 101)).scheme
        )
        assert db.get(SchemeMessage, (2, 201)) is None
        telegram_menu(db, db.get(User, 1), "te", command("/unsubscribe"))
        db.commit()
        assert not db.get(SchemeSubscription, 1)
        db.get(FarmerState, 2).state = "Telangana"
        db.commit()
        discovery.record(
            db,
            url,
            "Telangana",
            b'<a href="/more">New crop subsidy scheme for farmers</a>',
        )
        for item in db.scalars(
            select(Announcement).where(Announcement.translations.is_(None))
        ):
            item.translations = '{"hi":"किसानों के लिए नई योजना"}'
        db.commit()
    alerts.dispatch()
    assert all(
        recipient == "telegram:2" and "सूचना" in data["body"]
        for recipient, data in sent[1:]
    )
    assert len(sent) >= 2
    assert len(voices) == len(sent)
    assert "पुष्टि नहीं" in voices[-1][1]


def test_pib_scope():
    from app.discovery import FEEDS, LINKS, candidates

    def parse(title):
        raw = f"<rss><channel><item><title>{title}</title><link>https://pib.gov.in/PressReleaseIframePage.aspx?PRID=123</link></item></channel></rss>"
        return list(candidates(raw.encode(), FEEDS[0], None))

    for state in LINKS:
        assert parse(f"{state} launches farm scheme")[0][1] == state
    assert parse("Nationwide crop insurance scheme launched")[0][1] == "*"
    assert not parse("Crop insurance scheme launched")
    assert not parse("Bihar reviews farmers scheme")
    assert not parse("Bihar launches healthcare scheme")
    assert not parse("Bihar and Assam launch new crop scheme")
    assert not list(
        candidates(
            b'<a href="https://example.org/">New crop scheme</a>',
            "https://test.gov.in/",
            "Bihar",
        )
    )
