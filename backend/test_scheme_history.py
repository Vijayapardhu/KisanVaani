from datetime import timedelta

from sqlalchemy.orm import Session


def test_conversation_remembers_order_and_switches(monkeypatch):
    from app import dialogue, scheme_history
    from app.db import FarmerState, Role, SchemeHistory, SchemeTopic, User, engine
    from app.groq import Transcript
    from app.schemes import schemes

    monkeypatch.setenv("SCHEME_DIALOGUE", "1")
    with Session(engine) as db:
        user = User(username="history", password_hash=b"x", role=Role.farmer)
        db.add(user)
        db.flush()
        state = "Andhra Pradesh"
        db.add(FarmerState(farmer_id=user.id, state=state))
        schemes(db, user, "en", "schemes")
        db.commit()
        turns = scheme_history.read(db, user.id, state)
        assert [item["id"] for item in turns[0]["list"]] == ["ap", "kisan", "crop"]

        def ask(question, context=None):
            reply = dialogue.dialogue(
                db,
                user,
                "en",
                Transcript(text=question, language="en"),
                context,
                "test",
                "damage_type",
            )
            db.commit()
            return reply

        prompts = []

        def model(key, payload):
            prompts.append(payload)
            scheme = payload["direct_reply"] or payload["recent_scheme"]
            return dialogue.Decision(
                intent="scheme",
                scheme=scheme,
                topic="who",
                evidence=payload["schemes"][scheme]["who"],
                reply="Whose name is on the land records?",
            )

        monkeypatch.setattr(dialogue, "decide", model)
        assert "Which one" in ask("Am I eligible for this?")[0]
        assert not prompts
        assert "land records" in ask("the second one")[2]
        assert prompts[-1]["direct_reply"] == "kisan"
        assert prompts[-1]["conversation"][-1]["farmer"] == "Am I eligible for this?"
        ask("I farm rented land")
        assert prompts[-1]["recent_scheme"] == "kisan"
        _, rows, _ = ask("Can I get it?")
        assert not rows
        assert prompts[-1]["conversation"][-1]["farmer"] == "I farm rented land"
        ask("Actually the first one")
        assert prompts[-1]["direct_reply"] == "ap"
        ask("Am I eligible for it?")
        assert prompts[-1]["direct_reply"] == "ap"
        ask("who can apply?", (state, "crop"))
        assert prompts[-1]["direct_reply"] == "crop"
        assert not scheme_history.read(db, user.id, "Bihar")
        assert not scheme_history.read(db, user.id + 1, state)
        assert b"rented land" not in db.get(SchemeHistory, user.id).encrypted
        scheme_history.forget(db, user.id)
        db.commit()
        assert not scheme_history.read(db, user.id, state)
        assert not db.get(SchemeTopic, user.id)
        assert db.get(FarmerState, user.id).state == state


def test_history_retention_and_language_references(monkeypatch):
    from app import scheme_history as h
    from app.db import Role, User, engine

    items = [{"id": "ap"}, {"id": "kisan"}]
    for phrase in ("రెండోది", "दूसरी योजना", "the second one", "2"):
        assert h.ordinal(phrase, items) == "kisan"
    assert not h.ordinal("I have 2 acres", items)
    with Session(engine) as db:
        user = User(username="demo", password_hash=b"x", role=Role.farmer)
        db.add(user)
        db.flush()
        for i in range(15):
            h.append(db, user.id, "Bihar", question=f"question {i} otp 123456")
        db.commit()
        turns = h.read(db, user.id, "Bihar")
        assert len(turns) == 10
        assert "123456" not in turns[-1]["farmer"]
        later = h.now() + timedelta(hours=25)
        monkeypatch.setattr(h, "now", lambda: later)
        assert not h.read(db, user.id, "Bihar")
