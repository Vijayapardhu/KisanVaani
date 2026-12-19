import httpx
from sqlalchemy.orm import Session


def test_clarification_language_and_audio(monkeypatch):
    from unittest.mock import Mock

    from app import whatsapp
    from app.telegram_ui import say

    text, voice = Mock(), Mock()
    monkeypatch.setattr(whatsapp, "chat_reply", text)
    monkeypatch.setattr(whatsapp, "send_voice", voice)
    monkeypatch.setattr(
        whatsapp, "speak", lambda line, lang, path: path.write_bytes(line.encode())
    )
    for lang in ("te", "hi", "en"):
        note = Mock(sender="telegram:123", count=0)
        whatsapp.clarify(None, None, note, lang)
        text.assert_called_with(None, None, note, say("clarify", lang))
        voice.assert_not_called()
        note.count = 1
        whatsapp.clarify(None, None, note, lang, unheard=True)
        text.assert_called_with(None, None, note, say("voice_retry", lang))
        voice.assert_called_once_with(
            None, note.sender, say("voice_retry", lang).encode()
        )
        voice.reset_mock()


def test_unclear_before_location(monkeypatch):
    from app import dialogue as chat
    from app.db import Role, User, engine
    from app.groq import Transcript

    monkeypatch.setenv("SCHEME_DIALOGUE", "1")
    line = "ఏ పంట గురించి అడుగుతున్నారు?"
    decision = chat.Decision(
        intent="clarify", scheme="", topic="other", evidence="", reply=line
    )
    monkeypatch.setattr(chat, "decide", lambda *_: decision)
    with Session(engine) as db:
        farmer = User(username="new", password_hash=b"x", role=Role.farmer)
        db.add(farmer)
        db.flush()
        note = Transcript(language="te", text="ఆ పంట")
        assert chat.dialogue(db, farmer, "te", note, None, "test", None) == (
            line,
            None,
            line,
        )
        decision.reply = "Which crop?"
        assert chat.dialogue(db, farmer, "te", note, None, "test", None)[0] == chat.say(
            "clarify", "te"
        )


def test_contextual_spoken_answers(monkeypatch):
    from app import dialogue as chat
    from app.db import FarmerState, Role, User, engine
    from app.groq import Transcript
    from app.schemes import scheme_data

    monkeypatch.setenv("SCHEME_DIALOGUE", "1")
    with Session(engine) as db:
        farmer = User(username="test", password_hash=b"x", role=Role.farmer)
        db.add(farmer)
        db.flush()
        db.add(FarmerState(farmer_id=farmer.id, state="Andhra Pradesh"))
        source = scheme_data("Andhra Pradesh", "te", "ap")["sections"]

        def decision(key, payload):
            assert list(payload["schemes"]) == ["ap"]
            assert payload["pending_claim_field"] is None
            assert payload["alternative"]
            return chat.Decision(
                intent="scheme",
                scheme="ap",
                topic="apply",
                evidence=source["apply"]["text"],
                reply="సరే, ముందు రైతు సేవా కేంద్రంలో అడగండి.",
            )

        monkeypatch.setattr(chat, "decide", decision)
        note = Transcript(
            language="te", text="ekkada start cheyyali", alternate="ఎక్కడ మొదలుపెట్టాలి"
        )
        reply = chat.dialogue(
            db, farmer, "te", note, ("Andhra Pradesh", "ap"), "test", "crop"
        )
        assert reply[2].startswith("సరే")

        def followup(key, payload):
            assert payload["recent_scheme"] == "ap"
            assert payload["previous_topic"] == "apply"
            return chat.Decision(
                intent="scheme",
                scheme="ap",
                topic="benefits",
                evidence=source["who"]["text"],
                reply="మీకు అర్హత లేదు.",
            )

        monkeypatch.setattr(chat, "decide", followup)
        assert (
            chat.dialogue(db, farmer, "te", note, None, "test", None)[2]
            == source["who"]["text"]
        )
        monkeypatch.setattr(
            chat,
            "decide",
            lambda *_: chat.Decision(
                intent="claim", scheme="", topic="other", evidence="", reply=""
            ),
        )
        note.uncertain = True
        assert chat.dialogue(db, farmer, "te", note, None, "test", "crop")
        note.uncertain = False
        assert chat.dialogue(db, farmer, "te", note, None, "test", "crop") is None


def test_reject_unsupported_amount_and_wrong_script():
    from app.dialogue import Decision, supported

    source = "Support of ₹1,000 is available."
    decision = Decision(
        intent="scheme",
        scheme="test",
        topic="benefits",
        evidence=source,
        reply="You get ₹5,000.",
    )
    assert not supported(decision, "en", source)
    decision.reply = "Support is ₹1,000."
    assert supported(decision, "en", source)
    assert not supported(decision, "te", source)
    decision.reply = "Aapko support milta hai."
    assert not supported(decision, "en", source)
    decision.reply = "Support is ₹1,000."
    decision.evidence = "Made up evidence"
    assert not supported(decision, "en", source)


def test_uncertain_audio_second_pass(monkeypatch):
    from app import groq

    calls = []

    def post(*args, **kwargs):
        calls.append(kwargs["data"])
        data = {
            "text": "ఏ పత్రాలు కావాలి?"
            if len(calls) == 1
            else "What documents are required?",
            "language": "te" if len(calls) == 1 else "en",
            "segments": [{"avg_logprob": -1.2 if len(calls) == 1 else -0.2}],
        }
        return httpx.Response(
            200, json=data, request=httpx.Request("POST", "https://example.org")
        )

    monkeypatch.setattr(groq.httpx, "post", post)
    note = groq.transcribe("key", b"voice", "ogg", "te", True)
    assert note.alternate == "What documents are required?"
    assert note.uncertain
    assert "పథకానికి" in calls[0]["prompt"]
    assert "language" not in calls[1]
    assert "alternate" not in note.model_dump()
