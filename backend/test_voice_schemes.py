import json

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from test_telegram import configure, message, update, webhook


def test_scheme_voice_with_pending_claim(monkeypatch):
    from app import channel, whatsapp
    from app.accounts import chat_farmer
    from app.db import Announcement, Conversation, FarmerState, SchemeMessage, engine
    from app.discovery import now
    from app.groq import Transcript
    from app.main import app
    from app.reminders import inbound
    from app.voice_schemes import answer

    configure(monkeypatch)
    calls = []
    audio = []
    monkeypatch.setattr(
        channel,
        "_telegram_post",
        lambda cfg, method, data, **kw: calls.append(data) or {"message_id": 1},
    )
    monkeypatch.setattr(whatsapp, "download", lambda *_: (b"audio", "ogg"))
    monkeypatch.setattr(
        whatsapp, "speak", lambda text, lang, path: path.write_bytes(text.encode())
    )
    monkeypatch.setattr(
        whatsapp, "send_voice", lambda cfg, sender, data: audio.append(data.decode())
    )
    monkeypatch.setattr(
        whatsapp,
        "extract",
        lambda *_: (_ for _ in ()).throw(AssertionError("claim extraction")),
    )
    with Session(engine) as db:
        user = chat_farmer(db, "telegram:8001")
        contact = inbound(db, user, "telegram:8001")
        contact.language = "te"
        db.add(
            Conversation(
                farmer_id=user.id, language="te", draft_json="{}", pending_field="crop"
            )
        )
        db.add(FarmerState(farmer_id=user.id, state="Telangana"))
        db.commit()
        uid = user.id
        assert (
            answer(db, user, "en", "My crop was damaged by floods across two acres")
            is None
        )
        assert "guide:kisan:docs" in str(
            answer(db, user, "hi", "PM किसान योजना के लिए कौन से दस्तावेज चाहिए?")[1]
        )
        assert "guide:crop:apply" in str(
            answer(db, user, "en", "How can I apply for crop insurance?")[1]
        )
        db.rollback()
    client = TestClient(app)

    def ask(n, q, target=None):
        monkeypatch.setattr(
            whatsapp, "transcribe", lambda *_: Transcript(language="te", text=q)
        )
        r = webhook(
            client,
            update(
                message(
                    8001,
                    n,
                    reply_to_message=target,
                    voice={"file_id": "AgACAgUAAx1234567890", "mime_type": "audio/ogg"},
                ),
                n,
            ),
        )
        assert r.status_code == 200

    ask(1, "రైతులకూ కొత్త పదకాలు ఏమున్నాఈ?")
    assert "30" in audio[-1] and "రైతు భరోసా" in audio[-1]
    ask(2, "ఏ పత్రాలు కావాలి?")
    assert "ఆధార్" in audio[-1]
    with Session(engine) as db:
        db.add(
            Announcement(
                key="demo",
                state="Telangana",
                title="New irrigation scheme",
                url="https://example.gov.in/",
                discovered=now(),
                baseline=False,
                translations=json.dumps({"te": "కొత్త సాగునీటి పథకం"}),
            )
        )
        db.commit()
    ask(3, "కొత్త పథకాలు చెప్పండి")
    assert "కొత్త సాగునీటి పథకం" in audio[-1]
    assert "https://example.gov.in/" in calls[-1]["reply_markup"]
    ask(3, "కొత్త పథకాలు చెప్పండి")
    assert len(audio) == 3
    with Session(engine) as db:
        item = db.get(Announcement, "demo")
        item.translations = json.dumps(
            {
                "te": "కొత్త సాగునీటి పథకం",
                "_guide": {
                    "who": ["Small farmers", "छोटे किसान", "చిన్న రైతులు"],
                    "apply": ["Apply locally", "स्थानीय आवेदन", "స్థానికంగా దరఖాస్తు చేయండి"],
                },
            }
        )
        for mid in (43, 44):
            db.add(
                SchemeMessage(
                    farmer_id=uid,
                    message_id=mid,
                    state="Telangana",
                    scheme="notice:demo",
                )
            )
        db.get(FarmerState, uid).state = "Andhra Pradesh"
        db.commit()

    def target(mid, **fields):
        return {
            "message_id": mid,
            "chat": {"id": 8001, "type": "private"},
            "from": {"id": 123, "is_bot": True},
            **fields,
        }

    ask(5, "నాకు వర్తిస్తుందా?", target(43, text="🌾"))
    assert "చిన్న రైతులు" in audio[-1] and "స్థానికంగా" not in audio[-1]
    ask(6, "ఇది ఎలా చేయాలి?", target(44, voice={"file_id": "bot_voice_12345"}))
    assert "స్థానికంగా" in audio[-1]
    ask(
        7,
        "ఎంత వస్తుంది?",
        target(45, text="🧪 పరీక్ష సందేశం · ఆంధ్రప్రదేశ్ 🌾 అన్నదాత సుఖీభవ – పీఎం కిసాన్"),
    )
    assert "అన్నదాత" in audio[-1]
    ask(10, "ఇద్వార్ పదకానికి నేను యలా దరఖాస్స్ చేయాలి?", target(45, text="🧪"))
    assert (
        "✓" in calls[-1]["reply_markup"]
        or "guide:ap:apply" in calls[-1]["reply_markup"]
    )
    from app.schemes import scheme_data

    assert (
        scheme_data("Andhra Pradesh", "te", "ap")["sections"]["apply"]["text"]
        in audio[-1]
    )
    ask(8, "పంట నష్టం అయితే?", target(43, text="🌾"))
    assert "కొత్త సాగునీటి పథకం" in audio[-1]
    ask(9, "తెలియజేయండి", target(46, voice={"file_id": "unknown_voice_12345"}))
    assert "ఏ పథకం" in audio[-1]
    monkeypatch.setattr(
        whatsapp, "speak", lambda *_: (_ for _ in ()).throw(TimeoutError())
    )
    ask(4, "పీఎం కిసాన్ గురించి చెప్పండి")
    assert "పీఎం కిసాన్" in calls[-1]["text"]
    with Session(engine) as db:
        assert db.get(Conversation, uid).pending_field == "crop"
